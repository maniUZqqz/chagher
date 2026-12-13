# -*- coding: utf-8 -*-
"""آزمون‌های تنظیماتِ امنیتی (chgsec ۱۴۰۵/۰۹/۲۱): کلیدِ جنگو، پرچمِ تولید، کوکیِ Secure، HSTS، CORS و CSRF؛ تنظیمات در پروسهٔ جدا و با envِ کنترل‌شده خوانده می‌شوند."""
import json
import os
import subprocess
import sys
import textwrap

from django.conf import settings
from django.test import SimpleTestCase, TestCase

# پوشهٔ backend/gym (جایی که manage.py و بستهٔ gym هست)
BASE = str(settings.BASE_DIR)
GOOD_KEY = 'unit-test-secret-key-' + 'x' * 40

_PROBE = textwrap.dedent('''
    import json, os, sys
    sys.path.insert(0, os.getcwd())
    import importlib
    m = importlib.import_module(os.environ['PROBE_MODULE'])
    names = ['CHAGHER_PRODUCTION', 'SMS_RETURN_CODE_IN_RESPONSE', 'SMS_EMERGENCY_CODE', 'SESSION_COOKIE_SECURE', 'CSRF_COOKIE_SECURE',
             'SECURE_HSTS_SECONDS', 'SECURE_HSTS_INCLUDE_SUBDOMAINS', 'SECURE_HSTS_PRELOAD', 'CORS_ALLOW_ALL_ORIGINS',
             'CORS_ALLOW_NULL_ORIGIN', 'CORS_ALLOW_CREDENTIALS', 'CORS_ALLOWED_ORIGINS', 'CORS_ALLOWED_ORIGIN_REGEXES',
             'CSRF_TRUSTED_ORIGINS', 'MIDDLEWARE', 'SECRET_KEY', 'SECURE_SSL_REDIRECT']
    out = {n: getattr(m, n, '<missing>') for n in names}
    out['SECRET_KEY'] = 'dev' if out['SECRET_KEY'] == m.DEV_SECRET_KEY else 'custom'
    print('PROBE=' + json.dumps(out))
''')


def _load(module, **env):
    """ماژولِ تنظیمات را در پروسهٔ جدا با envِ کنترل‌شده می‌خواند؛ (کدِ خروج، دیکشنریِ مقدارها، stderr) را برمی‌دهد. envِ ارسالی None باشد حذف می‌شود."""
    base_env = {'PATH': os.environ.get('PATH', ''), 'PYTHONDONTWRITEBYTECODE': '1', 'PROBE_MODULE': module,
                'DJANGO_SECRET_KEY': GOOD_KEY, 'SYSTEMROOT': os.environ.get('SYSTEMROOT', '')}
    base_env.update(env)
    base_env = {k: v for k, v in base_env.items() if v is not None}
    proc = subprocess.run([sys.executable, '-X', 'utf8', '-c', _PROBE], cwd=BASE, env=base_env,
                          capture_output=True, text=True, encoding='utf-8', timeout=120)
    data = None
    for line in proc.stdout.splitlines():
        if line.startswith('PROBE='):
            data = json.loads(line[len('PROBE='):])
    return proc.returncode, data, proc.stderr


class ServerSettingsTests(SimpleTestCase):
    """gym.settings_server: پیش‌فرض‌های امن و قطع‌کننده‌ها."""

    def test_secure_defaults(self):
        """پیش‌فرض‌ها: پرچمِ تولید، کد در پاسخ خاموش، بدونِ کدِ اضطراری، کوکیِ Secure، HSTS کوچکِ بی‌preload، ریدایرکتِ https اول در زنجیره."""
        rc, d, err = _load('gym.settings_server')
        self.assertEqual(rc, 0, err[-600:])
        self.assertIs(d['CHAGHER_PRODUCTION'], True)
        self.assertIs(d['SMS_RETURN_CODE_IN_RESPONSE'], False)
        self.assertEqual(d['SMS_EMERGENCY_CODE'], '')
        self.assertIs(d['SESSION_COOKIE_SECURE'], True)
        self.assertIs(d['CSRF_COOKIE_SECURE'], True)
        self.assertEqual(d['SECURE_HSTS_SECONDS'], 86400)
        self.assertIs(d['SECURE_HSTS_INCLUDE_SUBDOMAINS'], False)
        self.assertIs(d['SECURE_HSTS_PRELOAD'], False)
        self.assertIs(d['SECURE_SSL_REDIRECT'], False)       # پروبِ نگهبان روی http://127.0.0.1:8001 است
        self.assertEqual(d['MIDDLEWARE'][0], 'app.middleware_secure.ForceHttpsMiddleware')
        self.assertEqual(d['SECRET_KEY'], 'custom')

    def test_env_cannot_turn_the_code_in_response_back_on(self):
        """حتی با SMS_RETURN_CODE_IN_RESPONSE=1 در env (مثلِ یونیتِ قدیمی) روی سرور خاموش می‌ماند."""
        rc, d, err = _load('gym.settings_server', SMS_RETURN_CODE_IN_RESPONSE='1')
        self.assertEqual(rc, 0, err[-600:])
        self.assertIs(d['SMS_RETURN_CODE_IN_RESPONSE'], False)
        self.assertIn('SMS_RETURN_CODE_IN_RESPONSE', err)    # هشدارِ راه‌اندازی برای کسی که یونیت را می‌خواند

    def test_missing_secret_key_fails_fast(self):
        """بدونِ DJANGO_SECRET_KEY سرور بالا نمی‌آید (ImproperlyConfigured)."""
        rc, d, err = _load('gym.settings_server', DJANGO_SECRET_KEY=None)
        self.assertNotEqual(rc, 0)
        self.assertIn('ImproperlyConfigured', err)

    def test_insecure_default_secret_key_fails_fast(self):
        """پیش‌فرضِ ناامنِ قدیمی (`django-insecure-…`) هم سرور را متوقف می‌کند؛ کلیدِ واقعی نه."""
        rc, d, err = _load('gym.settings_server', DJANGO_SECRET_KEY='django-insecure-f8sgu=byn40z)4s%t$_dw4sej@v8@h)ht5&dgh3d61^o5pbaa)')
        self.assertNotEqual(rc, 0)
        self.assertIn('ImproperlyConfigured', err)

    def test_cookie_and_hsts_have_env_switches_for_instant_rollback(self):
        """برگشتِ فوری بدونِ تغییرِ کد: CHAGHER_SECURE_COOKIES=0، CHAGHER_HSTS_SECONDS، CHAGHER_FORCE_HTTPS=0."""
        rc, d, err = _load('gym.settings_server', CHAGHER_SECURE_COOKIES='0', CHAGHER_HSTS_SECONDS='0', CHAGHER_FORCE_HTTPS='0')
        self.assertEqual(rc, 0, err[-600:])
        self.assertIs(d['SESSION_COOKIE_SECURE'], False)
        self.assertIs(d['CSRF_COOKIE_SECURE'], False)
        self.assertEqual(d['SECURE_HSTS_SECONDS'], 0)
        self.assertNotIn('app.middleware_secure.ForceHttpsMiddleware', d['MIDDLEWARE'])
        rc, d, err = _load('gym.settings_server', CHAGHER_HSTS_SECONDS='not-a-number')
        self.assertEqual(rc, 0, err[-600:])
        self.assertEqual(d['SECURE_HSTS_SECONDS'], 86400)

    def test_cors_is_an_explicit_allowlist(self):
        """CORS: فهرستِ صریحِ مبدأهای چغر؛ نه «همه»، نه `null`، نه کوکیِ cross-origin؛ فقط https؛ localhost فقط با رِجِکسِ پورت‌دار."""
        rc, d, err = _load('gym.settings_server')
        self.assertEqual(rc, 0, err[-600:])
        self.assertIs(d['CORS_ALLOW_ALL_ORIGINS'], False)
        self.assertIs(d['CORS_ALLOW_NULL_ORIGIN'], False)
        self.assertIs(d['CORS_ALLOW_CREDENTIALS'], False)
        self.assertEqual(sorted(d['CORS_ALLOWED_ORIGINS']), sorted(
            ['https://chagher.ir', 'https://www.chagher.ir', 'https://app.chagher.ir', 'https://my.chagher.ir', 'https://panel.chagher.ir']))
        self.assertTrue(all(o.startswith('https://') for o in d['CORS_ALLOWED_ORIGINS']))
        self.assertEqual(len(d['CORS_ALLOWED_ORIGIN_REGEXES']), 1)
        # آی‌پیِ سرورِ قبلی و آدرس‌های http دیگر در فهرستِ CSRF نیستند
        self.assertFalse([o for o in d['CSRF_TRUSTED_ORIGINS'] if not o.startswith('https://')])

    def test_cors_extra_origins_and_localhost_switch(self):
        """CHAGHER_CORS_EXTRA_ORIGINS فقط https می‌پذیرد؛ CHAGHER_CORS_ALLOW_LOCALHOST=0 localhost را می‌بندد؛ متغیرِ قدیمیِ DJANGO_CORS_ALLOWED_ORIGINS هنوز اثری ندارد."""
        rc, d, err = _load('gym.settings_server', CHAGHER_CORS_EXTRA_ORIGINS='https://partner.example,http://plain.example',
                           CHAGHER_CORS_ALLOW_LOCALHOST='0', DJANGO_CORS_ALLOWED_ORIGINS='http://185.239.3.189:8000')
        self.assertEqual(rc, 0, err[-600:])
        self.assertIn('https://partner.example', d['CORS_ALLOWED_ORIGINS'])
        self.assertNotIn('http://plain.example', d['CORS_ALLOWED_ORIGINS'])
        self.assertNotIn('http://185.239.3.189:8000', d['CORS_ALLOWED_ORIGINS'])
        self.assertEqual(d['CORS_ALLOWED_ORIGIN_REGEXES'], [])


class DevSettingsTests(SimpleTestCase):
    """gym.settings (رایانهٔ توسعه): بدونِ env هم بالا می‌آید ولی با کلیدِ «فقط توسعه» و بدونِ هیچ پرچمِ تولید."""

    def test_dev_boot_without_env_uses_the_dev_key(self):
        """بدونِ DJANGO_SECRET_KEY: کلیدِ فقط‌توسعه، کد در پاسخ هنوز خاموش (DEBUG=False)، بدونِ کدِ اضطراری."""
        rc, d, err = _load('gym.settings', DJANGO_SECRET_KEY=None)
        self.assertEqual(rc, 0, err[-600:])
        self.assertEqual(d['SECRET_KEY'], 'dev')
        self.assertIs(d['CHAGHER_PRODUCTION'], False)
        self.assertIs(d['SMS_RETURN_CODE_IN_RESPONSE'], False)
        self.assertEqual(d['SMS_EMERGENCY_CODE'], '')

    def test_dev_can_opt_in_to_code_in_response(self):
        """فقط در توسعه می‌شود با env پرچم را روشن کرد."""
        rc, d, err = _load('gym.settings', SMS_RETURN_CODE_IN_RESPONSE='1')
        self.assertEqual(rc, 0, err[-600:])
        self.assertIs(d['SMS_RETURN_CODE_IN_RESPONSE'], True)


class CorsBehaviourTests(TestCase):
    """رفتارِ واقعیِ هدرها: فقط مبدأهای چغر هدرِ CORS می‌گیرند."""

    def _preflight(self, origin):
        """درخواستِ preflight به یک endpoint ِ API با Origin ِ داده‌شده؛ هدرِ Access-Control-Allow-Origin را برمی‌گرداند (یا None)."""
        response = self.client.options('/api/auth/login/', HTTP_ORIGIN=origin,
                                       HTTP_ACCESS_CONTROL_REQUEST_METHOD='POST',
                                       HTTP_ACCESS_CONTROL_REQUEST_HEADERS='authorization,content-type')
        return response.headers.get('Access-Control-Allow-Origin'), response

    def test_chagher_origins_are_allowed(self):
        """مبدأهای خودِ چغر مجازند و اعتبارنامهٔ cross-origin نمی‌گیرند."""
        for origin in ('https://chagher.ir', 'https://www.chagher.ir', 'https://app.chagher.ir',
                       'https://my.chagher.ir', 'https://panel.chagher.ir'):
            allow, response = self._preflight(origin)
            self.assertEqual(allow, origin)
            self.assertIsNone(response.headers.get('Access-Control-Allow-Credentials'))

    def test_foreign_and_null_origins_are_not(self):
        """مبدأِ بیگانه، زیردامنهٔ شبیه‌سازی‌شده، http و `null` هدرِ CORS نمی‌گیرند."""
        for origin in ('https://evil.example', 'https://chagher.ir.evil.example', 'http://chagher.ir',
                       'https://sub.chagher.ir', 'null', 'http://localhost.evil.example', 'http://localhost'):
            allow, _ = self._preflight(origin)
            self.assertIsNone(allow, origin)
        response = self.client.get('/api/auth/login/', HTTP_ORIGIN='https://evil.example')
        self.assertIsNone(response.headers.get('Access-Control-Allow-Origin'))

    def test_local_flutter_web_dev_still_works(self):
        """`flutter run -d chrome` (localhost با پورتِ تصادفی) که در لاگ‌ها دیده شد کار می‌کند."""
        for origin in ('http://localhost:52828', 'http://127.0.0.1:5173'):
            self.assertEqual(self._preflight(origin)[0], origin)
