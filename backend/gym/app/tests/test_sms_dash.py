# -*- coding: utf-8 -*-
"""آزمون‌های داشبوردِ پیامکِ ادمین و دادهٔ تحویل (chgsmsdash): عدد == ردیف‌ها، نشت‌نکردنِ کد/کلید/شماره، پرسیدنِ تحویل با فاصله و توقف، اعتبار، اکسل و دسترسی."""
import importlib.util
import io
import re
import zipfile
from datetime import timedelta
from decimal import Decimal
from html import unescape
from pathlib import Path
from unittest import mock

from django.contrib.auth.models import Permission
from django.db import connection
from django.utils import timezone

from app import sms_bulk, sms_provider, sms_stats
from app.models import CustomUser, SMSOutbox
from app.models_sms import SMSBatch, SMSCampaign, SMSCreditSnapshot, SMSOptOut, SMSProviderLog, SMSRecipient, SMSSettings
from app.smsir import SmsIrClient
from .fake_smsir import FAKE_KEY
from .test_smsir import Base

B, C, L, R = SMSBatch, SMSCampaign, SMSProviderLog, SMSRecipient
FA = str.maketrans('۰۱۲۳۴۵۶۷۸۹', '0123456789')


def row_count(html):
    """عددِ «N ردیف» ِ بالای صفحهٔ ردیف‌ها."""
    return int(re.search(r'<p class="q">([۰-۹٬]+) ردیف', html).group(1).replace('٬', '').translate(FA))


def log(state, days=0, kind='register', **kw):
    """یک ردیفِ گزارشِ کد در days روزِ پیش."""
    return L.objects.create(kind=kind, phone='0990***0001', state=state, ok=state in ('sent', 'delivered', 'undelivered'),
                            **dict(dict(created_at=timezone.now() - timedelta(days=days, minutes=1)), **kw))


class DeliveryTests(Base):
    """کارگر وضعیتِ کد و بسته را فقط با GET می‌پرسد."""

    def answer(self, status=1, state=1, at=None, http=200):
        """پاسخِ GET /send/{id} ِ سرورِ ساختگی؛ متنِ پیامک عمداً کد دارد."""
        real = self.api.default
        data = {'messageId': 89545112, 'mobile': 989900000001, 'messageText': 'کد تایید شما: 739154', 'sendDateTime': 0, 'lineNumber': 3000,
                'cost': 1.0, 'deliveryState': state, 'deliveryDateTime': at}

        def go(method, path, body):
            """فقط گزارشِ تکی عوض می‌شود."""
            if method == 'GET' and re.fullmatch(r'send/\d+', path):
                return http, {'status': status, 'message': 'x', 'data': data if status == 1 else None}
            return real(method, path, body)
        self.api.default = go

    def test_code_delivery_and_no_text(self):
        """کدِ فرستاده‌شده پس از ۲ دقیقه پرسیده می‌شود، زمانِ رسیدن ثبت و متن (کد) هیچ‌جا نمی‌ماند؛ نهایی ⇒ دیگر نمی‌پرسد."""
        self.smsir()
        sms_provider.send_registration_code('09900000001', '739154', 300)
        row = L.objects.get()
        self.assertEqual((row.state, row.ok), ('sent', True))
        self.assertGreater(row.next_poll_at, timezone.now() + timedelta(minutes=1))
        self.assertEqual(sms_bulk.run()['codes'], 0)
        L.objects.update(next_poll_at=timezone.now(), created_at=timezone.now() - timedelta(seconds=30))
        sent = L.objects.get().created_at
        self.answer(at=int(sent.timestamp()) + 12)
        self.assertNotIn('messageText', SmsIrClient(FAKE_KEY).message(5))
        self.api.packs['p'] = [{'messageId': 1, 'messageText': '739154'}]
        self.assertNotIn('messageText', SmsIrClient(FAKE_KEY).pack('p')[0])
        self.assertEqual(sms_bulk.run()['codes'], 1)
        row.refresh_from_db()
        self.assertEqual((row.state, row.delivery, row.next_poll_at, row.error), ('delivered', 1, None, ''))
        self.assertTrue(11 <= (row.delivered_at - row.created_at).total_seconds() <= 12)
        for table in ('app_smsproviderlog', 'app_smssettings', 'app_smscreditsnapshot'):
            with connection.cursor() as cur:
                cur.execute('SELECT * FROM %s' % table)
                self.assertNotIn('739154', str(cur.fetchall()))
        self.assertEqual([c[0] for c in self.api.calls if c[1] == 'send/89545112'], ['GET'])
        self.assertEqual(sms_bulk.run()['codes'], 0)

    def test_back_off_and_stop(self):
        """بی‌نتیجه ⇒ نوبت‌های دورتر تا ۴۸ ساعت؛ خطای حساب/نرخ ⇒ همه نیم ساعت عقب؛ پیدانشدن کارگر را نمی‌خواباند."""
        self.smsir()
        now = timezone.now()
        row = log('sent', message_id=7, next_poll_at=now, created_at=now - timedelta(minutes=20))
        self.answer(state=5)
        sms_bulk.run()
        row.refresh_from_db()
        self.assertEqual((row.state, row.delivery), ('sent', 5))
        self.assertAlmostEqual((row.next_poll_at - row.created_at).total_seconds(), 3600, delta=2)
        old = log('sent', message_id=8, next_poll_at=now, created_at=now - timedelta(hours=49))
        self.answer(status=111, http=400)
        sms_bulk.run()
        old.refresh_from_db()
        self.assertEqual((old.state, old.next_poll_at), ('sent', None))
        L.objects.update(next_poll_at=now)
        self.answer(status=10, http=401)
        self.api.calls.clear()
        sms_bulk.run()
        self.assertEqual(len([c for c in self.api.calls if c[1].startswith('send/')]), 1)
        self.assertFalse(L.objects.filter(next_poll_at__lte=now + timedelta(minutes=29)).exists())
        L.objects.filter(pk=row.pk).update(next_poll_at=now)
        self.answer(state=2)
        sms_bulk.run()
        row.refresh_from_db()
        self.assertEqual((row.state, row.error, row.next_poll_at), ('undelivered', 'به گوشی نرسید', None))

    def test_states_of_failures(self):
        """نامعلوم، فهرستِ سیاه و ناموفق از هم جدا ثبت می‌شوند."""
        self.smsir()
        for i, (answer, state) in enumerate([('timeout', 'uncertain'), ((400, {'status': 115}), 'blacklist'), ((400, {'status': 102}), 'failed')]):
            self.api.queue = [answer]
            with self.assertRaises(sms_provider.SMSSendError):
                sms_provider.send_registration_code('0990000000%d' % i, '1111', 300)
            self.assertEqual(L.objects.latest('pk').state, state)

    def test_old_rows_are_adopted(self):
        """ردیفِ نسخهٔ قبل (بی‌حالت) حالت و نوبتِ پرسیدن می‌گیرد و پیش از آن هم در شمارش گم نمی‌شود."""
        self.smsir()
        for ok, mid, code, err in ((True, 7, 1, ''), (False, None, 115, 'x'), (False, None, None, 'معلوم نیست پیامک رفته'), (False, None, 102, 'y')):
            L.objects.create(kind='register', phone='x', ok=ok, message_id=mid, status_code=code, error=err)
        sc = sms_stats.Scope()
        self.assertEqual((sms_stats.totals(sc)['total'], sms_stats.rows(sc).count()), (4, 4))
        self.answer(state=1)
        sms_bulk.run()
        self.assertEqual(sorted(L.objects.values_list('state', flat=True)), ['blacklist', 'delivered', 'failed', 'uncertain'])

    def test_recipient_time_and_cost(self):
        """سهمِ هزینه جمعش دقیقاً هزینهٔ دسته است؛ برگشت به صف همه را پاک می‌کند؛ بستهٔ آینده «فرستاده» نیست."""
        rows = [R(parts=p, state=s) for p, s in ((1, 'sent'), (1, 'sent'), (1, 'sent'), (2, 'blacklist'))]
        sms_bulk.split_cost(rows, Decimal('10'))
        self.assertEqual([r.cost for r in rows], [Decimal('3.333'), Decimal('3.333'), Decimal('3.334'), None])
        self.smsir()
        c = sms_bulk.submit(sms_bulk.create_draft(title='t', text='سلام', entries=[('09900000001', ''), ('09900000002', '')]))
        self.api.queue = [(400, {'status': 102})]
        sms_bulk.run()
        self.assertEqual(set(c.recipients.values_list('state', 'sent_at', 'batch', 'cost')), {('pending', None, None, None)})
        c.refresh_from_db()
        sms_bulk.resume(c)
        sms_bulk.run()
        self.assertEqual(sum(c.recipients.values_list('cost', flat=True)), B.objects.get(status='accepted').cost)
        self.assertEqual(sms_stats.totals(sms_stats.Scope(type='bulk'))['total'], 2)
        c.recipients.update(sent_at=timezone.now() + timedelta(hours=1))
        self.assertEqual(sms_stats.totals(sms_stats.Scope(type='bulk'))['total'], 0)

    def test_migration_fill(self):
        """پرکردنِ دادهٔ قبل از این نسخه: زمان و سهمِ هزینه از دسته؛ اعتبارِ دانسته اولین نقطه می‌شود مگر بعد از خواندنش خرجی شده باشد."""
        from importlib import import_module
        from django.apps import apps
        fill = import_module('app.migrations.0049_chgsmsdash').fill
        self.smsir(credit=Decimal('9'))
        c = C.objects.create(title='t', text='x', status='done')
        at = timezone.now() - timedelta(days=2)
        b = B.objects.create(campaign=c, size=3, status='accepted', cost=Decimal('5'), created_at=at)
        for i, s in enumerate(('delivered', 'sent', 'blacklist')):
            R.objects.create(campaign=c, batch=b, phone='0990000000%d' % i, state=s)
        R.objects.create(campaign=c, phone='09900000009', state='pending')
        fill(apps, None)
        self.assertEqual(list(c.recipients.values_list('sent_at', 'cost')), [(at, Decimal('2.5')), (at, Decimal('2.5')), (at, None), (None, None)])
        self.assertEqual(SMSCreditSnapshot.objects.get().credit, 9)
        SMSCreditSnapshot.objects.all().delete()
        log('sent', created_at=timezone.now() + timedelta(seconds=5))
        fill(apps, None)
        self.assertFalse(SMSCreditSnapshot.objects.exists())

    def test_credit_history(self):
        """هر خواندنِ واقعی یک نقطه؛ پس از کدِ ورود نیم ساعت بعد دوباره خوانده می‌شود؛ شکست نقطه نمی‌سازد."""
        self.smsir(credit_at=timezone.now() - timedelta(minutes=40))
        self.assertFalse(sms_bulk.run()['credit'])
        log('sent')
        self.assertTrue(sms_bulk.run()['credit'])
        self.assertFalse(sms_bulk.run()['credit'])
        self.assertEqual(list(SMSCreditSnapshot.objects.values_list('credit', flat=True)), [Decimal('165.3')])
        self.assertIsNotNone(SMSSettings.get_solo().worker_at)
        self.api.default = lambda *a: (500, {})
        SMSSettings.objects.update(credit_at=None)
        sms_bulk.run()
        self.assertEqual(SMSCreditSnapshot.objects.count(), 1)

    def test_needed_script(self):
        """ExecCondition کدهای منتظرِ گزارش، ردیفِ بی‌حالت و اعتبارِ پس از کد را می‌بیند."""
        spec = importlib.util.spec_from_file_location('needed', Path(sms_bulk.__file__).parent / 'deploy' / 'sms_worker_needed.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        connection.ensure_connection()
        raw = connection.connection
        with mock.patch.object(mod.sqlite3, 'connect', return_value=mock.Mock(execute=lambda q, a: raw.execute(q, a), close=lambda: None)):
            self.smsir()
            row = log('sent', next_poll_at=timezone.now() + timedelta(minutes=5), created_at=timezone.now() - timedelta(hours=1))
            self.assertFalse(mod.needed('x'))
            L.objects.update(next_poll_at=timezone.now())
            self.assertTrue(mod.needed('x'))
            L.objects.update(next_poll_at=None, state='')
            self.assertTrue(mod.needed('x'))
            L.objects.update(state='sent')
            self.assertFalse(mod.needed('x'))
            SMSSettings.objects.update(credit_at=row.created_at - timedelta(minutes=1))
            self.assertTrue(mod.needed('x'))


class DashboardTests(Base):
    """صفحهٔ /admin/sms/ و ردیف‌هایش."""

    def setUp(self):
        """مالک، دو بازاریاب، کدها و ارسال‌های همه‌جور."""
        super().setUp()
        from field_marketing.models import FieldMarketer, MarketerSMS
        self.st = self.smsir(credit=Decimal('9'))
        self.boss = CustomUser.objects.create_superuser(phone_number='09120007777', password='Admin-pass-1')
        self.client.force_login(self.boss)
        self.m = FieldMarketer.objects.create(full_name='بازاریابِ یک', username='dash_a', can_send_bulk_sms=True)
        self.m2 = FieldMarketer.objects.create(full_name='بازاریابِ دو', username='dash_b')
        now = timezone.now()
        for state, days, kind, err in (('delivered', 0, 'register', ''), ('delivered', 3, 'password_reset', ''), ('failed', 3, 'register', 'اعتبارِ حسابِ sms.ir کافی نیست.'),
                                       ('undelivered', 20, 'register', 'به گوشی نرسید'), ('uncertain', 5, 'register', 'معلوم نیست'), ('sent', 0, 'test', ''),
                                       ('delivered', 60, 'register', '')):
            row = log(state, days, kind, error=err, cost=1)
            if state == 'delivered':
                L.objects.filter(pk=row.pk).update(delivered_at=row.created_at + timedelta(seconds=10))
        self.camps = []
        for i, (title, m) in enumerate((('ارسالِ مالک', None), ('ارسالِ یک', self.m), ('ارسالِ دو', self.m2))):
            c = C.objects.create(title=title, text='x', status='done', submitted_at=now, created_by='boss')
            if m:
                MarketerSMS.objects.create(marketer=m, campaign=c)
            for j, s in enumerate(('delivered', 'delivered', 'undelivered', 'blacklist', 'sent', 'uncertain', 'optout', 'cancelled', 'pending')[:9 - i]):
                R.objects.create(campaign=c, phone='0990%07d' % (i * 100 + j), state=s, cost=2 if j < 5 else None,
                                 sent_at=now - timedelta(days=j * 4, minutes=2) if j < 6 else None)
            self.camps.append(c)

    def test_every_number_equals_its_rows(self):
        """هر پیوندِ /admin/sms/rows/ ِ داشبورد، با چند فیلتر، دقیقاً همان تعداد ردیف دارد که عددش می‌گوید."""
        checked = 0
        for qs in ('', '?period=today', '?period=90&type=otp', '?period=7&type=bulk', '?marketer=%d' % self.m.pk, '?marketer=owner&status=delivered', '?status=failed'):
            html = self.client.get('/admin/sms/' + qs).content.decode()
            html = re.sub(r'<div class="sd-tile"><b><a href="[^"]+">[^<]*</a></b><span>هزینه', '', html)          # هزینه عددِ ردیف نیست
            seen = {}
            for href, body in re.findall(r'<a (?:class="[^"]*" )?href="(/admin/sms/rows/\?[^"]+)"[^>]*>(.*?)</a>', html, re.S):
                n = re.findall(r'[۰-۹٬]+', re.sub(r'<[^>]+>', ' ', body))
                if 'sd-bar' not in body and n:                  # میله‌ها همان پیوندهای جدولِ زیرشان‌اند
                    seen.setdefault(unescape(href), set()).add(int(n[-1].replace('٬', '').translate(FA)))
            self.assertGreater(len(seen), 5, qs)
            for href, numbers in seen.items():
                self.assertEqual({row_count(self.client.get(href).content.decode())}, numbers, (qs, href))
                checked += 1
        self.assertGreater(checked, 80)

    def test_engine_counts(self):
        """برای هر برش: جمعِ سطل‌ها == کل == ردیف‌ها == جمعِ روزها؛ هزینهٔ ردیف‌ها == هزینهٔ جمع."""
        n = 0
        for period in ('today', '7', '30', 'month', '90'):
            for kind in ('', 'otp', 'bulk', 'test'):
                for status in ('', *sms_stats.BUCKET_LABEL):
                    for who in ('', 'owner', str(self.m.pk)):
                        sc, _ = sms_stats.scope_from({'period': period, 'type': kind, 'status': status, 'marketer': who})
                        t, keys = sms_stats.totals(sc), list(sms_stats.rows(sc))
                        self.assertEqual(t['total'], len(keys), sc)
                        self.assertEqual(t['total'], sum(p['total'] for p in sms_stats.daily(sc)), sc)
                        self.assertEqual(t['cost'] or 0, sum(r['cost'] or 0 for r in sms_stats.load(keys)), sc)
                        again, _ = sms_stats.scope_from(dict(p.split('=') for p in sms_stats.query(sc).replace('%2F', '/').split('&')))
                        self.assertEqual(sms_stats.rows(again).count(), len(keys))
                        n += len(keys)
        self.assertGreater(n, 100)
        self.assertEqual(sms_stats.totals(sms_stats.scope_from({'period': '90'})[0])['total'], 7 + 6 * 3)

    def test_long_range_groups_by_month(self):
        """بازهٔ بیش از ۹۲ روز ماهانه می‌شود و چیزی کم نمی‌آورد؛ دادهٔ خراب صفحه را نمی‌شکند."""
        sc, _ = sms_stats.scope_from({'from': '1405/01/01', 'to': '1410/01/01'})
        days = sms_stats.daily(sc)
        self.assertLess(len(days), 14)
        self.assertEqual(sum(p['total'] for p in days), sms_stats.totals(sc)['total'])
        for qs in ('from=abc', 'period=zzz', 'marketer=99999', 'marketer=²', 'campaign=x', 'status=zz&type=qq', 'period=all', 'type=phone'):
            for page in ('/admin/sms/', '/admin/sms/rows/', '/admin/sms/export/'):
                self.assertEqual(self.client.get(page + '?' + qs).status_code, 200, (page, qs))

    def test_account_and_health(self):
        """هشدارِ کمبود، برآوردِ روز/پیامک، قالب، خطا، کارگرِ عقب‌افتاده و سلامتِ کد."""
        acc = sms_stats.account()
        self.assertTrue(acc['low'])
        self.assertEqual(acc['codes_left'], 9)
        self.assertGreaterEqual(acc['days_left'], 0)
        self.assertIsNone(acc['parts_left'])
        codes = sms_stats.otp_health(sms_stats.scope_from({'period': '30'})[0])
        self.assertEqual((codes['t']['total'], codes['t']['delivered'], codes['avg']), (5, 2, 10.0))
        self.assertEqual({r['reason'] for r in codes['reasons']}, {'اعتبارِ حسابِ sms.ir کافی نیست.', 'به گوشی نرسید', 'معلوم نیست'})
        self.assertEqual(sms_stats.health()['stuck'], 0)
        L.objects.filter(state='sent').update(next_poll_at=timezone.now() - timedelta(minutes=11))
        self.assertEqual(sms_stats.health()['stuck'], 1)
        html = self.client.get('/admin/sms/').content.decode()
        for text in ('اعتبار کم است', 'کارگرِ پیامک عقب است', 'https://sms.ir/panel/', '/admin/app/smscampaign/add/', 'چرا نرسید؟'):
            self.assertIn(text, html)

    def test_phone_method_rows(self):
        """کدهای روشِ قبلی: عدد == ردیف؛ خودِ کد و شمارهٔ کامل دیده نمی‌شود و شمارهٔ آزمون شمرده نمی‌شود."""
        now = timezone.now()
        for phone, sent, exp in (('09123334444', True, 1), ('09123335555', False, -1), ('09123336666', False, 5), ('00001234567', True, 1)):
            SMSOutbox.objects.create(phone=phone, code='864209', sent=sent, expires_at=now + timedelta(minutes=exp))
        for status, n in (('', 3), ('sent', 1), ('failed', 1), ('wait', 1)):
            html = self.client.get('/admin/sms/rows/?type=phone&status=' + status).content.decode()
            self.assertEqual(row_count(html), n)
            for secret in ('864209', '09123334444', '09123335555', '09123336666'):
                self.assertNotIn(secret, html)

    def test_no_secret_and_masked(self):
        """کلید و شمارهٔ کامل نه در داشبورد، نه ردیف‌ها، نه اکسل؛ و هیچ درخواستی به sms.ir نمی‌رود."""
        self.api.calls.clear()
        phones = list(R.objects.values_list('phone', flat=True))
        book = self.client.get('/admin/sms/export/?period=90').content
        with zipfile.ZipFile(io.BytesIO(book)) as z:
            sheets = {n: z.read(n).decode() for n in z.namelist()}
        for text in [self.client.get(u).content.decode() for u in ('/admin/sms/', '/admin/sms/rows/?period=all')] + ['\n'.join(sheets.values())]:
            self.assertNotIn(FAKE_KEY, text)
            self.assertNotIn(FAKE_KEY[-4:], text)
            for p in phones:
                self.assertNotIn(p, text)
        self.assertEqual(self.api.calls, [])
        self.assertEqual(sheets['xl/worksheets/sheet3.xml'].count('<row '), 1 + 7 + 18)
        self.assertEqual(len([n for n in sheets if 'worksheets/' in n]), 6)

    def test_permission_menu_and_back(self):
        """بی‌اجازه ۴۰۳ و بی‌منو؛ داشبورد اولین ردیفِ گروه است؛ «آزمایشِ اتصال» به داشبورد برمی‌گردد."""
        html = self.client.get('/admin/').content.decode()
        self.assertLess(html.index('داشبوردِ پیامک'), html.index('/admin/app/smssettings/'))
        r = self.client.post('/admin/app/smssettings/test-connection/', {'back': 'dashboard'})
        self.assertRedirects(r, '/admin/sms/')
        staff = CustomUser.objects.create_user(phone_number='09120008888', password='x', is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename='view_smssettings'))
        c = self.client_class()
        c.force_login(staff)
        for u in ('/admin/sms/', '/admin/sms/rows/', '/admin/sms/export/'):
            self.assertEqual(c.get(u).status_code, 403)
        self.assertNotIn('داشبوردِ پیامک', c.get('/admin/').content.decode())
        self.assertEqual(self.client_class().get('/admin/sms/').status_code, 302)
        self.assertEqual(self.client.post('/admin/sms/').status_code, 405)

    def test_empty(self):
        """نصبِ تازه و بی‌داده: صفحه باز می‌شود و جملهٔ راهنما دارد."""
        for M in (L, R, C, SMSCreditSnapshot, SMSOptOut):
            M.objects.all().delete()
        SMSSettings.objects.update(credit=None, credit_at=None)
        r = self.client.get('/admin/sms/')
        self.assertContains(r, 'هنوز خوانده نشده')
        self.assertContains(r, 'با اولین ارسال')

    def test_query_count(self):
        """شمارِ کوئری با زیادشدنِ ارسال و گیرنده بالا نمی‌رود."""
        def queries():
            """شمارِ کوئریِ یک بار بازکردنِ داشبورد."""
            from django.test.utils import CaptureQueriesContext
            with CaptureQueriesContext(connection) as q:
                self.client.get('/admin/sms/')
            return len(q)
        queries()
        first = queries()
        for i in range(8):
            c = C.objects.create(title='q%d' % i, text='x', status='done')
            R.objects.create(campaign=c, phone='09900099999', state='delivered', sent_at=timezone.now() - timedelta(minutes=1))
        self.assertLessEqual(queries(), first)
        self.assertLess(first, 110)
