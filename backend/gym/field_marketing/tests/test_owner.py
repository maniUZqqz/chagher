"""آزمونِ سمتِ مالک: ادمین (ساختِ بازاریاب با رمز و ماتریسِ دسترسی، همهٔ فهرست‌ها، تصمیمِ تعارض، تأییدِ برنامه، ثبتِ پرداخت، دفترِ تغییرات)، گردشِ برنامه و گزارش‌های هفتگی/ماهانه."""
import datetime
import io
import zipfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.utils import timezone

from field_marketing import attribution, earnings, reports, services
from field_marketing.models import (AttributionConflict, EarningEntry, FieldChangeLog, FieldCustomer, FieldMarketer, MarketingPlan,
                                    Payout)

from .base import PASSWORD, FMTestCase

ADMIN_MODELS = ['fieldmarketer', 'fieldcustomer', 'attributionconflict', 'marketingplan', 'marketerreport', 'fieldchangelog',
                'earningentry', 'payout', 'marketerloginaudit']


class OwnerAdminTests(FMTestCase):
    """ادمینِ مالک."""

    def setUp(self):
        """مدیرِ کل و ورود به ادمین."""
        super().setUp()
        self.admin = get_user_model().objects.create_superuser(phone_number='09900000900', password='Admin-pass-2026')
        self.client.force_login(self.admin)

    def test_create_marketer_from_admin(self):
        """ساختِ بازاریاب در ادمین: رمز هش، تیک‌های دسترسی، لینکِ کمپینِ nm_insight، و ردیفِ دفتر."""
        r = self.client.post('/admin/field_marketing/fieldmarketer/add/', {
            'full_name': 'علی آزمون', 'phone': '09900000910', 'username': 'ali_test', 'new_password': 'Owner-set-123',
            'must_change_password': 'on', 'is_active': 'on', 'commission_percent': '7.5', 'customer_fee': '30000', 'fee_trigger': 'signup',
            'code': 'alitest1', 'landing_path': '/', 'message_template': '', 'editable_fields': ['status', 'phone'],
            'can_add_customers': 'on', 'can_add_notes': 'on', 'see_analytics': 'on', 'see_heatmap': 'on', 'see_payments': 'on',
            'see_phone': 'on', 'owner_notes': '', 'created_at_0': '2026-12-13', 'created_at_1': '10:00:00'})
        self.assertEqual(r.status_code, 302, r.content[:2000].decode('utf-8', 'ignore'))
        m = FieldMarketer.objects.get(username='ali_test')
        self.assertTrue(m.check_password('Owner-set-123'))
        self.assertEqual(m.editable_fields, ['phone', 'status'])
        self.assertEqual(m.campaign_slug, 'fm-alitest1')
        self.assertTrue(FieldChangeLog.objects.filter(marketer=m, object_type='marketer', action='create').exists())
        page = self.client.get('/admin/field_marketing/fieldmarketer/%d/change/' % m.pk)
        self.assertContains(page, '/go/fm-alitest1/')
        self.assertContains(page, 'data:image/png;base64')
        self.assertContains(page, '۱۴۰۵/')                 # تاریخ‌های فقط‌خواندنی جلالی‌اند، نه «دسامبر»
        self.assertNotContains(page, 'دسامبر')

    def test_jalali_datetime_field_keeps_unchanged_time(self):
        """فیلدِ تاریخِ جلالیِ ادمین: روزِ تازه ⇒ نیمه‌شبِ تهران؛ روزِ بی‌تغییر ⇒ همان زمانِ دقیقِ قبلی."""
        from field_marketing.admin import JalaliDateTimeField, keep_same_day
        f = JalaliDateTimeField(required=False)
        v = f.clean('۱۴۰۵/۰۹/۲۲')
        local = timezone.localtime(v)
        self.assertEqual((local.date(), local.hour, local.minute), (datetime.date(2026, 12, 13), 0, 0))
        original = timezone.make_aware(datetime.datetime(2026, 12, 13, 15, 40))
        self.assertEqual(keep_same_day(v, original), original)
        other = f.clean('۱۴۰۵/۰۹/۲۰')
        self.assertEqual(keep_same_day(other, original), other)
        self.assertIsNone(f.clean(''))

    def test_marketer_password_required_on_create_and_change_logged(self):
        """بی‌رمز ساخته نمی‌شود؛ تغییرِ کمیسیون در دفتر با قبلی/تازه."""
        r = self.client.post('/admin/field_marketing/fieldmarketer/add/', {'full_name': 'x', 'username': 'nopass', 'code': 'nopass1',
                                                                           'landing_path': '/', 'fee_trigger': 'signup', 'commission_percent': '1',
                                                                           'customer_fee': '0'})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(FieldMarketer.objects.filter(username='nopass').exists())
        m = self.make_marketer()
        data = {f: getattr(m, f) for f in ('full_name', 'username', 'code', 'landing_path', 'fee_trigger', 'customer_fee')}
        data.update({'commission_percent': '15', 'is_active': 'on', 'editable_fields': ['status'], 'can_add_customers': 'on',
                     'created_at_0': '2026-12-13', 'created_at_1': '10:00:00'})
        r = self.client.post('/admin/field_marketing/fieldmarketer/%d/change/' % m.pk, data)
        self.assertEqual(r.status_code, 302)
        log = FieldChangeLog.objects.get(marketer=m, field='commission_percent')
        self.assertEqual((log.old_value, log.new_value, log.actor_kind), ('10', '15', 'owner'))

    def test_all_admin_pages_open(self):
        """فهرست و (در صورتِ وجود) صفحهٔ افزودنِ همهٔ مدل‌ها و صفحهٔ گزارش با داده، و منوی اولِ ادمین."""
        m = self.make_marketer()
        u = self.make_user('09900000920')
        row, _ = attribution.claim(m, u.phone_number, user=u, source='link', created_by='system', new_signup=True)
        earnings.record_commission(self.make_purchase(u, 100000))
        attribution.claim(self.make_marketer('fm_b'), u.phone_number, user=u, source='link', new_signup=True)
        MarketingPlan.objects.create(marketer=m, title='آزمون', period_start=datetime.date(2026, 12, 1), period_end=datetime.date(2026, 12, 31))
        for model in ADMIN_MODELS:
            r = self.client.get('/admin/field_marketing/%s/' % model)
            self.assertEqual(r.status_code, 200, model)
        for model in ('fieldmarketer', 'fieldcustomer', 'marketingplan', 'earningentry', 'payout'):
            self.assertEqual(self.client.get('/admin/field_marketing/%s/add/' % model).status_code, 200, model)
        for obj, model in ((row, 'fieldcustomer'), (AttributionConflict.objects.get(), 'attributionconflict'), (m, 'fieldmarketer')):
            self.assertEqual(self.client.get('/admin/field_marketing/%s/%d/change/' % (model, obj.pk)).status_code, 200, model)
        log = FieldChangeLog.objects.filter(field='status').first()
        self.assertEqual(self.client.get('/admin/field_marketing/fieldchangelog/%d/change/' % log.pk).status_code, 200)
        lst = self.client.get('/admin/field_marketing/fieldchangelog/?field=status')
        self.assertEqual(lst.status_code, 200)
        self.assertContains(lst, 'وضعیتِ پیگیری')          # فیلترِ «کدام فیلد» با نامِ فارسی
        r = self.client.get('/admin/field_marketing/marketerreport/?marketer=%d&by=month' % m.pk)
        self.assertContains(r, 'گزارشِ بازاریابانِ میدانی')
        self.assertContains(r, '<svg')
        x = self.client.get('/admin/field_marketing/marketerreport/?export=xlsx')
        self.assertIn('xl/worksheets/sheet2.xml', zipfile.ZipFile(io.BytesIO(x.content)).namelist())
        self.assertTrue(self.client.get('/admin/field_marketing/marketerreport/?export=pdf').content.startswith(b'%PDF'))
        self.assertContains(self.client.get('/admin/'), 'بازاریابانِ میدانی')

    def test_conflict_buttons(self):
        """دکمهٔ «به مدعی بده» در صفحهٔ تعارض، همراهِ ذخیرهٔ توضیحِ مالک."""
        a, b = self.make_marketer('fm_a'), self.make_marketer('fm_b')
        ra, _ = attribution.claim(a, '09900000930')
        rb, _ = attribution.claim(b, '09900000930')
        c = AttributionConflict.objects.get()
        r = self.client.post('/admin/field_marketing/attributionconflict/%d/change/' % c.pk,
                             {'grant_fee': 'on', 'owner_note': 'تماسِ اول با ب بود', '_fm_award': '1'})
        self.assertEqual(r.status_code, 302)
        c.refresh_from_db()
        rb.refresh_from_db()
        self.assertEqual((c.status, c.owner_note, rb.claim_state), ('awarded', 'تماسِ اول با ب بود', 'accepted'))

    def test_owner_customer_edit_logged(self):
        """ویرایشِ شمارهٔ مشتری به دستِ مالک در ادمین ⇒ دفتر با قبلی/تازه و نامِ مالک."""
        m = self.make_marketer()
        row, _ = attribution.claim(m, '09900000940', data={'full_name': 'م'})
        data = {'marketer': m.pk, 'full_name': 'م', 'phone': '09900000941', 'role': 'coach', 'status': 'lead', 'source': 'manual',
                'claim_state': 'accepted', 'created_by': 'marketer', 'fee_eligible': 'on', 'notes-TOTAL_FORMS': '1', 'notes-INITIAL_FORMS': '0',
                'notes-MIN_NUM_FORMS': '0', 'notes-MAX_NUM_FORMS': '1000', 'notes-0-text': 'یادداشتِ مالک', 'created_at_0': '2026-12-13',
                'created_at_1': '10:00:00'}
        r = self.client.post('/admin/field_marketing/fieldcustomer/%d/change/' % row.pk, data)
        self.assertEqual(r.status_code, 302, r.content[:3000].decode('utf-8', 'ignore'))
        log = FieldChangeLog.objects.get(customer=row, field='phone')
        self.assertEqual((log.old_value, log.new_value, log.actor_kind), ('09900000940', '09900000941', 'owner'))
        self.assertEqual(row.notes.get().author_kind, 'owner')

    def test_earning_pay_action(self):
        """اکشنِ «ثبتِ پرداخت» برای ردیف‌های تأییدشده ⇒ صفحهٔ پرداخت."""
        m = self.make_marketer()
        u = self.make_user('09900000950')
        attribution.claim(m, u.phone_number, user=u, source='link', new_signup=True)
        ids = list(EarningEntry.objects.values_list('pk', flat=True))
        self.client.post('/admin/field_marketing/earningentry/', {'action': 'approve_action', '_selected_action': ids})
        r = self.client.post('/admin/field_marketing/earningentry/', {'action': 'pay_action', '_selected_action': ids})
        p = Payout.objects.get()
        self.assertRedirects(r, '/admin/field_marketing/payout/%d/change/' % p.pk, fetch_redirect_response=False)
        self.assertEqual(p.amount, 50000)


class PlanFlowTests(FMTestCase):
    """گردشِ برنامهٔ مارکتینگ: دادنِ مالک، پیشنهاد، تأیید/رد/اصلاح، پیشنهادِ تغییر و جایگزینی، پیشرفت."""

    def test_full_flow(self):
        """پیشنهادِ بازاریاب ⇒ اصلاح بخواه ⇒ ویرایش ⇒ تأیید؛ پیشنهادِ تغییر ⇒ تأیید ⇒ برنامهٔ پایه «جایگزین»."""
        m = self.make_marketer()
        self.login_marketer(m)
        r = self.client.post('/marketer/plans/new/', {'title': 'محله‌های غرب', 'period_start': '۱۴۰۵/۰۹/۰۱', 'period_end': '۱۴۰۵/۰۹/۳۰',
                                                      'target_customers': '20', 'target_signups': '10', 'target_paying': '3', 'target_revenue': '0',
                                                      'goals': 'ده باشگاه'})
        p = MarketingPlan.objects.get()
        self.assertEqual((p.status, p.origin), ('proposed', 'marketer'))
        services.decide_plan(p, 'changes', 'مالک', comment='هدفِ خرید را بیشتر کن')
        r = self.client.get('/marketer/plans/%d/' % p.pk)
        self.assertContains(r, 'هدفِ خرید را بیشتر کن')
        self.client.post('/marketer/plans/%d/edit/' % p.pk, {'title': 'محله‌های غرب', 'period_start': '۱۴۰۵/۰۹/۰۱', 'period_end': '۱۴۰۵/۰۹/۳۰',
                                                             'target_customers': '20', 'target_signups': '10', 'target_paying': '5',
                                                             'target_revenue': '0'})
        p.refresh_from_db()
        self.assertEqual((p.status, p.target_paying), ('proposed', 5))
        services.decide_plan(p, 'approve', 'مالک')
        p.refresh_from_db()
        self.assertEqual(p.status, 'active')
        self.client.post('/marketer/plans/new/?based_on=%d' % p.pk, {'title': 'نسخهٔ دوم', 'period_start': '۱۴۰۵/۰۹/۰۱', 'period_end': '۱۴۰۵/۱۰/۱۵',
                                                                     'target_customers': '25', 'target_signups': '10', 'target_paying': '5',
                                                                     'target_revenue': '0', 'based_on': p.pk})
        p2 = MarketingPlan.objects.get(based_on=p)
        services.decide_plan(p2, 'approve', 'مالک')
        p.refresh_from_db()
        self.assertEqual(p.status, 'replaced')
        self.assertTrue(FieldChangeLog.objects.filter(object_type='plan', object_id=p.pk, actor_kind='owner').exists())

    def test_reject_and_bad_dates(self):
        """تاریخِ پایانِ پیش از آغاز رد می‌شود؛ رد ⇒ «رد شد» و دیگر قابلِ ویرایش نیست."""
        m = self.make_marketer()
        self.login_marketer(m)
        r = self.client.post('/marketer/plans/new/', {'title': 'x', 'period_start': '۱۴۰۵/۰۹/۳۰', 'period_end': '۱۴۰۵/۰۹/۰۱',
                                                      'target_customers': '0', 'target_signups': '0', 'target_paying': '0', 'target_revenue': '0'})
        self.assertContains(r, 'پایانِ بازه پیش از آغازش است')
        p = MarketingPlan.objects.create(marketer=m, title='y', origin='marketer', status='proposed', period_start=datetime.date(2026, 12, 1),
                                         period_end=datetime.date(2026, 12, 31))
        services.decide_plan(p, 'reject', 'مالک')
        r = self.client.get('/marketer/plans/%d/edit/' % p.pk)
        self.assertEqual(r.status_code, 302)

    def test_plan_progress(self):
        """پیشرفت: مشتریِ تازه، ثبت‌نام، خریدار و فروش در بازهٔ برنامه در برابرِ هدف."""
        m = self.make_marketer()
        today = timezone.localdate()
        p = MarketingPlan.objects.create(marketer=m, title='ماه', period_start=today - datetime.timedelta(days=3),
                                         period_end=today + datetime.timedelta(days=3), target_customers=4, target_paying=1, target_revenue=200000)
        u = self.make_user('09900000960')
        attribution.claim(m, u.phone_number, user=u, source='link', new_signup=True)
        attribution.claim(m, '09900000961')
        earnings.record_commission(self.make_purchase(u, 100000))
        prog = {r['label']: r for r in reports.plan_progress(p)}
        self.assertEqual(prog['مشتریِ تازه']['raw_pct'], 50)
        self.assertEqual(prog['مشتریِ خریدار']['raw_pct'], 100)
        self.assertEqual(prog['فروش از مشتری‌ها (تومان)']['raw_pct'], 50)


class ReportTests(FMTestCase):
    """گزارش‌های هفتگی/ماهانه و خلاصه."""

    def test_week_starts_on_saturday_and_buckets(self):
        """هفته از شنبه؛ ۱۲ بازهٔ پیوسته؛ ماه‌ها جلالی با برچسبِ فارسی."""
        d = datetime.date(2026, 12, 16)              # چهارشنبه
        self.assertEqual(reports.week_start(d), datetime.date(2026, 12, 12))   # شنبه
        self.assertEqual(reports.week_start(datetime.date(2026, 12, 12)), datetime.date(2026, 12, 12))
        b = reports.buckets('week', 12, today=d)
        self.assertEqual(len(b), 12)
        for x, y in zip(b, b[1:]):
            self.assertEqual(x['end'], y['start'])
        mb = reports.buckets('month', 6, today=d)
        self.assertEqual(len(mb), 6)
        self.assertIn('آذر', mb[-1]['label'])

    def test_series_and_summary_numbers(self):
        """سری و خلاصه با دادهٔ ساختگی: ۲ پرونده، ۱ ثبت‌نام، ۱ خریدار، فروش و درآمدِ درست."""
        m = self.make_marketer(commission_percent=Decimal('10'))
        u = self.make_user('09900000970')
        attribution.claim(m, u.phone_number, user=u, source='link', new_signup=True)
        attribution.claim(m, '09900000971')
        earnings.record_commission(self.make_purchase(u, 300000))
        s = reports.summary(m)
        self.assertEqual((s['customers'], s['signups'], s['paying'], s['revenue'], s['earned']), (2, 1, 1, 300000, 50000 + 30000))
        ser = reports.series([m], 'week', 4)
        self.assertEqual(sum(b['new'] for b in ser), 2)
        self.assertEqual(sum(b['revenue'] for b in ser), 300000)
        self.assertEqual(sum(b['earned'] for b in ser), 80000)
        w = reports.this_week(m)
        self.assertEqual(w['customers'], 2)
