# `gym/gym` — تنظیماتِ پروژهٔ جنگو

| فایل | کار |
|---|---|
| `settings.py` | تنظیماتِ اصلی: اپ‌ها، middleware، دیتابیس SQLite، DRF + Swagger، CORS/CSRF، لاگ، پیامک، کش، آدرسِ عمومی |
| `settings_server.py` | تنظیماتِ سرورِ تولید (روی `settings.py` سوار می‌شود؛ `DJANGO_SETTINGS_MODULE=gym.settings_server`) |
| `urls.py` | نقشهٔ آدرس‌های ریشه: `/admin/`، `/api/`، مستندات، سایتِ معرفی، پنلِ وب، رزومه، sitemap |
| `wsgi.py` / `asgi.py` | ورودیِ gunicorn (`gym.wsgi:application`) / ASGI (استفاده نمی‌شود) |

- فقط بعضی مقدارها از متغیرِ محیطی (`/etc/cheghar/cheghar.env`) می‌آیند؛ رمزها هرگز در کد نگذارید. ⚠ `DJANGO_DEBUG`، `DJANGO_CSRF_TRUSTED_ORIGINS` و `DJANGO_CORS_ALLOWED_ORIGINS` خوانده نمی‌شوند (فهرستِ درست: `docs/ARCHITECTURE-fa.md` بخشِ ۱۱).
- برای افزودنِ اپِ جدید: نامش را به `INSTALLED_APPS` و مسیرش را به `urls.py` اضافه کنید.
- بیشترِ توضیحات: [`docs/ARCHITECTURE-fa.md`](../../../docs/ARCHITECTURE-fa.md).
