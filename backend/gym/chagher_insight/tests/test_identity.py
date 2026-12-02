"""آزمونِ identity.py: شناسهٔ دستگاه از توکن، احترام به شناسهٔ خودِ درخواست، و تشخیصِ درخواستِ محلی."""
from django.test import RequestFactory, SimpleTestCase, override_settings

from chagher_insight import identity

TOKEN_A = 'a' * 40
TOKEN_B = 'b' * 40


class TokenKeyTests(SimpleTestCase):
    """خواندنِ کلیدِ توکن از هدرِ Authorization."""

    def req(self, auth=None):
        """درخواستِ ساختگی با هدرِ Authorization اختیاری."""
        extra = {'HTTP_AUTHORIZATION': auth} if auth is not None else {}
        return RequestFactory().get('/api/x/', **extra)

    def test_valid_token_header(self):
        """«Token <کلید>» پذیرفته می‌شود (حروفِ بزرگ/کوچکِ واژه فرق ندارد)."""
        self.assertEqual(identity.token_key(self.req('Token ' + TOKEN_A)), TOKEN_A)
        self.assertEqual(identity.token_key(self.req('token ' + TOKEN_A)), TOKEN_A)

    def test_other_schemes_and_junk_are_ignored(self):
        """Bearer، کلیدِ کوتاه، نویسهٔ نامجاز و هدرِ خالی نادیده گرفته می‌شود."""
        for bad in (None, '', 'Bearer ' + TOKEN_A, 'Token short', 'Token ' + '!' * 40, 'Token', 'Token a b'):
            self.assertEqual(identity.token_key(self.req(bad)), '', bad)


class DeviceIdTests(SimpleTestCase):
    """شناسهٔ مشتق از توکن: پایدار، یکتا و سازگار با قاعدهٔ شناسهٔ nm_insight."""

    def test_stable_unique_and_valid(self):
        """یک توکن همیشه یک شناسه می‌دهد؛ دو توکن دو شناسه؛ شناسه معتبر و بدونِ نشانی از توکن است."""
        from nm_insight import util
        a1, a2, b = (identity.device_id_for_token(t) for t in (TOKEN_A, TOKEN_A, TOKEN_B))
        self.assertEqual(a1, a2)
        self.assertNotEqual(a1, b)
        self.assertTrue(util.valid_id(a1))
        self.assertTrue(a1.startswith('tk'))
        self.assertNotIn(TOKEN_A[:10], a1)

    def test_changes_with_secret_key(self):
        """با عوض‌شدنِ SECRET_KEY شناسه عوض می‌شود (کسی بدونِ کلید نمی‌تواند شناسه را از توکن بسازد)."""
        before = identity.device_id_for_token(TOKEN_A)
        with override_settings(SECRET_KEY='another-secret-key-for-test-1234567890'):
            self.assertNotEqual(identity.device_id_for_token(TOKEN_A), before)


class AdoptTests(SimpleTestCase):
    """گذاشتنِ شناسه روی درخواست."""

    def req(self, **extra):
        """درخواستِ API ِ ساختگی."""
        return RequestFactory().get('/api/programs/history/', **extra)

    def test_prepare_sets_header_for_token_requests_on_api(self):
        """درخواستِ API با توکن و بدونِ شناسه، X-Device-Id مشتق می‌گیرد."""
        r = self.req(HTTP_AUTHORIZATION='Token ' + TOKEN_A)
        self.assertTrue(identity.prepare(r))
        self.assertEqual(r.META['HTTP_X_DEVICE_ID'], identity.device_id_for_token(TOKEN_A))

    def test_prepare_skips_non_api_and_tokenless(self):
        """مسیرِ غیر API یا درخواستِ بی‌توکن دست نمی‌خورد."""
        r = RequestFactory().get('/panel/me/', HTTP_AUTHORIZATION='Token ' + TOKEN_A)
        self.assertFalse(identity.prepare(r))
        self.assertNotIn('HTTP_X_DEVICE_ID', r.META)
        r = self.req()
        self.assertFalse(identity.prepare(r))

    def test_own_device_id_wins(self):
        """اگر اپ خودش X-Device-Id فرستاده، همان می‌ماند."""
        r = self.req(HTTP_AUTHORIZATION='Token ' + TOKEN_A, HTTP_X_DEVICE_ID='phone-1234567890')
        self.assertFalse(identity.prepare(r))
        self.assertEqual(r.META['HTTP_X_DEVICE_ID'], 'phone-1234567890')

    def test_visitor_cookie_wins(self):
        """بازدیدکنندهٔ مرورگر (کوکیِ nmi_v) شناسهٔ خودش را نگه می‌دارد."""
        r = self.req(HTTP_AUTHORIZATION='Token ' + TOKEN_A)
        r.COOKIES['nmi_v'] = 'c' * 32
        self.assertFalse(identity.prepare(r))

    def test_cached_identity_is_not_changed(self):
        """اگر nm_insight هویت را حساب کرده، دیگر عوضش نمی‌کنیم (وگرنه رکوردهای یک درخواست چند شناسه می‌گرفتند)."""
        r = self.req(HTTP_AUTHORIZATION='Token ' + TOKEN_A)
        r._nmi_ident = {'vid': 'x' * 32}
        self.assertFalse(identity.adopt_token(r, TOKEN_A))

    def test_switch_off(self):
        """با DERIVE_DEVICE_ID=False هیچ شناسه‌ای ساخته نمی‌شود."""
        with override_settings(CHAGHER_INSIGHT={'DERIVE_DEVICE_ID': False}):
            r = self.req(HTTP_AUTHORIZATION='Token ' + TOKEN_A)
            self.assertFalse(identity.prepare(r))


class LocalProbeTests(SimpleTestCase):
    """تشخیصِ درخواستِ محلی (نگهبان، curl، آزمون)."""

    def test_probe_vs_real(self):
        """بدونِ هدرِ nginx از loopback = محلی؛ با X-Real-IP یا X-Forwarded-For = واقعی؛ از آی‌پیِ بیرونی = واقعی."""
        f = RequestFactory()
        self.assertTrue(identity.is_local_probe(f.get('/')))
        self.assertTrue(identity.is_local_probe(f.get('/', REMOTE_ADDR='::1')))
        self.assertFalse(identity.is_local_probe(f.get('/', HTTP_X_REAL_IP='203.0.113.7')))
        self.assertFalse(identity.is_local_probe(f.get('/', HTTP_X_FORWARDED_FOR='203.0.113.7')))
        self.assertFalse(identity.is_local_probe(f.get('/', REMOTE_ADDR='198.51.100.9')))
        # curl ِ خودِ سرور از راهِ nginx/https: هدرها loopback‌اند ⇒ هنوز محلی؛ بازدیدکنندهٔ واقعی (یا هدرِ جعلیِ loopback پشتِ آی‌پیِ واقعی) نه
        self.assertTrue(identity.is_local_probe(f.get('/', HTTP_X_REAL_IP='127.0.0.1', HTTP_X_FORWARDED_FOR='127.0.0.1')))
        self.assertFalse(identity.is_local_probe(f.get('/', HTTP_X_REAL_IP='203.0.113.7', HTTP_X_FORWARDED_FOR='127.0.0.1, 203.0.113.7')))
        self.assertFalse(identity.is_local_probe(f.get('/', HTTP_X_REAL_IP='203.0.113.7', HTTP_X_FORWARDED_FOR='127.0.0.1')))

    def test_switch_off(self):
        """با SKIP_LOCAL_PROBES=False هیچ درخواستی محلی حساب نمی‌شود."""
        with override_settings(CHAGHER_INSIGHT={'SKIP_LOCAL_PROBES': False}):
            self.assertFalse(identity.is_local_probe(RequestFactory().get('/')))
