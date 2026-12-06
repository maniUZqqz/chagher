"""آزمونِ «ارتباط‌ها» در ادمینِ چغر (۱٫۱٫۲): کاربر ⇄ بازدیدکننده ⇄ نشست ⇄ رویداد ⇄ صفحه ⇄ کمپین ⇄ پرداخت، نقشهٔ حرارتی و خط زمانی.

همهٔ داده‌ها ساختگی‌اند (شمارهٔ تلفن‌های 0912000xxxx). هیچ پیامکی ارسال نمی‌شود: SMS_OUTBOX/یادآوری‌ها در این آزمون‌ها خاموش‌اند.
"""
import re
from datetime import timedelta
from decimal import Decimal

from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone
from io import StringIO

from app.models import CustomUser, TokenPurchase
from app.tests.utils import create_user

from .base import CHROME_UA, InsightCase


class MarketingAdminBase(InsightCase):
    """پایه: یک مدیرِ کل در ادمین، یک کاربرِ چغر با دو دستگاه، کمپین، نشست‌ها، کلیک‌ها و یک خریدِ پرداخت‌شده."""

    def setUp(self):
        """دنیای ساختگی را می‌سازد (بدونِ فلاشر: مستقیم در دیتابیس)."""
        super().setUp()
        from nm_insight.models import CampaignLink, Event, Page, ReplayChunk, Session, Visitor
        call_command('chagher_insight_setup', '--examples', stdout=StringIO())
        self.boss = create_user('09120000900', is_staff=True, is_superuser=True)
        self.client.credentials()
        self.client.defaults['HTTP_USER_AGENT'] = CHROME_UA
        self.client.force_login(self.boss)
        self.user = create_user('09120000901', account_type='coach', gym_name='باشگاه آزمون')
        self.camp = CampaignLink.objects.get(slug='camp-a')
        now = timezone.now()
        self.web = Visitor.objects.create(vid='w' * 32, user=self.user, user_label=self.user.phone_number, first_campaign=self.camp, last_campaign=self.camp,
                                          platform='web', sessions_count=1, events_count=4, pageviews_count=1)
        self.app = Visitor.objects.create(vid='tk' + 'a' * 30, user=self.user, user_label=self.user.phone_number, platform='android', sessions_count=1)
        self.anon = Visitor.objects.create(vid='z' * 32, platform='web', sessions_count=1)
        t = now - timedelta(hours=2)
        self.s_web = Session.objects.create(sid='sw' + '0' * 30, visitor=self.web, user=self.user, campaign=self.camp, started_at=t, ended_at=t,
                                            entry_path='/features/', pageviews=1, converted=True)
        self.s_app = Session.objects.create(sid='sa' + '0' * 30, visitor=self.app, user=self.user, started_at=now - timedelta(hours=1), ended_at=now, entry_path='/api/me/')
        self.s_anon = Session.objects.create(sid='sz' + '0' * 30, visitor=self.anon, started_at=t, ended_at=t, entry_path='/features/')
        self.page, _ = Page.objects.get_or_create(path='/features/', defaults={'views_count': 2, 'clicks_count': 2})
        for vis, ses in ((self.web, self.s_web), (self.anon, self.s_anon)):
            Event.objects.create(visitor=vis, session=ses, user=ses.user, type='pageview', path='/features/', page=self.page, ts=t)
            Event.objects.create(visitor=vis, session=ses, user=ses.user, type='click', path='/features/', page=self.page, ts=t + timedelta(seconds=5), x=5000, y=400,
                                 vw=1280, vh=800, dh=2000, element='main>section.hero:nth-of-type(1)', name='دکمهٔ شروع')
        Event.objects.create(visitor=self.web, session=self.s_web, user=self.user, type='signup', path='/panel/', ts=t + timedelta(minutes=2), campaign=self.camp)
        ReplayChunk.objects.create(session=self.s_web, seq=0, data=b'x', n_events=1, size=1)
        self.joined_after = now - timedelta(hours=1, minutes=50)
        CustomUser.objects.filter(pk=self.user.pk).update(date_joined=self.joined_after)
        self.purchase = TokenPurchase.objects.create(user=self.user, token_amount=100, original_price=Decimal('200000'), final_price=Decimal('200000'), status='paid',
                                                     payment_method='card')
        TokenPurchase.objects.filter(pk=self.purchase.pk).update(created_at=now - timedelta(hours=1, minutes=30))
        TokenPurchase.objects.create(user=self.user, token_amount=50, original_price=Decimal('100000'), final_price=Decimal('100000'), status='under_review',
                                     payment_method='card')


class UserAdminMarketingTests(MarketingAdminBase):
    """صفحهٔ کاربرِ چغر: پنلِ «مارکتینگ»، ستون‌ها و فیلترها."""

    def test_user_change_page_has_marketing_panel_with_working_links(self):
        """پنلِ مارکتینگ: دستگاه‌ها، کمپینِ جذب، خط زمانی، نقشهٔ حرارتی و سفارش‌ها؛ همهٔ لینک‌های ادمینِ آن ۲۰۰ می‌دهند."""
        url = reverse('admin:app_customuser_change', args=[self.user.pk])
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        for needle in ('📈 مارکتینگ', 'خط زمانیِ فعالیت', 'نقشهٔ حرارتیِ کلیک‌های این کاربر', 'کمپین الف', 'در چغر', 'آخرین سفارش‌های توکن',
                       '/admin/nm_insight/timelinepage/?user=%d' % self.user.pk, '/admin/nm_insight/visitor/?user__id__exact=%d' % self.user.pk):
            self.assertIn(needle, html, needle)
        hrefs = sorted({h.replace('&amp;', '&') for h in re.findall(r'href="(/admin/[^"#]*)"', html)})
        marketing = [h for h in hrefs if '/nm_insight/' in h or '/tokenpurchase/' in h]
        self.assertGreaterEqual(len(marketing), 5)
        bad = [(h, self.client.get(h, follow=True).status_code) for h in marketing if self.client.get(h, follow=True).status_code != 200]
        self.assertEqual(bad, [])

    def test_user_without_visits_says_so(self):
        """کاربری که هیچ بازدیدی ندارد، پنل عبارتِ «هیچ بازدیدی» را نشان می‌دهد و صفحه نمی‌شکند."""
        lone = create_user('09120000902')
        r = self.client.get(reverse('admin:app_customuser_change', args=[lone.pk]))
        self.assertEqual(r.status_code, 200)
        self.assertIn('هیچ بازدیدی', r.content.decode())

    def test_user_list_columns_and_filters(self):
        """فهرستِ کاربران ستونِ «آخرین بازدید / مارکتینگ» دارد و فیلترهای «بازدید ثبت‌شده» و «از کدام کمپین» درست کار می‌کنند."""
        lone = create_user('09120000903')
        base = reverse('admin:app_customuser_changelist')
        html = self.client.get(base).content.decode()
        self.assertIn('آخرین بازدید', html)
        self.assertIn('2 دستگاه', html.replace('۲', '2'))
        ids = lambda q: set(self.client.get(base + q).context['cl'].queryset.values_list('pk', flat=True))      # noqa: E731
        self.assertIn(self.user.pk, ids('?visited=1'))
        self.assertNotIn(lone.pk, ids('?visited=1'))
        self.assertIn(lone.pk, ids('?visited=0'))
        self.assertEqual(ids('?mkt_campaign=%d' % self.camp.pk), {self.user.pk})

    def test_token_purchase_shows_buyer_source_and_filters_by_campaign(self):
        """صفحهٔ خرید «منبعِ جذبِ خریدار» را نشان می‌دهد و فیلترِ کمپین فقط خریدهای همان کاربران را می‌آورد."""
        r = self.client.get(reverse('admin:app_tokenpurchase_change', args=[self.purchase.pk]))
        self.assertEqual(r.status_code, 200)
        html = r.content.decode()
        self.assertIn('کمپین الف', html)
        self.assertIn('/admin/nm_insight/timelinepage/?user=%d' % self.user.pk, html)
        lst = self.client.get(reverse('admin:app_tokenpurchase_changelist') + '?buyer_campaign=%d' % self.camp.pk)
        self.assertEqual(lst.context['cl'].result_count, 2)
        other = create_user('09120000904')
        TokenPurchase.objects.create(user=other, token_amount=50, original_price=Decimal('1'), final_price=Decimal('1'), status='paid')
        self.assertEqual(self.client.get(reverse('admin:app_tokenpurchase_changelist') + '?buyer_campaign=%d' % self.camp.pk).context['cl'].result_count, 2)


class CampaignAndHeatmapTests(MarketingAdminBase):
    """کمپین ⇄ ثبت‌نام/پرداختِ چغر، نقشهٔ حرارتی و خط زمانیِ کاربر."""

    def test_campaign_page_shows_chagher_signups_and_payments(self):
        """صفحهٔ کمپین: کاربرِ آمده از کمپین، ثبت‌نامِ پس از اولین کلیک، سفارش، رسیدِ منتظر و پرداختِ موفق با مبلغ."""
        from nm_insight import related
        p = related.campaign_performance(self.camp, days=30)
        rows = {r['label']: r['value'] for r in p['extra']['rows']}
        self.assertEqual(rows['کاربرِ چغر که از این کمپین آمده (ثبت‌نام‌شده یا واردشده)'], '۱')
        self.assertEqual(rows['ثبت‌نامِ جدید پس از اولین کلیکِ کمپین'], '۱')
        self.assertEqual(rows['پرداختِ موفقِ خریدارانِ این کمپین (تعداد)'], '۱')
        self.assertEqual(rows['رسیدِ کارت‌به‌کارتِ منتظرِ تأییدِ خریدارانِ این کمپین'], '۱')
        self.assertIn('۲۰۰٬۰۰۰', rows['مبلغِ پرداخت‌های موفقِ خریدارانِ این کمپین'].replace(',', '٬'))
        html = self.client.get(reverse('admin:nm_insight_campaignlink_change', args=[self.camp.pk])).content.decode()
        self.assertIn('پرداختِ موفق', html)
        self.assertIn('/admin/app/tokenpurchase/?buyer_campaign=%d&amp;status__exact=paid' % self.camp.pk, html)       # فقط خریدارانِ همین کمپین

    def test_campaign_signup_is_not_counted_for_users_who_registered_before_the_click(self):
        """کاربری که پیش از اولین کلیکِ کمپین ثبت‌نام کرده «ثبت‌نامِ جدید» حساب نمی‌شود (ولی «کاربرِ آمده از کمپین» هست)."""
        from nm_insight import related
        CustomUser.objects.filter(pk=self.user.pk).update(date_joined=timezone.now() - timedelta(days=30))
        rows = {r['label']: r['value'] for r in related.campaign_performance(self.camp, days=30)['extra']['rows']}
        self.assertEqual(rows['ثبت‌نامِ جدید پس از اولین کلیکِ کمپین'], '۰')
        self.assertEqual(rows['کاربرِ چغر که از این کمپین آمده (ثبت‌نام‌شده یا واردشده)'], '۱')

    def test_heatmap_per_page_per_user_and_frame_is_same_origin(self):
        """نقشهٔ حرارتی برای صفحه و برای فقط یک کاربر؛ قاب با ?nmi_hm=1 باز می‌شود و سایت اجازهٔ قابِ هم‌مبدأ را می‌دهد."""
        base = reverse('admin:nm_insight_heatmappage_changelist') + '?days=30&path=/features/'
        self.assertEqual(self.client.get(base).context['hm']['total_clicks'], 2)
        r = self.client.get(base + '&user=%d' % self.user.pk)
        self.assertEqual(r.context['hm']['total_clicks'], 1)
        self.assertIn('nmi_hm=1', r.context['frame'])
        page = self.client.get('/features/?nmi_hm=1', HTTP_ACCEPT='text/html')
        self.assertEqual(page.headers.get('X-Frame-Options'), 'SAMEORIGIN')

    def test_frame_visit_of_the_admin_is_not_recorded(self):
        """باز کردنِ صفحه در قابِ نقشهٔ حرارتی (?nmi_hm=1) هیچ بازدیدی ثبت نمی‌کند."""
        from nm_insight.models import Event
        before = Event.objects.count()
        self.client.get('/features/?nmi_hm=1', HTTP_ACCEPT='text/html', HTTP_X_REAL_IP='203.0.113.9')
        self.flush()
        self.assertEqual(Event.objects.count(), before)

    def test_timeline_of_the_user_merges_devices_and_chagher_facts(self):
        """خط زمانیِ کاربر: نشستِ وب و اپ، رویدادها، و واقعیت‌های چغر (ثبت‌نام، سفارش‌های توکن)."""
        from nm_insight import reports
        tl = reports.timeline(user=self.user.pk)
        titles = [i['title'] for i in tl['items']]
        self.assertEqual(sum(1 for i in tl['items'] if i['kind'] == 'session'), 2)
        self.assertIn('ثبت‌نام در چغر', titles)
        self.assertTrue(any(t.startswith('سفارش توکن') for t in titles))
        r = self.client.get(reverse('admin:nm_insight_timelinepage_changelist') + '?user=%d' % self.user.pk)
        self.assertEqual(r.status_code, 200)
        self.assertIn('سفارش توکن', r.content.decode())

    def test_every_marketing_admin_page_renders(self):
        """همهٔ صفحه‌ها و فهرست‌های بخشِ «کنترل بازدید» (۲۰۰) با دادهٔ چغر."""
        from django.contrib import admin
        names = [m._meta.model_name for m in admin.site._registry if m._meta.app_label == 'nm_insight']
        self.assertGreaterEqual(len(names), 30)
        for name in names:
            r = self.client.get(reverse('admin:nm_insight_%s_changelist' % name), follow=True)
            self.assertEqual(r.status_code, 200, name)


class LoginMergeTests(InsightCase):
    """ورود/ثبت‌نامِ واقعیِ چغر: سابقهٔ بازدیدِ ناشناسِ همان مرورگر به کاربر وصل می‌شود."""

    def test_register_merges_the_anonymous_history_and_keeps_the_campaign(self):
        """مشتری از QR می‌آید، چند صفحه می‌بیند، ثبت‌نام می‌کند ⇒ بازدیدکننده، نشست‌ها و رویدادهای پیش از ثبت‌نام همه به کاربر وصل‌اند و کمپین می‌ماند."""
        from app.sms_hook import issue_registration_code
        from nm_insight.models import CampaignLink, Event, Session, Visitor
        call_command('chagher_insight_setup', '--examples', stdout=StringIO())
        self.client.defaults['HTTP_USER_AGENT'] = CHROME_UA
        r = self.client.get('/go/camp-qr/?via=qr', HTTP_ACCEPT='text/html')
        self.client.get(r['Location'], HTTP_ACCEPT='text/html')
        self.client.get('/features/', HTTP_ACCEPT='text/html')
        self.flush()
        self.assertFalse(Event.objects.filter(user__isnull=False).exists())
        phone = '09120000911'
        reg = self.client.post('/api/auth/register/', {'phone_number': phone, 'password': 'StrongPass123', 'password_confirm': 'StrongPass123',
                                                       'verification_code': issue_registration_code(phone), 'gym_name': 'باشگاه'})
        self.assertEqual(reg.status_code, 201, reg.data)
        self.flush()
        user = CustomUser.objects.get(phone_number=phone)
        v = Visitor.objects.get(user=user)
        self.assertEqual(v.first_campaign, CampaignLink.objects.get(slug='camp-qr'))
        self.assertGreaterEqual(Event.objects.filter(visitor=v, type='pageview', user=user).count(), 2)       # پیش از ثبت‌نام دیده بود
        self.assertTrue(Session.objects.filter(visitor=v, user=user).exists())
        self.assertTrue(Event.objects.filter(type='signup', user=user).exists())
        # همین کاربر در پنلِ ادمین یک بازدیدکننده با کمپینِ QR دارد
        boss = create_user('09120000910', is_staff=True, is_superuser=True)
        self.client.force_login(boss)
        self.client.credentials()
        html = self.client.get(reverse('admin:app_customuser_change', args=[user.pk])).content.decode()
        self.assertIn('کمپین QR', html)
