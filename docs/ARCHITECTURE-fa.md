# معماریِ چغر (Chagher) — راهنمای توسعه‌دهنده

این سند می‌گوید چغر از چه ساخته شده، یک درخواست چطور در آن می‌گردد، داده کجا می‌رود و **برای هر تغییر کدام فایل‌ها را باید باز کرد**.
جزئیاتِ هر فایل در [`FILES-fa.md`](FILES-fa.md) است و داخلِ خودِ کدها هم برای هر فایل/کلاس/تابع توضیحِ فارسی نوشته شده.
هدف: بدونِ Claude Code هم بشود به پروژه خط اضافه کرد.

> فهرستِ تقسیمِ پوشه‌ها: `backend/gym/` سرورِ جنگو، `app/lib/` اپِ فلاتر، `frontend/web/` خروجیِ ساخته‌شدهٔ فلاتر، `deploy/` تنظیماتِ سرور، `dataset/` دادهٔ حرکت‌ها، `docs/` همین مستندات، `tools/` ابزارهای کمکی.

---

## ۱) چغر چیست؟

سامانه‌ای برای ساختِ **برنامهٔ ورزشی و غذایی** با دو دنیا در یک سرور:

| دنیا | کاربر | ورود | نمونه‌ها |
|---|---|---|---|
| **B2B (باشگاه)** | `coach` (مربی) و `gym_client` (مشتریِ باشگاه) | شمارهٔ موبایل + رمز؛ مشتری با «کدِ دسترسی» | تجهیزات و غذاهای باشگاه، کدِ دسترسی، برند، برنامه‌سازِ دستی، تمپلیت‌ها |
| **B2C (ورزشکارِ شخصی)** | `personal` | شمارهٔ موبایل + کدِ پیامکی | پروفایلِ ورزشکار، اسکنِ باشگاه با دوربین، بررسیِ فرمِ حرکت، برنامهٔ خودش |

«اقتصادِ توکنی»: هر برنامه/ویرایش/اسکن هزینهٔ **توکن** دارد؛ توکن با درگاهِ پرداخت یا کارت‌به‌کارت خریده می‌شود و هر حرکتِ مالی در **دفترِ حساب** (`LedgerEntry`) و حسابداریِ دوطرفه (`accounting`) ثبت می‌شود.

---

## ۲) نمودارِ کلی

```
                  ┌────────────────────────── مرورگر / گوشی ───────────────────────────┐
                  │  chagher.ir (سایتِ معرفی + ادمین)    panel.chagher.ir (اپِ فلاتر وب)   │
                  │  app.chagher.ir / my.chagher.ir (ورزشکارِ شخصی)   اپِ فلاتر (موبایل)   │
                  └───────────────────────────────┬──────────────────────────────────────┘
                                                  │ HTTPS
                          ┌───────────────────────▼───────────────────────┐
                          │ nginx (aaPanel)  zz-chagher.conf               │
                          │  /static/ /media/  ←  فایل‌ها مستقیم           │
                          │  panel.chagher.ir: /  ←  frontend/web (فلاتر)  │
                          │  بقیه  →  proxy  127.0.0.1:8001                │
                          └───────────────────────┬───────────────────────┘
                                                  │
                          ┌───────────────────────▼───────────────────────┐
                          │ gunicorn  (cheghar.service، کاربرِ www)        │
                          │   gym.wsgi → Django 5 + DRF                    │
                          │   middleware: CORS ▸ Security ▸ Session ▸      │
                          │     Common ▸ CSRF ▸ Auth ▸ Messages ▸          │
                          │     B2CHostMiddleware ▸ XFrame                 │
                          └───┬───────────┬───────────┬───────────┬───────┘
                              │           │           │           │
                     app (API، ادمین،  accounting   portfolio   ai_engine / pdf_generator
                     مدل‌ها، پنلِ وب)   (دفترِ دوطرفه) (رزومه/نمونه‌کار) (بسته‌های ساده، نه اپ)
                              │
                ┌─────────────┼────────────────────────────────────────────┐
                ▼             ▼                         ▼                  ▼
          SQLite          private_media/          ارائه‌دهنده‌های AI    درگاه‌های پرداخت
        db.sqlite3     (رسیدِ کارت‌به‌کارت)    (OpenAI-سازگار: ابری،   (زرین‌پال، آیدی‌پی،
                                               اولاما محلی، «شنونده»)   نکست‌پی، تستی)
                                                                          │
                  گوشیِ فرستندهٔ پیامک  ⇄  /api/next-otp  /api/mark-sent  (صفِ SMSOutbox)
```

- دیتابیس: **SQLite** (`backend/gym/db.sqlite3`)، با `timeout=20` و حالتِ WAL (در `app/apps.py`).
- کشِ جنگو: جدولِ دیتابیس (`django_cache_table`) — برای کدِ پیامکِ ثبت‌نام و وضعیتِ دستگاهِ پیامک.
- **Celery/Redis ندارد.** کارِ سنگین (تولیدِ برنامه) داخلِ همان درخواست انجام می‌شود (تا ۳۳۰ ثانیه). راهِ موازیِ «هر دو» با `ThreadPoolExecutor` در `ai_engine/ai_generator.py` آماده است ولی با `PARALLEL_BOTH = False` خاموش است.

---

## ۳) میزبان‌ها (دامنه‌ها)

| میزبان | چه چیزی می‌دهد |
|---|---|
| `chagher.ir`، `www.chagher.ir` | همه‌چیز از gunicorn: سایتِ معرفی، `/admin/`، `/api/`، `/team/`، `/portfolio/`، پنلِ وبِ `/panel/…` |
| `panel.chagher.ir` | ریشه = اپِ فلاتر (`frontend/web`)؛ مسیرهای `/api/`، `/panel/`، `/exercise/`، `/exercises/`، `/form-check/` به gunicorn |
| `app.chagher.ir` | لندینگِ ورزشکارِ شخصی (B2C) |
| `my.chagher.ir` | پنلِ ورزشکارِ شخصی؛ ریشه‌اش مستقیم به `/panel/` می‌رود |

تشخیصِ B2C/B2B را `app/middleware_b2c.py` (`B2CHostMiddleware`) از روی هدرِ Host انجام می‌دهد و `request.is_b2c` / `request.b2b_host` را می‌گذارد. فهرستِ میزبان‌ها در `gym/settings.py` (`B2C_HOSTS`، `B2C_PANEL_HOST`، `B2B_HOST`) است.

---

## ۴) بخش‌های بک‌اند

| پوشه | نقش |
|---|---|
| `backend/gym/gym/` | تنظیماتِ پروژه: `settings.py`، `settings_server.py` (تولید)، `urls.py`، `wsgi.py`، `asgi.py` |
| `backend/gym/app/` | **اپِ اصلی**: مدل‌ها (`models.py`)، API (`views*.py` + `urls.py`)، سریالایزرها، ادمین (`admin.py`)، پرداخت، پیامک، برنامهٔ دستی، اسکن، فرم‌چک، پنلِ وب، سایتِ معرفی |
| `backend/gym/accounting/` | حسابداریِ دوطرفه (سرفصل، شرکا، سالِ مالی، سند) فقط برای ادمین |
| `backend/gym/portfolio/` | رزومه و نمونه‌کارِ تیم (`/team/`, `/portfolio/`) |
| `backend/gym/ai_engine/` | تولید و ویرایشِ برنامه با هوش مصنوعی (پکیجِ ساده، بدونِ `__init__.py`) |
| `backend/gym/pdf_generator/` | ساختِ PDF با WeasyPrint و پشتیبانِ ReportLab |
| `backend/gym/static/`, `staticfiles_src/` | فایل‌های ایستا (`collectstatic` به `static/`) |
| `backend/gym/media/`, `private_media/` | رسانهٔ عمومی / فایل‌های خصوصی (رسید) — **در گیت نیست** |

### فایل‌های کلیدیِ `app/`

- `models.py` — همهٔ جدول‌ها. کاربر: `CustomUser` (شماره‌تلفن، `account_type`، `token_balance`).
- `views.py` — ثبت‌نام/ورود/رمز، دستگاه/غذا، تولید/ویرایش/PDF برنامه، کدِ اشتراک، و صفحه‌های سایت.
- `views_extended.py` — خرید توکن و پرداخت، کدِ تخفیف، برند، مشتریانِ باشگاه، درخواستِ توکن، محتوا.
- `views_manual.py`, `manual_program.py`, `manual_ai.py` — برنامهٔ دستی (بدون AI) و کمک‌های اختیاریِ AI.
- `views_scan.py`, `equipment_scan.py`, `equipment_catalog.py` — اسکنِ تجهیزات با عکس.
- `views_formcheck.py`, `form_check.py` — بررسیِ فرمِ حرکت.
- `views_b2c.py` — ورزشکارِ شخصی (پروفایل، وضعیت، قابلیت‌ها).
- `views_coach.py`, `coach_profiles.py`, `coach_templates.py` — ابزارهای مربی (ورزشکاران، صفِ تمدید، تمپلیت).
- `views_panel.py` + `templates/app/panel/*` — پنلِ وب (همان قابلیت‌ها در مرورگرِ گوشی).
- `payment_gateway.py` — درگاه‌ها؛ `sms_service.py`/`sms_hook.py`/`sms_gateway.py` — پیامک.
- `ai_bridge.py` — «پلِ شنونده» (کارگرِ محلی کارهای AI را از سرور می‌گیرد).
- `pricing.py` — قاعده‌های قیمت؛ `branding.py` — مهرِ برندِ لوگو؛ `permissions.py`/`throttling.py` — دسترسی و محدودیتِ نرخ.
- `admin.py`، `admin_layout.py` — ادمین و چیدمانِ گروه‌بندیِ منو.
- `checks.py` — بررسی‌های `manage.py check --deploy` (فونتِ PDF، پوشهٔ خصوصی، درگاهِ تستی).

---

## ۵) جریانِ یک درخواست (Request flow)

1. مرورگر/اپ به `https://chagher.ir/api/...` می‌رود؛ nginx آن را به `127.0.0.1:8001` پروکسی می‌کند (هدرهای `X-Forwarded-Proto` و `X-Real-IP` را می‌گذارد).
2. gunicorn (`gym.wsgi:application`) درخواست را به Django می‌دهد. زنجیرهٔ middleware (به ترتیبِ `settings.MIDDLEWARE`): CORS → Security → Session → Common → CSRF → Authentication → Messages → `B2CHostMiddleware` → XFrame.
3. `gym/urls.py` مسیر را می‌خواند: `/admin/`، `/api/` (⇒ `app/urls.py`)، `/api/docs/` (Swagger)، صفحه‌های سایت، `/panel/...`، `/team/...`.
4. در `/api/` احرازِ هویتِ DRF = **`TokenAuthentication`** (هدرِ `Authorization: Token <کلید>`)؛ پیش‌فرضِ دسترسی `IsAuthenticated`. نقش‌ها در `app/permissions.py` (`IsCoach`، `IsGymClient`، `IsCoachOrPersonal`). مسیرهای حساس `SensitiveScopedRateThrottle` دارند (`login` ۱۰/دقیقه، `password_reset` ۵/ساعت، `client_access` ۳۰/ساعت).
5. ویو (`views*.py`) ورودی را با **سریالایزر** (`serializers.py`) می‌سنجد، مدل‌ها را می‌خواند/می‌نویسد، در صورتِ نیاز توکن کم می‌کند و پاسخ JSON می‌دهد.
6. صفحه‌های وب (`/panel/…`) با **نشستِ Django** کار می‌کنند؛ اپِ فلاتر با `POST /panel/sso/` (توکن ⇒ نشستِ وب) آن‌ها را بدونِ فرمِ ورود باز می‌کند.

لاگ‌ها: `logs/gym.log` (چرخشی ۵×۵MB) + خروجیِ gunicorn در journalِ systemd.

---

## ۶) جریان‌های اصلیِ داده

### ۶.۱ ثبت‌نام و ورود
- ثبت‌نام: `POST /api/auth/send-register-code/` ⇒ کدِ ۴ رقمی در کش (`sms_hook.issue_registration_code`) و در صفِ `SMSOutbox` ⇒ **گوشیِ فرستنده** با `GET /api/next-otp` کد را برمی‌دارد، پیامک می‌زند و `mark-sent` می‌زند ⇒ `POST /api/auth/register/` (یا `register-personal/`) کد را با `verify_registration_code` می‌سنجد و کاربر را می‌سازد.
- ورود: `POST /api/auth/login/` ⇒ توکنِ DRF + `account_type`. بازیابیِ رمز: OTP پیامکی (`PasswordResetOTP`).
- مشتریِ باشگاه: `POST /api/client-access/` با «کدِ دسترسی» (دائمی یا زمان‌دار) که مربی در `GymClient` ساخته.

### ۶.۲ تولیدِ برنامه با هوش مصنوعی
`GenerateProgramView` (`views.py`) ⇒ هزینه (`PlatformSettings` و `PricingRule`) ⇒ کسرِ توکن (`CustomUser.deduct_tokens`) ⇒ `ai_engine.generate_program` ⇒ زنجیرهٔ **ارائه‌دهنده‌ها** (`APIConfig` به ترتیبِ اولویت؛ شکست ⇒ بعدی؛ تطبیقِ خودکارِ پارامترِ مدل) ⇒ ذخیرهٔ `ClientProgram` + مصرفِ AI (`AIUsageLog.record`، `ClientProgram.record_ai_usage`) + ردیفِ `LedgerEntry.record`. اگر همهٔ ارائه‌دهنده‌ها شکست بخورند توکن برمی‌گردد. ویرایش (`EditProgramView`) همین مسیر را با `edit_engine` دارد.
- «شنونده»: اگر ارائه‌دهنده از نوعِ listener باشد، کار در `AIJob` می‌ماند و کارگرِ محلی از `/api/ai-bridge/claim|heartbeat|result|fail` آن را می‌گیرد (`ai_bridge.py`).

### ۶.۳ برنامهٔ دستی (بدونِ AI)
`ManualProgramView` ⇒ اعتبارسنجیِ جلسه‌ها (`manual_program._clean_exercise`) ⇒ اولین برنامه رایگان، بعدی ۲۵ توکن (تنظیماتِ `PlatformSettings`) ⇒ `ClientProgram(source='manual')` ⇒ PDF. تغذیه می‌تواند دستی یا با «درخواستِ سریع/محاسبهٔ هوشمند» (`manual_ai.py`) باشد؛ شکست ⇒ بازگشتِ توکن.

### ۶.۴ خرید توکن و پرداخت
`PurchaseTokenView` ⇒ `TokenPurchase`. دو روش:
- **درگاه**: `PaymentGateway` (`app/payment_gateway.py`، کلاسِ هر درگاه از `BaseGateway`) ⇒ `payment_url`؛ بازگشت از درگاه `PaymentCallbackView` ⇒ **verify مستقیم با درگاه** ⇒ `_complete_purchase` (idempotent) ⇒ توکن + دفتر.
- **کارت‌به‌کارت**: سفارش `awaiting_receipt`؛ کاربر رسید را بالا می‌دهد (در `private_media`)؛ ادمین در `TokenPurchaseAdmin` اکشنِ «تأیید رسید» را می‌زند ⇒ تنها همین‌جا توکن آزاد می‌شود.
- درگاهِ **تستی** (`mock`) فقط وقتی `ALLOW_MOCK_PAYMENT_GATEWAY` روشن باشد کار می‌کند.

### ۶.۵ حسابداری
`accounting` جدا از دفترِ توکنی است: `services.import_payments` خریدهای پرداخت‌شده را به **سندِ حسابداری** (`JournalEntry` + `JournalLine`) تبدیل می‌کند. سندِ «قطعی» غیرقابلِ تغییر است (در مدل و با تریگرِ SQLite در `accounting/db.py`)؛ اصلاح = سندِ برگشتی. بستنِ سال سود را بینِ شرکا تقسیم می‌کند.

### ۶.۵.۱ PDF
`pdf_generator/pdf_gen.py`: متنِ برنامه تجزیه می‌شود ⇒ HTML ⇒ **WeasyPrint**؛ اگر نبود/خطا داد ⇒ **ReportLab** (با `arabic-reshaper` + `python-bidi`). لوگوی چغر و لوگوی باشگاه بالای صفحه می‌آیند؛ هر حرکت لینکِ `/exercise/<id>/` دارد.

### ۶.۶ اسکنِ تجهیزات و فرم‌چک
عکس/فریم ⇒ مدلِ بینایی با `ai_engine.call_model` ⇒ نتیجه در `EquipmentScan*` / `FormCheck*` ⇒ کسرِ توکن در پایان؛ شکست ⇒ بازگشت.

---

## ۷) مدلِ داده (خلاصه)

```
CustomUser ─┬─ GymBrand (۱:۱، کیفِ توکنِ مشترک)
            ├─ Equipment, EquipmentCategory, Meal
            ├─ ClientProgram ── AIUsageLog
            ├─ GymClient (gym_owner=مربی، client_user=حسابِ مشتری) ── TokenRequest
            ├─ TokenPurchase ── CardPaymentAccount / PaymentGatewayConfig
            ├─ LedgerEntry (دفترِ توکنی؛ فقط‌افزودنی)
            ├─ AthleteProfile (ورزشکارِ شخصی/پروفایلِ مربی)
            └─ CoachTemplate (owner خالی = عمومی)
ProgramShareCode → ClientProgram          DiscountCode ── DiscountCodeUsage
ExerciseLibrary ── ExerciseAlias, UnmatchedExercise        EquipmentCatalog
EquipmentScan ── EquipmentScanPhoto / EquipmentScanItem    FormCheckSession ── FormCheckFrame
APIConfig (زنجیرهٔ AI) ── AIJob (صفِ شنونده)               PlatformSettings / PricingRule (تک‌ردیفی/قاعده‌ها)
SMSConfig, SMSOutbox, PasswordResetOTP                      HomePage, BlogPost, ContactMessage, TeamMember, Feature
(accounting)  Account ─ Partner ─ FiscalYear ─ JournalEntry ─ JournalLine ─ AccountingSettings
(portfolio)   TeamMember ◂ SocialLink/Experience/Education/Certification/Skill/LanguageSkill/Award
              PortfolioProject ─ ProjectMember / ProjectImage ─ PortfolioCategory
```

قاعده‌های مهم: `LedgerEntry` ویرایش/حذف‌ناپذیر است؛ سندِ قطعیِ حسابداری تغییرناپذیر است؛ همیشه فقط یک `HomePage`/`PaymentGatewayConfig`/`SMSConfig`/`PlatformSettings`/`CardPaymentAccount` فعال است (`save()` بقیه را غیرفعال می‌کند).

---

## ۸) کارهای پس‌زمینه و زمان‌بندی

| چه | کجا | هر چند وقت |
|---|---|---|
| نگهبانِ سلامت (`chagher-watchdog.sh`) | cron ِ root | هر ۲ دقیقه — اگر `:8001` پاسخ نداد سرویس را ری‌استارت می‌کند |
| بکاپِ شبانه (`chagher-backup.sh`) | cron ِ root | ۰۳:۳۰ — دیتابیس (backupِ امنِ sqlite) + کد + تنظیمات؛ ۷ نسخهٔ آخر |
| آینه‌کردنِ سرور به GitHub (`chagher-git-autopush.sh`) | تایمرِ سرور | هر ۶ ساعت |
| بازگشتِ توکنِ رزروشدهٔ منقضی | `manage.py reclaim_expired_tokens` | روزی یک بار (cron؛ مهلت از `PlatformSettings`) |
| تولیدِ موازیِ برنامه (خاموش: `PARALLEL_BOTH=False`) | `ThreadPoolExecutor` داخلِ درخواست | هنگامِ تولیدِ «هر دو» (در صورتِ روشن‌شدن) |
| ارسالِ پیامک | گوشیِ فرستنده، polling روی `/api/next-otp` | پیوسته |

---

## ۹) اپِ فلاتر (`app/lib`)

```
main.dart ▸ SessionBootstrap ▸ (نشست؟) ┬─ Dashboard (مربی)            ← dashboard/, sidbar/, pages/, coach_tools/
                                        ├─ VarzeshkarSide (مشتریِ باشگاه) ← varzeshkar_side/input.dart
                                        └─ AuthChoicePage ▸ AuthPage       ← rigester-login/
```
- **نشست**: `core/session/*` — توکن/شماره/نوعِ نشست در `SharedPreferences` (روی وب localStorage).
- **تماس با سرور**: `rigester-login/token_manegment.dart` (`ApiService` — GET/POST/PUT/PATCH/DELETE، آپلود، لاگ، استخراجِ خطا) + `core/network/server_endpoints.dart` (**همهٔ مسیرها فقط اینجا**) + `core/network/api_config.dart` (آدرسِ پایه) + `core/network/athlete_api.dart` (پنلِ ورزشکار).
- **صفحه‌های مربی**: `dashboard/dashboard.dart` قابِ اصلی؛ `sidbar/sidbar.dart` ناوبری و پروفایلِ باشگاه؛ `pages/*` (برنامهٔ جدید با AI، دستگاه‌ها، خرید توکن، تاریخچه، دستورالعمل، راهنما، کدِ یک‌بارمصرف)؛ `coach_tools/*` (برنامه‌سازِ دستی، کتابخانهٔ حرکت‌ها، تمپلیت‌ها، ورزشکارها، صفِ تمدید).
- **واکنش‌گرا**: `responsive.dart` + کلاس‌های `_…Sizes` در هر صفحه.
- **تم/رنگ**: `colors.dart` و `theme/app_theme.dart`.
- **پلتفرم**: `core/platform/` برای ذخیره/باز کردنِ PDF و بازکردنِ آدرس (با conditional import: وب یا موبایل/دسکتاپ).
- وابستگی‌ها (`pubspec.yaml`): `http`، `image_picker`، `shared_preferences`، `path_provider`، `open_filex`/`open_file`.
- ساختِ وب: `flutter build web` ⇒ محتوای `build/web` را در `frontend/web/` بگذارید (panel.chagher.ir از همان‌جا سرو می‌شود).

---

## ۱۰) سرور و استقرار

- کد روی سرور: `/www/wwwroot/Cheghar` (**منبعِ حقیقت**). سرویس: `cheghar.service` (gunicorn، ۲ worker × ۴ thread، `--preload`، timeout ۳۳۰، کاربرِ `www`، `127.0.0.1:8001`).
- تنظیمات: `DJANGO_SETTINGS_MODULE=gym.settings_server`؛ رمزها و متغیرها در `/etc/cheghar/cheghar.env` (فقط root؛ **هرگز در گیت نیست**).
- nginx (aaPanel): `/www/server/panel/vhost/nginx/zz-chagher.conf` (+ `zz-chagher-ip.conf`) و `/www/server/nginx/conf/chagher-proxy.conf`. پیشوندِ `zz-` یعنی tamouz.studio پیش‌فرضِ ۴۴۳ بماند.
- گواهی: Let's Encrypt (`/etc/letsencrypt`)، تمدید با webroot ‏`/var/www/html`.
- بکاپ: `/root/backups/chagher-<تاریخ>/` (db.sqlite3، code.tar.gz، config.tar.gz، crontab). بکاپِ دستی پیش از migration: با API ِ backupِ sqlite بگیرید و نامش را `chg_<کلید>-<تاریخ>` بگذارید (نه پیشوندِ `chagher-` که پاک‌کنِ شبانه می‌شمارد).
- گیت: `maniuzqqz/chagher`؛ `/usr/local/bin/chagher-git-autopush.sh` سرور را به مخزن آینه می‌کند و تغییراتِ مستقیمِ `app/` و فایل‌های متنیِ ریشه را که مالک در GitHub زده اول به سرور می‌آورد. `deploy/` و `README.md` ریشه را همین اسکریپت می‌نویسد (دستی ویرایش نکنید).
- دستورهای رایج (روی سرور):

```bash
cd /www/wwwroot/Cheghar/backend/gym
sudo -u www venv/bin/python manage.py check            # بررسیِ تنظیمات
sudo -u www venv/bin/python manage.py test app accounting portfolio   # آزمون‌ها
sudo -u www venv/bin/python manage.py migrate          # بعد از بکاپ!
sudo -u www venv/bin/python manage.py collectstatic --noinput
systemctl restart cheghar.service                      # بعد از تغییرِ پایتون
journalctl -u cheghar.service -n 100 --no-pager        # لاگ
tail -f /www/wwwroot/Cheghar/backend/gym/logs/gym.log
```

⚠ تغییرِ فقط‌کامنت/مستندات نیازی به ری‌استارت ندارد؛ تغییرِ کد دارد. قبل از هر `migrate` بکاپِ دیتابیس بگیرید (کاربرانِ واقعی دارد).

---

## ۱۱) متغیرهای محیطی (فقط نام‌ها)

`DJANGO_SETTINGS_MODULE`، `DJANGO_DEBUG`، `DJANGO_SECRET_KEY`، `DJANGO_CSRF_TRUSTED_ORIGINS`، `DJANGO_CORS_ALLOWED_ORIGINS`، `DJANGO_SCRIPT_NAME`، `DJANGO_PRIVATE_MEDIA_ROOT`، `DJANGO_ALLOW_MOCK_GATEWAY`، `GYM_PDF_FONT_PATH`، `B2C_HOSTS`، `B2C_PANEL_HOST`، `B2B_HOST`، `PUBLIC_BASE_URL`، `SMS_RETURN_CODE_IN_RESPONSE`، `SMS_CODE_TTL`، `SMS_HOOK_URL`، `SMS_HOOK_TIMEOUT`، `SMS_EMERGENCY_CODE`، `DISABLE_API_THROTTLING` (فقط آزمون).
تنظیماتِ هر کدام در `gym/settings.py` و `gym/settings_server.py` توضیح داده شده؛ مقدارِ واقعی را در مخزن ننویسید.

---

## ۱۲) «اگر خواستید X را عوض کنید ⇒ این فایل‌ها»

| می‌خواهم… | فایل‌ها |
|---|---|
| یک endpoint ِ API ِ تازه | `app/views*.py` (ویو) ⇒ `app/serializers.py` (در صورتِ نیاز) ⇒ `app/urls.py` (مسیر) ⇒ آزمون در `app/tests/` ⇒ در فلاتر `core/network/server_endpoints.dart` |
| یک فیلد/جدولِ تازه | `app/models.py` ⇒ `python manage.py makemigrations app` ⇒ **بکاپ** ⇒ `migrate` ⇒ ادمین `app/admin.py` ⇒ سریالایزر |
| قیمتِ هر کار (توکن) | ادمین ⇒ «تنظیمات سراسری» و «قاعده‌های قیمت» (`PlatformSettings`/`PricingRule`)؛ منطق در `app/pricing.py` |
| سهمیهٔ برنامهٔ رایگان | ادمین ⇒ تنظیمات سراسری؛ کد: `PlatformSettings` در `app/models.py`، `app/views_manual.py`، `app/views.py` |
| پرامپتِ هوش مصنوعی / ساختارِ خروجی | `ai_engine/ai_generator.py` (`_build_prompt`، `_meal_format_for_part`) و `ai_engine/edit_engine.py` |
| اضافه‌کردنِ ارائه‌دهندهٔ AI | ادمین ⇒ «ارائه‌دهنده‌های هوش مصنوعی»؛ کد: `APIConfig` در `models.py` و `build_client`/`call_model` در `ai_generator.py` |
| ظاهر/چیدمانِ PDF | `pdf_generator/pdf_gen.py` (`_build_html`, `_build_reportlab_pdf`, CSS داخلِ همان) |
| درگاهِ پرداختِ تازه | `app/payment_gateway.py` (کلاسِ جدید از `BaseGateway` و ثبت در `PaymentGateway`) + نوعِ درگاه در `PaymentGatewayConfig.GATEWAY_CHOICES` (`app/models.py`) |
| سرویسِ پیامکِ تازه | `app/sms_service.py` (کلاسِ جدید از `BaseSMSService`) و `SMSConfig` |
| متنِ پیامک / طولِ کد / مهلت | `app/sms_hook.py`، `SMS_CODE_TTL`، `SMSConfig` در ادمین |
| ثبت‌نام/ورود/رمز | `app/views.py` (Register/Login/PasswordReset)، `app/serializers.py`، `app/sms_hook.py` |
| کدِ دسترسیِ مشتریِ باشگاه | `GymClient` در `models.py`، `ClientAccessView` در `views_extended.py` |
| محدودیتِ نرخِ (throttle) | `gym/settings.py` (`DEFAULT_THROTTLE_RATES`) و `app/throttling.py` |
| میزبان‌های B2B/B2C | `gym/settings.py`، `app/middleware_b2c.py`، nginx (`deploy/zz-chagher.conf`) |
| صفحه‌های سایتِ معرفی | `app/templates/app/*.html`، `app/views.py` (`home_page`…)، محتوا از ادمین (HomePage/Feature/BlogPost) |
| پنلِ وبِ ورزشکار | `app/views_panel.py`، `app/templates/app/panel/*` |
| سایتِ رزومه/نمونه‌کار | `portfolio/` (`models.py`, `views.py`, `templates/portfolio/*`, `admin.py`) |
| حسابداری / گزارش‌ها | `accounting/services.py` (ثبت)، `reports.py`، `views.py`، `admin.py`، `forms.py`، قالب‌ها `accounting/templates/…` |
| سرفصل‌های پیش‌فرضِ حسابداری | `accounting/seed.py` (`CHART`) |
| منوی ادمین (گروه‌بندی) | `app/admin_layout.py` |
| کتابخانهٔ حرکت‌ها (واردکردن) | `app/exercise_library_api.py`، `dataset/`، `app/exercise_match.py` (تطبیقِ نام) |
| اسکنِ تجهیزات/فرم‌چک | `app/equipment_scan.py`, `app/views_scan.py` / `app/form_check.py`, `app/views_formcheck.py` |
| لاگ | `gym/settings.py` (`LOGGING`) |
| تنظیماتِ تولید | `gym/settings_server.py` + `/etc/cheghar/cheghar.env` |
| یک صفحهٔ تازه در اپِ مربی | `app/lib/pages/` (صفحه) ⇒ `sidbar/sidbar.dart` (`DashboardPage` + آیتمِ منو) ⇒ `dashboard/dashboard.dart` (`_pageFor`) |
| یک تماسِ API تازه در فلاتر | مسیر در `core/network/server_endpoints.dart` ⇒ تماس با `ApiService` (`rigester-login/token_manegment.dart`) یا `AthleteApi` / `CoachToolsApi` |
| رنگ و ظاهرِ کلی اپ | `app/lib/colors.dart`، `theme/app_theme.dart` |
| آدرسِ سرورِ اپ | `core/network/api_config.dart` |
| ابزارهای مربی (برنامه‌سازِ دستی…) | `app/lib/coach_tools/` (پوشهٔ `pages`، `widgets`، `models`، `data`) |
| فرمِ ساختِ برنامهٔ AI | `app/lib/pages/new_program.dart` |
| پنلِ مشتریِ باشگاه | `app/lib/varzeshkar_side/input.dart` |
| استقرارِ وب | `flutter build web` ⇒ `frontend/web/`؛ nginx: `deploy/zz-chagher.conf` |

---

## ۱۳) آزمون‌ها

- بک‌اند: `python manage.py test app accounting portfolio` (آزمون‌ها آفلاین‌اند: AI، PDF و درگاه mock می‌شوند؛ rate-limit خاموش است). پوشهٔ `app/tests/` هر موضوع یک فایل `test_*.py` دارد؛ `accounting/tests.py` و `portfolio/tests.py` برای آن اپ‌ها.
- ⚠ چند آزمونِ قدیمی از پیش شکست‌خورده بودند (محیطِ سرور)؛ پیش از تغییر، وضعیتِ پایه را ثبت کنید.
- فلاتر: `flutter analyze` و `flutter test`.

---

## ۱۴) قاعده‌های مستندنویسی (برای هر تغییر)

- هر فایلِ جدید: سرِ فایل توضیحِ فارسیِ کوتاه (کار، کلاس‌ها/تابع‌های اصلی، چه کسی صدایش می‌زند)؛ هر کلاس/تابع/متد: docstring (پایتون) یا `///` (Dart).
- بعد از تغییر: `python tools/gen_files_doc.py` فهرستِ `docs/FILES-fa.md` را از روی توضیحِ سرِ فایل‌ها بازمی‌سازد.
- اگر فقط توضیح عوض کردید: `python tools/check_comments_only.py --git HEAD` ثابت می‌کند رفتارِ کد تغییر نکرده است.
- پیشرفتِ مستندسازی: [`DOCS-PROGRESS.md`](DOCS-PROGRESS.md).
