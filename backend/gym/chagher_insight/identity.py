"""هویتِ بازدیدکننده برای اپِ فلاتر (شناسهٔ دستگاه از روی توکن) و تشخیصِ درخواست‌های محلیِ بی‌ارزش؛ بدونِ هیچ دسترسی به دیتابیس.

چرا لازم است: اپِ فلاتر هنوز هدرِ X-Device-Id نمی‌فرستد و کوکی هم ندارد؛ بدونِ این فایل nm_insight برای هر
درخواستِ اپ از روی «آی‌پی + User-Agent» یک بازدیدکننده می‌سازد و کاربری که از وای‌فای به اینترنتِ موبایل می‌رود
چند نفر شمرده می‌شود (و چند کاربرِ هم‌آی‌پی یکی). این‌جا از روی توکنِ DRF (هدرِ Authorization) یک شناسهٔ پایدار
می‌سازیم؛ هش با HMAC و کلیدِ SECRET_KEY است، پس از روی شناسه نمی‌شود توکن را بازساخت.
وقتی توسعه‌دهندهٔ اپ هدرِ X-Device-Id را اضافه کند، همان مقدم است و این‌جا کنار می‌رود.
"""
import hashlib
import hmac
import re

from django.conf import settings

from . import conf

_TOKEN_RE = re.compile(r'^[A-Za-z0-9]{20,64}$')          # کلیدِ توکنِ DRF = ۴۰ حرفِ هگز
_LOOPBACK = ('127.0.0.1', '::1')
_SALT = b'chagher-insight-device|'


def _nmi():
    """ماژول‌های conf و util ِ nm_insight (دیر import می‌شوند تا بدونِ بسته هم فایل بالا بیاید)."""
    from nm_insight import conf as nmi_conf, util as nmi_util
    return nmi_conf, nmi_util


def token_key(request):
    """کلیدِ توکنِ DRF از هدرِ «Authorization: Token …» (یا '' اگر نبود یا شکلش درست نبود)."""
    parts = request.META.get('HTTP_AUTHORIZATION', '').split()
    if len(parts) == 2 and parts[0].lower() == 'token' and _TOKEN_RE.match(parts[1]):
        return parts[1]
    return ''


def device_id_for_token(key):
    """شناسهٔ پایدارِ ۳۲نویسه‌ای برای یک توکن: 'tk' + بخشی از HMAC-SHA256 (فقط حرف و عددِ مجاز برای nm_insight)."""
    mac = hmac.new(settings.SECRET_KEY.encode('utf-8'), _SALT + key.encode('ascii', 'ignore'), hashlib.sha256)
    return 'tk' + mac.hexdigest()[:30]


def has_own_identity(request):
    """آیا درخواست خودش شناسه دارد؟ (هدرِ X-Device-Id ِ معتبر یا کوکیِ بازدیدکننده) — اگر دارد دستش نمی‌زنیم."""
    nmi_conf, nmi_util = _nmi()
    if nmi_util.valid_id(request.META.get(nmi_conf.get('HEADER_DEVICE_ID'))):
        return True
    return bool(nmi_util.valid_id(request.COOKIES.get(nmi_conf.get('COOKIE_VISITOR'))))


def is_api_path(path):
    """آیا مسیر زیرِ یکی از پیشوندهای API ِ چغر است؟"""
    return any(path.startswith(p) for p in conf.get('API_PREFIXES'))


def adopt_token(request, key):
    """شناسهٔ مشتق از توکنِ key را به‌عنوان X-Device-Id روی همین درخواست می‌گذارد (اگر درخواست شناسهٔ خودش را ندارد).

    خروجی True یعنی شناسه گذاشته شد. باید پیش از آن صدا زده شود که nm_insight هویت را حساب کند (هویت یک‌بار کش می‌شود).
    """
    if not conf.get('DERIVE_DEVICE_ID') or not key:
        return False
    if getattr(request, '_nmi_ident', None) is not None or has_own_identity(request):
        return False
    nmi_conf, _ = _nmi()
    request.META[nmi_conf.get('HEADER_DEVICE_ID')] = device_id_for_token(key)
    return True


def prepare(request):
    """پیش از اجرای ویو: اگر درخواستِ API توکن دارد ولی شناسه ندارد، شناسهٔ مشتق از توکن را می‌گذارد."""
    if conf.get('DERIVE_DEVICE_ID') and is_api_path(request.path):
        return adopt_token(request, token_key(request))
    return False


def is_local_probe(request):
    """درخواستِ محلی؟ از خودِ سرور آمده (آدرسِ loopback) و از nginx نگذشته (هدرِ X-Real-IP / X-Forwarded-For ندارد).

    نگهبانِ سرور (chagher-watchdog.sh) هر دو دقیقه «/» را با curl می‌زند و آزمون‌های جنگو هم از 127.0.0.1 می‌آیند؛
    این‌ها بازدیدِ واقعی نیستند. هر درخواستِ واقعی از nginx می‌گذرد و X-Real-IP دارد.
    (۱۴۰۵/۰۹/۱۱ اصلاحِ یکپارچه‌ساز) اگر خودِ سرور آدرسِ https ِ سایت را بزند، nginx هدرِ X-Real-IP: 127.0.0.1 می‌گذارد؛ آن هم محلی است.
    """
    if not conf.get('SKIP_LOCAL_PROBES'):
        return False
    meta = request.META
    if meta.get('REMOTE_ADDR', '') not in _LOOPBACK:
        return False
    # بی‌هدرِ nginx ⇒ محلی. با هدر: وقتی همهٔ نشانی‌های X-Real-IP و X-Forwarded-For هم loopback باشند (curl ِ خودِ سرور از راهِ https)
    # هنوز محلی است؛ بازدیدکنندهٔ واقعی همیشه نشانیِ غیرِ loopback دارد (nginx هدرِ X-Real-IP را همیشه خودش می‌نویسد، پس جعل‌شدنی نیست).
    real = (meta.get('HTTP_X_REAL_IP') or '').strip()
    xff = [a.strip() for a in (meta.get('HTTP_X_FORWARDED_FOR') or '').split(',') if a.strip()]
    return (not real or real in _LOOPBACK) and all(a in _LOOPBACK for a in xff)
