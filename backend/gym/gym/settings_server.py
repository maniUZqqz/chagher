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
from .settings import *  # noqa: F401,F403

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
# (settings.py: SECURE_PROXY_SSL_HEADER). این چهار تنظیم از زمانی که فقط HTTP/آی‌پی داشتیم خاموش مانده‌اند؛ پیش از
# روشن‌کردنشان (ریدایرکت، کوکیِ secure، HSTS) ورودِ ادمین و اپ را آزمایش کنید.
SECURE_SSL_REDIRECT = False
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
SECURE_HSTS_SECONDS = 0

# ---- SMS ----
# در حالت تست، کد تایید در پاسخ API برگردانده می‌شود.
# ⚠️ بعد از تست، در /etc/cheghar/cheghar.env مقدارش را 0 کن.
import os as _os
SMS_RETURN_CODE_IN_RESPONSE = _os.environ.get(
    'SMS_RETURN_CODE_IN_RESPONSE', '0'
).strip().lower() in ('1', 'true', 'yes', 'on')










