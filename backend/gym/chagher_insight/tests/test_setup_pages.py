"""آزمونِ دستورِ chagher_insight_setup، لینک/QR کمپین، برچسبِ ردیاب در صفحه‌های عمومی، گروهِ ادمین و بازشدنِ همهٔ صفحه‌های گزارش."""
from io import StringIO
from unittest import mock

from django.contrib import admin
from django.core.management import call_command
from django.test import RequestFactory
from django.urls import reverse

from app.models import CustomUser

from .base import CHROME_UA, InsightCase


def run_setup(*args):
    """دستورِ setup را اجرا می‌کند و خروجیِ متنی‌اش را برمی‌گرداند."""
    out = StringIO()
    call_command('chagher_insight_setup', *args, stdout=out)
    return out.getvalue()


class SetupCommandTests(InsightCase):
    """chagher_insight_setup: ساختنِ قیف‌ها و قانون‌ها، تکرارپذیر، بدونِ فعال‌کردنِ ارسال."""

    def test_creates_everything_inactive_and_is_idempotent(self):
        """سه قیف با گام‌های درست، قانون‌های امتیاز، سه هشدارِ غیرفعال، یک یادآوریِ غیرفعال؛ اجرای دوباره چیزی نمی‌افزاید."""
        from nm_insight.models import AlertRule, CampaignLink, CartReminderRule, Funnel, InsightSettings, LeadScoreRule
        out = run_setup()
        self.assertIn('3 قیف', out)
        self.assertEqual(Funnel.objects.count(), 3)
        f1 = Funnel.objects.get(name__startswith='چرخهٔ مشتری')
        self.assertEqual(f1.scope, 'visitor')
        self.assertEqual([(s.event_type, s.event_name) for s in f1.steps.order_by('order')],
                         [('signup', ''), ('custom', 'ساخت برنامه'), ('purchase', '')])
        self.assertEqual(AlertRule.objects.filter(is_active=False).count(), 3)
        self.assertEqual(AlertRule.objects.filter(is_active=True).count(), 0)
        self.assertEqual(CartReminderRule.objects.filter(is_active=False).count(), 1)
        self.assertGreaterEqual(LeadScoreRule.objects.count(), 14)
        self.assertEqual(CampaignLink.objects.count(), 0)
        s = InsightSettings.load()
        self.assertFalse(s.telegram_enabled)
        self.assertFalse(s.reminders_enabled)
        self.assertFalse(s.replay_enabled)
        counts = (Funnel.objects.count(), AlertRule.objects.count(), CartReminderRule.objects.count(), LeadScoreRule.objects.count())
        run_setup()
        self.assertEqual(counts, (Funnel.objects.count(), AlertRule.objects.count(), CartReminderRule.objects.count(),
                                  LeadScoreRule.objects.count()))

    def test_owner_edits_survive_a_second_run(self):
        """اگر مالک قانونی را فعال یا ویرایش کرده، اجرای دوباره آن را برنمی‌گرداند."""
        from nm_insight.models import AlertRule
        run_setup()
        AlertRule.objects.filter(kind='traffic_spike').update(is_active=True, min_count=500)
        run_setup()
        rule = AlertRule.objects.get(kind='traffic_spike')
        self.assertTrue(rule.is_active)
        self.assertEqual(rule.min_count, 500)

    def test_examples_flag_creates_three_links(self):
        """--examples سه لینکِ کمپین (الف، ب، QR) می‌سازد."""
        from nm_insight.models import CampaignLink
        run_setup('--examples')
        self.assertEqual(sorted(CampaignLink.objects.values_list('slug', flat=True)), ['camp-a', 'camp-b', 'camp-qr'])
        run_setup('--examples')
        self.assertEqual(CampaignLink.objects.count(), 3)


class CampaignLinkTests(InsightCase):
    """لینکِ کوتاه، ریدایرکت با UTM، QR و ثبتِ کلیک."""

    def setUp(self):
        """لینک‌های نمونه."""
        super().setUp()
        run_setup('--examples')
        self.client.defaults['HTTP_USER_AGENT'] = CHROME_UA

    def test_go_redirects_with_utm_and_records_click(self):
        """/go/camp-a/ به مقصد با UTM می‌رود، کوکیِ کمپین می‌گذارد و کلیک را صف می‌کند."""
        r = self.client.get('/go/camp-a/')
        self.assertEqual(r.status_code, 302)
        self.assertIn('utm_source=instagram', r['Location'])
        self.assertIn('utm_campaign=camp-a', r['Location'])
        self.assertEqual(r.cookies['nmi_cl'].value, 'camp-a')
        rec = self.queued()[0]
        self.assertEqual((rec['t'], rec['cl']), ('link_click', 'camp-a'))

    def test_qr_link_and_images(self):
        """نسخهٔ QR (?via=qr) utm_medium=qr دارد و تصویرِ SVG/PNG ساخته می‌شود."""
        r = self.client.get('/go/camp-qr/?via=qr')
        self.assertIn('utm_medium=qr', r['Location'])
        svg = self.client.get('/insight/qr/camp-qr.svg')
        self.assertEqual(svg.status_code, 200)
        self.assertIn(b'<svg', svg.content)
        png = self.client.get('/insight/qr/camp-qr.png')
        self.assertEqual(png.status_code, 200)
        self.assertTrue(png.content.startswith(b'\x89PNG'))

    def test_unknown_link_is_404(self):
        """لینکِ ناموجود ۴۰۴ است."""
        self.assertEqual(self.client.get('/go/nope/').status_code, 404)

    def test_tracker_script_is_served_and_the_consent_pages_are_gone(self):
        """اسکریپتِ ردیاب در دسترس است؛ نوارِ رضایت، صفحهٔ حریم خصوصی و «حذفِ اطلاعاتِ من» دیگر نیستند (۴۰۴)."""
        js = self.client.get('/insight/t.js')
        self.assertEqual(js.status_code, 200)
        self.assertIn('javascript', js['Content-Type'])
        text = js.content.decode('utf-8')
        for needle in ('nmi-banner', 'innerHTML', 'consent', '/privacy/'):
            self.assertNotIn(needle, text)
        self.assertEqual(self.client.get('/insight/privacy/').status_code, 404)
        self.assertEqual(self.client.post('/insight/consent', data='{}', content_type='application/json').status_code, 404)
        self.assertEqual(self.client.post('/insight/forget').status_code, 404)


class PublicPagesTrackerTests(InsightCase):
    """برچسبِ ردیاب در صفحه‌های عمومیِ سایت."""

    def setUp(self):
        """مرورگرِ معمولی."""
        super().setUp()
        self.client.defaults['HTTP_USER_AGENT'] = CHROME_UA

    def test_tracker_is_on_public_pages(self):
        """خانه، تماس، درباره، امکانات، بلاگ، تیم و نمونه‌کار اسکریپتِ ردیاب (با گزینهٔ ضبط) دارند."""
        for path in ('/', '/contact/', '/about/', '/features/', '/blog/', '/team/', '/portfolio/'):
            r = self.client.get(path, HTTP_ACCEPT='text/html')
            self.assertEqual(r.status_code, 200, path)
            self.assertContains(r, 'src="/insight/t.js"', msg_prefix=path)
            self.assertContains(r, 'data-replay="1"', msg_prefix=path)
            self.assertNotContains(r, 'data-banner', msg_prefix=path)       # نواری در کار نیست

    def test_b2c_landing_has_tracker_too(self):
        """لندینگِ ورزشکار (app.chagher.ir) هم ردیاب دارد."""
        r = self.client.get('/', HTTP_HOST='app.chagher.ir', HTTP_ACCEPT='text/html')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'src="/insight/t.js"')

    def test_no_tracker_inside_the_flutter_app_webview(self):
        """صفحه‌ای که داخلِ اپِ فلاتر باز شده (app_mode) ردیابِ وب را نمی‌گیرد."""
        session = self.client.session
        session['from_app'] = True
        session.save()
        r = self.client.get('/contact/', HTTP_ACCEPT='text/html')
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, '/insight/t.js')

    def test_tag_is_empty_without_the_package(self):
        """اگر nm_insight نصب نباشد تگ رشتهٔ خالی می‌دهد و صفحه نمی‌شکند."""
        from app.templatetags import chagher_insight_tags as tags
        with mock.patch.object(tags.apps, 'is_installed', return_value=False):
            self.assertEqual(tags.chagher_insight_script({}), '')
        self.assertEqual(tags.chagher_insight_script({'app_mode': True}), '')


class AdminSectionTests(InsightCase):
    """بخشِ «کنترل بازدید و بازخورد مارکتینگ» در ادمینِ چغر."""

    def setUp(self):
        """مدیرِ کل."""
        super().setUp()
        self.admin_user = CustomUser.objects.create_superuser(phone_number='09120000099', password='x')
        self.client.force_login(self.admin_user)
        self.client.defaults.pop('HTTP_USER_AGENT', None)

    def app_list(self, app_label=None):
        """فهرستِ منوی ادمین برای مدیر (همان چیزی که صفحهٔ اول می‌بیند)."""
        req = RequestFactory().get('/admin/')
        req.user = self.admin_user
        return admin.site.get_app_list(req, app_label)

    def test_insight_is_its_own_group_after_site_content_with_dashboard_first(self):
        """گروهِ جدا، بعد از «سایت و محتوا»، با داشبورد در ردیفِ اول؛ هیچ مدلِ nm_insight در «سایر» نیست."""
        groups = self.app_list()
        names = [g['name'] for g in groups]
        self.assertIn('📈 کنترل بازدید و بازخورد مارکتینگ', names)
        i = names.index('📈 کنترل بازدید و بازخورد مارکتینگ')
        self.assertEqual(names[i - 1], '🌐 سایت و محتوا')
        insight = groups[i]
        self.assertEqual(insight['models'][0]['object_name'], 'DashboardPage')
        self.assertGreaterEqual(len(insight['models']), 30)
        rest = [g for g in groups if g['name'] == '📦 سایر']
        for g in rest:
            self.assertEqual([m for m in g['models'] if m['object_name'] in ('Visitor', 'Event', 'Funnel')], [])

    def test_other_groups_are_unchanged(self):
        """گروه‌های قدیمی (مالی، کاربران، …) همچنان هستند."""
        names = [g['name'] for g in self.app_list()]
        for expect in ('💳 مالی، توکن و پرداخت', '👥 کاربران و باشگاه‌ها', '🏋 برنامه‌ها', '⚙️ تنظیمات سامانه'):
            self.assertIn(expect, names)

    def test_standard_app_page_is_ordered(self):
        """صفحهٔ خودِ اپ (کلیک روی عنوان) هم با ترتیبِ بسته (داشبورد اول) است."""
        apps_ = self.app_list('nm_insight')
        self.assertEqual(apps_[0]['models'][0]['object_name'], 'DashboardPage')

    def test_admin_index_renders(self):
        """صفحهٔ اولِ ادمین بالا می‌آید و عنوانِ بخش را دارد."""
        r = self.client.get('/admin/')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'کنترل بازدید و بازخورد مارکتینگ')

    def test_every_report_and_list_page_opens(self):
        """همهٔ صفحه‌های گزارش و فهرست‌های بخش (داشبورد، آنلاین، نقشه، قیف، A/B، حرارتی، ربات…) با دادهٔ خالی ۲۰۰ می‌دهند."""
        bad = []
        n = 0
        for model in admin.site._registry:
            if model._meta.app_label != 'nm_insight':
                continue
            url = reverse('admin:nm_insight_%s_changelist' % model._meta.model_name)
            n += 1
            r = self.client.get(url)
            if model._meta.model_name == 'insightsettings':          # تک‌ردیفی: فهرست مستقیم به فرمِ ویرایش می‌رود
                self.assertEqual(r.status_code, 302)
                r = self.client.get(r['Location'])
            if r.status_code != 200:
                bad.append((url, r.status_code))
        self.assertGreaterEqual(n, 30)
        self.assertEqual(bad, [])

    def test_web_only_reports_say_so_for_the_app(self):
        """نقشهٔ حرارتی، بازپخش و سرعت در ادمین صریح می‌گویند فقط برای صفحه‌های وب‌اند (نه اپِ فلاتر)؛ بقیهٔ گزارش‌ها یادداشت ندارند."""
        for name in ('heatmappage', 'replaypage', 'performancepage'):
            r = self.client.get(reverse('admin:nm_insight_%s_changelist' % name))
            self.assertContains(r, 'توجه (اپِ فلاتر)', msg_prefix=name)
            self.assertContains(r, 'صفحه‌های وبِ سایت', msg_prefix=name)
        self.assertNotContains(self.client.get(reverse('admin:nm_insight_dashboardpage_changelist')), 'توجه (اپِ فلاتر)')

    def test_app_order_lets_our_templates_win(self):
        """chagher_insight پیش از nm_insight است تا قالب‌های همنامِ آن جایگزینِ قالب‌های بسته شوند."""
        from django.conf import settings
        apps_ = list(settings.INSTALLED_APPS)
        self.assertLess(apps_.index('chagher_insight'), apps_.index('nm_insight'))

    def test_export_actions_exist(self):
        """خروجیِ CSV و Excel برای فهرستِ بازدیدکننده‌ها در دسترس است."""
        url = reverse('admin:nm_insight_visitor_changelist')
        r = self.client.get(url + '?_export=csv')
        self.assertEqual(r.status_code, 200)
        self.assertIn('csv', r['Content-Type'])
        r = self.client.get(url + '?_export=xlsx')
        self.assertEqual(r.status_code, 200)
        self.assertIn('spreadsheetml', r['Content-Type'])
        self.assertContains(self.client.get(url), 'خروجی CSV')

    def test_dashboard_with_data(self):
        """بعد از چند بازدید و فلاش، داشبورد و نقشهٔ آنلاین بدونِ خطا بالا می‌آیند."""
        self.client.defaults['HTTP_USER_AGENT'] = CHROME_UA
        self.client.logout()
        for p in ('/', '/contact/', '/blog/'):
            self.client.get(p, HTTP_ACCEPT='text/html')
        self.flush()
        self.client.force_login(self.admin_user)
        for name in ('dashboardpage', 'onlinepage', 'mappage', 'funnelreportpage', 'cohortpage', 'attributionpage', 'segmentpage', 'botpage'):
            r = self.client.get(reverse('admin:nm_insight_%s_changelist' % name))
            self.assertEqual(r.status_code, 200, name)
