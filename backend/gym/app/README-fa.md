# `gym/app` — اپِ اصلیِ چغر

مدل‌ها، API، ادمین، پرداخت، پیامک، برنامهٔ دستی، اسکن، فرم‌چک، پنلِ وب و سایتِ معرفی. فهرستِ کاملِ فایل‌ها: [`docs/FILES-fa.md`](../../../docs/FILES-fa.md).

| گروه | فایل‌ها |
|---|---|
| **مدل و دیتابیس** | `models.py` (همهٔ جدول‌ها)، `migrations/` |
| **API (ویو + مسیر)** | `urls.py`؛ `views.py` (احراز هویت، برنامه، PDF)، `views_extended.py` (خرید، تخفیف، برند، مشتری، محتوا)، `views_manual.py` (برنامهٔ دستی)، `views_scan.py` (اسکن)، `views_formcheck.py`، `views_b2c.py`، `views_coach.py`، `sms_views.py`، `sms_gateway.py`، `sms_webhook.py`، `ai_bridge.py` |
| **سریالایزر / دسترسی** | `serializers.py`، `permissions.py`، `throttling.py` |
| **ادمین** | `admin.py`، `admin_layout.py` (گروه‌بندیِ منو)، `branding.py` (مهرِ لوگو) |
| **پرداخت و پیامک** | `payment_gateway.py`، `sms_service.py`، `sms_hook.py` (کدِ ثبت‌نام + تأییدِ امن)، `sms_views.py` (ارسالِ کد)، `sms_gateway.py` (next-otp/mark-sent با کلید)، `sms_webhook.py` (فقط توسعه)، `otp_guard.py` (سقفِ نرخ، آی‌پیِ واقعی) |
| **امنیت** | `middleware_secure.py` (http⇒https برای `app.`/`my.`)؛ `sms_gateway.is_selftest` (تماسِ بازبینِ زنده در وضعیتِ «آخرین تماسِ گوشی» ثبت نمی‌شود)؛ ابزارهای سرور در `deploy/` (بازبینِ زنده، کلیدِ گیت‌وی با راهنمای https، برگشتِ chgsec و chgpolish با وصلهٔ معکوس (`chgsec-rollback.sh`، `chgpolish-rollback.sh`)، اصلاحِ X-Forwarded-Proto ِ nginx با کامنتِ فارسیِ map، `run_with_env_stdin.py` برای env ِ بی‌argv)؛ راهنمای کامل: [`docs/SECURITY-fa.md`](../../../docs/SECURITY-fa.md) |
| **منطقِ برنامه** | `manual_program.py`، `manual_ai.py`، `coach_templates.py`، `coach_profiles.py`، `pricing.py`، `suggestions.py` |
| **کتابخانهٔ حرکت‌ها و دستگاه‌ها** | `exercise_catalog.py`، `exercise_library_api.py`، `exercise_mine_api.py`، `exercise_match.py`، `equipment_catalog.py`، `equipment_scan.py`، `form_check.py` |
| **وب (قالب‌ها)** | `views_panel.py`، `templates/`، `context_processors.py`، `sitemaps.py`، `middleware_b2c.py`، `templatetags/chagher_insight_tags.py` (تگِ ردیابِ بازدید در `templates/app/base.html`) |
| **راه‌اندازی** | `apps.py` (تنظیمِ SQLite)، `checks.py` (بررسی‌های `check --deploy`) |
| **دستورهای مدیریتی** | `management/commands/` — `reclaim_expired_tokens` (⚠ زمان‌بندی خودکار ندارد؛ دستی اجرا می‌شود)، `seed_site_content`، `setup_mock_gateway`، `backfill_athlete_profiles` |
| **آزمون** | `tests/` — هر فایل یک موضوع (`test_*.py`) |

امنیتِ کدِ پیامکی: کد هرگز در پاسخِ API/لاگ نیست؛ هر شماره ۵ پیامک/ساعت، هر کد ۵ حدسِ غلط؛ next-otp با کلیدِ مشترکِ گوشی (در حالتِ نرم کدِ «فراموشیِ رمز» فقط با کلید؛ شماره‌های آزمونِ `0000…` هرگز به گوشی نمی‌روند)؛ کدِ اضطراری فقط با تأییدِ کارمند و حداقل ۸ نویسه. هر ویوی تازهٔ OTP باید از `otp_guard.check_send` و `sms_hook.verify_registration_code(…, ip=client_ip(request))` استفاده کند.

قاعده‌ها: توکن همیشه با `CustomUser.deduct_tokens/add_tokens` عوض می‌شود (نه مستقیم)؛ `LedgerEntry` ویرایش‌ناپذیر است؛ هر ویوی تازه باید دسترسیِ مناسب (`permissions.py`) و آزمون داشته باشد.
فایل‌های `*.bak-*` نسخه‌های پشتیبانِ قدیمی‌اند و کدِ فعال نیستند.

## پیامک: روش، sms.ir و انبوه (chgsms)

| فایل | کار |
|---|---|
| `models_sms.py` | جدول‌های تنظیمات، ارسالِ انبوه، دسته، گیرنده، لغو و گزارش (از `models.py` import می‌شوند) |
| `smsir.py` | کلاینتِ API ِ sms.ir و معنیِ فارسیِ کدها |
| `sms_provider.py` | کدِ ورود با روشِ انتخاب‌شده؛ وضعیتِ قالب (`read_template`)؛ «آزمایشِ اتصال» و «پیامکِ آزمایشی» |
| `sms_bulk.py` + `management/commands/sms_worker.py` | موتور و کارگرِ پیامکِ انبوه |
| `sms_text.py`، `sms_crypto.py` | شماره و شمارِ بخش؛ رمزِ کلید |
| `sms_forms.py`، `admin_sms.py`، `templates/admin/app/sms*` | فرم‌ها و صفحه‌های ادمین |
| `sms_stats.py`، `admin_sms_dash.py`، `templates/sms/*`، `templates/admin/app/sms/*` | داشبوردِ پیامک (`/admin/sms/`): شمارش، نمودار، ردیف‌های پشتِ هر شمارش (`Scope`، برای صف و سقف `Scope.only`)، اکسل؛ `sms_stats` و `templates/sms` را پنلِ بازاریاب هم به کار می‌برد |
| `deploy/cheghar-sms-worker.*`، `install_sms_worker.sh`، `sms_worker_needed.py`، `chgsms-rollback.sh` | تایمر و برگشت |

روشِ قبلی (`sms_gateway.py`، `sms_service.py`، `SMSOutbox`، `SMSConfig`) دست‌نخورده است. آزمون: `app.tests.test_smsir`، `app.tests.test_sms_dash`. راهنما: `docs/SMS-fa.md`.
