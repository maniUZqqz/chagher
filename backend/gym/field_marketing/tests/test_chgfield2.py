"""آزمون‌های chgfield2: تغییرِ شماره همیشه به صفِ تعارض می‌رود، ثبتِ مشتری خنثی است و درصد/رقم‌ها درست نمایش داده می‌شوند.

دادهٔ ساختگی (شماره‌های 0990…):

۱) دورزدنِ صفِ تعارض با «تغییرِ شماره» بسته شد: شمارهٔ تازه‌ای که مالِ کاربرِ موجودِ چغر یا مشتریِ بازاریابِ دیگری است همیشه به
   AttributionConflict می‌رود، هرگز وصلِ خودکار و دستمزدِ جذب؛ ثبتِ دوبارهٔ همان شماره هم وصل نمی‌کند.
۲) ثبتِ مشتری لو نمی‌دهد شماره مالِ کیست: پیام، برچسبِ انتساب، داشبورد و تاریخچه برای پروندهٔ «در انتظار» و سرنخِ عادی یکی است؛ مالک جزئیات را دارد.
۳) نمایش: درصدِ کمیسیون «۱۰٪» (نه 1E+1)، رقمِ فارسی در دفترِ تغییرات (۵۰٬۰۰۰ تومان)، منوی گوشی که می‌شکند، docstring ِ مایگریشن.
۴) chgfield2-fix: درصد در صفحهٔ درآمد و ستون‌های ادمین هم «۱۰٪» است (PercentEverywhereTests).
"""
from decimal import Decimal

from django.test import Client

from field_marketing import attribution, fmt, reports, services
from field_marketing.models import AttributionConflict, EarningEntry, FieldChangeLog, FieldCustomer

from .base import FMTestCase

NEW = '/marketer/customers/new/'


def _new(client, phone, name='سرنخ'):
    """فرمِ «مشتریِ تازه» را با شمارهٔ phone می‌فرستد (و ریدایرکت را دنبال می‌کند)."""
    return client.post(NEW, {'full_name': name, 'phone': phone, 'role': 'coach', 'status': 'lead'}, follow=True)


class PhoneChangeBypassTests(FMTestCase):
    """مسیرِ بازبین: سرنخِ خود ⇒ شماره را به کاربرِ قدیمی عوض کن ⇒ دوباره «مشتریِ تازه» ⇒ پیش‌تر وصل + ۵۰٬۰۰۰ دستمزد بی‌بررسیِ مالک."""

    def setUp(self):
        """بازاریابِ A با اجازهٔ ویرایشِ شماره، کاربرِ قدیمیِ U بی‌بازاریاب، و ورودِ A."""
        super().setUp()
        self.a = self.make_marketer('fm_pa', editable_fields=['phone', 'status'])
        self.u = self.make_user('09900000707')
        self.login_marketer(self.a)

    def test_edit_to_existing_user_phone_goes_to_conflict_queue(self):
        """تغییرِ شمارهٔ سرنخ به شمارهٔ کاربرِ موجود ⇒ «در انتظار» + تعارضِ existing_user ِ باز، بی‌وصل، بی‌درآمد."""
        _new(self.client, '09900000710')
        row = FieldCustomer.objects.get(marketer=self.a, phone='09900000710')
        self.assertEqual(row.claim_state, 'accepted')
        self.client.post('/marketer/customers/%d/edit/' % row.pk, {'phone': '09900000707', 'status': 'lead'})
        row.refresh_from_db()
        self.assertEqual((row.phone, row.claim_state, row.user_id, row.attributed_at, row.fee_eligible),
                         ('09900000707', 'pending', self.u.pk, None, False))
        c = AttributionConflict.objects.get(claimant=row)
        self.assertEqual((c.kind, c.status, c.grant_fee, c.user_id), ('existing_user', 'open', False, self.u.pk))
        self.assertFalse(EarningEntry.objects.filter(customer=row).exists())
        self.assertTrue(FieldChangeLog.objects.filter(customer=row, action='claim').exists())     # مالک ردیفش را دارد

    def test_reviewer_repro_full_path_never_links_or_pays(self):
        """بازتولیدِ دقیقِ بازبین: ویرایشِ شماره و بعد POST ِ «مشتریِ تازه» با همان شماره ⇒ هنوز «در انتظار»، بی‌انتساب، بی‌دستمزد."""
        _new(self.client, '09900000710')
        row = FieldCustomer.objects.get(marketer=self.a, phone='09900000710')
        self.client.post('/marketer/customers/%d/edit/' % row.pk, {'phone': '09900000707', 'status': 'lead'})
        r = _new(self.client, '09900000707')
        self.assertEqual(r.status_code, 200)
        row.refresh_from_db()
        self.assertEqual(row.claim_state, 'pending')
        self.assertIsNone(row.attributed_at)
        self.assertFalse(FieldCustomer.objects.filter(user=self.u, claim_state='accepted').exists())
        self.assertFalse(EarningEntry.objects.filter(marketer=self.a).exists())
        self.assertEqual(AttributionConflict.objects.filter(claimant=row, status='open').count(), 1)

    def test_own_lead_holding_an_old_users_phone_is_reviewed_on_manual_claim(self):
        """مسیرِ «پروندهٔ خودم هست» در claim: سرنخِ بی‌حسابی که شماره‌اش مالِ کاربرِ قدیمی است ⇒ صفِ تعارض، نه link."""
        row, _ = attribution.claim(self.a, '09900000711', data={'full_name': 'سرنخ'})
        FieldCustomer.objects.filter(pk=row.pk).update(phone=self.u.phone_number)   # مثلِ داده‌ای که پیش از این اصلاح عوض شده بود
        row2, res = attribution.claim(self.a, self.u.phone_number, source='manual', created_by='marketer')
        self.assertEqual((row2.pk, res), (row.pk, 'exists'))
        row.refresh_from_db()
        self.assertEqual((row.claim_state, row.attributed_at), ('pending', None))
        self.assertEqual(AttributionConflict.objects.get(claimant=row).kind, 'existing_user')
        self.assertFalse(EarningEntry.objects.filter(customer=row).exists())

    def test_owner_award_after_phone_change_links_without_fee(self):
        """مالک تعارضِ تغییرِ شماره را «به مدعی بده» ⇒ وصل، کمیسیون از اکنون، بی‌دستمزدِ جذب (مگر خودش grant_fee را روشن کند)."""
        _new(self.client, '09900000710')
        row = FieldCustomer.objects.get(marketer=self.a, phone='09900000710')
        self.client.post('/marketer/customers/%d/edit/' % row.pk, {'phone': '09900000707', 'status': 'lead'})
        attribution.award(AttributionConflict.objects.get(claimant=row), by_label='مالک')
        row.refresh_from_db()
        self.assertEqual((row.claim_state, row.user_id), ('accepted', self.u.pk))
        self.assertFalse(EarningEntry.objects.filter(customer=row, kind='fee').exists())

    def test_edit_to_another_marketers_customer_phone_is_reviewed(self):
        """شمارهٔ مشتریِ بازاریابِ دیگر (وصل‌شده) ⇒ تعارضِ already_attributed؛ سرنخِ بی‌حسابِ بازاریابِ دیگر ⇒ two_marketers."""
        b = self.make_marketer('fm_pb')
        attribution.claim(b, self.u.phone_number, user=self.u, source='link', created_by='system', new_signup=True)
        attribution.claim(b, '09900000720', data={'full_name': 'سرنخِ ب'})
        _new(self.client, '09900000710')
        _new(self.client, '09900000712')
        r1 = FieldCustomer.objects.get(marketer=self.a, phone='09900000710')
        r2 = FieldCustomer.objects.get(marketer=self.a, phone='09900000712')
        self.client.post('/marketer/customers/%d/edit/' % r1.pk, {'phone': self.u.phone_number, 'status': 'lead'})
        self.client.post('/marketer/customers/%d/edit/' % r2.pk, {'phone': '09900000720', 'status': 'lead'})
        self.assertEqual(AttributionConflict.objects.get(claimant=r1).kind, 'already_attributed')
        self.assertEqual(AttributionConflict.objects.get(claimant=r2).kind, 'two_marketers')
        self.assertEqual(FieldCustomer.objects.get(pk=r1.pk).claim_state, 'pending')

    def test_free_number_change_stays_accepted(self):
        """شمارهٔ آزاد (نه کاربر، نه مشتریِ دیگران) ⇒ همان پروندهٔ پذیرفته، بی‌تعارض."""
        _new(self.client, '09900000710')
        row = FieldCustomer.objects.get(marketer=self.a, phone='09900000710')
        self.client.post('/marketer/customers/%d/edit/' % row.pk, {'phone': '09900000799', 'status': 'lead'})
        row.refresh_from_db()
        self.assertEqual((row.phone, row.claim_state), ('09900000799', 'accepted'))
        self.assertFalse(AttributionConflict.objects.exists())

    def test_service_level_edit_is_reviewed_too(self):
        """همان قاعده در services.apply_edit (بی‌ویو) هم هست."""
        row, _ = attribution.claim(self.a, '09900000713', data={'full_name': 'سرنخ'})
        services.apply_edit(self.a, row, {'phone': self.u.phone_number}, posted_keys=['phone'])
        row.refresh_from_db()
        self.assertEqual(row.claim_state, 'pending')


    def test_pending_row_phone_change_closes_stale_conflict_and_rechecks(self):
        """پروندهٔ «در انتظار» (کاربرِ قدیمیِ U) ⇒ شماره به کاربرِ قدیمیِ دیگرِ V ⇒ تعارضِ قبلی «بسته»، تعارضِ تازه برای V؛ هرگز وصل نمی‌شود."""
        v = self.make_user('09900000708')
        _new(self.client, self.u.phone_number)
        row = FieldCustomer.objects.get(marketer=self.a, phone=self.u.phone_number)
        self.assertEqual(row.claim_state, 'pending')
        self.client.post('/marketer/customers/%d/edit/' % row.pk, {'phone': v.phone_number, 'status': 'lead'})
        row.refresh_from_db()
        self.assertEqual((row.claim_state, row.user_id, row.attributed_at), ('pending', v.pk, None))
        cs = {c.user_id: c.status for c in AttributionConflict.objects.filter(claimant=row)}
        self.assertEqual(cs, {self.u.pk: 'closed', v.pk: 'open'})
        self.assertFalse(EarningEntry.objects.filter(customer=row).exists())

    def test_pending_row_phone_change_to_free_number_becomes_plain_lead(self):
        """پروندهٔ «در انتظار» ⇒ شمارهٔ آزاد ⇒ سرنخِ پذیرفتهٔ بی‌حساب، تعارضِ قبلی بسته، بی‌وصل؛ پنل همان «ثبت‌شده» را نشان می‌دهد."""
        _new(self.client, self.u.phone_number)
        row = FieldCustomer.objects.get(marketer=self.a, phone=self.u.phone_number)
        self.client.post('/marketer/customers/%d/edit/' % row.pk, {'phone': '09900000798', 'status': 'lead'})
        row.refresh_from_db()
        self.assertEqual((row.claim_state, row.user_id), ('accepted', None))
        self.assertFalse(AttributionConflict.objects.filter(claimant=row, status='open').exists())
        page = self.client.get('/marketer/customers/%d/' % row.pk).content.decode()
        self.assertNotIn('تعارض', page)
        self.assertIn('ثبت‌شده', page)


class NeutralAddTests(FMTestCase):
    """ثبتِ مشتری هیچ نشانی از «مالِ کیست» ندارد؛ مالک جزئیات را می‌بیند."""

    def setUp(self):
        """بازاریابِ A (وارد)، کاربرِ قدیمیِ U، و مشتریِ وصل‌شدهٔ بازاریابِ B."""
        super().setUp()
        self.a = self.make_marketer('fm_na')
        self.b = self.make_marketer('fm_nb')
        self.u = self.make_user('09900000801')
        self.ub = self.make_user('09900000802')
        attribution.claim(self.b, self.ub.phone_number, user=self.ub, source='link', created_by='system', new_signup=True)
        self.login_marketer(self.a)

    def _page_text(self, r):
        """متنِ پاسخ بی شماره و نام (برای مقایسهٔ دو حالت)."""
        return r.content.decode()

    def test_same_message_and_labels_for_fresh_old_user_and_other_marketers_customer(self):
        """سه حالت (شمارهٔ آزاد، کاربرِ قدیمی، مشتریِ بازاریابِ دیگر) ⇒ همان پیام، همان برچسبِ «ثبت‌شده»، بی «در انتظار»."""
        pages = [_new(self.client, p, name='نفر') for p in ('09900000899', self.u.phone_number, self.ub.phone_number)]
        states = [FieldCustomer.objects.get(marketer=self.a, phone=p).claim_state
                  for p in ('09900000899', self.u.phone_number, self.ub.phone_number)]
        self.assertEqual(states, ['accepted', 'pending', 'pending'])          # مالک تفاوت را دارد
        for r in pages:
            html = self._page_text(r)
            self.assertIn('مشتری ثبت شد. اگر این شماره نیاز به بررسی داشته باشد', html)
            self.assertIn('ثبت‌شده', html)
            for leak in ('در انتظار', 'منتظرِ تصمیمِ مالک', 'بررسیِ مالک دارد', 'کاربرِ قبلیِ چغر', 'بازاریابِ دیگری', 'از قبل'):
                self.assertNotIn(leak, html, leak)
        lst = self.client.get('/marketer/customers/').content.decode()
        self.assertEqual(lst.count('ok">ثبت‌شده<'), 3)      # فقط برچسبِ ردیف‌ها (نه گزینهٔ فیلتر)
        self.assertNotIn('در انتظار', lst)
        self.assertNotIn('value="pending"', lst)
        dash = self.client.get('/marketer/').content.decode()
        self.assertNotIn('در انتظارِ بررسیِ مالک', dash)
        s = reports.summary(self.a, marketer_view=True)
        self.assertEqual((s['pending'], s['accepted'], s['leads']), (0, 3, 3))
        owner = reports.summary(self.a)
        self.assertEqual((owner['pending'], owner['accepted']), (2, 1))
        self.assertEqual(AttributionConflict.objects.filter(claimant__marketer=self.a).count(), 2)

    def test_detail_page_of_pending_and_plain_lead_are_identical(self):
        """صفحهٔ پرونده (و اکسلش) برای «کاربرِ قدیمی»، «مشتریِ بازاریابِ دیگر» و «شمارهٔ آزاد» پس از حذفِ شماره/شناسه/توکن/زمان یکی است."""
        import re as _re
        phones = ('09900000899', self.u.phone_number, self.ub.phone_number)
        for p in phones:
            _new(self.client, p, name='نفر')
        pages = []
        for p in phones:
            row = FieldCustomer.objects.get(marketer=self.a, phone=p)
            html = self.client.get('/marketer/customers/%d/' % row.pk).content.decode()
            html = html.replace(p, 'PHONE').replace(p[-4:], 'NNNN')
            html = _re.sub(r'/customers/\d+/', '/customers/N/', html)
            html = _re.sub(r'name="csrfmiddlewaretoken" value="[^"]+"', '', html)
            html = _re.sub(r'[۰-۹0-9]{1,4}[/:][۰-۹0-9]{1,2}([/:][۰-۹0-9]{1,2})?', 'T', html)
            pages.append(html)
        self.assertEqual(pages[0], pages[1])
        self.assertEqual(pages[0], pages[2])

    def test_claim_filter_pending_is_not_offered_and_accepted_includes_pending(self):
        """فیلترِ «انتساب» فقط «ثبت‌شده/رد شد» دارد و «ثبت‌شده» پرونده‌های در انتظار را هم دارد."""
        _new(self.client, self.u.phone_number, name='قدیمی')
        html = self.client.get('/marketer/customers/?claim=accepted').content.decode()
        self.assertIn('قدیمی', html)
        self.assertEqual(self.client.get('/marketer/customers/?claim=pending').content.decode().count('ok">ثبت‌شده<'), 0)

    def test_marketer_exports_do_not_reveal_pending(self):
        """اکسلِ گزارش و اکسلِ پرونده هم «ثبت‌شده» دارند، نه «در انتظار»."""
        import io
        import zipfile
        _new(self.client, self.u.phone_number, name='قدیمی')
        row = FieldCustomer.objects.get(marketer=self.a, phone=self.u.phone_number)
        for url in ('/marketer/reports/?export=xlsx', '/marketer/customers/%d/?export=xlsx' % row.pk):
            x = self.client.get(url)
            z = zipfile.ZipFile(io.BytesIO(x.content))
            blob = b''.join(z.read(n) for n in z.namelist()).decode('utf-8', 'replace')
            self.assertNotIn('در انتظارِ تصمیمِ مالک', blob, url)
            self.assertNotIn('در انتظار ', blob.replace('در انتظارِ مالک', '').replace('در انتظارِ تأیید', ''), url)


class PresentationTests(FMTestCase):
    """درصدِ کمیسیون، رقمِ فارسیِ دفترِ تغییرات، منوی گوشی و docstring ِ مایگریشن."""

    def test_percent_has_no_scientific_notation(self):
        """۱۰٫۰۰ ⇒ «۱۰»، ۱۲٫۵۰ ⇒ «۱۲٫۵»، ۷٫۵ ⇒ «۷٫۵»، صفر و None ⇒ «۰»."""
        self.assertEqual(fmt.percent(Decimal('10.00')), '۱۰')
        self.assertEqual(fmt.percent(Decimal('12.50')), '۱۲٫۵')
        self.assertEqual(fmt.percent(Decimal('7.5')), '۷٫۵')
        self.assertEqual(fmt.percent(Decimal('100')), '۱۰۰')
        self.assertEqual(fmt.percent(Decimal('0.00')), '۰')
        self.assertEqual(fmt.percent(None), '۰')

    def test_customer_page_shows_rate_and_persian_log_values(self):
        """صفحهٔ مشتری: «۱۰٪» در جدولِ درآمد (نه 1E+1) و «۵۰٬۰۰۰ تومان» در تاریخچه (نه 50,000)."""
        m = self.make_marketer('fm_pr', commission_percent=Decimal('10.00'))
        u = self.make_user('09900000901')
        row, _ = attribution.claim(m, u.phone_number, user=u, source='link', created_by='system', new_signup=True)
        from field_marketing import earnings
        earnings.record_commission(self.make_purchase(u, amount=1000000))
        self.assertTrue(EarningEntry.objects.filter(customer=row, kind='commission').exists())
        c = Client()
        self.login_marketer(m, c)
        html = c.get('/marketer/customers/%d/' % row.pk).content.decode()
        self.assertNotIn('1E+1', html)
        self.assertIn('<td>۱۰٪</td>', html)
        self.assertIn('۵۰٬۰۰۰ تومان', html)
        self.assertNotIn('50,000', html)
        fee_log = FieldChangeLog.objects.filter(customer=row, field='amount').first()
        self.assertEqual(fee_log.new_value, '۵۰٬۰۰۰ تومان')                 # از ریشه فارسی ثبت می‌شود

    def test_log_value_keeps_phones_and_persianizes_amounts(self):
        """مقدارهای قدیمیِ دفتر (لاتین) هنگامِ نمایش فارسی می‌شوند؛ شماره‌ها دست نمی‌خورند."""
        self.assertEqual(fmt.log_value('50,000 تومان'), '۵۰٬۰۰۰ تومان')
        self.assertEqual(fmt.log_value('پرداخت‌شده: 1,250,000 تومان'), 'پرداخت‌شده: ۱٬۲۵۰٬۰۰۰ تومان')
        self.assertEqual(fmt.log_value('09900000601'), '09900000601')
        self.assertEqual(fmt.log_value('الف، ب'), 'الف، ب')
        self.assertEqual(fmt.log_value(None), '')

    def test_nav_wraps_on_phones(self):
        """منوی پنل در عرضِ گوشی می‌شکند (flex-wrap) به‌جای اسکرولِ افقیِ پنهان."""
        m = self.make_marketer('fm_nav')
        self.login_marketer(m)
        html = self.client.get('/marketer/').content.decode()
        self.assertIn('.fm-nav { flex-wrap:wrap', html)

    def test_migration_class_has_persian_docstring(self):
        """کلاسِ Migration ِ 0001 docstring ِ فارسی دارد (یافتهٔ بازبین)."""
        import importlib
        mod = importlib.import_module('field_marketing.migrations.0001_initial')
        self.assertRegex(mod.Migration.__doc__ or '', '[؀-ۿ]')


class PercentEverywhereTests(FMTestCase):
    """chgfield2-fix: درصدِ ۱۰٫۰۰/۳۰٫۰۰ در صفحهٔ درآمدِ بازاریاب و ستون‌های ادمین «۱۰٪» است، نه «۱E+۱٪» (پیش‌تر `.normalize` مستقیم)."""

    def setUp(self):
        """بازاریابِ ۱۰٪ با یک ردیفِ کمیسیونِ واقعی (rate=10.00)، بازاریابِ ۳۰٪، و مدیرِ ادمین."""
        super().setUp()
        from django.contrib.auth import get_user_model
        from field_marketing import earnings
        self.m = self.make_marketer('fm_pe10', commission_percent=Decimal('10.00'), see_payments=True)
        self.m30 = self.make_marketer('fm_pe30', commission_percent=Decimal('30.00'))
        u = self.make_user('09900000951')
        attribution.claim(self.m, u.phone_number, user=u, source='link', created_by='system', new_signup=True)
        earnings.record_commission(self.make_purchase(u, amount=1000000))
        self.entry = EarningEntry.objects.get(marketer=self.m, kind='commission')
        self.assertEqual(self.entry.rate, Decimal('10.00'))
        self.admin = get_user_model().objects.create_superuser(phone_number='09900000952', password='Admin-pass-2026')

    @staticmethod
    def _no_sci(test, html):
        """هیچ نمادِ علمی (لاتین یا فارسی) در html نباشد."""
        for bad in ('E+', 'e+', '۱E', '۳E'):
            test.assertNotIn(bad, html)

    def test_filter_percent(self):
        """فیلترِ قالبِ percent همان fmt.percent است."""
        from field_marketing.templatetags import fm_tags
        self.assertEqual(fm_tags.percent(Decimal('10.00')), '۱۰')
        self.assertEqual(fm_tags.percent(Decimal('30.00')), '۳۰')
        self.assertEqual(fm_tags.percent(Decimal('12.50')), '۱۲٫۵')

    def test_earnings_page(self):
        """/marketer/earnings/: «درصدِ سودِ شما: ۱۰٪» و درصدِ ردیف «۱۰٪»."""
        c = Client()
        self.login_marketer(self.m, c)
        html = c.get('/marketer/earnings/').content.decode()
        self._no_sci(self, html)
        self.assertIn('درصدِ سودِ شما: ۱۰٪', html)
        self.assertIn('<td>۱۰٪</td>', html)

    def test_admin_marketer_list_commission_col(self):
        """فهرستِ بازاریابان در ادمین: «۱۰٪» و «۳۰٪»."""
        c = Client()
        c.force_login(self.admin)
        html = c.get('/admin/field_marketing/fieldmarketer/').content.decode()
        self._no_sci(self, html)
        self.assertRegex(html, r'field-commission_col">۱۰٪<')
        self.assertRegex(html, r'field-commission_col">۳۰٪<')

    def test_admin_earning_list_rate_col(self):
        """دفترِ درآمد در ادمین: ستونِ درصد «۱۰٪» (نه 10.00)."""
        c = Client()
        c.force_login(self.admin)
        r = c.get('/admin/field_marketing/earningentry/')
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self._no_sci(self, html)
        self.assertRegex(html, r'field-rate_col">۱۰٪<')
