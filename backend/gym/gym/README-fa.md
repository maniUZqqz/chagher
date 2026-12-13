# `gym/gym` — تنظیماتِ پروژهٔ جنگو

| فایل | کار |
|---|---|
| `settings.py` | تنظیماتِ اصلی: اپ‌ها، middleware، دیتابیس SQLite، DRF + Swagger، CORS/CSRF، لاگ، پیامک، کش، آدرسِ عمومی |
| `settings_server.py` | تنظیماتِ سرورِ تولید (روی `settings.py` سوار می‌شود؛ `DJANGO_SETTINGS_MODULE=gym.settings_server`) |
| `urls.py` | نقشهٔ آدرس‌های ریشه: `/admin/`، `/api/`، مستندات، سایتِ معرفی، پنلِ وب، رزومه، sitemap |
| `wsgi.py` / `asgi.py` | ورودیِ gunicorn (`gym.wsgi:application`) / ASGI (استفاده نمی‌شود) |

- فقط بعضی مقدارها از متغیرِ محیطی (`/etc/cheghar/cheghar.env`) می‌آیند؛ رمزها هرگز در کد نگذارید. ⚠ `DJANGO_DEBUG`، `DJANGO_CSRF_TRUSTED_ORIGINS` و `DJANGO_CORS_ALLOWED_ORIGINS` خوانده نمی‌شوند (فهرستِ درست: `docs/ARCHITECTURE-fa.md` بخشِ ۱۱).
- امنیت (۱۴۰۵/۰۹/۲۱): `settings.py` دیگر کلیدِ جنگوی ناامن ندارد (روی سرور نبودنِ `DJANGO_SECRET_KEY` راه‌اندازی را متوقف می‌کند)، CORS یک فهرستِ صریحِ https است، کدِ اضطراری پیش‌فرض ندارد؛ `settings_server.py` پرچمِ `CHAGHER_PRODUCTION`، کوکیِ Secure، HSTS و خاموش‌کردنِ «کد در پاسخ» را می‌گذارد. همه‌چیز و برگشت: `docs/SECURITY-fa.md`.
- بلوکِ «کنترل بازدید و بازخورد مارکتینگ» (nm_insight) در انتهای `settings_server.py` فقط وقتی بسته نصب باشد اپ، middleware و تنظیماتش را اضافه می‌کند؛ `urls.py` هم فقط در آن حالت `/insight/…` و `/go/…` را می‌گذارد (راهنما: `docs/INSIGHT-fa.md`).
- برای افزودنِ اپِ جدید: نامش را به `INSTALLED_APPS` و مسیرش را به `urls.py` اضافه کنید.
- بیشترِ توضیحات: [`docs/ARCHITECTURE-fa.md`](../../../docs/ARCHITECTURE-fa.md).
