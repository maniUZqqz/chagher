"""جدولِ «کدام مسیرِ API/وب ⇒ کدام رویدادِ کسب‌وکار» و نامِ فارسیِ رویدادهای سفارشی؛ بعد از هر پاسخِ موفق رویداد را در صفِ nm_insight می‌گذارد.

هیچ ویوِ چغر دست نمی‌خورد: middleware (middleware.py) بعد از پاسخ، از روی نامِ مسیر (url_name)، روشِ HTTP و کدِ پاسخ تصمیم می‌گیرد.
اگر ویو فرمتِ پاسخش را عوض کند، فقط همین‌جا باید به‌روز شود (آزمونِ tests/test_events.py مسیرها را با ویوهای واقعی می‌سنجد).

رویدادهای استاندارد nm_insight: signup، login، add_to_cart (سفارشِ ثبت‌شده و پرداخت‌نشده)، checkout (رسیدِ کارت‌به‌کارت فرستاده شد)،
purchase (خرید پرداخت‌شده؛ از signals.py می‌آید). بقیه «custom» با نامِ فارسیِ ثابتِ پایین‌اند و قیف‌ها و امتیازِ سرنخ با همین نام‌ها کار می‌کنند.
"""
import logging

from django.utils import timezone

from . import adapters, conf, identity

log = logging.getLogger('chagher_insight')

# ── نامِ رویدادهای سفارشی (قیف‌ها و امتیازِ سرنخ در chagher_insight_setup از همین نام‌ها ساخته می‌شوند) ──
EV_PROGRAM = 'ساخت برنامه'
EV_PACKAGES = 'مشاهدهٔ بسته‌های توکن'
EV_CONTACT = 'ارسال پیام تماس'
EV_PDF = 'دانلود PDF برنامه'
EV_SCAN = 'شروع اسکن دستگاه'
EV_FORMCHECK = 'شروع بررسی فرم حرکت'
EV_TOKEN_REQUEST = 'درخواست توکن'
EV_REDEEM = 'دریافت برنامه با کد'

# پیامِ پاسخِ ClientAccessView در «اولین فعال‌سازیِ کد» (ورودِ دوباره پیامِ دیگری دارد)
FIRST_ACTIVATION_PREFIX = 'با موفقیت به باشگاه متصل'

# پنجرهٔ «تازه ساخته شد» برای ثبت‌نامِ پنلِ وب (ثانیه)
FRESH_USER_SECONDS = 180


def _who(data):
    """کاربرِ «کوچک» از دادهٔ پاسخِ ثبت‌نام/ورود (data['user']) برای track(user=…)؛ None اگر شناسه نبود."""
    u = data.get('user') if isinstance(data, dict) else None
    if not isinstance(u, dict) or u.get('id') is None:
        return None
    return adapters.LabelUser(u['id'], u.get('phone_number', ''), u.get('account_type', ''))


def _signup(request, data):
    """رویدادِ «ثبت‌نام» از پاسخِ register/register-personal (کاربر و توکن در پاسخ هست)."""
    u = (data.get('user') or {}) if isinstance(data, dict) else {}
    return {'event': 'signup', 'user': _who(data), 'token': data.get('token'),
            'props': {'account_type': u.get('account_type', ''), 'via': 'api'}}


def _login(request, data):
    """رویدادِ «ورود» از پاسخِ login."""
    u = (data.get('user') or {}) if isinstance(data, dict) else {}
    return {'event': 'login', 'user': _who(data), 'token': data.get('token'),
            'props': {'account_type': u.get('account_type', ''), 'via': 'api'}}


def _client_access(request, data):
    """ورودِ مشتریِ باشگاه با «کدِ دسترسی»: اولین فعال‌سازی = ثبت‌نام، دفعاتِ بعد = ورود."""
    first = str(data.get('message', '')).startswith(FIRST_ACTIVATION_PREFIX)
    return {'event': 'signup' if first else 'login', 'user': None, 'token': data.get('token'),
            'props': {'account_type': 'gym_client', 'via': 'access_code'}}


def _panel_signup(request, data):
    """ثبت‌نامِ پنلِ وب: فقط وقتی پاسخِ ۳۰۲ است و کاربرِ همین‌الان ساخته و وارد شده (مرحله‌های میانیِ فرم رویداد نمی‌دهند)."""
    u = request.__dict__.get('user')
    try:
        if not (u is not None and getattr(u, 'is_authenticated', False)):
            return None
        if (timezone.now() - u.date_joined).total_seconds() > FRESH_USER_SECONDS:
            return None
    except Exception:
        return None
    return {'event': 'signup', 'user': None, 'props': {'account_type': getattr(u, 'account_type', ''), 'via': 'panel'}}


def _packages(request, data):
    """دیدنِ فهرستِ بسته‌های توکن = «دیدنِ محصول» در قیفِ فروش."""
    return {'event': 'custom', 'name': EV_PACKAGES}


def _order(request, data):
    """ثبتِ سفارشِ خرید (هنوز پرداخت‌نشده) = «افزودن به سبد»؛ ارزشش مبلغِ نهاییِ سفارش است."""
    props = {'purchase_id': data.get('purchase_id'), 'package_id': data.get('package_id'),
             'tokens': data.get('token_amount'), 'method': data.get('payment_method', ''), 'status': data.get('status', '')}
    return {'event': 'add_to_cart', 'value': data.get('final_price'), 'props': {k: v for k, v in props.items() if v not in (None, '')}}


def _receipt(request, data):
    """فرستادنِ رسیدِ کارت‌به‌کارت = «شروعِ پرداخت/تکمیلِ پرداختِ کاربر» (سبد دیگر رهاشده نیست)."""
    kw = getattr(getattr(request, 'resolver_match', None), 'kwargs', None) or {}
    return {'event': 'checkout', 'props': {'purchase_id': kw.get('purchase_id'), 'method': 'card'}}


def _custom(name, **props):
    """سازندهٔ ساده برای رویدادهای سفارشیِ بی‌جزئیات (name ثابت، props اختیاری)."""
    def build(request, data):
        """رویدادِ سفارشیِ name را با props ثابت برمی‌گرداند."""
        return {'event': 'custom', 'name': name, 'props': dict(props) or None}
    return build


# url_name ⇒ (روشِ HTTP، کمترین کدِ موفق، بیشترین کدِ موفق، سازندهٔ رویداد)
ROUTES = {
    'register': ('POST', 201, 201, _signup),
    'register-personal': ('POST', 201, 201, _signup),
    'login': ('POST', 200, 200, _login),
    'client-access': ('POST', 200, 200, _client_access),
    'panel-signup': ('POST', 302, 302, _panel_signup),
    'token-package-list': ('GET', 200, 200, _packages),
    'purchase-token': ('POST', 201, 201, _order),
    'purchase-receipt': ('POST', 200, 201, _receipt),
    'generate-program': ('POST', 200, 201, _custom(EV_PROGRAM, source='ai')),
    'manual-program': ('POST', 201, 201, _custom(EV_PROGRAM, source='manual')),
    'contact': ('POST', 201, 201, _custom(EV_CONTACT)),
    'generate-pdf': ('GET', 200, 200, _custom(EV_PDF, kind='full')),
    'program-pdf-workout': ('GET', 200, 200, _custom(EV_PDF, kind='workout')),
    'program-pdf-meal': ('GET', 200, 200, _custom(EV_PDF, kind='meal')),
    'program-redeem-code': ('POST', 200, 201, _custom(EV_REDEEM)),
    'equipment-scan-start': ('POST', 200, 201, _custom(EV_SCAN)),
    'form-check-start': ('POST', 200, 201, _custom(EV_FORMCHECK)),
    'token-request-list': ('POST', 201, 201, _custom(EV_TOKEN_REQUEST)),
}


def emit(request, response):
    """بعد از پاسخ: اگر مسیر در ROUTES است و پاسخ موفق بود، رویدادِ متناظر را به صفِ nm_insight می‌دهد؛ True اگر صف‌شد.

    برای ثبت‌نام/ورود، توکنِ پاسخ پیش از track() به‌عنوان شناسهٔ دستگاه گذاشته می‌شود تا همین رویداد و
    تماس‌های بعدیِ همان کاربر (که توکن دارند) یک «بازدیدکننده» باشند.
    """
    if not conf.get('BUSINESS_EVENTS'):
        return False
    match = getattr(request, 'resolver_match', None)
    spec = ROUTES.get(getattr(match, 'url_name', '') or '')
    if spec is None:
        return False
    method, lo, hi, build = spec
    if request.method != method or not (lo <= getattr(response, 'status_code', 0) <= hi):
        return False
    data = getattr(response, 'data', None)
    if not isinstance(data, dict):
        data = {}
    out = build(request, data)
    if not out:
        return False
    key = out.get('token')
    if isinstance(key, str) and key:
        identity.adopt_token(request, key)
    from nm_insight.tracking import track
    return bool(track(request, out['event'], value=out.get('value'), props=out.get('props') or None,
                      name=out.get('name', ''), user=out.get('user')))
