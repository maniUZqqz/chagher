"""آزمونِ پنلِ بازاریاب: همهٔ صفحه‌ها باز می‌شوند، ایزوله‌سازیِ کامل (هر نشانی برای دادهٔ بازاریابِ دیگر ۴۰۴)، ویرایشِ محدود با دفترِ تغییرات، یادداشت، لینک/QR/کارت و خروجی‌ها."""
import io
import zipfile

from django.urls import reverse

from field_marketing import attribution
from field_marketing.models import FieldChangeLog, FieldCustomer, MarketingPlan

from .base import FMTestCase

PANEL_PAGES = ['dashboard', 'link', 'link_card', 'customers', 'customer_new', 'plans', 'plan_new', 'earnings', 'reports', 'password']


class PanelPagesTests(FMTestCase):
    """باز شدنِ همهٔ صفحه‌ها و خروجی‌ها برای بازاریابِ واردشده."""

    def setUp(self):
        """بازاریاب با یک مشتریِ ثبت‌نام‌کرده و یک خریدِ پرداخت‌شده، و ورود."""
        super().setUp()
        self.m = self.make_marketer(see_replay=True)
        attribution.ensure_campaign(self.m)
        self.u = self.make_user('09900000401')
        self.row, _ = attribution.claim(self.m, self.u.phone_number, user=self.u, source='link', created_by='system', new_signup=True)
        from field_marketing import earnings
        earnings.record_commission(self.make_purchase(self.u, 400000))
        self.login_marketer(self.m)

    def test_every_page_opens(self):
        """هر صفحهٔ پنل ۲۰۰ و فارسی/راست‌به‌چپ است."""
        for name in PANEL_PAGES:
            r = self.client.get(reverse('field_marketing:%s' % name))
            self.assertEqual(r.status_code, 200, name)
            self.assertContains(r, 'dir="rtl"')
        for name in ('customer', 'customer_edit', 'customer_heatmap', 'customer_replay'):
            r = self.client.get(reverse('field_marketing:%s' % name, args=[self.row.pk]))
            self.assertEqual(r.status_code, 200, name)

    def test_link_page_qr_and_card(self):
        """لینکِ رسمی = /go/fm-<کد>/؛ QR ِ PNG و SVG؛ کارتِ PDF واقعی."""
        r = self.client.get('/marketer/link/')
        self.assertContains(r, '/go/fm-%s/' % self.m.code)
        png = self.client.get('/marketer/link/qr.png?download=1')
        self.assertEqual(png['Content-Type'], 'image/png')
        self.assertTrue(png.content.startswith(b'\x89PNG'))
        self.assertIn('attachment', png['Content-Disposition'])
        svg = self.client.get('/marketer/link/qr.svg')
        self.assertIn(b'<svg', svg.content)
        self.assertEqual(self.client.get('/marketer/link/qr.gif').status_code, 404)
        pdf = self.client.get('/marketer/link/card/?pdf=1')
        self.assertEqual(pdf['Content-Type'], 'application/pdf')
        self.assertTrue(pdf.content.startswith(b'%PDF'))

    def test_exports(self):
        """اکسلِ گزارش (چهار برگه) و PDF ِ گزارش و گزارشِ یک مشتری."""
        x = self.client.get('/marketer/reports/?export=xlsx')
        z = zipfile.ZipFile(io.BytesIO(x.content))
        self.assertIn('xl/worksheets/sheet4.xml', z.namelist())
        self.assertIn('rightToLeft="1"', z.read('xl/worksheets/sheet1.xml').decode())
        p = self.client.get('/marketer/reports/?export=pdf')
        self.assertTrue(p.content.startswith(b'%PDF'))
        c = self.client.get('/marketer/customers/%d/?export=xlsx' % self.row.pk)
        self.assertIn('xl/worksheets/sheet5.xml', zipfile.ZipFile(io.BytesIO(c.content)).namelist())
        cp = self.client.get('/marketer/customers/%d/?export=pdf' % self.row.pk)
        self.assertTrue(cp.content.startswith(b'%PDF'))

    def test_filters_are_accepted(self):
        """فیلترهای «کنترل بازدید» (بازه، دستگاه، پلتفرم، بخش، کمپین) خطا نمی‌دهند؛ مقدارِ ناروا به پیش‌فرض برمی‌گردد."""
        for qs in ('days=7&device=mobile&platform=web&path=/panel/', 'days=0&device=desktop&platform=app&campaign=1',
                   'days=abc&device=x&path=//evil&campaign=zz'):
            r = self.client.get('/marketer/customers/%d/?%s' % (self.row.pk, qs))
            self.assertEqual(r.status_code, 200, qs)

    def test_heatmap_only_for_own_pages(self):
        """نقشهٔ حرارتی فقط برای صفحه‌هایی که خودِ مشتری دیده؛ مسیرِ دیگر ۴۰۴."""
        r = self.client.get('/marketer/customers/%d/heatmap/?page=/admin/' % self.row.pk)
        self.assertEqual(r.status_code, 404)

    def test_replay_permission(self):
        """بی‌اجازهٔ «دیدنِ ضبط» ⇒ ۴۰۴؛ نشستِ کاربرِ دیگر ⇒ ۴۰۴."""
        from nm_insight.models import Session, Visitor
        other = self.make_user('09900000499')
        v = Visitor.objects.create(vid='fmothervisitor', user=other)
        s = Session.objects.create(sid='fmothersession', visitor=v)
        r = self.client.get('/marketer/customers/%d/replay/?json=1&session=%d' % (self.row.pk, s.pk))
        self.assertEqual(r.status_code, 404)
        self.m.see_replay = False
        self.m.save()
        self.assertEqual(self.client.get('/marketer/customers/%d/replay/' % self.row.pk).status_code, 404)


class IsolationTests(FMTestCase):
    """ایزوله‌سازی: بازاریاب هرگز دادهٔ بازاریابِ دیگر یا کاربرانِ دیگر را نمی‌بیند."""

    def setUp(self):
        """دو بازاریاب، هر کدام یک مشتری و یک برنامه؛ B وارد است."""
        super().setUp()
        self.a, self.b = self.make_marketer('fm_a'), self.make_marketer('fm_b')
        self.ua = self.make_user('09900000501')
        self.ra, _ = attribution.claim(self.a, self.ua.phone_number, user=self.ua, source='link', created_by='system', new_signup=True)
        self.ra.full_name = 'مشتری‌الفِ‌محرمانه'
        self.ra.save()
        self.rb, _ = attribution.claim(self.b, '09900000502', data={'full_name': 'مشتری‌ب'})
        import datetime
        self.pa = MarketingPlan.objects.create(marketer=self.a, title='برنامه‌الفِ‌محرمانه', period_start=datetime.date(2026, 12, 1),
                                               period_end=datetime.date(2026, 12, 31))
        self.draft = MarketingPlan.objects.create(marketer=self.b, title='پیش‌نویس', status='draft', period_start=datetime.date(2026, 12, 1),
                                                  period_end=datetime.date(2026, 12, 31))
        self.login_marketer(self.b)

    def test_object_urls_of_other_marketer_are_404(self):
        """هر نشانیِ پرونده/برنامهٔ بازاریابِ دیگر ⇒ ۴۰۴ (GET و POST)."""
        for name in ('customer', 'customer_edit', 'customer_heatmap', 'customer_replay'):
            url = reverse('field_marketing:%s' % name, args=[self.ra.pk])
            self.assertEqual(self.client.get(url).status_code, 404, name)
            self.assertEqual(self.client.post(url, {'text': 'x', 'status': 'lost'}).status_code, 404, name)
        for q in ('?export=xlsx', '?export=pdf'):
            self.assertEqual(self.client.get(reverse('field_marketing:customer', args=[self.ra.pk]) + q).status_code, 404)
        for name in ('plan', 'plan_edit'):
            self.assertEqual(self.client.get(reverse('field_marketing:%s' % name, args=[self.pa.pk])).status_code, 404, name)
        self.assertEqual(self.client.get(reverse('field_marketing:plan', args=[self.draft.pk])).status_code, 404)
        self.assertEqual(self.client.get('/marketer/plans/new/?based_on=%d' % self.pa.pk).status_code, 404)

    def test_lists_reports_and_exports_show_only_own(self):
        """فهرست، داشبورد، درآمد، گزارش و خروجیِ اکسل نامِ مشتری/برنامهٔ دیگری را ندارند."""
        for url in ('/marketer/', '/marketer/customers/', '/marketer/plans/', '/marketer/earnings/', '/marketer/reports/'):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            self.assertNotContains(r, 'محرمانه')
            self.assertNotContains(r, self.ua.phone_number)
        # جست‌وجوی نام/شمارهٔ مشتریِ بازاریابِ دیگر هیچ ردیفی نمی‌دهد (متنِ جست‌وجو خودش در کادرِ جست‌وجو تکرار می‌شود، پس ردیف‌ها را می‌سنجیم)
        for q in ('محرمانه', self.ua.phone_number):
            r = self.client.get('/marketer/customers/', {'q': q})
            self.assertEqual(r.context['rows'], [], q)
            self.assertNotContains(r, '/marketer/customers/%d/' % self.ra.pk)
        x = self.client.get('/marketer/reports/?export=xlsx')
        blob = b''.join(zipfile.ZipFile(io.BytesIO(x.content)).read(n) for n in zipfile.ZipFile(io.BytesIO(x.content)).namelist())
        self.assertNotIn('محرمانه'.encode('utf-8'), blob)
        self.assertNotIn(self.ua.phone_number.encode(), blob)

    def test_claiming_other_marketers_customer_reveals_nothing(self):
        """ثبتِ شمارهٔ مشتریِ بازاریابِ دیگر ⇒ پروندهٔ «در انتظار» بی‌نامِ او، بی‌دادهٔ تحلیلی.

        chgfield2: بازاریاب هم نمی‌فهمد که شماره مالِ کسِ دیگری است — پیام و برچسبِ «ثبت‌شده» مثلِ هر سرنخِ تازه (پیش‌تر «منتظرِ تصمیمِ مالک»)."""
        r = self.client.post('/marketer/customers/new/', {'full_name': 'ادعا', 'phone': self.ua.phone_number, 'role': 'coach', 'status': 'lead'},
                             follow=True)
        row = FieldCustomer.objects.get(marketer=self.b, phone=self.ua.phone_number)
        self.assertEqual(row.claim_state, 'pending')
        self.assertNotContains(r, 'محرمانه')
        self.assertNotContains(r, 'منتظرِ تصمیمِ مالک')
        self.assertNotContains(r, 'در انتظار')
        self.assertContains(r, 'ثبت‌شده')

    def test_anonymous_gets_login_everywhere(self):
        """بی‌ورود: همهٔ صفحه‌های پنل به ورود می‌روند."""
        self.client.post('/marketer/logout/')
        for name in PANEL_PAGES:
            r = self.client.get(reverse('field_marketing:%s' % name))
            self.assertEqual(r.status_code, 302, name)
            self.assertIn('/marketer/login/', r['Location'])
        r = self.client.get(reverse('field_marketing:customer', args=[self.rb.pk]))
        self.assertIn('/marketer/login/', r['Location'])


class EditAndLogTests(FMTestCase):
    """ویرایشِ محدود به اجازه، دفترِ تغییرات با مقدارِ قبلی/تازه، آی‌پی و دستگاه، و یادداشت."""

    def setUp(self):
        """بازاریاب با یک سرنخ؛ ورود."""
        super().setUp()
        self.m = self.make_marketer()
        self.row, _ = attribution.claim(self.m, '09900000601', data={'full_name': 'سرنخ', 'city': 'همدان'})
        self.login_marketer(self.m)

    def test_permitted_edit_is_logged_with_old_new_ip_device(self):
        """وضعیت (مجاز) عوض و با قبلی/تازه، آی‌پی و دستگاه ثبت می‌شود."""
        r = self.client.post('/marketer/customers/%d/edit/' % self.row.pk, {'status': 'interested', 'tags': 'داغ', 'next_follow_up': '۱۴۰۵/۱۰/۰۱'},
                             HTTP_X_REAL_IP='9.8.7.6', HTTP_USER_AGENT='Mozilla/5.0 (Windows NT 10.0) Chrome/120')
        self.assertEqual(r.status_code, 302)
        self.row.refresh_from_db()
        self.assertEqual(self.row.status, 'interested')
        log = FieldChangeLog.objects.get(customer=self.row, field='status', action='update')
        self.assertEqual((log.old_value, log.new_value, log.actor_kind, log.ip), ('سرنخ', 'علاقه‌مند', 'marketer', '9.8.7.6'))
        self.assertIn('رایانه', log.device)
        self.assertTrue(FieldChangeLog.objects.filter(customer=self.row, field='next_follow_up', new_value='1405/10/01').exists())

    def test_locked_phone_change_is_denied_and_logged(self):
        """شماره (قفل) حتی با فرستادنِ دستی در POST عوض نمی‌شود و «ردشده» ثبت می‌شود."""
        self.client.post('/marketer/customers/%d/edit/' % self.row.pk, {'status': 'contacted', 'phone': '09900000699', 'city': 'تهران'})
        self.row.refresh_from_db()
        self.assertEqual((self.row.phone, self.row.city), ('09900000601', 'همدان'))
        self.assertTrue(FieldChangeLog.objects.filter(customer=self.row, field='phone', action='denied').exists())

    def test_phone_change_when_permitted_logs_old_and_new(self):
        """اگر مالک اجازهٔ شماره را بدهد، تغییرِ شماره با مقدارِ قبلی و تازه ثبت می‌شود."""
        self.m.editable_fields = ['phone']
        self.m.save()
        self.client.post('/marketer/customers/%d/edit/' % self.row.pk, {'phone': '۰۹۹۰۰۰۰۰۶۹۸'})
        log = FieldChangeLog.objects.get(customer=self.row, field='phone', action='update')
        self.assertEqual((log.old_value, log.new_value), ('09900000601', '09900000698'))

    def test_note_and_no_note_permission(self):
        """یادداشت ثبت و در دفتر می‌آید؛ بی‌اجازه ⇒ ۴۰۳."""
        self.client.post('/marketer/customers/%d/' % self.row.pk, {'text': 'فردا تماس'})
        self.assertEqual(self.row.notes.get().text, 'فردا تماس')
        self.assertTrue(FieldChangeLog.objects.filter(customer=self.row, action='note').exists())
        self.m.can_add_notes = False
        self.m.save()
        self.assertEqual(self.client.post('/marketer/customers/%d/' % self.row.pk, {'text': 'x'}).status_code, 403)

    def test_cannot_add_customers_without_permission(self):
        """بی‌اجازهٔ «ثبتِ مشتری» ⇒ ۴۰۳."""
        self.m.can_add_customers = False
        self.m.save()
        self.assertEqual(self.client.get('/marketer/customers/new/').status_code, 403)
