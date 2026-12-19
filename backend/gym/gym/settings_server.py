"""تنظیماتِ مخصوصِ سرورِ تولید: روی gym.settings سوار می‌شود (HTTP/HTTPS پشتِ nginx، کوکیِ امن، پیامکِ تست).
سرویسِ cheghar آن را با DJANGO_SETTINGS_MODULE=gym.settings_server می‌خواند؛ settings.py دست‌نخورده می‌ماند.
"""

import os
# ⚠ رشتهٔ سه‌نقل‌قولِ پایین بقایای docstringِ قدیمیِ این فایل است؛ چون بعد از `import os` آمده docstring حساب
#   نمی‌شود و فقط یک عبارتِ بی‌اثر است. آدرسِ 185.239.3.189 در آن سرورِ قبلی بود؛ چغر از ۱۴۰۵/۰۷/۲۸ روی
#   87.107.160.17 است. (پاک‌کردنِ رشته تغییرِ کد حساب می‌شود، پس فعلاً می‌ماند.)
"""
تنظیماتِ مخصوصِ همین سرور (185.239.3.189) — روی gym/settings.py سوار می‌شود.

سرویسِ cheghar این فایل را با DJANGO_SETTINGS_MODULE=gym.settings_server بار
می‌کند (/etc/cheghar/cheghar.env). خودِ settings.py دست نخورده است.
"""
import sys as _sys

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F401,F403

# ==================== امنیت (chgsec، ۱۴۰۵/۰۹/۲۱) ====================
# «این پروسه روی سرورِ زنده است»؛ کدهای حساس (کد در پاسخِ API، peek، webhookِ آزمایشی) با این پرچم هرگز کار نمی‌کنند. جزئیات: docs/SECURITY-fa.md
CHAGHER_PRODUCTION = True

# ⚠ کلیدِ جنگو فقط از env: نبودن، ماندنِ مقدارِ «فقط توسعه» یا پیش‌فرضِ قدیمیِ `django-insecure-…` ⇒ راه‌اندازی متوقف می‌شود (نه یک سایتِ بی‌صدا ناامن).
#   ⚠ کلیدِ زندهٔ موجود عمداً عوض نشد (عوض‌شدنش همهٔ کاربران را از نشست بیرون می‌اندازد).
if (not os.environ.get('DJANGO_SECRET_KEY', '').strip()
        or SECRET_KEY == DEV_SECRET_KEY or SECRET_KEY.startswith('django-insecure')):
    raise ImproperlyConfigured(
        'DJANGO_SECRET_KEY در /etc/cheghar/cheghar.env تنظیم نشده (یا مقدارِ ناامنِ پیش‌فرض است)؛ سرور بدونِ کلیدِ واقعی بالا نمی‌آید.')

# http ⇒ https برای مرورگرها (فقط وقتی nginx صریحاً X-Forwarded-Proto: http می‌دهد، یعنی بلوکِ :80ِ app./my.)؛ درخواستِ بدونِ این هدر (پروبِ محلی،
# نگهبان) و مسیرهای گوشیِ پیامک دست نمی‌خورند. کوکیِ Secure فقط وقتی بی‌خطر است که مرورگر هیچ‌وقت چغر را روی http نبیند.
CHAGHER_FORCE_HTTPS = os.environ.get('CHAGHER_FORCE_HTTPS', '1').strip().lower() not in ('0', 'false', 'no', 'off')
if CHAGHER_FORCE_HTTPS:
    MIDDLEWARE = ['app.middleware_secure.ForceHttpsMiddleware'] + list(MIDDLEWARE)

# ---- مسیر ----
# nginx روی پورتِ 8000 پروژه را زیرِ /chagher/ سرو می‌کند و پیشوند را پیش از
# رسیدن به gunicorn برمی‌دارد؛ جنگو باید بداند تا لینک‌ها و ریدایرکت‌های ادمین
# را با همان پیشوند بسازد.
# ⚠ nginx جنگو را روی **ریشهٔ دامنه** سرو می‌کند (location / → gunicorn)،
# پس پیشوند باید خالی باشد؛ وگرنه هر آدرسِ تولیدشده یک ری‌دایرکتِ اضافه
# می‌خورد و POSTها (مثلِ ورودِ یک‌باره) روی ۳۰۱ به GET تبدیل و خراب می‌شوند.
# لینک‌های قدیمیِ /chagher/... در nginx به ریشه هدایت می‌شوند.
FORCE_SCRIPT_NAME = os.environ.get('DJANGO_SCRIPT_NAME', '').strip() or None
STATIC_URL = '/static/'
MEDIA_URL = '/media/'

# ---- HTTP/HTTPS پشتِ nginx ----
# (توضیحِ قدیمیِ «هنوز دامنه و گواهی نداریم» دیگر درست نیست: chagher.ir و زیردامنه‌هایش گواهیِ Let's Encrypt دارند.)
# nginx خودش TLS را تمام می‌کند، ریدایرکتِ http⇒https را (برای chagher.ir و panel) انجام می‌دهد و هدرِ X-Forwarded-Proto را به gunicorn می‌دهد
# (settings.py: SECURE_PROXY_SSL_HEADER).
# ۱۴۰۵/۰۹/۲۱ (chgsec): بررسیِ لاگ‌ها نشان داد ورود/کوکی فقط روی https رخ می‌دهد (اپِ فلاتر با توکن و https://chagher.ir/api/؛ ادمین و پنل روی https)،
# و تنها بلوکِ :80ی که جنگو را بدونِ ریدایرکت سرو می‌کرد app./my. بود؛ آن را ForceHttpsMiddleware (بالا) به https می‌برد. پس:
#   - کوکیِ نشست و CSRF «Secure» شد. کلیدِ برگشتِ فوری بدونِ تغییرِ کد: CHAGHER_SECURE_COOKIES=0 در env + ری‌استارت.
#   - HSTS «کوچک و بی‌preload»: ۱ روز و بدونِ زیردامنه‌ها (CHAGHER_HSTS_SECONDS؛ ۰ = خاموش). بعد از چند روزِ بی‌مشکل می‌شود بزرگ‌ترش کرد.
#   - SECURE_SSL_REDIRECT عمداً خاموش می‌ماند: پروبِ نگهبان و تست‌ها http://127.0.0.1:8001 را بدونِ X-Forwarded-Proto صدا می‌زنند.
SECURE_SSL_REDIRECT = False
_secure_cookies = os.environ.get('CHAGHER_SECURE_COOKIES', '1').strip().lower() not in ('0', 'false', 'no', 'off')
SESSION_COOKIE_SECURE = _secure_cookies
CSRF_COOKIE_SECURE = _secure_cookies
try:
    SECURE_HSTS_SECONDS = max(0, int(os.environ.get('CHAGHER_HSTS_SECONDS', '86400').strip() or 0))
except ValueError:
    SECURE_HSTS_SECONDS = 86400
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False

# ---- SMS ----
# ⚠ روی سرور کدِ پیامک **هرگز** در پاسخِ API نمی‌آید و آدرسِ peek ۴۰۴ است؛ مقدارِ SMS_RETURN_CODE_IN_RESPONSE در env/یونیت نادیده گرفته می‌شود
# (تا ۱۴۰۵/۰۹/۲۱ یونیتِ cheghar.service آن را 1 می‌گذاشت و هر کسی می‌توانست برای هر شماره ثبت‌نام کند). برای آزمونِ محلی از settings.py استفاده کنید.
_sms_flag_requested = os.environ.get('SMS_RETURN_CODE_IN_RESPONSE', '0').strip().lower() in ('1', 'true', 'yes', 'on')
SMS_RETURN_CODE_IN_RESPONSE = False
if _sms_flag_requested:
    _sys.stderr.write('chgsec: SMS_RETURN_CODE_IN_RESPONSE در env روشن است ولی روی سرور نادیده گرفته می‌شود؛ '
                      'خطِ Environment= را از cheghar.service بردارید.' + chr(10))
# کدِ اضطراریِ کوتاه‌تر از ۸ نویسه (app/sms_hook.EMERGENCY_MIN_LENGTH) هیچ‌جا پذیرفته نمی‌شود؛ هشدار در journal تا مدیر بداند (خودِ کد چاپ نمی‌شود).
if 0 < len(SMS_EMERGENCY_CODE) < 8:
    _sys.stderr.write('chgsec: SMS_EMERGENCY_CODE کوتاه‌تر از ۸ نویسه است و نادیده گرفته می‌شود؛ یک مقدارِ بلند و تصادفی بگذارید.' + chr(10))


# ==================== کنترل بازدید و بازخورد مارکتینگ (nm_insight) ====================
# بخشِ «کنترل بازدید و بازخورد مارکتینگ» در ادمین: ثبتِ بازدید و رفتارِ کاربران (وب + اپِ فلاتر از راهِ API)، لینک و QR کمپین،
# قیف، نقشهٔ حرارتی، ضبطِ نشست، اتریبیوشن، A/B، امتیازِ سرنخ، هشدار، تشخیصِ ربات و نقشهٔ شهرها. راهنما: docs/INSIGHT-fa.md.
# فقط وقتی فعال می‌شود که بستهٔ nm_insight در venv نصب باشد (نصبِ خصوصی از /opt/nm-insight/dist، نه PyPI)؛
# کلیدِ خاموش‌کردنِ فوری: CHAGHER_INSIGHT=0 در /etc/cheghar/cheghar.env (و ری‌استارتِ سرویس).
try:
    import nm_insight as _nm_insight  # noqa: F401
except ImportError:
    _nm_insight = None

if _nm_insight is not None and os.environ.get('CHAGHER_INSIGHT', '1').strip().lower() not in ('0', 'false', 'no', 'off'):
    # ⚠ ترتیب مهم است: chagher_insight پیش از nm_insight تا قالب‌های همنامش (یادداشتِ «این گزارش مخصوصِ وب است») جایگزینِ قالب‌های بسته شوند
    INSTALLED_APPS = INSTALLED_APPS + ['chagher_insight', 'nm_insight']
    # بعد از AuthenticationMiddleware و B2CHostMiddleware (آخرِ فهرست)؛ زیرکلاسِ InsightMiddleware با هویتِ دستگاهِ اپ و رویدادهای کسب‌وکار
    MIDDLEWARE = MIDDLEWARE + ['chagher_insight.middleware.ChagherInsightMiddleware']

    NM_INSIGHT = {
        # صفِ سبک در ردیس (دیتابیسِ ۶، پیشوندِ جدا از NM و بقیه)؛ بدونِ ردیس صفِ داخلِ پروسه می‌ماند ولی فقط برای یک پروسه کافی است
        'REDIS_URL': os.environ.get('CHAGHER_INSIGHT_REDIS_URL', 'redis://127.0.0.1:6379/6'),
        'KEY_PREFIX': os.environ.get('CHAGHER_INSIGHT_PREFIX', 'chg:insight:'),
        'SITE_NAME': 'چغر',
        # ⚠ فایلِ GeoIP حدود ۱۲۰ مگابایت است و کدِ این پوشه به گیت‌هاب آینه می‌شود؛ پس پوشهٔ داده باید بیرونِ /www/wwwroot/Cheghar باشد
        'DATA_DIR': os.environ.get('CHAGHER_INSIGHT_DATA_DIR', '/var/lib/cheghar-insight'),
        # ⚠ فایلِ GeoIP (≈۱۲۵ مگ) یک نسخهٔ مشترک برای NM، چغر و InstAI است (دیسکِ سرور تنگ است): اول فایلِ مشترک، بعد نسخهٔ خودِ چغر.
        # فقط یک تایمرِ ماهانهٔ systemd (nm-insight-geoip.timer) آن را تازه می‌کند؛ چغر فقط می‌خواند (کاربرِ www به پوشهٔ مشترک دسترسیِ خواندن دارد).
        'GEOIP_PATH': [os.environ.get('CHAGHER_INSIGHT_GEOIP_SHARED', '/var/lib/nm-insight-geoip/dbip-city-lite.mmdb'),
                       os.path.join(os.environ.get('CHAGHER_INSIGHT_DATA_DIR', '/var/lib/cheghar-insight'), 'geoip', 'dbip-city-lite.mmdb')],
        'API_PREFIXES': ['/api/'],
        # پیش‌فرض‌های بسته + مسیرهایی که ثبتشان فقط نویز است: گوشیِ فرستندهٔ پیامک هر چند ثانیه next-otp را می‌خواند،
        # کارگرِ محلیِ هوش مصنوعی ai-bridge را، و مستنداتِ API
        'EXCLUDE_PREFIXES': ['/static/', '/media/', '/favicon.ico', '/robots.txt', '/sitemap.xml', '/health', '/healthz',
                             '/admin/jsi18n', '/insight/', '/go/',
                             '/api/next-otp', '/api/mark-sent', '/chagher/api/', '/api/ai-bridge/', '/api/sms/webhook/',
                             '/api/schema/', '/api/docs/', '/api/redoc/', '/chagherpanel/',
                             # پنلِ بازاریابانِ میدانی و لینکِ ارجاعشان (رفتارِ بازاریاب «بازدیدِ مشتری» نیست؛ کلیکِ لینک را خودِ /go/ ثبت می‌کند)
                             '/marketer/', '/m/'],
        'TRUSTED_PROXIES': ['127.0.0.1', '::1'],     # nginx روی همین سرور است و X-Real-IP می‌گذارد
        'CART_URL': 'https://chagher.ir/panel/',      # لینکِ داخلِ پیامِ یادآوریِ سفارشِ پرداخت‌نشده
        # آداپتورها (همه در chagher_insight/adapters.py؛ تلگرام و ایمیل عمداً خالی‌اند)
        'USER_RESOLVER': 'chagher_insight.adapters.resolve_user',
        'OPTOUT_CHECKER': 'chagher_insight.adapters.optout_checker',
        'SMS_ADAPTER': 'chagher_insight.adapters.sms_adapter',
        # ۱٫۱٫۲ — ارتباطِ صفحه‌های ادمینِ «کنترل بازدید» با دادهٔ چغر (فقط خواندن؛ chagher_insight/conversions.py): ثبت‌نام و پرداختِ هر کمپین، و خط زمانیِ کاربر
        'CAMPAIGN_CONVERSIONS': 'chagher_insight.conversions.campaign_conversions',
        'TIMELINE_EXTRA': 'chagher_insight.conversions.timeline_extra',
        'TELEGRAM_ADAPTER': None,
        'EMAIL_ADAPTER': None,
    }

    # تنظیماتِ اتصالِ چغر (chagher_insight/conf.py)؛ مقدارِ پیش‌فرضِ همه امن است
    CHAGHER_INSIGHT = {
        'USER_LABEL': os.environ.get('CHAGHER_INSIGHT_USER_LABEL', 'phone'),                 # phone | masked | id
        'SKIP_LOCAL_PROBES': os.environ.get('CHAGHER_INSIGHT_SKIP_LOCAL', '1').strip().lower() not in ('0', 'false', 'no', 'off'),
        'SMS_OUTBOX': os.environ.get('CHAGHER_INSIGHT_SMS_OUTBOX', '0').strip().lower() in ('1', 'true', 'yes', 'on'),
        'SMS_CODE': os.environ.get('CHAGHER_INSIGHT_SMS_CODE', ''),
    }

    # نقشهٔ حرارتی در ادمین خودِ صفحه را زیرِ لایه می‌گذارد (قابِ هم‌مبدأ)؛ از سایت‌های دیگر همچنان قاب‌کردنِ چغر ممنوع است
    X_FRAME_OPTIONS = 'SAMEORIGIN'

    # اگر اپِ فلاتر (یا نسخهٔ وبش) هدرهای شناسهٔ دستگاه را به‌صورتِ cross-origin بفرستد، preflight نباید ردشان کند
    from corsheaders.defaults import default_headers as _cors_default_headers
    CORS_ALLOW_HEADERS = list(_cors_default_headers) + ['x-device-id', 'x-platform', 'x-app-version', 'x-session-id',
                                                        'x-insight-key']
