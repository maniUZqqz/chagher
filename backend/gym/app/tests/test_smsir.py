# -*- coding: utf-8 -*-
"""آزمون‌های chgsms: کلاینتِ sms.ir، انتخابِ روش، کدِ ورود، موتورِ انبوه و ادمین — همه با سرورِ ساختگی (tests/fake_smsir.py)؛ هیچ پیامکِ واقعی."""
import importlib.util
import io
import logging
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.contrib.admin.models import LogEntry
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone

from app import sms_bulk, sms_provider
from app.models import CustomUser, PasswordResetOTP, SMSConfig, SMSOutbox
from app.models_sms import SMSBatch, SMSCampaign, SMSOptOut, SMSProviderLog, SMSRecipient, SMSSettings, opted_out
from app.sms_text import normalize, parse_list, parts, render
from app.smsir import SmsIrClient, SmsIrError
from .fake_smsir import FAKE_KEY, FakeSmsIr

C, R, B = SMSCampaign, SMSRecipient, SMSBatch


class TextTests(SimpleTestCase):
    """شماره، فهرستِ چسبانده‌شده و شمارِ بخش."""

    def test_normalize(self):
        """همهٔ شکل‌های رایج یکی می‌شوند؛ نامعتبر خالی."""
        for raw in ('09123456789', '۰۹۱۲۳۴۵۶۷۸۹', '+98 912 345 6789', '00989123456789', '989123456789', '9123456789', '0912-345-6789',
                    '+9809123456789', '\u200e09123456789\u200f', 9123456789):
            self.assertEqual(normalize(raw), '09123456789', raw)
        for raw in ('', None, '0912345678', '02112345678', 'abc', '091234567890'):
            self.assertEqual(normalize(raw), '', raw)

    def test_parse_list(self):
        """نام بعد از ویرگول یا فاصله، تکراری و نامعتبر شمرده می‌شوند."""
        rows, dup, bad = parse_list('09123456789، علی رضایی\n۰۹۱۲۳۴۵۶۷۸۹\n09350000001;09350000002\n09350000003 مریم\n09350000004 09350000005\nسلام\n0912')
        self.assertEqual(rows[:2], [('09123456789', 'علی رضایی'), ('09350000001', '')])
        self.assertEqual([p for p, _ in rows][2:], ['09350000002', '09350000003', '09350000004', '09350000005'])
        self.assertEqual(rows[3][1], 'مریم')
        self.assertEqual(dup, 1)
        self.assertEqual(len(bad), 2)

    def test_parts(self):
        """مرزهای ۷۰/۶۷ فارسی و ۱۶۰/۱۵۳ لاتین."""
        for text, n in (('', 0), ('س' * 70, 1), ('س' * 71, 2), ('س' * 134, 2), ('س' * 135, 3), ('a' * 160, 1), ('a' * 161, 2), ('a' * 306, 2),
                        ('a' * 307, 3), ('{' * 80, 1), ('{' * 81, 2), ('😀' * 35, 1), ('😀' * 36, 2)):
            self.assertEqual(parts(text)[0], n, text[:5])
        self.assertEqual(render('سلام {نام}', 'علی'), 'سلام علی')
        self.assertEqual(render('سلام {نام}'), 'سلام کاربر گرامی')


class Base(TestCase):
    """سرورِ ساختگی، تنظیماتِ آمادهٔ sms.ir و کشِ خالی."""

    @classmethod
    def setUpClass(cls):
        """سرور و نشانی‌اش."""
        super().setUpClass()
        cls.over = override_settings(SMSIR_READ_TIMEOUT=0.5, SMSIR_CONNECT_TIMEOUT=0.5, SMS_RESET_ASYNC=False, DISABLE_API_THROTTLING=False,
                                     SMS_GATEWAY_KEY='', SMS_GATEWAY_ENFORCE=False)
        cls.over.enable()
        cls.addClassCleanup(cls.over.disable)

    def setUp(self):
        """سرورِ تازه برای هر آزمون."""
        cache.clear()
        self.api = FakeSmsIr()
        self.addCleanup(self.api.stop)
        o = override_settings(SMSIR_BASE_URL=self.api.url)
        o.enable()
        self.addCleanup(o.disable)

    def smsir(self, **kw):
        """تنظیماتِ کامل با روشِ sms.ir برای هر دو کار."""
        st = SMSSettings.get_solo()
        st.set_api_key(FAKE_KEY)
        for k, v in dict(dict(otp_method='smsir', bulk_method='smsir', verify_template_id=123456, line_number=30001234567890, batch_pause=0,
                              credit_at=timezone.now()), **kw).items():
            setattr(st, k, v)
        st.save()
        return st


class ClientTests(Base):
    """قرارداد و دسته‌بندیِ خطاهای API."""

    def err(self, answer, status=None):
        """خطای یک ارسالِ انبوه با پاسخِ داده‌شده."""
        self.api.queue = [answer]
        with self.assertRaises(SmsIrError) as cm:
            SmsIrClient(FAKE_KEY).bulk(3000, 'x', ['09120000000'])
        self.assertNotIn(FAKE_KEY, cm.exception.message + repr(cm.exception))
        self.assertNotIn('0912', cm.exception.message)
        return cm.exception

    def test_contract(self):
        """مسیر، هدرِ کلید و بدنهٔ هر درخواست مطابقِ مستند است."""
        cl = SmsIrClient(FAKE_KEY)
        self.assertNotIn(FAKE_KEY, repr(cl))
        self.assertEqual(cl.credit(), Decimal('165.3'))
        self.assertEqual(cl.lines(), self.api.lines)
        self.assertEqual(cl.verify('09120000000', 5, {'CODE': '1234'}), {'message_id': 89545112, 'cost': Decimal('1.0')})
        when = timezone.now() + timedelta(hours=3)
        cl.bulk(3000, 'سلام', ['09120000000'], when)
        cl.like_to_like(3000, ['a', 'b'], ['09120000000', '09120000001'])
        cl.cancel_scheduled('p/1')
        self.assertEqual({c[3] for c in self.api.calls}, {FAKE_KEY})
        self.assertEqual(self.api.calls[2][:3], ('POST', 'send/verify', {'mobile': '09120000000', 'templateId': 5,
                                                                         'parameters': [{'name': 'CODE', 'value': '1234'}]}))
        self.assertEqual(self.api.calls[3][2], {'lineNumber': 3000, 'messageText': 'سلام', 'mobiles': ['09120000000'],
                                                'sendDateTime': int(when.timestamp())})
        self.assertEqual(self.api.calls[4][2], {'lineNumber': 3000, 'messageTexts': ['a', 'b'], 'mobiles': ['09120000000', '09120000001']})
        self.assertEqual(self.api.calls[5][:2], ('DELETE', 'send/scheduled/p%2F1'))

    def test_error_classes(self):
        """نامعلوم، قابلِ تکرار، حساب و گیرنده از هم جدا می‌شوند."""
        cases = [('timeout', 'uncertain'), ('drop', 'uncertain'), ((500, {'status': 0}), 'uncertain'), ((502, '<html>'), 'uncertain'),
                 ((200, 'not json'), 'uncertain'), ((200, {'status': 0}), 'uncertain'), ((429, ''), 'retryable'), ((400, {'status': 20}), 'retryable'),
                 ((401, {'status': 10}), 'account'), ((401, {'status': 12}), 'account'), ((400, {'status': 102}), 'account'),
                 ((400, {'status': 113}), 'account'), ((400, 'x'), 'account'), ((302, ''), 'account'), ((400, {'status': 115}), None),
                 ((400, {'status': 104}), None), ((400, {'status': 777}), None)]
        for answer, kind in cases:
            e = self.err(answer)
            self.assertEqual([k for k in ('uncertain', 'retryable', 'account') if getattr(e, k)], [kind] if kind else [], answer)
        self.assertIn('آی‌پی', self.err((401, {'status': 12})).message)

    def test_refused_is_safe(self):
        """سرورِ خاموش ⇒ حتماً نرفته."""
        with self.assertRaises(SmsIrError) as cm:
            SmsIrClient(FAKE_KEY, base_url='http://127.0.0.1:9/').credit()
        self.assertTrue(cm.exception.retryable)

    def test_limits(self):
        """بیش از ۱۰۰ شماره و پارامترِ بلند پیش از شبکه رد می‌شود."""
        cl = SmsIrClient(FAKE_KEY)
        for call, status in ((lambda: cl.bulk(1, 'x', ['0'] * 101), 105), (lambda: cl.verify('0', 1, {'CODE': '1' * 26}), 114),
                             (lambda: cl.like_to_like(1, ['a'], ['0', '1']), 110)):
            with self.assertRaises(SmsIrError) as cm:
                call()
            self.assertEqual(cm.exception.status, status)
        self.assertEqual(self.api.calls, [])


class OtpTests(Base):
    """کدِ ثبت‌نام و فراموشیِ رمز با هر روش."""
    phone = '09120001122'
    SEND, RESET = '/api/auth/send-register-code/', '/api/auth/password-reset/'

    def setUp(self):
        """نشانیِ فراموشیِ رمز از نقشهٔ آدرس‌ها."""
        super().setUp()
        from django.urls import reverse
        self.RESET = reverse('password-reset')

    def test_default_is_phone(self):
        """پس از نصب روشِ قبلی فعال است: کد در صفِ گوشی، بی‌تماس با sms.ir."""
        st = SMSSettings.get_solo()
        self.assertEqual((st.otp_method, st.bulk_method, st.fallback_to_phone), ('phone', 'phone', False))
        self.assertEqual(self.client.post(self.SEND, {'phone_number': self.phone}).status_code, 200)
        self.assertEqual(SMSOutbox.pending().count(), 1)
        self.assertEqual(self.api.calls, [])

    def test_register_with_smsir(self):
        """کد فقط با قالبِ verify می‌رود؛ نه در صفِ گوشی، نه در پاسخ، نه در گزارش و لاگ؛ و همان کد ثبت‌نام را تمام می‌کند."""
        self.smsir()
        with self.assertLogs('', logging.DEBUG) as logs:
            r = self.client.post(self.SEND, {'phone_number': self.phone})
        self.assertEqual(r.status_code, 200)
        method, path, body, _ = self.api.calls[0]
        code = body['parameters'][0]['value']
        self.assertEqual((path, body['mobile'], body['templateId'], body['parameters'][0]['name'], len(code)), ('send/verify', self.phone, 123456, 'CODE', 4))
        self.assertEqual(SMSOutbox.objects.count(), 0)
        self.assertEqual(self.client.get('/api/next-otp').json(), [])
        row = SMSProviderLog.objects.get()
        self.assertTrue(row.ok)
        blob = r.content.decode() + ' '.join(str(v) for v in row.__dict__.values() if v != row.message_id) + '\n'.join(
            x for x in logs.output if 'urllib3' not in x)
        self.assertNotIn(self.phone, blob)
        self.assertNotIn(FAKE_KEY, '\n'.join(logs.output))
        self.assertNotIn('"%s"' % code, r.content.decode())
        # تکراری در بازهٔ کوتاه: پیامکِ دوم نمی‌رود
        self.client.post(self.SEND, {'phone_number': self.phone})
        self.assertEqual(len(self.api.calls), 1)
        done = self.client.post('/api/auth/register/', {'phone_number': self.phone, 'password': 'StrongPass123', 'password_confirm': 'StrongPass123',
                                                        'verification_code': code})
        self.assertEqual(done.status_code, 201, done.content)
        again = self.client.post('/api/auth/register/', {'phone_number': '09120001123', 'password': 'StrongPass123',
                                                         'password_confirm': 'StrongPass123', 'verification_code': code})
        self.assertEqual(again.status_code, 400)

    def test_five_wrong_guesses(self):
        """سقفِ ۵ حدس با sms.ir هم برقرار است."""
        self.smsir()
        self.client.post(self.SEND, {'phone_number': self.phone})
        code = self.api.calls[0][2]['parameters'][0]['value']
        from app.sms_hook import verify_registration_code
        wrong = '1111' if code != '1111' else '2222'
        for _ in range(5):
            self.assertFalse(verify_registration_code(self.phone, wrong))
        self.assertFalse(verify_registration_code(self.phone, code))

    def test_failure_message_and_retry(self):
        """شکست ⇒ ۵۰۳ با پیامِ فارسیِ بی‌جزئیاتِ حساب، ثبت برای مالک، و تلاشِ بعدی «تکراری» حساب نمی‌شود؛ سقفِ ساعتی می‌ماند."""
        self.smsir()
        for answer, text in (((401, {'status': 10}), 'ممکن نیست'), ('timeout', 'پاسخِ سامانه'), ((400, {'status': 115}), 'فهرستِ سیاه'),
                             ((400, {'status': 113}), 'ممکن نیست'), ((429, ''), 'ممکن نیست')):
            self.api.queue = [answer]
            r = self.client.post(self.SEND, {'phone_number': self.phone})
            self.assertEqual(r.status_code, 503, answer)
            self.assertIn(text, r.json()['error'])
            self.assertNotIn('کلید', r.json()['error'])
        self.assertEqual(SMSOutbox.objects.count(), 0)
        self.assertTrue(SMSSettings.get_solo().has_open_error)
        self.assertEqual(SMSProviderLog.objects.filter(ok=False).count(), 5)
        self.assertEqual(self.client.post(self.SEND, {'phone_number': self.phone}).status_code, 429)

    def test_web_signup_shows_message(self):
        """ثبت‌نامِ وب همان پیام را نشان می‌دهد و در مرحلهٔ شماره می‌ماند."""
        self.smsir()
        self.api.queue = [(400, {'status': 102})]
        r = self.client.post('/panel/signup/', {'action': 'phone', 'phone_number': self.phone})
        self.assertContains(r, sms_provider.UNAVAILABLE)

    def test_fallback(self):
        """گزینهٔ جایگزین فقط وقتِ شکست کد را به صفِ گوشی می‌برد."""
        self.smsir(fallback_to_phone=True)
        self.client.post(self.SEND, {'phone_number': self.phone})
        self.assertEqual(SMSOutbox.objects.count(), 0)
        self.api.queue = [(500, '')]
        self.assertEqual(self.client.post(self.SEND, {'phone_number': '09120001133'}).status_code, 200)
        self.assertEqual(SMSOutbox.pending().get().phone, '09120001133')
        self.assertTrue(SMSProviderLog.objects.first().fallback)

    def test_test_numbers_never_reach_smsir(self):
        """شمارهٔ آزمونِ بازبینِ زنده (۰۰۰۰…) به sms.ir نمی‌رود."""
        self.smsir()
        self.client.post(self.SEND, {'phone_number': '00001234567'})
        self.assertEqual(self.api.calls, [])

    def test_reset(self):
        """فراموشیِ رمز: پاسخِ یکسان برای شمارهٔ ناشناخته، کدِ درست، بی‌صفِ گوشی و بی‌سرویسِ قبلی."""
        self.smsir()
        SMSConfig.objects.create(provider='kavenegar', api_key='x', sender_number='1', is_active=True)
        CustomUser.objects.create_user(phone_number=self.phone, password='OldPass12345')
        known = self.client.post(self.RESET, {'phone_number': self.phone})
        unknown = self.client.post(self.RESET, {'phone_number': '09120009999'})
        self.assertEqual((known.status_code, known.content), (unknown.status_code, unknown.content))
        self.assertEqual(len(self.api.calls), 1)
        self.assertEqual(self.api.calls[0][2]['parameters'][0]['value'], PasswordResetOTP.objects.get().code)
        self.assertEqual(SMSOutbox.objects.count(), 0)

    def test_reset_failure_does_not_leak_accounts(self):
        """پس از شکست، هر شماره‌ای (با حساب یا بی‌حساب) همان ۵۰۳ را می‌گیرد؛ شکستِ خودِ درخواست پاسخ را عوض نمی‌کند."""
        self.smsir()
        CustomUser.objects.create_user(phone_number=self.phone, password='OldPass12345')
        self.api.queue = [(400, {'status': 102})]
        self.assertEqual(self.client.post(self.RESET, {'phone_number': self.phone}).status_code, 200)
        a, b = (self.client.post(self.RESET, {'phone_number': p}) for p in (self.phone, '09120009999'))
        self.assertEqual((a.status_code, a.content), (503, b.content))
        cache.delete('smsir:otp-down')
        self.assertEqual(self.client.post(self.RESET, {'phone_number': self.phone}).status_code, 200)
        self.assertEqual(len(self.api.calls), 2)          # تلاشِ دوم واقعاً رفت

    def test_reset_runs_in_thread(self):
        """در حالتِ واقعی ارسال در نخِ جداست."""
        with override_settings(SMS_RESET_ASYNC=True), mock.patch('app.sms_provider.threading.Thread') as t:
            sms_provider.send_reset_code(self.phone, '1234', 600)
        t.return_value.start.assert_called_once()


class BulkTests(Base):
    """موتورِ انبوه: دسته‌بندی، بی‌تکراری، خطاها، زمان‌بندی، لغو و تحویل."""

    def camp(self, n=3, text='سلام', submit=True, **kw):
        """یک پیامکِ انبوه با n گیرندهٔ ساختگی."""
        c = sms_bulk.create_draft(title='t', text=text, entries=[('0912%07d' % i, 'ن%d' % i) for i in range(n)], **kw)
        return sms_bulk.submit(c) if submit else c

    def states(self, c):
        """شمارِ هر وضعیتِ گیرنده."""
        return sms_bulk.summary(c)['counts']

    def test_batches_of_100(self):
        """۲۳۰ گیرنده ⇒ ۱۰۰+۱۰۰+۳۰، هر شماره یک بار؛ اجرای دوباره چیزی نمی‌فرستد."""
        self.smsir()
        c = self.camp(230)
        self.assertEqual(self.api.calls, [])               # تأیید در درخواستِ وب چیزی نمی‌فرستد
        sms_bulk.run()
        self.assertEqual([len(x[2]['mobiles']) for x in self.api.sent()], [100, 100, 30])
        self.assertEqual(len({m for x in self.api.sent() for m in x[2]['mobiles']}), 230)
        c.refresh_from_db()
        self.assertEqual((c.status, self.states(c)), ('done', {'sent': 230}))
        sms_bulk.run()
        self.assertEqual(len(self.api.sent()), 3)
        st = SMSSettings.get_solo()
        self.assertEqual((st.learned_part_cost, st.credit), (Decimal('2.000'), Decimal('165.3')))
        self.assertEqual(sms_bulk.summary(c)['cost'], Decimal('460'))

    def test_personal_uses_like_to_like(self):
        """{نام} ⇒ likeToLike با متنِ هر نفر."""
        self.smsir()
        self.camp(2, 'سلام {نام}')
        sms_bulk.run()
        self.assertEqual(self.api.sent()[0][1:3], ('send/likeToLike', {'lineNumber': 30001234567890, 'messageTexts': ['سلام ن0', 'سلام ن1'],
                                                                       'mobiles': ['09120000000', '09120000001']}))

    def test_partial_batch(self):
        """messageIds: صفر = فهرستِ سیاه، null = نادرست."""
        self.smsir()
        c = self.camp(3)
        self.api.queue = [(200, {'status': 1, 'data': {'packId': 'p', 'messageIds': [11, 0, None], 'cost': 2.5}})]
        sms_bulk.run()
        self.assertEqual(self.states(c), {'sent': 1, 'blacklist': 1, 'failed': 1})
        self.assertEqual(sms_bulk.retry_failed(c), 1)
        sms_bulk.run()
        self.assertEqual(self.api.sent()[1][2]['mobiles'], ['09120000002'])

    def test_timeout_is_never_resent(self):
        """مهلتِ خواندن ⇒ نامعلوم و توقف؛ ادامه فقط بقیه را می‌فرستد."""
        self.smsir()
        c = self.camp(150)
        self.api.queue = ['timeout']
        sms_bulk.run()
        c.refresh_from_db()
        self.assertEqual((c.status, self.states(c)), ('paused', {'uncertain': 100, 'pending': 50}))
        sms_bulk.run()
        self.assertEqual(len(self.api.sent()), 1)
        sms_bulk.resume(c)
        sms_bulk.run()
        first, second = (set(x[2]['mobiles']) for x in self.api.sent())
        self.assertEqual((len(second), first & second), (50, set()))

    def test_crash_mid_batch(self):
        """قطعِ کارگر پس از ثبتِ دسته و پیش از پاسخ ⇒ اجرای بعدی دوباره نمی‌فرستد."""
        self.smsir()
        c = self.camp(5)
        with mock.patch('app.sms_bulk._accepted', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            sms_bulk.run()
        self.assertEqual(self.states(c), {'sending': 5})
        out = sms_bulk.run()
        self.assertEqual((out['recovered'], self.states(c), len(self.api.sent())), (1, {'uncertain': 5}, 1))

    def test_429_backs_off(self):
        """سقفِ نرخ ⇒ به صف برمی‌گردد و بعداً یک بار می‌رود."""
        self.smsir()
        c = self.camp(2)
        self.api.queue = [(429, '')]
        sms_bulk.run()
        sms_bulk.run()
        c.refresh_from_db()
        self.assertEqual((c.status, self.states(c), len(self.api.sent())), ('sending', {'pending': 2}, 1))
        self.assertGreater(c.next_try_at, timezone.now())
        C.objects.update(next_try_at=timezone.now())
        sms_bulk.run()
        self.assertEqual(self.states(c), {'sent': 2})

    def test_429_gives_up_politely(self):
        """پس از چند شکستِ پیاپی متوقف می‌شود."""
        self.smsir()
        c = self.camp(1)
        self.api.queue = [(429, '')] * 6
        for _ in range(6):
            C.objects.update(next_try_at=None)
            sms_bulk.run()
        c.refresh_from_db()
        self.assertEqual((c.status, self.states(c)), ('paused', {'pending': 1}))

    def test_account_errors_pause(self):
        """کلید/اعتبار/خط ⇒ توقف، هیچ گیرنده‌ای نمی‌سوزد."""
        for answer, word in (((401, {'status': 10}), 'کلید'), ((401, {'status': 12}), 'آی‌پی'), ((400, {'status': 102}), 'اعتبار'),
                             ((400, {'status': 113}), 'قالب')):
            self.smsir()
            c = self.camp(2)
            self.api.queue = [answer]
            sms_bulk.run()
            c.refresh_from_db()
            self.assertEqual((c.status, self.states(c)), ('paused', {'pending': 2}))
            self.assertIn(word, c.last_error)
            sms_bulk.cancel(c)

    def test_blacklist_rejection_isolates_number(self):
        """اگر کلِ دسته برای یک شماره رد شود، نصف‌نصف جدا می‌شود و بقیه می‌روند."""
        self.smsir()
        c, real = self.camp(4), self.api.default

        def picky(method, path, data):
            """دسته‌ای که شمارهٔ بد دارد رد می‌شود."""
            if data and '09120000002' in data.get('mobiles', []):
                return 400, {'status': 115}
            return real(method, path, data)
        self.api.default = picky
        sms_bulk.run()
        self.assertEqual(self.states(c), {'sent': 3, 'blacklist': 1})

    def test_optout_checked_twice(self):
        """لغوکرده‌ها در ساخت و درست پیش از ارسال کنار می‌روند؛ کدِ ورود اثری نمی‌گیرد."""
        self.smsir()
        SMSOptOut.objects.create(phone='09120000000')
        CustomUser.objects.create_user(phone_number='09120000001', password='x', no_marketing_sms=True)
        c = self.camp(4)
        self.assertEqual((c.recipients.count(), c.excluded), (2, {'optout': 2}))
        SMSOptOut.objects.create(phone='09120000002')
        sms_bulk.run()
        self.assertEqual(self.api.sent()[0][2]['mobiles'], ['09120000003'])
        self.assertEqual(self.states(c), {'optout': 1, 'sent': 1})
        self.assertEqual(opted_out(['09120000001', '09120000003']), {'09120000001'})
        self.assertEqual(self.client.post('/api/auth/send-register-code/', {'phone_number': '09120000000'}).status_code, 200)
        self.assertEqual(self.api.calls[-1][1], 'send/verify')

    def test_pause_and_cancel(self):
        """توقف و لغو جلوی دسته‌های بعدی را می‌گیرند؛ کارِ ناممکن خطای روشن می‌دهد."""
        self.smsir()
        c = self.camp(3)
        sms_bulk.pause(c)
        sms_bulk.run()
        self.assertEqual(self.api.sent(), [])
        sms_bulk.resume(c)
        sms_bulk.cancel(c)
        sms_bulk.run()
        self.assertEqual((self.api.sent(), self.states(c)), ([], {'cancelled': 3}))
        with self.assertRaises(sms_bulk.BulkError):
            sms_bulk.resume(c)
        d = self.camp(1)
        with self.assertRaises(sms_bulk.BulkError):          # دوبار زدنِ دکمهٔ ارسال
            sms_bulk.submit(d)

    def test_cancel_between_batches(self):
        """لغو وسطِ کار: دستهٔ دوم نمی‌رود."""
        self.smsir()
        c = self.camp(150)
        with mock.patch('app.sms_bulk._throttle', side_effect=lambda x: sms_bulk.cancel(C.objects.get(pk=c.pk))):
            sms_bulk.run()
        self.assertEqual((len(self.api.sent()), self.states(c)), (1, {'sent': 100, 'cancelled': 50}))

    def test_schedule(self):
        """کمتر از ۱ ساعت رد؛ دور نگه داشته؛ نزدیک با sendDateTime سپرده؛ لغو ⇒ DELETE؛ زیرِ یک ساعت خودمان سرِ وقت."""
        self.smsir()
        with self.assertRaises(sms_bulk.BulkError):
            self.camp(1, scheduled_at=timezone.now() + timedelta(minutes=50))
        c = self.camp(2, scheduled_at=timezone.now() + timedelta(hours=5))
        sms_bulk.run()
        self.assertEqual(self.api.sent(), [])
        when = timezone.now() + timedelta(minutes=90)
        C.objects.update(scheduled_at=when)
        sms_bulk.run()
        self.assertEqual(self.api.sent()[0][2]['sendDateTime'], int(when.timestamp()))
        c.refresh_from_db()
        self.assertEqual((c.status, sms_bulk.summary(c)['handed']), ('done', 2))
        sms_bulk.cancel_handed(c)
        self.assertEqual(sms_bulk.run()['cancelled'], 1)
        self.assertEqual(('DELETE', 'send/scheduled/pack-1'), self.api.calls[-2][:2] if self.api.calls[-1][1] == 'credit' else self.api.calls[-1][:2])
        self.assertEqual(self.states(c), {'cancelled': 2})
        d = self.camp(1, scheduled_at=timezone.now() + timedelta(hours=2, minutes=30))
        C.objects.filter(pk=d.pk).update(scheduled_at=timezone.now() + timedelta(minutes=30))
        sms_bulk.run()
        self.assertEqual(self.states(d), {'pending': 1})
        C.objects.filter(pk=d.pk).update(scheduled_at=timezone.now())
        sms_bulk.run()
        self.assertNotIn('sendDateTime', self.api.sent()[-1][2])

    def test_late_schedule_needs_decision(self):
        """زمانِ گذشته هنگامِ تأیید/ادامه/تکرار بی‌تصمیم رد می‌شود؛ کارگرِ دیررسیده هم خودکار نمی‌فرستد."""
        self.smsir()
        past = timezone.now() - timedelta(hours=6)
        for status, fn in (('approval', sms_bulk.approve), ('paused', sms_bulk.resume)):
            c = self.camp(1, scheduled_at=timezone.now() + timedelta(hours=5))
            C.objects.filter(pk=c.pk).update(status=status, scheduled_at=past)
            c.refresh_from_db()
            with self.assertRaisesMessage(sms_bulk.BulkError, 'گذشته است'):
                fn(c)
            with self.assertRaises(sms_bulk.BulkError):
                fn(c, new_time=timezone.now() + timedelta(minutes=10))
            c.refresh_from_db()
            self.assertEqual((c.status, c.scheduled_at), (status, past))
            sms_bulk.run()
            self.assertEqual(self.api.sent(), [])
            later = timezone.now() + timedelta(hours=9)
            fn(c, new_time=later)
            self.assertEqual((c.status, c.scheduled_at), ('queued', later))
            sms_bulk.run()
            self.assertEqual(self.api.sent(), [])
            C.objects.filter(pk=c.pk).update(status=status, scheduled_at=past)
            c.refresh_from_db()
            fn(c, send_now=True)
            sms_bulk.run()
            self.assertEqual(self.states(c), {'sent': 1})
            self.api.calls.clear()
        d = self.camp(1, scheduled_at=timezone.now() + timedelta(hours=5))
        C.objects.filter(pk=d.pk).update(scheduled_at=past)          # کارگر ساعت‌ها خواب بوده
        sms_bulk.run()
        d.refresh_from_db()
        self.assertEqual((d.status, self.states(d), self.api.sent()), ('paused', {'pending': 1}, []))
        with self.assertRaisesMessage(sms_bulk.BulkError, 'گذشته است'):
            R.objects.filter(campaign=d).update(state='failed')
            sms_bulk.retry_failed(d)

    def test_delivery(self):
        """وضعیتِ تحویل از pack خوانده می‌شود و وقتی همه نهایی شد دیگر نمی‌پرسد."""
        self.smsir()
        c = self.camp(3)
        sms_bulk.run()
        self.assertNotIn('send/pack/pack-1', [x[1] for x in self.api.calls])
        self.api.packs['pack-1'] = [{'messageId': 1000, 'deliveryState': 1}, {'messageId': 1001, 'deliveryState': 2}, {'messageId': 1002, 'deliveryState': 5}]
        B.objects.update(next_poll_at=timezone.now())
        self.assertEqual(sms_bulk.run()['polled'], 1)
        self.assertEqual(self.states(c), {'delivered': 1, 'undelivered': 1, 'sent': 1})
        self.api.packs['pack-1'][2]['deliveryState'] = 7
        B.objects.update(next_poll_at=timezone.now())
        sms_bulk.run()
        self.assertEqual(self.states(c), {'delivered': 1, 'undelivered': 1, 'blacklist': 1})
        self.assertIsNone(B.objects.get().next_poll_at)

    def test_old_method(self):
        """روشِ قبلی: بی‌سرویسِ فعال دلیلِ روشن؛ با سرویسِ فعال تک‌تک از همان تابعِ قدیمی؛ قطعِ ارتباط ⇒ نامعلوم."""
        with self.assertRaisesMessage(sms_bulk.BulkError, 'برنامهٔ گوشی فقط کد می‌فرستد'):
            self.camp(1)
        SMSConfig.objects.create(provider='kavenegar', api_key='secret-old', sender_number='1', is_active=True)
        c = self.camp(3)
        answers = [{'success': True, 'message_id': 7}, {'success': False, 'error': 'رد'}, {'success': False, 'error': 'خطا در ارسال پیامک: secret-old'}]
        with mock.patch('app.sms_service.KavenegarService.send_sms', side_effect=answers) as send, mock.patch('app.sms_bulk._throttle'):
            sms_bulk.run()
        self.assertEqual([x.args for x in send.call_args_list], [('0912000000%d' % i, 'سلام') for i in range(3)])
        c.refresh_from_db()
        self.assertEqual((c.status, self.states(c)), ('paused', {'sent': 1, 'failed': 1, 'uncertain': 1}))
        self.assertNotIn('secret-old', c.last_error + ''.join(B.objects.values_list('error', flat=True)))
        self.assertEqual(self.api.calls, [])

    def test_command_and_lock(self):
        """دستورِ sms_worker کار می‌کند و با قفلِ گرفته‌شده کنار می‌کشد."""
        import tempfile
        self.smsir()
        self.camp(1)
        with tempfile.TemporaryDirectory() as d, override_settings(SMS_WORKER_LOCK=d + '/lock'):
            with sms_bulk.worker_lock() as mine:
                self.assertTrue(mine)
                out = io.StringIO()
                call_command('sms_worker', stdout=out)
                self.assertIn('busy', out.getvalue())
            out = io.StringIO()
            call_command('sms_worker', stdout=out)
            self.assertIn('batches=1', out.getvalue())

    def test_needed_script_queries(self):
        """پرس‌وجوهای ExecCondition با جدول‌های واقعی می‌خوانند و کارِ مانده را می‌بینند."""
        spec = importlib.util.spec_from_file_location('needed', Path(sms_bulk.__file__).parent / 'deploy' / 'sms_worker_needed.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        connection.ensure_connection()
        raw = connection.connection
        fake = mock.Mock(execute=lambda q, a: raw.execute(q, a), close=lambda: None)
        with mock.patch.object(mod.sqlite3, 'connect', return_value=fake):
            self.assertFalse(mod.needed('x'))
            self.smsir()
            self.assertFalse(mod.needed('x'))
            c = self.camp(1)
            self.assertTrue(mod.needed('x'))
            C.objects.filter(pk=c.pk).update(scheduled_at=timezone.now() + timedelta(hours=4))
            self.assertFalse(mod.needed('x'))
            C.objects.filter(pk=c.pk).update(status='done')
            B.objects.create(campaign=c, size=1, status='accepted', next_poll_at=timezone.now())
            self.assertTrue(mod.needed('x'))
            B.objects.update(next_poll_at=None)
            SMSSettings.objects.update(credit_at=timezone.now() - timedelta(hours=7))
            self.assertTrue(mod.needed('x'))


class AdminTests(Base):
    """صفحه‌های ادمین: کلیدِ فقط‌نوشتنی، شرطِ روشن‌کردن، آزمایش، نوشتن و تأییدِ انبوه."""
    URL = '/admin/app/smssettings/1/change/'

    def setUp(self):
        """ورودِ مالکِ آزمونی."""
        super().setUp()
        self.boss = CustomUser.objects.create_superuser(phone_number='09120007777', password='Admin-pass-1')
        self.client.force_login(self.boss)

    def form(self, **kw):
        """بدنهٔ فرمِ تنظیمات."""
        return dict({'otp_method': 'phone', 'bulk_method': 'phone', 'verify_param': '#CODE#', 'verify_template_id': '', 'line_number': '',
                     'batch_pause': 3, 'part_cost': '', 'low_credit': 100}, **kw)

    def test_key_is_write_only_and_encrypted(self):
        """کلید رمزشده در دیتابیس است، فقط ۴ نویسه‌اش دیده می‌شود و در تاریخچهٔ ادمین نیست."""
        self.assertRedirects(self.client.get('/admin/app/smssettings/'), self.URL)
        self.assertRedirects(self.client.post(self.URL, self.form(new_api_key=FAKE_KEY)), self.URL)
        st = SMSSettings.get_solo()
        self.assertEqual((st.api_key(), st.verify_param), (FAKE_KEY, 'CODE'))
        with connection.cursor() as cur:
            cur.execute('SELECT * FROM app_smssettings')
            self.assertNotIn(FAKE_KEY, str(cur.fetchall()))
        page = self.client.get(self.URL)
        self.assertNotContains(page, FAKE_KEY)
        self.assertContains(page, '••••••••XYZW')
        self.assertNotIn(FAKE_KEY, ' '.join(LogEntry.objects.values_list('change_message', flat=True)))
        self.client.post(self.URL, self.form())                   # خالی ⇒ کلید می‌ماند
        self.assertEqual(SMSSettings.get_solo().api_key(), FAKE_KEY)
        with override_settings(SECRET_KEY='another-secret-key-for-test-only'):
            self.assertEqual(SMSSettings.get_solo().api_key(), '')
            with self.assertRaisesMessage(SmsIrError, 'دوباره وارد کنید'):
                SMSSettings.get_solo().client()
        self.client.post(self.URL, self.form(clear_api_key='on'))
        self.assertEqual(SMSSettings.get_solo().smsir_key_enc, '')

    def test_bad_key_error_does_not_echo(self):
        """کلیدِ نادرست در صفحهٔ خطا تکرار نمی‌شود."""
        r = self.client.post(self.URL, self.form(new_api_key='کلید-بد-secret'))
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'کلید-بد-secret')

    def test_cannot_switch_half_configured(self):
        """sms.ir بدونِ کلید/قالب/خط انتخاب نمی‌شود."""
        r = self.client.post(self.URL, self.form(otp_method='smsir', bulk_method='smsir'))
        self.assertContains(r, 'شناسهٔ قالب را وارد کنید')
        self.assertContains(r, 'شمارهٔ خط را وارد کنید')
        self.assertEqual(SMSSettings.get_solo().otp_method, 'phone')

    def test_switch_needs_approved_template(self):
        """کدِ ورود فقط با قالبِ تأییدشده و پارامترِ درست روی sms.ir می‌رود؛ وضعیت با روشِ قبلی هم ذخیره و دیده می‌شود."""
        st = SMSSettings.get_solo()
        st.set_api_key(FAKE_KEY)
        st.save()
        self.api.templates = {1: (1, ['CODE'], None), 3: (3, ['CODE'], 'متن نامناسب'), 4: None, 5: (2, ['NAME'], None), 6: 'timeout'}
        for tid, text in ((1, 'در حالِ بررسی'), (3, 'متن نامناسب'), (4, 'قالبی با این شناسه'), (5, 'پارامترِ قالب'), (6, 'خوانده نشد')):
            r = self.client.post(self.URL, self.form(otp_method='smsir', verify_template_id=tid))
            self.assertContains(r, 'کدِ ورود روی sms.ir نرفت')
            self.assertContains(r, text)
            self.assertEqual(SMSSettings.get_solo().otp_method, 'phone')
        self.assertRedirects(self.client.post(self.URL, self.form(verify_template_id=1)), self.URL)
        self.assertContains(self.client.get(self.URL), 'در حالِ بررسی')
        self.api.templates[1] = (2, ['CODE'], None)
        self.assertContains(self.client.post('/admin/app/smssettings/test-connection/', follow=True), '✔ تأییدشده')
        self.assertRedirects(self.client.post(self.URL, self.form(otp_method='smsir', verify_template_id=1)), self.URL)
        self.assertEqual((SMSSettings.get_solo().otp_method, SMSSettings.get_solo().template_state()[0]), ('smsir', True))
        n = len(self.api.calls)                                   # ذخیرهٔ بی‌ربط ⇒ بی‌تماس با sms.ir
        self.assertRedirects(self.client.post(self.URL, self.form(otp_method='smsir', verify_template_id=1, low_credit=5)), self.URL)
        self.assertEqual(len(self.api.calls), n)
        self.assertContains(self.client.post(self.URL, self.form(otp_method='smsir', verify_template_id=4)), 'قالبی با این شناسه')
        self.assertEqual(SMSSettings.get_solo().verify_template_id, 1)
        self.api.templates[1] = None                              # برگشت به روشِ قبلی همیشه ممکن است
        self.assertRedirects(self.client.post(self.URL, self.form(verify_template_id=1)), self.URL)
        self.assertEqual(SMSSettings.get_solo().otp_method, 'phone')
        self.assertFalse([c for c in self.api.calls if c[0] == 'POST'])

    def test_menu_name_and_phone_stalled(self):
        """نامِ منو «تنظیماتِ پیامک» است و خوابیدنِ برنامهٔ گوشی هشدار می‌دهد (شمارهٔ آزمون و روشِ sms.ir نه)."""
        page = self.client.get('/admin/')
        self.assertContains(page, '>تنظیماتِ پیامک')
        self.assertContains(page, 'سرویس‌های قبلی (تنظیمات SMS)')
        past = timezone.now() - timedelta(minutes=1)
        SMSOutbox.objects.create(phone='00001234567', code='1111', expires_at=past)
        self.assertEqual(SMSSettings.get_solo().phone_stalled, 0)
        SMSOutbox.objects.create(phone='09120000001', code='1111', expires_at=past)
        self.assertEqual(SMSSettings.get_solo().phone_stalled, 1)
        self.assertContains(self.client.get(self.URL), 'برنامهٔ پیامکِ گوشی کد نمی‌فرستد')
        self.assertContains(self.client.get('/admin/'), '1 هشدار')
        SMSOutbox.objects.create(phone='09120000002', code='2222', sent=True, sent_at=timezone.now(), expires_at=past)
        self.assertEqual(SMSSettings.get_solo().phone_stalled, 0)
        SMSOutbox.objects.all().delete()
        SMSOutbox.objects.create(phone='09120000001', code='1111', expires_at=past)
        self.smsir()
        self.assertEqual(SMSSettings.get_solo().phone_stalled, 0)

    def test_unknown_cost_needs_tick_and_test_sms_teaches(self):
        """هزینهٔ نامعلوم ⇒ تأیید تیکِ جدا می‌خواهد؛ «پیامکِ آزمایشی» از خطِ انبوه هزینهٔ هر بخش را یاد می‌دهد و برآورد و کفایتِ اعتبار کار می‌کند."""
        self.smsir(credit=Decimal('3'))
        c = sms_bulk.create_draft(title='t', text='سلام', entries=[('0912000000%d' % i, '') for i in range(4)])
        url, do = '/admin/app/smscampaign/%d/change/' % c.pk, '/admin/app/smscampaign/%d/do/' % c.pk
        self.assertContains(self.client.get(url), 'name="cost_ok"')
        self.assertContains(self.client.post(do, {'act': 'confirm', 'sure': 'on'}, follow=True), 'هنوز معلوم نیست')
        c.refresh_from_db()
        self.assertEqual(c.status, 'draft')
        self.client.post('/admin/app/smssettings/test-sms/', {'phone': '09120005555', 'kind': 'verify', 'sure': 'on'})
        self.assertIsNone(SMSSettings.get_solo().cost_per_part())
        self.client.post('/admin/app/smssettings/test-sms/', {'phone': '09120005555', 'kind': 'bulk', 'sure': 'on'})
        self.assertEqual(SMSSettings.get_solo().cost_per_part(), Decimal('2'))
        page = self.client.get(url)
        self.assertNotContains(page, 'name="cost_ok"')
        self.assertEqual(page.context['estimate'], '۸')
        self.assertContains(page, 'اول sms.ir را شارژ کنید')
        self.client.post(do, {'act': 'confirm', 'sure': 'on'})
        c.refresh_from_db()
        self.assertEqual(c.status, 'queued')

    def test_resume_late_from_page(self):
        """«ادامه» برای زمانِ گذشته در صفحه تصمیم می‌خواهد؛ زمانِ تازهٔ جلالی پذیرفته می‌شود."""
        from accounting import jalali
        self.smsir(part_cost=1)
        c = sms_bulk.create_draft(title='t', text='x', entries=[('09120000001', '')])
        C.objects.update(status='paused', scheduled_at=timezone.now() - timedelta(hours=6))
        do = '/admin/app/smscampaign/%d/do/' % c.pk
        self.assertContains(self.client.get('/admin/app/smscampaign/%d/change/' % c.pk), 'name="send_now"')
        day = timezone.localdate() + timedelta(days=2)
        new = {'send_date': jalali.fmt(day), 'send_time': '18:30'}
        for data, word in (({}, 'گذشته است'), (dict(new, send_now='on'), 'هر دو با هم'), ({'send_time': '18:30'}, 'هم تاریخ لازم است')):
            self.assertContains(self.client.post(do, dict(data, act='resume'), follow=True), word)
            c.refresh_from_db()
            self.assertEqual(c.status, 'paused')
        self.client.post(do, dict(new, act='resume'))
        c.refresh_from_db()
        self.assertEqual((c.status, timezone.localtime(c.scheduled_at).strftime('%H:%M'), timezone.localtime(c.scheduled_at).date()), ('queued', '18:30', day))

    def test_connection_button(self):
        """آزمایشِ اتصال فقط credit و line را می‌خواند، خط‌ها را به فهرست می‌آورد؛ GET بسته است."""
        st = SMSSettings.get_solo()
        st.set_api_key(FAKE_KEY)
        st.save()
        self.assertEqual(self.client.get('/admin/app/smssettings/test-connection/').status_code, 405)
        r = self.client.post('/admin/app/smssettings/test-connection/', follow=True)
        self.assertEqual([c[1] for c in self.api.calls], ['credit', 'line'])
        self.assertContains(r, '۱۶۵٫۳')
        self.assertContains(r, '<option value="10001234">')
        self.assertRedirects(self.client.post(self.URL, self.form(otp_method='smsir', bulk_method='smsir', verify_template_id=5, line_number=10001234)), self.URL)
        SMSSettings.objects.update(credit=5)
        self.assertContains(self.client.get(self.URL), 'حساب را شارژ کنید')
        self.assertContains(self.client.get('/admin/'), '1 هشدار')

    def test_test_sms_needs_confirmation(self):
        """پیامکِ آزمایشی فقط با تیک و فقط به شمارهٔ نوشته‌شده."""
        self.smsir()
        url = '/admin/app/smssettings/test-sms/'
        self.client.post(url, {'phone': '09120005555', 'kind': 'verify'})
        self.assertEqual(self.api.calls, [])
        self.client.post(url, {'phone': '۰۹۱۲۰۰۰۵۵۵۵', 'kind': 'verify', 'sure': 'on'})
        self.client.post(url, {'phone': '09120005555', 'kind': 'bulk', 'sure': 'on'})
        self.assertEqual([(c[1], c[2].get('mobile') or c[2]['mobiles'][0]) for c in self.api.calls],
                         [('send/verify', '09120005555'), ('send/bulk', '09120005555')])

    def test_compose_preview_confirm(self):
        """فیلتر + فهرست ⇒ پیش‌نمایش ⇒ تأیید با تیک ⇒ صف؛ در وب هیچ ارسالی نیست."""
        self.smsir(part_cost=Decimal('1.5'))
        CustomUser.objects.create_user(phone_number='09120000001', password='x', gym_name='باشگاهِ الف')
        CustomUser.objects.create_user(phone_number='09900000009', password='x', account_type='gym_client')
        r = self.client.post('/admin/app/smscampaign/add/', {'title': 'جشنواره', 'text': 'سلام {نام}', 'account_types': ['coach'],
                                                             'pasted': '09120000001\n09120000002، مریم\n12345'})
        c = C.objects.get()
        url = '/admin/app/smscampaign/%d/change/' % c.pk
        self.assertRedirects(r, url)
        self.assertEqual(sorted(c.recipients.values_list('phone', 'name')), [('09120000001', 'باشگاهِ الف'), ('09120000002', 'مریم')])
        page = self.client.get(url)
        self.assertContains(page, 'سلام باشگاهِ الف')
        self.assertEqual(page.context['estimate'], '۳')
        do = '/admin/app/smscampaign/%d/do/' % c.pk
        self.client.post(do, {'act': 'confirm'})
        c.refresh_from_db()
        self.assertEqual(c.status, 'draft')
        self.client.post(do, {'act': 'confirm', 'sure': 'on'})
        c.refresh_from_db()
        self.assertEqual((c.status, self.api.calls), ('queued', []))
        sms_bulk.run()
        self.assertContains(self.client.get(url), 'فرستاده شد')
        self.assertContains(self.client.get('/admin/app/smscampaign/'), 'جشنواره')
        self.assertEqual(LogEntry.objects.filter(object_id=str(c.pk)).count(), 2)

    def test_compose_rejects_empty(self):
        """بی‌گیرنده و زمانِ نزدیک رد می‌شود."""
        r = self.client.post('/admin/app/smscampaign/add/', {'title': 't', 'text': 'x'})
        self.assertContains(r, 'گیرنده‌ای انتخاب نشده')
        r = self.client.post('/admin/app/smscampaign/add/', {'title': 't', 'text': 'x', 'pasted': '09120000001', 'send_date': '۱۴۰۴/۰۱/۰۱', 'send_time': '۱۰:۰۰'})
        self.assertContains(r, 'دستِ‌کم یک ساعت')
        self.assertEqual(C.objects.count(), 0)

    def test_user_list_actions(self):
        """انتخاب در فهرستِ کاربران ⇒ صفحهٔ نوشتن؛ اکشنِ لغوِ تبلیغات پرچم را روشن می‌کند."""
        u = CustomUser.objects.create_user(phone_number='09120000001', password='x')
        r = self.client.post('/admin/app/customuser/', {'action': 'bulk_sms_action', '_selected_action': [u.pk]})
        self.assertRedirects(r, '/admin/app/smscampaign/add/')
        self.client.post('/admin/app/smscampaign/add/', {'title': 't', 'text': 'x'})
        self.assertEqual(C.objects.get().recipients.get().phone, '09120000001')
        self.client.post('/admin/app/customuser/', {'action': 'no_marketing_action', '_selected_action': [u.pk]})
        u.refresh_from_db()
        self.assertTrue(u.no_marketing_sms)
        self.assertContains(self.client.get('/admin/app/customuser/%d/change/' % u.pk), 'پیامکِ تبلیغاتی نفرست')

    def test_other_pages_and_permissions(self):
        """فهرستِ لغو، گزارش و منو باز می‌شوند؛ کارمندِ بی‌مجوز راهی ندارد."""
        self.client.post('/admin/app/smsoptout/add/', {'phone': '+989120000001', 'reason': 'خودش خواست'})
        self.assertEqual(SMSOptOut.objects.get().phone, '09120000001')
        for u in ('/admin/app/smsoptout/', '/admin/app/smsproviderlog/', '/admin/app/smscampaign/add/'):
            self.assertEqual(self.client.get(u).status_code, 200, u)
        self.assertContains(self.client.get('/admin/'), '✉️ پیامک')
        self.smsir()
        self.assertContains(self.client.get('/admin/app/smsoutbox/'), 'روشِ کدِ ورود الان sms.ir است')
        c = sms_bulk.create_draft(title='t', text='x', entries=[('09120000001', ''), ('09120000002', '')])
        staff = CustomUser.objects.create_user(phone_number='09120008888', password='x', is_staff=True)
        self.client.force_login(staff)
        for method, u in (('post', '/admin/app/smscampaign/%d/do/' % c.pk), ('post', '/admin/app/smssettings/test-connection/'),
                          ('post', '/admin/app/smssettings/test-sms/'), ('get', '/admin/app/smscampaign/%d/change/' % c.pk),
                          ('get', '/admin/app/smscampaign/add/'), ('get', self.URL)):
            self.assertEqual(getattr(self.client, method)(u).status_code, 403, u)
        self.assertEqual(self.api.calls, [])

    def test_insight_adapter_respects_optout(self):
        """یادآوریِ «کنترل بازدید» هم به لغوکرده نمی‌رود."""
        try:
            from chagher_insight.adapters import optout_checker
        except ImportError:
            self.skipTest('nm_insight نصب نیست')
        u = CustomUser.objects.create_user(phone_number='09120000001', password='x')
        self.assertFalse(optout_checker(u.pk))
        SMSOptOut.objects.create(phone='09120000001')
        self.assertTrue(optout_checker(u.pk))
