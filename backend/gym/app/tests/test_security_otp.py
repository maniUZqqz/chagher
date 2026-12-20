# -*- coding: utf-8 -*-
"""آزمون‌های امنیتیِ کدِ پیامکی (chgsec ۱۴۰۵/۰۹/۲۱–۲۲): کد در پاسخ نیست، peek ۴۰۴ است، سقفِ ارسال/حدس، کدِ اضطراریِ تأییدشده، کلیدِ گیت‌وی، شماره‌های آزمونِ بی‌پیامک، CORS، webhook، بی‌لاگِ کد.

جزئیاتِ ۰۹/۲۲: کدِ اضطراریِ کوتاه‌تر از ۸ نویسه پذیرفته نمی‌شود؛ در حالتِ نرمِ گیت‌وی کدِ «فراموشیِ رمز» فقط به درخواستِ کلیددار داده می‌شود؛
ردیفِ شماره‌های آزمون (پیشوندِ 0000) هرگز به گوشیِ فرستنده نمی‌رسد.
"""
import logging
import re
import time

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings
from rest_framework import status

from app import sms_hook
from app.middleware_secure import ForceHttpsMiddleware
from app.models import CustomUser, PasswordResetOTP, SMSOutbox
from app.otp_guard import client_ip, mask_phone
from .utils import BaseAPITestCase, create_user

PHONE = '09121234567'
PHONE2 = '09127654321'
UUID_RE = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')


def _send(client, phone=PHONE, **extra):
    """درخواستِ کدِ ثبت‌نام برای phone."""
    return client.post('/api/auth/send-register-code/', {'phone_number': phone}, **extra)


def _register(client, code, phone=PHONE, **extra):
    """ثبت‌نام با کدِ code (رمزِ ثابتِ آزمون)."""
    return client.post('/api/auth/register/', {
        'phone_number': phone, 'password': 'StrongPass123', 'password_confirm': 'StrongPass123',
        'verification_code': code}, **extra)


def _stored_code(phone=PHONE):
    """کدِ ثبت‌نامِ ذخیره‌شده در کش (برای آزمون؛ در دنیای واقعی فقط روی گوشیِ کاربر است)."""
    return cache.get('reg_otp:%s' % phone)


class _Base(BaseAPITestCase):
    """پایهٔ آزمون‌های این فایل: کشِ پاک در شروع و پایان (کد/شمارنده/تأییدِ اضطراری در کش‌اند)."""

    def setUp(self):
        """کش را پاک می‌کند."""
        cache.clear()

    def tearDown(self):
        """کش را برای آزمونِ بعدی پاک می‌کند."""
        cache.clear()


# ───────────────────────── ۱) کد در پاسخِ API نیست؛ peek ۴۰۴ است ─────────────────────────

class OTPNotInResponseTests(_Base):
    """کدِ پیامکی روی سرور هرگز در پاسخ نمی‌آید، هرچه پرچم بگوید؛ ابزارِ peek ناپیداست."""

    @override_settings(CHAGHER_PRODUCTION=True, SMS_RETURN_CODE_IN_RESPONSE=True)
    def test_production_never_returns_code_even_if_flag_on(self):
        """با پرچمِ روشن هم روی سرور 'debug' و کد در پاسخ نیست."""
        response = _send(self.client)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertNotIn('debug', response.json())
        self.assertNotIn(_stored_code(), response.content.decode('utf-8'))

    @override_settings(CHAGHER_PRODUCTION=False, SMS_RETURN_CODE_IN_RESPONSE=True)
    def test_local_dev_can_still_return_code(self):
        """توسعهٔ محلی با پرچمِ روشن هنوز کد را می‌بیند (تنها کاربردِ باقی‌مانده)."""
        response = _send(self.client)
        self.assertEqual(response.json()['debug']['code'], _stored_code())

    @override_settings(CHAGHER_PRODUCTION=False, SMS_RETURN_CODE_IN_RESPONSE=False)
    def test_flag_off_means_no_code_in_dev_too(self):
        """پرچمِ خاموش ⇒ در توسعه هم نه."""
        self.assertNotIn('debug', _send(self.client).json())

    @override_settings(CHAGHER_PRODUCTION=True, SMS_RETURN_CODE_IN_RESPONSE=True)
    def test_peek_is_404_in_production_regardless_of_flag(self):
        """peek روی سرور ۴۰۴ است؛ حتی وقتی برای شماره کدِ فعالی هست و پرچم روشن است."""
        _send(self.client)
        response = self.client.get('/api/auth/peek-register-code/', {'phone_number': PHONE})
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertNotIn(_stored_code(), response.content.decode('utf-8'))
        self.assertIsNone(sms_hook.peek_registration_code(PHONE))

    @override_settings(CHAGHER_PRODUCTION=False, SMS_RETURN_CODE_IN_RESPONSE=True)
    def test_peek_works_only_in_local_dev(self):
        """در توسعهٔ محلی با پرچم، peek کار می‌کند."""
        _send(self.client)
        response = self.client.get('/api/auth/peek-register-code/', {'phone_number': PHONE})
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.json()['code'], _stored_code())

    @override_settings(CHAGHER_PRODUCTION=False, SMS_RETURN_CODE_IN_RESPONSE=False)
    def test_peek_is_404_when_flag_off(self):
        """پرچمِ خاموش ⇒ peek ۴۰۴."""
        _send(self.client)
        self.assertEqual(self.client.get('/api/auth/peek-register-code/', {'phone_number': PHONE}).status_code, 404)

    @override_settings(SMS_GATEWAY_KEY='', SMS_GATEWAY_ENFORCE=False)  # chgpolish: حالتِ باز، مستقل از env ِ سرور (کلید آنجا اجباری است)
    def test_registration_still_works_with_the_sms_code(self):
        """جریانِ واقعی سالم است: کد را گوشی می‌گیرد (صف)، کاربر وارد می‌کند، ثبت‌نام می‌شود."""
        _send(self.client)
        code = self.client.get('/api/next-otp').json()[0]['code']
        self.assertEqual(_register(self.client, code).status_code, status.HTTP_201_CREATED)

    def test_phone_must_be_digits(self):
        """شمارهٔ غیرِ رقمی به صفِ پیامک نمی‌رود."""
        for bad in ('abc', '0912-123-45', '09121234567890', '+98912345'):
            self.assertEqual(_send(self.client, bad).status_code, status.HTTP_400_BAD_REQUEST, bad)
        self.assertEqual(SMSOutbox.objects.count(), 0)


# ───────────────────────── ۲) سقفِ ارسال ─────────────────────────

@override_settings(DISABLE_API_THROTTLING=False)
class SendRateLimitTests(_Base):
    """سقفِ ارسالِ کد برای هر شماره و هر آی‌پی (ضدِ پیامک‌باران)."""

    def test_repeat_within_cooldown_is_idempotent(self):
        """درخواستِ تکراری در ۴۵ ثانیه پاسخِ موفق می‌دهد ولی پیامکِ تازه نمی‌سازد."""
        first = _send(self.client)
        item = SMSOutbox.objects.get()
        SMSOutbox.objects.filter(pk=item.pk).update(sent=True)   # گوشی فرستاده؛ بدونِ سقف، درخواستِ دوم ردیفِ تازه می‌ساخت
        second = _send(self.client)
        self.assertEqual((first.status_code, second.status_code), (200, 200))
        self.assertEqual(first.json(), second.json())
        self.assertEqual(SMSOutbox.objects.count(), 1)

    @override_settings(SMS_SEND_COOLDOWN=0, SMS_SEND_PER_PHONE_HOUR=3, SMS_SEND_PER_IP_HOUR=100)
    def test_per_phone_hourly_cap(self):
        """هر شماره در ساعت ۳ بار؛ چهارمی ۴۲۹ با Retry-After."""
        for _ in range(3):
            self.assertEqual(_send(self.client).status_code, 200)
            SMSOutbox.objects.update(sent=True)
        response = _send(self.client)
        self.assertEqual(response.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertGreater(int(response['Retry-After']), 0)
        self.assertEqual(SMSOutbox.objects.count(), 3)
        # شمارهٔ دیگر آزاد است
        self.assertEqual(_send(self.client, PHONE2).status_code, 200)

    @override_settings(SMS_SEND_COOLDOWN=0, SMS_SEND_PER_PHONE_HOUR=100, SMS_SEND_PER_IP_HOUR=3)
    def test_per_ip_hourly_cap_uses_the_real_ip_not_a_forged_header(self):
        """سقفِ آی‌پی با آی‌پیِ واقعی (X-Real-IP از nginx) شمرده می‌شود؛ هدرِ X-Forwarded-For جعلی دور نمی‌زند."""
        real = {'HTTP_X_REAL_IP': '5.5.5.5'}
        for i in range(3):
            phone = '0912000000%d' % i
            response = _send(self.client, phone, HTTP_X_FORWARDED_FOR='1.1.1.%d, 5.5.5.5' % i, **real)
            self.assertEqual(response.status_code, 200)
        blocked = _send(self.client, '09120000009', HTTP_X_FORWARDED_FOR='9.9.9.9, 5.5.5.5', **real)
        self.assertEqual(blocked.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        # آی‌پیِ واقعیِ دیگر آزاد است
        self.assertEqual(_send(self.client, '09120000009', HTTP_X_REAL_IP='6.6.6.6').status_code, 200)

    def test_drf_login_throttle_is_not_bypassed_by_forged_forwarded_for(self):
        """سقفِ ورودِ DRF (۱۰ در دقیقه) با X-Forwarded-For جعلی دور نمی‌خورد: nginx آی‌پیِ واقعی را آخر می‌افزاید و NUM_PROXIES=1 همان را می‌خواند."""
        create_user(phone=PHONE, password='StrongPass123')
        codes = []
        for i in range(12):
            r = self.client.post('/api/auth/login/', {'phone_number': PHONE, 'password': 'WrongPass'},
                                 HTTP_X_FORWARDED_FOR='10.0.0.%d, 7.7.7.7' % i)
            codes.append(r.status_code)
        self.assertEqual(codes[:10], [400] * 10)
        self.assertEqual(codes[10:], [429, 429])

    @override_settings(SMS_SEND_COOLDOWN=0, SMS_SEND_PER_PHONE_HOUR=2)
    def test_password_reset_cap_is_identical_for_known_and_unknown_phones(self):
        """سقفِ بازیابیِ رمز برای شمارهٔ ثبت‌شده و ناشناخته یکسان است (وجودِ حساب لو نمی‌رود)."""
        create_user(phone=PHONE)
        for phone in (PHONE, PHONE2):
            xff = {'HTTP_X_FORWARDED_FOR': '198.51.100.%d' % (1 if phone == PHONE else 2)}   # سقفِ IPِ DRF را جدا می‌کند تا فقط سقفِ هر شماره سنجیده شود
            statuses = [self.client.post('/api/auth/password-reset/', {'phone_number': phone}, **xff).status_code for _ in range(3)]
            self.assertEqual(statuses, [200, 200, 429], phone)

    def test_password_reset_repeat_keeps_the_first_valid_code(self):
        """درخواستِ تکراریِ بازیابی در بازهٔ کوتاه کدِ تازه نمی‌سازد (کدِ اولی معتبر می‌ماند) و پاسخ همان پاسخ است."""
        user = create_user(phone=PHONE)
        r1 = self.client.post('/api/auth/password-reset/', {'phone_number': PHONE})
        r2 = self.client.post('/api/auth/password-reset/', {'phone_number': PHONE})
        self.assertEqual((r1.status_code, r2.status_code, r1.json()), (200, 200, r2.json()))
        self.assertEqual(PasswordResetOTP.objects.filter(user=user, is_used=False).count(), 1)
        self.assertEqual(PasswordResetOTP.objects.filter(user=user).count(), 1)

    @override_settings(SMS_SEND_COOLDOWN=0, SMS_SEND_PER_PHONE_HOUR=1)
    def test_web_signup_shows_a_message_not_a_500(self):
        """ثبتِ‌نامِ وب (/panel/signup/) وقتی سقف پر است پیامِ فارسی می‌دهد، نه خطای ۵۰۰."""
        first = self.client.post('/panel/signup/', {'action': 'phone', 'phone_number': PHONE})
        self.assertEqual(first.status_code, 200)
        self.assertFalse(first.context['error'])
        self.client.post('/panel/signup/', {'action': 'restart'})
        second = self.client.post('/panel/signup/', {'action': 'phone', 'phone_number': PHONE})
        self.assertEqual(second.status_code, 200)
        self.assertIn('بیش از حد', second.context['error'])


# ───────────────────────── ۳) سقفِ حدسِ غلط ─────────────────────────

class VerifyAttemptTests(_Base):
    """هر کد فقط چند حدسِ غلط می‌پذیرد؛ کدِ ۴ رقمی با حدسِ نامحدود در چند دقیقه شکسته می‌شد."""

    def test_five_wrong_guesses_invalidate_the_code(self):
        """۵ حدسِ غلط ⇒ کد باطل؛ حتی کدِ درست دیگر کار نمی‌کند و باید کدِ تازه خواست."""
        _send(self.client)
        real = _stored_code()
        wrong = '1111' if real != '1111' else '2222'
        for _ in range(5):
            self.assertEqual(_register(self.client, wrong).status_code, 400)
        self.assertIsNone(_stored_code())
        self.assertEqual(_register(self.client, real).status_code, 400)
        # کدِ تازه: شمارنده صفر است و ثبت‌نام کار می‌کند
        _send(self.client)
        self.assertEqual(_register(self.client, _stored_code()).status_code, 201)

    def test_attempts_below_the_limit_do_not_burn_the_code(self):
        """چهار حدسِ غلط + یک حدسِ درست ⇒ ثبت‌نام می‌شود."""
        _send(self.client)
        real = _stored_code()
        wrong = '1111' if real != '1111' else '2222'
        for _ in range(4):
            _register(self.client, wrong)
        self.assertEqual(_register(self.client, real).status_code, 201)

    def test_persian_digits_do_not_crash(self):
        """ورودیِ غیرِ ASCII (رقمِ فارسی) ۴۰۰ می‌دهد، نه ۵۰۰ (compare_digest روی رشتهٔ غیرِ ASCII استثنا می‌داد)."""
        _send(self.client)
        self.assertEqual(_register(self.client, '۱۲۳۴').status_code, 400)

    @override_settings(DISABLE_API_THROTTLING=False, SMS_VERIFY_FAIL_PER_IP_HOUR=3, SMS_VERIFY_MAX_ATTEMPTS=100)
    def test_per_ip_failure_cap(self):
        """از یک آی‌پی بیش از ۳ حدسِ غلط در ساعت ⇒ ۴۲۹؛ آی‌پیِ دیگر آزاد است."""
        _send(self.client)
        real = _stored_code()
        wrong = '1111' if real != '1111' else '2222'
        ip = {'HTTP_X_REAL_IP': '8.8.8.8'}
        self.assertEqual([_register(self.client, wrong, **ip).status_code for _ in range(3)], [400, 400, 400])
        blocked = _register(self.client, real, **ip)
        self.assertEqual(blocked.status_code, status.HTTP_429_TOO_MANY_REQUESTS)
        self.assertTrue(CustomUser.objects.filter(phone_number=PHONE).count() == 0)
        self.assertEqual(_register(self.client, real, HTTP_X_REAL_IP='8.8.4.4').status_code, 201)

    def test_code_is_single_use(self):
        """کدِ درست یک بار مصرف می‌شود."""
        _send(self.client)
        code = _stored_code()
        self.assertEqual(_register(self.client, code).status_code, 201)
        self.assertIsNone(_stored_code())


# ───────────────────────── ۴) کدِ اضطراری ─────────────────────────

@override_settings(SMS_EMERGENCY_CODE='Zq9-Lk82')
class EmergencyCodeTests(_Base):
    """کدِ اضطراری: فقط env، فقط با تأییدِ کارمند برای همان شماره، یک بار، لاگ‌شده."""

    def test_no_hardcoded_default(self):
        """در settings.py دیگر مقدارِ پیش‌فرضی برای کدِ اضطراری نیست و کدِ قدیمیِ ۶۹۸۵ مجاز نیست."""
        import inspect
        from gym import settings as base
        self.assertNotIn('6985', inspect.getsource(base))
        self.assertNotIn('6985', inspect.getsource(sms_hook))
        with override_settings(SMS_EMERGENCY_CODE=''):
            _send(self.client)
            self.assertFalse(sms_hook.approve_emergency(PHONE, 'x'))
            self.assertEqual(_register(self.client, '6985').status_code, 400)

    def test_unapproved_emergency_code_is_rejected(self):
        """بدونِ تأییدِ کارمند، کدِ اضطراریِ درستِ env هم رد می‌شود."""
        _send(self.client)
        self.assertEqual(_register(self.client, 'Zq9-Lk82').status_code, 400)
        self.assertFalse(CustomUser.objects.filter(phone_number=PHONE).exists())

    def test_approved_emergency_code_works_once_and_for_that_phone_only(self):
        """تأییدِ یک شماره فقط برای همان شماره و فقط یک بار کار می‌کند؛ کدِ اضطراریِ بلند (۸ نویسه) از API می‌گذرد."""
        _send(self.client)
        _send(self.client, PHONE2)
        self.assertTrue(sms_hook.approve_emergency(PHONE, 'کارمندِ آزمون'))
        self.assertEqual(sms_hook.emergency_approved_by(PHONE), 'کارمندِ آزمون')
        # شمارهٔ دیگر تأیید ندارد
        self.assertEqual(_register(self.client, 'Zq9-Lk82', phone=PHONE2).status_code, 400)
        self.assertFalse(CustomUser.objects.filter(phone_number=PHONE2).exists())
        # شمارهٔ تأییدشده می‌گذرد و تأیید مصرف می‌شود
        self.assertEqual(_register(self.client, 'Zq9-Lk82').status_code, 201)
        self.assertIsNone(sms_hook.emergency_approved_by(PHONE))

    def test_approval_is_consumed_and_logged_without_the_code(self):
        """تأیید با یک ثبت‌نام مصرف می‌شود؛ لاگ شمارهٔ ماسک‌شده و نامِ کارمند دارد ولی خودِ کد را نه."""
        _send(self.client)
        with self.assertLogs('app', level='INFO') as captured:
            self.assertTrue(sms_hook.approve_emergency(PHONE, 'مدیرِ آزمون'))
            self.assertTrue(sms_hook.verify_registration_code(PHONE, 'Zq9-Lk82'))
        text = '\n'.join(captured.output)
        self.assertIn(mask_phone(PHONE), text)
        self.assertIn('مدیرِ آزمون', text)
        self.assertNotIn('Zq9-Lk82', text)
        self.assertNotIn(PHONE, text)
        # دوباره: تأیید مصرف شده
        self.assertFalse(sms_hook.verify_registration_code(PHONE, 'Zq9-Lk82'))

    @override_settings(SMS_EMERGENCY_APPROVAL_TTL=1)
    def test_approval_expires(self):
        """تأییدِ کارمند بعد از TTL از بین می‌رود."""
        sms_hook.approve_emergency(PHONE, 'x')
        self.assertTrue(sms_hook.is_emergency_code('Zq9-Lk82', PHONE))
        time.sleep(1.3)
        self.assertFalse(sms_hook.is_emergency_code('Zq9-Lk82', PHONE))

    def test_guessing_the_emergency_code_burns_the_approval(self):
        """با تأییدِ فعال هم حدسِ غلط شمرده می‌شود و بعد از سقف تأیید باطل می‌شود."""
        sms_hook.approve_emergency(PHONE, 'x')
        for _ in range(5):
            self.assertFalse(sms_hook.verify_registration_code(PHONE, 'wrong-guess'))
        self.assertIsNone(sms_hook.emergency_approved_by(PHONE))
        self.assertFalse(sms_hook.verify_registration_code(PHONE, 'Zq9-Lk82'))

    def test_admin_action_approves_selected_phones(self):
        """کارمند در ادمینِ «صف پیامک» با یک اکشن شمارهٔ ردیف را تأیید می‌کند."""
        User = get_user_model()
        staff = User.objects.create_superuser(phone_number='09120009999', password='StrongPass123')
        _send(self.client)
        row = SMSOutbox.objects.get(phone=PHONE)
        self.client.force_login(staff)
        response = self.client.post('/admin/app/smsoutbox/', {
            'action': 'approve_emergency_registration', '_selected_action': [str(row.pk)]})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(sms_hook.emergency_approved_by(PHONE), staff.get_username())

    @override_settings(SMS_EMERGENCY_CODE='6985')
    def test_short_emergency_code_counts_as_not_configured(self):
        """(۱۴۰۵/۰۹/۲۲) کدِ اضطراریِ کوتاه‌تر از ۸ نویسه (مثلِ همان ۴ رقمیِ قدیمی) حتی در env هم پذیرفته نمی‌شود و تأیید هم نمی‌گیرد."""
        self.assertEqual(sms_hook.EMERGENCY_MIN_LENGTH, 8)
        self.assertFalse(sms_hook.emergency_configured())
        _send(self.client)
        self.assertFalse(sms_hook.approve_emergency(PHONE, 'x'))
        self.assertEqual(_register(self.client, '6985').status_code, 400)
        self.assertFalse(CustomUser.objects.filter(phone_number=PHONE).exists())

    @override_settings(SMS_EMERGENCY_CODE='')
    def test_admin_action_does_nothing_without_env_code(self):
        """اگر کدِ اضطراری در env نیست اکشن فقط هشدار می‌دهد."""
        User = get_user_model()
        staff = User.objects.create_superuser(phone_number='09120009999', password='StrongPass123')
        _send(self.client)
        row = SMSOutbox.objects.get(phone=PHONE)
        self.client.force_login(staff)
        self.client.post('/admin/app/smsoutbox/', {'action': 'approve_emergency_registration', '_selected_action': [str(row.pk)]})
        self.assertIsNone(sms_hook.emergency_approved_by(PHONE))


# ───────────────────────── ۵) کلیدِ گیت‌وی پیامک ─────────────────────────

KEY = 'gw-test-key-Xy7'


class GatewayKeyTests(_Base):
    """next-otp و mark-sent با کلیدِ مشترکِ اختیاری؛ باز / نرم / اجباری."""

    def _row(self, code='7391'):
        """یک ردیفِ در صف می‌سازد."""
        return SMSOutbox.enqueue(PHONE, code)

    @override_settings(SMS_GATEWAY_KEY='', SMS_GATEWAY_ENFORCE=False)  # chgpolish: حالتِ باز، مستقل از env ِ سرور (کلید آنجا اجباری است)
    def test_open_mode_keeps_legacy_behaviour(self):
        """بدونِ کلیدِ تنظیم‌شده، گوشیِ فعلی مثلِ قبل کار می‌کند (سازگاری)."""
        self._row()
        self.assertEqual(len(self.client.get('/api/next-otp').json()), 1)

    @override_settings(SMS_GATEWAY_KEY=KEY, SMS_GATEWAY_ENFORCE=False)
    def test_soft_mode_allows_keyless_but_marks_it(self):
        """حالتِ نرم: گوشیِ بدونِ کلید هنوز جواب می‌گیرد (قفل نمی‌شود) ولی در وضعیت «soft» ثبت می‌شود؛ با کلید «key»."""
        import app.sms_gateway as gw
        from app.sms_gateway import gateway_status
        gw._last_write.clear()
        self._row()
        self.assertEqual(len(self.client.get('/api/next-otp', HTTP_USER_AGENT='Dart/3.13').json()), 1)
        self.assertEqual(gateway_status()['poll_phone']['auth'], 'soft')
        cache.clear()
        import app.sms_gateway as gw
        gw._last_write.clear()
        self.assertEqual(len(self.client.get('/api/next-otp', HTTP_USER_AGENT='Dart/3.13',
                                             HTTP_X_GATEWAY_KEY=KEY).json()), 1)
        self.assertEqual(gateway_status()['poll_phone']['auth'], 'key')

    @override_settings(SMS_GATEWAY_KEY=KEY, SMS_GATEWAY_ENFORCE=False)
    def test_wrong_key_is_always_forbidden(self):
        """کلیدِ اشتباه حتی در حالتِ نرم ۴۰۳ است و کدی نشان نمی‌دهد."""
        self._row('7391')
        response = self.client.get('/api/next-otp', HTTP_X_GATEWAY_KEY='nope')
        self.assertEqual(response.status_code, 403)
        self.assertNotIn('7391', response.content.decode('utf-8'))
        self.assertEqual(self.client.post('/api/mark-sent', {'id': 'x'}, format='json', HTTP_X_GATEWAY_KEY='nope').status_code, 403)

    @override_settings(SMS_GATEWAY_KEY=KEY, SMS_GATEWAY_ENFORCE=True)
    def test_enforced_requires_key_in_every_supported_form(self):
        """حالتِ اجباری: بدونِ کلید ۴۰۳؛ با کلید به هر یک از چهار شکل (Bearer، X-Gateway-Key، Basic، query) ۲۰۰."""
        import base64
        item = self._row()
        self.assertEqual(self.client.get('/api/next-otp').status_code, 403)
        self.assertEqual(self.client.post('/api/mark-sent', {'id': str(item.id)}, format='json').status_code, 403)
        basic = base64.b64encode(('gateway:%s' % KEY).encode()).decode()
        for extra, path in (({'HTTP_AUTHORIZATION': 'Bearer ' + KEY}, '/api/next-otp'),
                            ({'HTTP_X_GATEWAY_KEY': KEY}, '/api/next-otp/'),
                            ({'HTTP_AUTHORIZATION': 'Basic ' + basic}, '/api/next-otp'),
                            ({}, '/api/next-otp?key=' + KEY)):
            response = self.client.get(path, **extra)
            self.assertEqual(response.status_code, 200, (extra, path))
            self.assertEqual(len(response.json()), 1)
        ok = self.client.post('/api/mark-sent?key=' + KEY, {'id': str(item.id)}, format='json')
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(self.client.get('/api/next-otp', HTTP_X_GATEWAY_KEY=KEY).json(), [])

    @override_settings(SMS_GATEWAY_KEY=KEY, SMS_GATEWAY_ENFORCE=True)
    def test_repeated_failures_are_rate_limited(self):
        """بیش از ۳۰ خطا در دقیقه از یک آی‌پی ⇒ ۴۲۹ (حدسِ کلید پرهزینه می‌شود)."""
        codes = [self.client.get('/api/next-otp', HTTP_X_REAL_IP='4.4.4.4').status_code for _ in range(33)]
        self.assertEqual(set(codes[:30]), {403})
        self.assertEqual(set(codes[30:]), {429})
        self.assertEqual(self.client.get('/api/next-otp', HTTP_X_REAL_IP='4.4.4.5', HTTP_X_GATEWAY_KEY=KEY).status_code, 200)

    @override_settings(SMS_GATEWAY_KEY=KEY, SMS_GATEWAY_ENFORCE=False)
    def test_soft_mode_holds_password_reset_codes_from_keyless_polls(self):
        """(۱۴۰۵/۰۹/۲۲) حالتِ نرم: گوشیِ بی‌کلید کدِ ثبت‌نام را می‌گیرد ولی کدِ «فراموشیِ رمز» را نه (تصاحبِ حساب)؛ با کلید هر دو را."""
        import app.sms_gateway as gw
        gw._last_write.clear()
        self._row('7391')
        SMSOutbox.enqueue(PHONE2, '4826', purpose=SMSOutbox.PURPOSE_PASSWORD_RESET, ttl_seconds=600)
        keyless = self.client.get('/api/next-otp', HTTP_USER_AGENT='Dart/3.13')
        self.assertEqual(keyless.status_code, 200)
        body = keyless.content.decode('utf-8')
        self.assertIn('7391', body)
        self.assertNotIn('4826', body)
        self.assertEqual(gw.gateway_status()['poll_phone']['held_reset'], 1)
        keyed = self.client.get('/api/next-otp', HTTP_X_GATEWAY_KEY=KEY).json()
        self.assertEqual(sorted(r['code'] for r in keyed), ['4826', '7391'])

    @override_settings(SMS_GATEWAY_KEY='', SMS_GATEWAY_ENFORCE=False)  # chgpolish: حالتِ باز، مستقل از env ِ سرور (کلید آنجا اجباری است)
    def test_open_mode_still_serves_password_reset_codes(self):
        """حالتِ باز (هنوز کلیدی تنظیم نشده): رفتارِ قدیمی، کدِ «فراموشیِ رمز» هم داده می‌شود (گوشیِ فعلی نمی‌شکند)."""
        SMSOutbox.enqueue(PHONE2, '4826', purpose=SMSOutbox.PURPOSE_PASSWORD_RESET, ttl_seconds=600)
        self.assertEqual([r['code'] for r in self.client.get('/api/next-otp').json()], ['4826'])

    @override_settings(SMS_GATEWAY_KEY=KEY, SMS_GATEWAY_ENFORCE=True)
    def test_test_phones_are_never_handed_to_the_phone(self):
        """شمارهٔ آزمون (پیشوندِ 0000) در هیچ حالتی به گوشی داده نمی‌شود (بازبینِ زنده هیچ پیامکِ واقعی نمی‌سازد)."""
        SMSOutbox.enqueue('00000000007', '5555')
        self._row('7391')
        self.assertEqual([r['code'] for r in self.client.get('/api/next-otp', HTTP_X_GATEWAY_KEY=KEY).json()], ['7391'])
        with override_settings(SMS_GATEWAY_KEY=''):
            self.assertEqual([r['code'] for r in self.client.get('/api/next-otp').json()], ['7391'])
        with override_settings(SMS_TEST_PHONE_PREFIX=''):
            self.assertEqual(len(self.client.get('/api/next-otp', HTTP_X_GATEWAY_KEY=KEY).json()), 2)

    @override_settings(SMS_GATEWAY_KEY='', SMS_GATEWAY_ENFORCE=False)  # chgpolish: حالتِ باز، مستقل از env ِ سرور (کلید آنجا اجباری است)
    def test_test_phone_registration_round_trip_works_without_the_gateway(self):
        """چرخهٔ ثبت‌نامِ شمارهٔ آزمون (همان کاری که بازبینِ زنده می‌کند): کد در صف هست ولی به گوشی نمی‌رسد؛ با کدِ ردیف ثبت‌نام می‌شود."""
        test_phone = '00000000007'
        self.assertEqual(_send(self.client, test_phone).status_code, 200)
        self.assertEqual(self.client.get('/api/next-otp').json(), [])
        code = SMSOutbox.objects.get(phone=test_phone).code
        self.assertEqual(_register(self.client, code, phone=test_phone).status_code, 201)
        self.assertEqual(self.client.post('/api/auth/login/', {'phone_number': test_phone, 'password': 'StrongPass123'}).status_code, 200)

    @override_settings(SMS_GATEWAY_KEY='', SMS_GATEWAY_ENFORCE=False)  # chgpolish: حالتِ باز، مستقل از env ِ سرور (کلید آنجا اجباری است)
    def test_mark_sent_erases_the_code_from_the_database(self):
        """بعد از «ارسال شد»، خودِ کد از ردیف پاک می‌شود."""
        item = self._row('7391')
        self.client.post('/api/mark-sent', {'id': str(item.id)}, format='json')
        item.refresh_from_db()
        self.assertTrue(item.sent)
        self.assertEqual(item.code, '')

    @override_settings(SMS_GATEWAY_KEY=KEY, SMS_GATEWAY_ENFORCE=True)
    def test_admin_banner_reports_the_mode(self):
        """بنرِ ادمین حالتِ کلید را می‌گوید (و بدونِ کلید هشدارِ باز‌بودن می‌دهد)."""
        User = get_user_model()
        staff = User.objects.create_superuser(phone_number='09120009999', password='StrongPass123')
        self.client.force_login(staff)
        page = self.client.get('/admin/app/smsoutbox/')
        self.assertContains(page, 'کلیدِ گیت‌وی اجباری است')
        with override_settings(SMS_GATEWAY_KEY=''):
            self.assertContains(self.client.get('/admin/app/smsoutbox/'), 'کلیدِ گیت‌وی تنظیم نشده')


# ───────────────────────── ۶) webhook، لاگ، ریدایرکتِ https ─────────────────────────

class WebhookAndLoggingTests(_Base):
    """webhookِ آزمایشی روی سرور ۴۰۴ است و هیچ‌جا کدِ پیامکی در لاگ نمی‌آید."""

    @override_settings(CHAGHER_PRODUCTION=True)
    def test_webhook_is_404_in_production_and_writes_nothing(self):
        """روی سرور webhook ۴۰۴ می‌دهد و هیچ فایلی در /tmp نمی‌نویسد."""
        import os
        before = os.path.exists('/tmp/sms_webhook.log') and os.path.getsize('/tmp/sms_webhook.log')
        response = self.client.post('/api/sms/webhook/', {PHONE: '7391'}, format='json')
        self.assertEqual(response.status_code, 404)
        after = os.path.exists('/tmp/sms_webhook.log') and os.path.getsize('/tmp/sms_webhook.log')
        self.assertEqual(before, after)

    @override_settings(CHAGHER_PRODUCTION=False)
    def test_webhook_in_dev_never_logs_the_payload(self):
        """در توسعه کار می‌کند ولی شماره و کد را لاگ نمی‌کند و فایلی نمی‌نویسد."""
        with self.assertLogs('app', level='INFO') as captured:
            response = self.client.post('/api/sms/webhook/', {PHONE: '7391'}, format='json')
        self.assertEqual(response.status_code, 200)
        text = '\n'.join(captured.output)
        self.assertNotIn('7391', text)
        self.assertNotIn(PHONE, text)

    @override_settings(SMS_EMERGENCY_CODE='Zq9-Lk82', CHAGHER_PRODUCTION=True)
    def test_no_otp_appears_in_any_app_log_line(self):
        """یک چرخهٔ کاملِ ثبت‌نام/بازیابی/گیت‌وی/اضطراری را اجرا می‌کند و در هیچ خطِ لاگِ `app.*` کد دیده نمی‌شود."""
        create_user(phone=PHONE2)
        with self.assertLogs('app', level='DEBUG') as captured:
            _send(self.client)
            cache.set('reg_otp:%s' % PHONE, '7391', 300)            # کدِ مشخص تا جستجو دقیق باشد
            SMSOutbox.objects.filter(phone=PHONE).update(code='7391')
            self.client.get('/api/next-otp')
            _register(self.client, '1111')                           # حدسِ غلط
            self.client.post('/api/auth/password-reset/', {'phone_number': PHONE2})
            otp = PasswordResetOTP.objects.get(user__phone_number=PHONE2)
            self.client.post('/api/auth/password-reset/confirm/', {
                'phone_number': PHONE2, 'code': '0000' if otp.code != '0000' else '9999',
                'new_password': 'StrongPass456', 'new_password_confirm': 'StrongPass456'})
            sms_hook.approve_emergency(PHONE, 'مدیر')
            sms_hook.verify_registration_code(PHONE, 'Zq9-Lk82')
            item = SMSOutbox.objects.filter(phone=PHONE).first()
            self.client.post('/api/mark-sent', {'id': str(item.id)}, format='json')
            self.client.get('/api/auth/peek-register-code/', {'phone_number': PHONE})
        text = UUID_RE.sub('<id>', '\n'.join(captured.output))
        text = text.replace(mask_phone(PHONE), '<phone>').replace(mask_phone(PHONE2), '<phone>')
        for secret in ('7391', 'Zq9-Lk82', otp.code):
            self.assertNotIn(secret, text, secret)
        for phone in (PHONE, PHONE2):
            self.assertNotIn(phone, text)    # لاگِ امنیتی فقط شمارهٔ ماسک‌شده دارد


class ForceHttpsMiddlewareTests(SimpleTestCase):
    """http (به‌گفتهٔ nginx) به https می‌رود؛ پروب‌ها و گوشیِ پیامک دست نمی‌خورند."""

    def _mw(self):
        """میان‌افزار با ویوِ ساختگی که «ok» می‌دهد."""
        return ForceHttpsMiddleware(lambda request: HttpResponse('ok'))

    def test_http_on_app_hosts_redirects_to_https(self):
        """درخواستِ http روی my./app./panel./chagher.ir با ۳۰۱ به https می‌رود و مسیر و query را نگه می‌دارد."""
        rf = RequestFactory()
        for host in ('my.chagher.ir', 'app.chagher.ir', 'panel.chagher.ir', 'chagher.ir'):
            response = self._mw()(rf.get('/panel/me/?x=1', HTTP_HOST=host, HTTP_X_FORWARDED_PROTO='http'))
            self.assertEqual(response.status_code, 301)
            self.assertEqual(response['Location'], 'https://%s/panel/me/?x=1' % host)

    def test_post_gets_308(self):
        """فرمِ POST با ۳۰۸ می‌رود تا روشش عوض نشود."""
        response = self._mw()(RequestFactory().post('/panel/login/', HTTP_HOST='my.chagher.ir', HTTP_X_FORWARDED_PROTO='http'))
        self.assertEqual(response.status_code, 308)

    def test_untouched_cases(self):
        """بدونِ هدرِ X-Forwarded-Proto (پروب)، https، مسیرهای گوشیِ پیامک و میزبانِ ناشناخته: بدونِ ریدایرکت."""
        rf = RequestFactory()
        for request in (rf.get('/', HTTP_HOST='127.0.0.1'),
                        rf.get('/', HTTP_HOST='my.chagher.ir', HTTP_X_FORWARDED_PROTO='https'),
                        rf.get('/api/next-otp', HTTP_HOST='chagher.ir', HTTP_X_FORWARDED_PROTO='http'),
                        rf.post('/api/mark-sent/', HTTP_HOST='chagher.ir', HTTP_X_FORWARDED_PROTO='http'),
                        rf.get('/', HTTP_HOST='evil.example', HTTP_X_FORWARDED_PROTO='http')):
            self.assertEqual(self._mw()(request).status_code, 200, request.path)


class ClientIpTests(SimpleTestCase):
    """client_ip فقط به X-Real-IP اتصالِ محلی (nginx) اعتماد می‌کند."""

    def test_untrusted_remote_ignores_forged_headers(self):
        """اتصالِ مستقیم از بیرون: هدرهای جعلی نادیده گرفته می‌شوند."""
        request = RequestFactory().get('/', REMOTE_ADDR='203.0.113.9', HTTP_X_REAL_IP='1.1.1.1', HTTP_X_FORWARDED_FOR='2.2.2.2')
        self.assertEqual(client_ip(request), '203.0.113.9')

    def test_local_proxy_uses_real_ip_then_last_forwarded(self):
        """از nginxِ محلی: اول X-Real-IP، بعد آخرین عضوِ X-Forwarded-For."""
        rf = RequestFactory()
        self.assertEqual(client_ip(rf.get('/', REMOTE_ADDR='127.0.0.1', HTTP_X_REAL_IP='5.6.7.8')), '5.6.7.8')
        self.assertEqual(client_ip(rf.get('/', REMOTE_ADDR='127.0.0.1', HTTP_X_FORWARDED_FOR='9.9.9.9, 5.6.7.8')), '5.6.7.8')
        self.assertEqual(client_ip(rf.get('/', REMOTE_ADDR='127.0.0.1')), '127.0.0.1')
