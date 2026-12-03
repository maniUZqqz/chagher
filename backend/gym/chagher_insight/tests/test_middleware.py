"""آزمونِ ChagherInsightMiddleware: هویتِ دستگاه، رد کردنِ درخواستِ محلی، مسیرهای بی‌نویز، بدونِ کوئری، و ایمنی در برابر خطا."""
from unittest import mock

from django.db import connection
from django.test import modify_settings, override_settings
from django.test.utils import CaptureQueriesContext

from app.tests.utils import create_user

from .base import InsightCase

MOBILE_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36'


class MiddlewareTests(InsightCase):
    """رفتارِ middleware روی درخواست‌های واقعی‌نما."""

    def token_of(self):
        """کلیدِ توکنِ کاربرِ واردشدهٔ کلاینتِ آزمون."""
        return self.client._credentials['HTTP_AUTHORIZATION'].split()[1]

    def test_middleware_is_installed(self):
        """در تنظیماتِ سرور، middleware ِ چغر جای InsightMiddleware نشسته (نه هر دو)."""
        from django.conf import settings
        self.assertIn('chagher_insight.middleware.ChagherInsightMiddleware', settings.MIDDLEWARE)
        self.assertNotIn('nm_insight.middleware.InsightMiddleware', settings.MIDDLEWARE)

    def test_api_call_with_token_uses_derived_visitor_and_user(self):
        """تماسِ API با توکن: بازدیدکننده از توکن مشتق می‌شود و کاربر (شناسه و برچسب) شناخته می‌شود."""
        from chagher_insight import identity
        user = create_user(phone='09121110001')
        self.auth(user)
        self.client.get('/api/user/profile/')
        rec = self.queued()[0]
        self.assertEqual(rec['t'], 'api_call')
        self.assertEqual(rec['vid'], identity.device_id_for_token(self.token_of()))
        self.assertEqual(rec['uid'], user.pk)
        self.assertEqual(rec['ul'], '09121110001')
        self.assertEqual(rec['pl'], 'app')
        self.assertEqual(rec['st'], 200)

    def test_two_users_same_ip_and_ua_are_two_visitors(self):
        """دو کاربر با یک آی‌پی و یک User-Agent (شبکهٔ مشترکِ موبایل) دو بازدیدکنندهٔ جدا می‌شوند؛ هر کاربر پایدار می‌ماند."""
        u1, u2 = create_user(phone='09121110001'), create_user(phone='09121110002')
        seen = {}
        for u in (u1, u2, u1):
            self.auth(u)
            self.client.get('/api/user/profile/')
            seen.setdefault(u.pk, set()).add(self.queued()[0]['vid'])
        self.assertEqual(len(seen[u1.pk]), 1)
        self.assertEqual(len(seen[u2.pk]), 1)
        self.assertNotEqual(seen[u1.pk], seen[u2.pk])

    def test_own_device_id_header_is_respected(self):
        """اگر اپ X-Device-Id بفرستد همان شناسه ثبت می‌شود، نه مشتقِ توکن."""
        self.auth(create_user(phone='09121110001'))
        self.client.get('/api/user/profile/', HTTP_X_DEVICE_ID='install-0123456789abcdef',
                        HTTP_X_PLATFORM='android', HTTP_X_APP_VERSION='2.1.0')
        rec = self.queued()[0]
        self.assertEqual(rec['vid'], 'install-0123456789abcdef')
        self.assertEqual(rec['pl'], 'android')
        self.assertEqual(rec['av'], '2.1.0')

    def test_local_requests_are_not_recorded(self):
        """درخواستِ محلی (بدونِ X-Real-IP؛ مثلِ نگهبان و curl) هیچ رکوردی نمی‌سازد."""
        self.client.defaults.pop('HTTP_X_REAL_IP')
        self.client.get('/', HTTP_ACCEPT='text/html')
        self.client.get('/api/features/')
        self.assertEqual(self.queued(kind=None), [])

    def test_local_probe_skip_can_be_switched_off(self):
        """CHAGHER_INSIGHT_SKIP_LOCAL=0 (برای آزمونِ دستیِ روی سرور) ثبتِ درخواستِ محلی را برمی‌گرداند."""
        self.client.defaults.pop('HTTP_X_REAL_IP')
        with override_settings(CHAGHER_INSIGHT={'SKIP_LOCAL_PROBES': False}):
            self.client.get('/api/features/')
        self.assertTrue(self.queued())

    def test_noisy_paths_are_excluded(self):
        """گوشیِ فرستندهٔ پیامک، پلِ AI، مستنداتِ API، static و ادمین ثبت نمی‌شوند."""
        for path in ('/api/next-otp', '/api/next-otp/', '/api/mark-sent/', '/api/ai-bridge/claim/', '/api/schema/',
                     '/static/css/x.css', '/media/a.png', '/admin/login/', '/sitemap.xml', '/robots.txt', '/chagherpanel/'):
            self.client.get(path)
        self.assertEqual(self.queued(kind=None), [])

    def test_html_page_is_a_pageview(self):
        """صفحهٔ HTML (خانه) pageview می‌شود و UTM خوانده می‌شود."""
        self.client.get('/?utm_source=instagram&utm_campaign=camp-a', HTTP_ACCEPT='text/html', HTTP_USER_AGENT=MOBILE_UA)
        rec = self.queued()[0]
        self.assertEqual(rec['t'], 'pageview')
        self.assertEqual(rec['q']['utm_source'], 'instagram')

    def test_no_extra_database_queries_on_the_request_path(self):
        """ثبتِ بازدید هیچ کوئری‌ای به دیتابیس اضافه نمی‌کند (قاعدهٔ طلاییِ nm_insight)."""
        self.auth(create_user(phone='09121110001'))
        self.client.get('/api/user/profile/')          # گرم‌کردنِ کش‌ها
        with CaptureQueriesContext(connection) as with_insight:
            self.client.get('/api/user/profile/')
        with modify_settings(MIDDLEWARE={'remove': ['chagher_insight.middleware.ChagherInsightMiddleware']}):
            self.client.get('/api/user/profile/')
            with CaptureQueriesContext(connection) as without:
                self.client.get('/api/user/profile/')
        self.assertEqual(len(with_insight), len(without))

    def test_business_event_failure_never_breaks_the_response(self):
        """اگر ثبتِ رویدادِ کسب‌وکار خطا بدهد، پاسخِ کاربر دست‌نخورده و ثبتِ عادی ادامه دارد."""
        self.auth(create_user(phone='09121110001'))
        with mock.patch('chagher_insight.events.emit', side_effect=RuntimeError('boom')):
            r = self.client.get('/api/user/profile/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.queued()[0]['t'], 'api_call')

    def test_identity_failure_never_breaks_the_response(self):
        """اگر ساختنِ شناسهٔ دستگاه خطا بدهد درخواست عادی جواب می‌دهد."""
        self.auth(create_user(phone='09121110001'))
        with mock.patch('chagher_insight.identity.prepare', side_effect=RuntimeError('boom')):
            r = self.client.get('/api/user/profile/')
        self.assertEqual(r.status_code, 200)

    def test_old_refusal_cookie_and_browser_signals_do_not_stop_recording(self):
        """کوکیِ «رد»ِ قدیمیِ نوارِ حذف‌شده (nmi_c=0) و هدرهای DNT/GPC/X-Insight-Consent جلوی ثبت را نمی‌گیرند."""
        self.auth(create_user(phone='09121110001'))
        self.client.cookies['nmi_c'] = '0'
        self.client.get('/api/user/profile/', HTTP_DNT='1', HTTP_SEC_GPC='1', HTTP_X_INSIGHT_CONSENT='0')
        self.assertEqual(self.queued()[0]['t'], 'api_call')

    def test_no_consent_setting_in_the_project(self):
        """بلوکِ NM_INSIGHT ِ چغر کلیدِ رضایت/حریم خصوصی ندارد و هدرِ رضایت در CORS نیست."""
        from django.conf import settings
        for key in ('CONSENT_MODE', 'COOKIE_CONSENT', 'HEADER_CONSENT', 'PRIVACY_URL'):
            self.assertNotIn(key, getattr(settings, 'NM_INSIGHT', {}))
        self.assertNotIn('x-insight-consent', [h.lower() for h in getattr(settings, 'CORS_ALLOW_HEADERS', [])])

    def test_server_error_is_recorded_as_api_call_with_status(self):
        """پاسخِ ۵xx هم به‌عنوان api_call با کدِ وضعیت ثبت می‌شود (خوراکِ هشدارِ «جهشِ خطا»)."""
        self.auth(create_user(phone='09121110001'))
        self.client.raise_request_exception = False
        with mock.patch('app.views.UserProfileView.get', side_effect=RuntimeError('db down')):
            r = self.client.get('/api/user/profile/')
        self.assertEqual(r.status_code, 500)
        self.assertEqual(self.queued()[0]['st'], 500)
