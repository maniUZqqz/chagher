"""تنظیماتِ اصلیِ جنگو برای چغر: مسیرها (media/static)، INSTALLED_APPS، middleware، دیتابیسِ SQLite، DRF و Swagger، CORS/CSRF، لاگ، پیامک، کش و آدرسِ عمومی.
روی سرور فایلِ gym/settings_server.py (با DJANGO_SETTINGS_MODULE=gym.settings_server) روی این فایل سوار می‌شود؛ فقط بعضی مقدارها از متغیرِ محیطی (/etc/cheghar/cheghar.env) خوانده می‌شوند — فهرستِ دقیقِ آن‌ها در docs/ARCHITECTURE-fa.md بخشِ ۱۱ است.
"""

from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent

# ==================== Media ====================
MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

# فایل‌های خصوصی — هرگز از طریق وب‌سرور مستقیم سرو نمی‌شوند.
PRIVATE_MEDIA_ROOT = os.environ.get(
    'DJANGO_PRIVATE_MEDIA_ROOT',
    os.path.join(BASE_DIR, 'private_media'),
)

# ==================== Static ====================
STATICFILES_DIRS = [
    os.path.join(BASE_DIR, 'staticfiles_src'),
]

STATIC_ROOT = os.path.join(BASE_DIR, 'static')
STATIC_URL = '/static/'


# ==================== Environment Helpers ====================
def _env_bool(name, default):
    """متغیرِ محیطیِ name را به bool تبدیل می‌کند (۱/true/yes/on = True)؛ اگر نبود از default استفاده می‌شود."""
    return os.environ.get(name, str(default)).strip().lower() in ('1', 'true', 'yes', 'on')


def _env_int(name, default):
    """متغیرِ محیطیِ name را به عدد (int) تبدیل می‌کند؛ اگر نبود یا عدد نبود، default برمی‌گردد (راه‌اندازی را نمی‌شکند)."""
    try:
        return int(os.environ.get(name, '').strip() or default)
    except ValueError:
        return default


def _env_list(name):
    """متغیرِ محیطیِ name را (جداشده با کاما) به لیستِ رشته‌ها تبدیل می‌کند؛ موردِ خالی حذف می‌شود."""
    return [item.strip() for item in os.environ.get(name, '').split(',') if item.strip()]


# ==================== Core ====================
# ⚠ کلیدِ جنگو فقط از env (DJANGO_SECRET_KEY) می‌آید. اگر نبود، مقدارِ «فقط توسعه»ی زیر می‌نشیند (علنی و بی‌ارزش) تا
#   `manage.py check/test` روی رایانهٔ توسعه کار کند؛ ولی روی سرور (settings_server.py) نبودنِ کلید یا ماندنِ همین مقدار
#   راه‌اندازی را با ImproperlyConfigured متوقف می‌کند. (پیش‌فرضِ ناامنِ قدیمیِ `django-insecure-…` با ۱۴۰۵/۰۹/۲۱ برداشته شد.)
DEV_SECRET_KEY = 'chagher-dev-only-secret-key-not-for-production'
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY', '').strip() or DEV_SECRET_KEY

# ⚠ فقط settings_server.py آن را True می‌کند: «این پروسه روی سرورِ زنده است». کدهای حساس (کد در پاسخِ API، peek، webhookِ آزمایشی)
#   وقتی True است هرگز کار نمی‌کنند، هرچه env بگوید.
CHAGHER_PRODUCTION = False

# ⚠ ثابتِ False است؛ متغیرِ DJANGO_DEBUG (حتی اگر در cheghar.env باشد) خوانده نمی‌شود و اثری ندارد.
DEBUG = False


# ── تفکیکِ دنیای ورزشکار (B2C) از باشگاه (B2B) ──
# میزبانِ B2C جداست تا لندینگ، پنل و قیمت‌گذاری‌شان قاطی نشود.
# دو میزبانِ B2C، قرینهٔ دو میزبانِ B2B:
#   app.chagher.ir → هوم‌پیج/لندینگِ ورزشکار   (قرینهٔ chagher.ir)
#   my.chagher.ir  → پنلِ ورزشکار              (قرینهٔ panel.chagher.ir)
B2C_HOSTS = [h.strip() for h in os.environ.get(
    'B2C_HOSTS', 'app.chagher.ir,my.chagher.ir').split(',') if h.strip()]
# روی این میزبان، ریشه مستقیم می‌رود به پنلِ ورزشکار (نه لندینگ)
B2C_PANEL_HOST = os.environ.get('B2C_PANEL_HOST', 'my.chagher.ir')
B2B_HOST = os.environ.get('B2B_HOST', 'chagher.ir')

# 185.239.3.189 آی‌پیِ سرورِ قبلی است (تا ۱۴۰۵/۰۷/۲۸)؛ دیگر به این سرور نمی‌رسد ولی بی‌ضرر است و عمداً پاک نشده.
ALLOWED_HOSTS = ['chagher.ir', 'www.chagher.ir', 'panel.chagher.ir',
                 'app.chagher.ir', 'my.chagher.ir',
                 '185.239.3.189', '127.0.0.1', 'testserver']

ALLOW_MOCK_PAYMENT_GATEWAY = _env_bool('DJANGO_ALLOW_MOCK_GATEWAY', DEBUG)


# ==================== Applications ====================
INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'django.contrib.sitemaps',

    'app',
    'accounting',          # حسابداریِ دوطرفه (۱۴۰۵/۰۸/۰۳)
    'portfolio',           # رزومه و نمونه‌کارِ تیم (۱۴۰۵/۰۸/۰۴)
    'field_marketing',     # بازاریابانِ میدانی: پنلِ /marketer/، لینک/QR، کمیسیون، دفترِ تغییرات (۱۴۰۵/۰۹/۲۲)
    'rest_framework',
    'rest_framework.authtoken',
    'corsheaders',
    'drf_spectacular',
]

AUTH_USER_MODEL = 'app.CustomUser'

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'app.middleware_b2c.B2CHostMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'gym.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [os.path.join(BASE_DIR, 'templates')],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'django.template.context_processors.media',
                'django.template.context_processors.static',
                'app.context_processors.app_mode',
                'app.context_processors.site_contact',
            ],
        },
    },
]

WSGI_APPLICATION = 'gym.wsgi.application'


# ==================== Database ====================
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        # مهلتِ انتظار برای قفلِ نوشتن؛ بی‌این، زیرِ هم‌زمانی خطا می‌دهد
        'OPTIONS': {'timeout': 20},
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}


# ==================== Auth ====================
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator'},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# ==================== i18n ====================
TIME_ZONE = 'Asia/Tehran'
DEFAULT_CHARSET = 'utf-8'
LANGUAGE_CODE = 'fa-ir'
USE_I18N = True
USE_TZ = True

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'


# ==================== DRF ====================
REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.TokenAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
        'rest_framework.renderers.BrowsableAPIRenderer',
    ],
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
    # ⚠ پشتِ nginx یک پراکسی هست: DRF باید «آخرین» آی‌پیِ X-Forwarded-For را (همان که nginx افزوده) بگیرد؛ بدونِ این، هدرِ جعلیِ
    #   X-Forwarded-For هر درخواست را «یک مشتریِ تازه» می‌کرد و سقفِ نرخ (login/…) دور زده می‌شد.
    'NUM_PROXIES': 1,
    'DEFAULT_THROTTLE_RATES': {
        'login': '10/min',
        'password_reset': '5/hour',
        'password_reset_confirm': '10/hour',
        'client_access': '30/hour',
    },
}

SPECTACULAR_SETTINGS = {
    'TITLE': 'Gym Management API',
    'DESCRIPTION': 'API چغر - ابزار هوش مصنوعی مربی‌ها برای برنامه ورزشی و غذایی',
    'VERSION': '1.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
    'SCHEMA_PATH_PREFIX': r'/api/',
    'ENUM_NAME_OVERRIDES': {
        'GenderEnum': 'app.models.ClientProgram.GENDER_CHOICES',
        'ProgramSectionEnum': 'app.models.ClientProgram.PROGRAM_TYPE_CHOICES',
        'TrainingPlaceEnum': 'app.models.ClientProgram.TRAINING_PLACE_CHOICES',
        'AccountTypeEnum': 'app.models.CustomUser.ACCOUNT_TYPE_CHOICES',
        'PaymentMethodEnum': 'app.models.TokenPurchase.PAYMENT_METHOD_CHOICES',
        'PurchaseStatusEnum': 'app.models.TokenPurchase.STATUS_CHOICES',
        'AIProviderTypeEnum': 'app.models.APIConfig.PROVIDER_TYPE_CHOICES',
    },
}


# ==================== CORS / CSRF ====================
# CORS = فهرستِ سفیدِ صریحِ مبدأهای خودِ چغر (قبلاً برای همهٔ مبدأها و حتی `null` باز بود). اپِ موبایل/دسکتاپ Origin نمی‌فرستد و
# به CORS وابسته نیست؛ نسخهٔ وبِ فلاتر هم API را از **همان دامنه** صدا می‌زند (core/network/api_config.dart) ⇒ هم‌مبدأ. فهرست برای
# جابه‌جاییِ بینِ زیردامنه‌هاست. بدونِ کوکی/اعتبارنامهٔ cross-origin (CORS_ALLOW_CREDENTIALS=False): ورود با توکنِ هدر است.
_CHAGHER_ORIGINS = [
    'https://chagher.ir', 'https://www.chagher.ir', 'https://app.chagher.ir',
    'https://my.chagher.ir', 'https://panel.chagher.ir',
]
CORS_ALLOW_ALL_ORIGINS = False
CORS_ALLOW_NULL_ORIGIN = False
CORS_ALLOW_CREDENTIALS = False
# مبدأهای اضافه (جداشده با کاما) فقط با CHAGHER_CORS_EXTRA_ORIGINS؛ متغیرِ قدیمیِ DJANGO_CORS_ALLOWED_ORIGINS هنوز خوانده نمی‌شود.
CORS_ALLOWED_ORIGINS = _CHAGHER_ORIGINS + [o for o in _env_list('CHAGHER_CORS_EXTRA_ORIGINS') if o.startswith('https://')]
# `flutter run -d chrome` روی رایانهٔ توسعه‌دهنده با پورتِ تصادفیِ localhost به API زنده وصل می‌شود (در لاگ‌ها دیده شد) ⇒ فقط
# localhost/127.0.0.1 مجاز است (صفحهٔ آن روی رایانهٔ خودِ کاربر است و بدونِ کوکی/توکنِ او چیزی نمی‌گیرد). خاموش: CHAGHER_CORS_ALLOW_LOCALHOST=0
CORS_ALLOW_LOCALHOST = _env_bool('CHAGHER_CORS_ALLOW_LOCALHOST', True)
CORS_ALLOWED_ORIGIN_REGEXES = [r'^http://(localhost|127\.0\.0\.1):\d{2,5}$'] if CORS_ALLOW_LOCALHOST else []

# مبدأهای مورداعتمادِ CSRF = همان مبدأهای خودِ چغر (آی‌پی‌های سرورِ قبلیِ http برداشته شد). فرم‌های هم‌میزبان (my./app./panel.) بدونِ
# این فهرست هم با قاعدهٔ «Origin == Host» می‌گذرند. افزودنِ دستی: CHAGHER_CSRF_EXTRA_ORIGINS (فقط https).
CSRF_TRUSTED_ORIGINS = _CHAGHER_ORIGINS + [o for o in _env_list('CHAGHER_CSRF_EXTRA_ORIGINS') if o.startswith('https://')]


# ==================== Production Hardening ====================
# ⚠ این‌جا (حالتِ توسعه روی http://localhost) خاموش‌اند؛ روی سرور settings_server.py آن‌ها را روشن می‌کند (CHAGHER_SECURE_COOKIES، پیش‌فرض ۱).
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'

# Nginx و Cloudflare مسئول SSL هستند، پس جنگو نباید ریدایرکت کنه
SECURE_SSL_REDIRECT = False
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

# HSTS فعلاً خاموش — چون هنوز روی HTTP (IP) هم سرویس می‌دیم
SECURE_HSTS_SECONDS = 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = False
SECURE_HSTS_PRELOAD = False


# ==================== Logging ====================
LOG_DIR = os.path.join(BASE_DIR, 'logs')
os.makedirs(LOG_DIR, exist_ok=True)

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '{levelname} {asctime} [{name}] {message}',
            'style': '{',
        },
        'simple': {
            'format': '{levelname} {message}',
            'style': '{',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'simple',
        },
        'file': {
            'class': 'logging.handlers.RotatingFileHandler',
            'filename': os.path.join(LOG_DIR, 'gym.log'),
            'maxBytes': 5 * 1024 * 1024,
            'backupCount': 5,
            'encoding': 'utf-8',
            'formatter': 'verbose',
        },
    },
    'root': {
        'handlers': ['console', 'file'],
        'level': 'INFO',
    },
    'loggers': {
        'django': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
        'django.request': {
            'handlers': ['console', 'file'],
            'level': 'WARNING',
            'propagate': False,
        },
        'app': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
        'ai_engine': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
        'pdf_generator': {
            'handlers': ['console', 'file'],
            'level': 'INFO',
            'propagate': False,
        },
    },
}


# ==================== SMS ====================
# ⚠ SMS_HOOK_URL / SMS_HOOK_TIMEOUT / SMS_HOOK_HEADERS فقط تعریف شده‌اند و هیچ کدی از آن‌ها استفاده نمی‌کند (۱۴۰۵/۰۹/۱۱ با grep
#   بررسی شد)؛ ارسالِ کد از راهِ صفِ SMSOutbox و گوشیِ فرستنده است (app/sms_hook.py، app/sms_gateway.py).
SMS_HOOK_URL = os.environ.get(
    'SMS_HOOK_URL',
    'http://127.0.0.1:8000/chagher/api/sms/webhook/'
)

SMS_HOOK_TIMEOUT = int(os.environ.get('SMS_HOOK_TIMEOUT', 5))
SMS_CODE_TTL = int(os.environ.get('SMS_CODE_TTL', 300))  # ۵ دقیقه

SMS_HOOK_HEADERS = {
    'Content-Type': 'application/json',
    'Accept': 'application/json',
}

# ⚠ فقط توسعه: کدِ پیامک را در پاسخِ API می‌گذارد. روی سرور (CHAGHER_PRODUCTION) هرگز اثر ندارد (settings_server.py آن را False می‌کند).
SMS_RETURN_CODE_IN_RESPONSE = _env_bool('SMS_RETURN_CODE_IN_RESPONSE', DEBUG)

# کدِ اضطراریِ ثبت‌نام: فقط از env و **بدونِ پیش‌فرض** (قبلاً یک عددِ ثابتِ ۴ رقمی در خودِ کد بود که برای همه کار می‌کرد). حتی با مقدار، فقط برای شماره‌ای
# کار می‌کند که کارمند در ادمین (صفِ پیامک ⇒ «تأییدِ کدِ اضطراری») تأییدش کرده و فقط SMS_EMERGENCY_APPROVAL_TTL ثانیه و یک بار.
# ⚠ کمتر از ۸ نویسه = تنظیم‌نشده (app/sms_hook.EMERGENCY_MIN_LENGTH)؛ یک مقدارِ بلند و تصادفی بگذارید.
SMS_EMERGENCY_CODE = os.environ.get('SMS_EMERGENCY_CODE', '').strip()
SMS_EMERGENCY_APPROVAL_TTL = _env_int('SMS_EMERGENCY_APPROVAL_TTL', 1800)

# گوشیِ فرستندهٔ پیامک (GET /api/next-otp و POST /api/mark-sent): کلیدِ مشترک. بدونِ کلید همه می‌توانستند کدهای در صف را بخوانند.
#   SMS_GATEWAY_KEY خالی ⇒ حالتِ قدیمی (باز). مقدار + SMS_GATEWAY_ENFORCE=0 ⇒ «نرم»: بدونِ کلید هنوز جواب می‌دهد ولی ثبت و نشان داده می‌شود
#   (برای وقتی که گوشی هنوز عوض نشده). مقدار + SMS_GATEWAY_ENFORCE=1 ⇒ بدونِ کلیدِ درست ۴۰۳.
SMS_GATEWAY_KEY = os.environ.get('SMS_GATEWAY_KEY', '').strip()
SMS_GATEWAY_ENFORCE = _env_bool('SMS_GATEWAY_ENFORCE', False)
# شماره‌های آزمون: ردیفِ صفِ پیامکِ شماره‌ای که با این پیشوند شروع شود هرگز به گوشیِ فرستنده داده نمی‌شود (هیچ موبایلی با 0000 شروع نمی‌شود)؛
#   بازبینِ زنده (app/deploy/chgsec-live-check.sh) چرخهٔ ثبت‌نام/ورود را با همین‌ها و بدونِ هیچ پیامکِ واقعی می‌آزماید. خالی = خاموش.
SMS_TEST_PHONE_PREFIX = os.environ.get('SMS_TEST_PHONE_PREFIX', '0000').strip()

# sms.ir (chgsms؛ app/smsir.py، docs/SMS-fa.md). کلیدِ API این‌جا نیست: در ادمین وارد و رمزشده ذخیره می‌شود.
SMSIR_BASE_URL = os.environ.get('SMSIR_BASE_URL', '').strip() or 'https://api.sms.ir/v1/'
SMSIR_CONNECT_TIMEOUT = _env_int('SMSIR_CONNECT_TIMEOUT', 4)     # ثانیه
SMSIR_READ_TIMEOUT = _env_int('SMSIR_READ_TIMEOUT', 8)           # ثانیه
SMS_SECRET_KEY = os.environ.get('SMS_SECRET_KEY', '').strip()    # رمزِ کلیدِ API در دیتابیس؛ خالی ⇒ از DJANGO_SECRET_KEY مشتق می‌شود
SMS_RESET_ASYNC = _env_bool('SMS_RESET_ASYNC', True)             # کدِ فراموشیِ رمز در نخِ جدا (زمانِ پاسخ وجودِ حساب را لو ندهد)

# سقف‌های کدِ پیامکی (app/otp_guard.py). آی‌پی‌ها آی‌پیِ واقعی‌اند (X-Real-IP از nginx)؛ مقدارها برای اینترنتِ موبایلِ مشترک (CGNAT) سخاوتمندانه‌اند.
SMS_SEND_COOLDOWN = _env_int('SMS_SEND_COOLDOWN', 45)                # ثانیه؛ درخواستِ دوباره در این بازه پیامکِ تازه نمی‌سازد (همان پاسخِ موفق)
SMS_SEND_PER_PHONE_HOUR = _env_int('SMS_SEND_PER_PHONE_HOUR', 5)     # پیامکِ کد برای هر شماره در ساعت
SMS_SEND_PER_IP_HOUR = _env_int('SMS_SEND_PER_IP_HOUR', 30)          # پیامکِ کد از هر آی‌پی در ساعت
SMS_VERIFY_MAX_ATTEMPTS = _env_int('SMS_VERIFY_MAX_ATTEMPTS', 5)     # حدسِ غلط برای هر کد؛ بعد کد باطل می‌شود
SMS_VERIFY_FAIL_PER_IP_HOUR = _env_int('SMS_VERIFY_FAIL_PER_IP_HOUR', 40)  # حدسِ غلطِ کل از هر آی‌پی در ساعت


# ==================== Cache ====================
CACHES = {
    'default': {
        'BACKEND': 'django.core.cache.backends.db.DatabaseCache',
        'LOCATION': 'django_cache_table',
        'TIMEOUT': 300,
        'OPTIONS': {
            'MAX_ENTRIES': 10000,
        },
    }
}


# ==================== Public URL ====================
PUBLIC_BASE_URL = os.environ.get('PUBLIC_BASE_URL', 'https://chagher.ir')
# ⚠ جنگو روی ریشهٔ دامنه نشسته است (nginx: location / → gunicorn).
# پیشوندِ /chagher فقط برای لینک‌های قدیمیِ چاپ‌شده مانده و در nginx به ریشه
# تغییرِ مسیر می‌خورد. اگر روزی مسیر عوض شد، فقط همین خط عوض می‌شود.







