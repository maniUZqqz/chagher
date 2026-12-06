"""آزمونِ «یک سامانهٔ متصل» (۱٫۱٫۳): هر ۳۳ ورودیِ منوی کنترل بازدید در ادمینِ چغر باز می‌شود و لینک‌هایش کار می‌کند؛ پنلِ کاربر (A/B، خطا، سبد، کوهورت)؛ کمپین ⇄ ثبت‌نام و پرداخت؛ ورودِ کاربرِ قدیمی سابقهٔ ناشناس را ادغام می‌کند.

جزئیات:

برای هر یک از ۳۳ ورودیِ بخشِ «کنترل بازدید و بازخورد مارکتینگ» (۳۱ ورودیِ تصویرِ مالک + «صفحه‌های سایت» + «خط زمانیِ فعالیتِ کاربر») روی ادمینِ واقعیِ چغر:
فهرست/گزارش و صفحهٔ جزئیات باز می‌شود، لینک‌های آن‌ها به ورودی‌های دیگر باز می‌شوند، و پنلِ «مارکتینگ» کاربرِ چغر همهٔ مسیرِ او را (A/B، خطا، سبد، کوهورت) دارد.
همهٔ داده‌ها ساختگی‌اند؛ هیچ پیامکی ارسال نمی‌شود (قانون‌های یادآوری/هشدار غیرفعال و آداپتورها خاموش‌اند).
"""
import html as htmllib
import re
from datetime import timedelta

from django.apps import apps
from django.urls import reverse
from django.utils import timezone

from app.tests.utils import create_user

from .base import CHROME_UA, InsightCase
from .test_marketing_links import MarketingAdminBase

#: نامِ مدل/صفحهٔ هر ۳۳ ورودیِ منو در ادمین (مدل‌های دارای صفحهٔ جزئیات و صفحه‌های گزارش)
MODELS = ["visitor", "session", "event", "campaignlink", "source", "deviceinfo", "funnel", "experiment", "leadscorerule", "replaychunk", "perfsample",
          "clienterror", "alertrule", "alertlog", "cartreminderrule", "reminderlog", "insightsettings", "dailystat", "analysisrun", "page"]
REPORTS = ["dashboardpage", "onlinepage", "mappage", "funnelreportpage", "cohortpage", "attributionpage", "experimentreportpage", "segmentpage", "heatmappage",
           "replaypage", "performancepage", "botpage", "timelinepage"]


def seed_all_entries_world(self):
    """داده‌های تکمیلیِ «دنیای کاملِ ساختگی» (A/B، خطای جاوااسکریپت، سرعت، هشدار، یادآوری، آمار روزانه، اجرای تحلیل) را روی یک MarketingAdminBase می‌سازد.

    جدا از کلاس است تا هم `AllEntriesTests` و هم `test_seeded_counts.SeededCountsTests` همین دنیا را بسازند (روی سایتِ زنده این رابطه‌ها خالی‌اند، پس فقط
    با دادهٔ ساختگی می‌شود زنجیره‌هایشان را کلیک کرد). ورودی: نمونهٔ آزمون (self، پس از super().setUp()). اثر: ردیف‌های ساختگی در دیتابیسِ آزمون و ویژگی‌های
    self.err، self.exp، self.cart_rule، self.run."""
    from nm_insight.models import (AlertLog, AlertRule, AnalysisRun, CartReminderRule, ClientError, DailyStat, DeviceInfo, Event, Experiment, ExperimentVariant,
                                   PerfSample, ReminderLog, Session, Source, Visitor)
    now = timezone.now()
    t = now - timedelta(hours=2)
    src = Source.objects.create(key='s' * 40, channel='instagram', utm_source='instagram', utm_campaign=self.camp.slug)
    dev = DeviceInfo.objects.create(key='d' * 40, device_type='mobile', is_mobile=True, browser_family='Chrome', os_family='Android')
    Session.objects.filter(pk=self.s_web.pk).update(source=src, device=dev)
    Visitor.objects.filter(pk=self.web.pk).update(first_source=src, device=dev)
    self.err = ClientError.objects.create(fingerprint='f' * 40, message='TypeError: x is undefined', path='/features/', page=self.page, count=2, last_seen=now)
    self.err.sessions.add(self.s_web)
    PerfSample.objects.create(ts=t, session=self.s_web, path='/features/', page=self.page, ttfb=100, fcp=800, lcp=1900, cls=0.01, load_ms=2300, device_type='pc')
    self.exp = Experiment.objects.create(name='آزمایش دکمهٔ شروع', key='cta', status='running', started_at=t - timedelta(days=1), page_path='/features/', goal_event_type='signup')
    ExperimentVariant.objects.create(experiment=self.exp, key='A', is_control=True)
    ExperimentVariant.objects.create(experiment=self.exp, key='B')
    for vis, ses, var in ((self.web, self.s_web, 'B'), (self.anon, self.s_anon, 'A')):
        Event.objects.create(visitor=vis, session=ses, user=ses.user, type='custom', name='ab_exposure', path='/features/', ts=t, props={'experiment': 'cta', 'variant': var})
    rule = AlertRule.objects.first() or AlertRule.objects.create(name='جهش ترافیک', kind='traffic_spike')
    AlertLog.objects.create(rule=rule, kind=rule.kind, message='نمونه', value=30, baseline=10)
    self.cart_rule = CartReminderRule.objects.first() or CartReminderRule.objects.create(name='یادآوری سبد')
    cart = Event.objects.create(visitor=self.web, session=self.s_web, user=self.user, type='add_to_cart', path='/panel/', ts=t)
    ReminderLog.objects.create(rule=self.cart_rule, visitor=self.web, user=self.user, channel='sms', status='dry', reason='dry_run', cart_event=cart)
    DailyStat.objects.create(date=(now - timedelta(days=120)).date(), kind='event_type', key='pageview', count=10, uniques=4)
    run = AnalysisRun.objects.create(kind='predictions', method='rule', n_samples=3, finished_at=now)
    self.run = run
    Visitor.objects.filter(pk=self.web.pk).update(analysis_run=run)


class AllEntriesTests(MarketingAdminBase):
    """دنیای ساختگیِ MarketingAdminBase + داده‌ی A/B، خطا، سرعت، هشدار، یادآوری، آمار روزانه و اجرای تحلیل؛ سپس خزیدن در همهٔ ورودی‌ها."""

    def setUp(self):
        """داده‌های تکمیلی را مستقیم در دیتابیسِ آزمون می‌سازد (seed_all_entries_world)."""
        super().setUp()
        seed_all_entries_world(self)

    def _get(self, url):
        """GET با پیگیریِ تغییرمسیر (فقط «تنظیمات» تغییرمسیر دارد)؛ ۲۰۰ لازم است."""
        r = self.client.get(url, follow=True)
        self.assertEqual(r.status_code, 200, url)
        return r.content.decode()

    def _hrefs(self, html):
        """لینک‌های ادمین یک صفحه بدونِ خروج/حذف/خروجی."""
        out = []
        for h in re.findall(r'href="(/admin/[^"#]*)"', html):
            h = htmllib.unescape(h)
            if h not in out and not any(x in h for x in ('/logout/', '/password_change/', '/jsi18n/', 'export=', '_export=', '/delete/')):
                out.append(h)
        return out

    def test_all_33_entries_open_and_their_links_resolve(self):
        """فهرستِ هر ۲۰ مدل و گزارشِ هر ۱۳ صفحه باز می‌شود؛ صفحهٔ جزئیاتِ ردیفِ اول هم؛ و هر لینکِ ادمینِ آن‌ها (تا ۳۰ لینک برای هر صفحه) ۲۰۰ می‌دهد."""
        checked = set()
        for name in REPORTS + MODELS:
            urls = [reverse('admin:nm_insight_%s_changelist' % name)]
            if name in MODELS:
                model = apps.get_model('nm_insight', name)
                obj = model.objects.order_by('pk').first()
                self.assertIsNotNone(obj, 'برای «%s» داده‌ای ساخته نشده' % name)
                urls.append(reverse('admin:nm_insight_%s_change' % name, args=[obj.pk]))
            for u in urls:
                html = self._get(u)
                n = 0
                for h in self._hrefs(html):
                    if h in checked or n >= 30:
                        continue
                    checked.add(h)
                    n += 1
                    r = self.client.get(h, follow=True)
                    self.assertEqual(r.status_code, 200, '%s ← %s' % (u, h))
        self.assertGreater(len(checked), 150)

    def test_user_marketing_panel_has_the_whole_trail(self):
        """صفحهٔ کاربرِ چغر: A/B (نسخهٔ B)، خطای دیده‌شده، یادآوریِ سبد، کوهورت، خط زمانی، نقشهٔ حرارتی و بازدیدها همه لینک دارند."""
        html = self._get(reverse('admin:app_customuser_change', args=[self.user.pk]))
        for needle in ('آزمایش دکمهٔ شروع', 'خطای جاوااسکریپتِ دیده‌شده', 'یادآوری‌های سبد', 'همکوهورتی‌های این کاربر', 'جدولِ بازگشت (کوهورت)',
                       '/admin/nm_insight/clienterror/?user=%d' % self.user.pk, '/admin/nm_insight/reminderlog/?user__id__exact=%d' % self.user.pk,
                       '/admin/nm_insight/timelinepage/?user=%d' % self.user.pk, '/admin/nm_insight/heatmappage/?user=%d' % self.user.pk):
            self.assertIn(needle, html, needle)
        for url in re.findall(r'href="(/admin/nm_insight/[^"#]*)"', html):
            self.assertEqual(self.client.get(htmllib.unescape(url), follow=True).status_code, 200, url)

    def test_visitor_to_user_and_back(self):
        """بازدیدکننده ⇄ کاربرِ چغر: از بازدیدکننده به صفحهٔ کاربر و از کاربر به فهرستِ بازدیدکننده‌هایش می‌رویم."""
        v = self._get(reverse('admin:nm_insight_visitor_change', args=[self.web.pk]))
        self.assertIn(reverse('admin:app_customuser_change', args=[self.user.pk]), v)
        u = self._get(reverse('admin:app_customuser_change', args=[self.user.pk]))
        self.assertIn('/admin/nm_insight/visitor/?user__id__exact=%d' % self.user.pk, u)
        lst = self._get('/admin/nm_insight/visitor/?user__id__exact=%d' % self.user.pk)
        self.assertIn('/admin/nm_insight/visitor/%d/change/' % self.web.pk, lst)

    def test_campaign_to_signups_and_payments(self):
        """کمپین ⇄ ثبت‌نام و پرداختِ واقعیِ چغر: صفحهٔ کمپین ردیف‌های «ثبت‌نام» و «پرداخت» با لینک به کاربران/خریدها دارد."""
        html = self._get(reverse('admin:nm_insight_campaignlink_change', args=[self.camp.pk]))
        for needle in ('ثبت‌نامِ جدید پس از اولین کلیکِ کمپین', 'پرداختِ موفق', '/admin/app/tokenpurchase/', '/admin/app/customuser/'):
            self.assertIn(needle, html, needle)

    def test_payment_list_shows_the_campaign_of_the_buyer(self):
        """از پرداخت به کمپین: فهرستِ خریدهای توکن ستونِ «از کدام کمپین آمد» با لینک به صفحهٔ کمپین دارد."""
        html = self._get(reverse('admin:app_tokenpurchase_changelist'))
        self.assertIn('/admin/nm_insight/campaignlink/%d/change/' % self.camp.pk, html)

    def test_ab_filters_and_errors_work_in_chagher(self):
        """فیلترهای A/B و خطا روی دادهٔ چغر: نسخهٔ B فقط بازدیدکنندهٔ واردشده را می‌دهد و خطا به نشست و صفحه‌اش لینک دارد."""
        h = self._get('/admin/nm_insight/visitor/?ab=cta%3AB')
        self.assertIn('/admin/nm_insight/visitor/%d/change/' % self.web.pk, h)
        self.assertNotIn('/admin/nm_insight/visitor/%d/change/' % self.anon.pk, h)
        e = self._get(reverse('admin:nm_insight_clienterror_change', args=[self.err.pk]))
        self.assertIn('/admin/nm_insight/session/%d/change/' % self.s_web.pk, e)
        self.assertIn('/admin/nm_insight/page/%d/change/' % self.page.pk, e)


class LoginMergeExistingUserTests(InsightCase):
    """ورودِ واقعیِ کاربرِ قدیمی (نه ثبت‌نام): سابقهٔ بازدیدِ ناشناسِ همان مرورگر پس از ورود به او وصل می‌شود و در ادمین از هر دو سو دیده می‌شود."""

    def test_login_merges_the_anonymous_history_into_the_existing_user(self):
        """مشتری ناشناس چند صفحه می‌بیند، با حسابِ قبلی‌اش وارد می‌شود ⇒ بازدیدکننده، نشست و رویدادهای پیش از ورود به او وصل می‌شوند؛ صفحهٔ او در ادمین بازدیدکننده را نشان می‌دهد."""
        from nm_insight.models import Event, Session, Visitor
        user = create_user('09120000931', password='StrongPass123')
        self.client.defaults['HTTP_USER_AGENT'] = CHROME_UA
        self.client.get('/features/', HTTP_ACCEPT='text/html')
        self.client.get('/', HTTP_ACCEPT='text/html')
        self.flush()
        self.assertFalse(Event.objects.filter(user__isnull=False).exists())
        r = self.client.post('/api/auth/login/', {'phone_number': '09120000931', 'password': 'StrongPass123'})
        self.assertEqual(r.status_code, 200, getattr(r, 'data', r.content))
        self.flush()
        v = Visitor.objects.get(user=user)
        self.assertGreaterEqual(Event.objects.filter(visitor=v, type='pageview', user=user).count(), 2)
        self.assertTrue(Session.objects.filter(visitor=v, user=user).exists())
        boss = create_user('09120000930', is_staff=True, is_superuser=True)
        self.client.credentials()
        self.client.force_login(boss)
        html = self.client.get(reverse('admin:app_customuser_change', args=[user.pk])).content.decode()
        self.assertIn('/admin/nm_insight/visitor/?user__id__exact=%d' % user.pk, html)
        self.assertIn('/admin/nm_insight/visitor/%d/change/' % v.pk, self.client.get('/admin/nm_insight/visitor/?user__id__exact=%d' % user.pk).content.decode())
