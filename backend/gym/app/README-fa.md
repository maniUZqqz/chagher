# `gym/app` — اپِ اصلیِ چغر

مدل‌ها، API، ادمین، پرداخت، پیامک، برنامهٔ دستی، اسکن، فرم‌چک، پنلِ وب و سایتِ معرفی. فهرستِ کاملِ فایل‌ها: [`docs/FILES-fa.md`](../../../docs/FILES-fa.md).

| گروه | فایل‌ها |
|---|---|
| **مدل و دیتابیس** | `models.py` (همهٔ جدول‌ها)، `migrations/` |
| **API (ویو + مسیر)** | `urls.py`؛ `views.py` (احراز هویت، برنامه، PDF)، `views_extended.py` (خرید، تخفیف، برند، مشتری، محتوا)، `views_manual.py` (برنامهٔ دستی)، `views_scan.py` (اسکن)، `views_formcheck.py`، `views_b2c.py`، `views_coach.py`، `sms_views.py`، `sms_gateway.py`، `sms_webhook.py`، `ai_bridge.py` |
| **سریالایزر / دسترسی** | `serializers.py`، `permissions.py`، `throttling.py` |
| **ادمین** | `admin.py`، `admin_layout.py` (گروه‌بندیِ منو)، `branding.py` (مهرِ لوگو) |
| **پرداخت و پیامک** | `payment_gateway.py`، `sms_service.py`، `sms_hook.py` |
| **منطقِ برنامه** | `manual_program.py`، `manual_ai.py`، `coach_templates.py`، `coach_profiles.py`، `pricing.py`، `suggestions.py` |
| **کتابخانهٔ حرکت‌ها و دستگاه‌ها** | `exercise_catalog.py`، `exercise_library_api.py`، `exercise_mine_api.py`، `exercise_match.py`، `equipment_catalog.py`، `equipment_scan.py`، `form_check.py` |
| **وب (قالب‌ها)** | `views_panel.py`، `templates/`، `context_processors.py`، `sitemaps.py`، `middleware_b2c.py`، `templatetags/chagher_insight_tags.py` (تگِ ردیابِ بازدید در `templates/app/base.html`) |
| **راه‌اندازی** | `apps.py` (تنظیمِ SQLite)، `checks.py` (بررسی‌های `check --deploy`) |
| **دستورهای مدیریتی** | `management/commands/` — `reclaim_expired_tokens` (⚠ زمان‌بندی خودکار ندارد؛ دستی اجرا می‌شود)، `seed_site_content`، `setup_mock_gateway`، `backfill_athlete_profiles` |
| **آزمون** | `tests/` — هر فایل یک موضوع (`test_*.py`) |

قاعده‌ها: توکن همیشه با `CustomUser.deduct_tokens/add_tokens` عوض می‌شود (نه مستقیم)؛ `LedgerEntry` ویرایش‌ناپذیر است؛ هر ویوی تازه باید دسترسیِ مناسب (`permissions.py`) و آزمون داشته باشد.
فایل‌های `*.bak-*` نسخه‌های پشتیبانِ قدیمی‌اند و کدِ فعال نیستند.
