# معماریِ چغر (Chagher) — راهنمای توسعه‌دهنده

این سند می‌گوید چغر از چه ساخته شده، یک درخواست چطور در آن می‌گردد، داده کجا می‌رود و **برای هر تغییر کدام فایل‌ها را باید باز کرد**.
جزئیاتِ هر فایل در [`FILES-fa.md`](FILES-fa.md) است و داخلِ خودِ کدها هم برای هر فایل/کلاس/تابع توضیحِ فارسی نوشته شده.
هدف: بدونِ Claude Code هم بشود به پروژه خط اضافه کرد.

> فهرستِ تقسیمِ پوشه‌ها: `backend/gym/` سرورِ جنگو، `app/lib/` اپِ فلاتر (و `app/test/` آزمون‌هایش)، `frontend/web/` خروجیِ ساخته‌شدهٔ فلاتر، `deploy/` تنظیماتِ سرور، `dataset/` دادهٔ حرکت‌ها، `docs/` همین مستندات، `tools/` ابزارهای کمکی.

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
- **بازدیدِ اولِ هر مرورگر یک بازدیدکننده است** (nm_insight ۱٫۱٫۵): ردیاب شناسه را پیش از اولین درخواست خودش می‌سازد؛ `/favicon.ico` به لوگوی سایت ریدایرکت می‌شود (در `gym/urls.py`).
- **Celery ندارد.** (ردیسِ سرور فقط صفِ سبکِ «کنترل بازدید» را نگه می‌دارد: دیتابیسِ ۶، پیشوندِ `chg:insight:`؛ چغر بدونِ آن هم کار می‌کند.) کارِ سنگین (تولیدِ برنامه) داخلِ همان درخواست انجام می‌شود (تا ۳۳۰ ثانیه). راهِ موازیِ «هر دو» با `ThreadPoolExecutor` در `ai_engine/ai_generator.py` آماده است ولی با `PARALLEL_BOTH = False` خاموش است.

---

## ۳) میزبان‌ها (دامنه‌ها)

| میزبان | چه چیزی می‌دهد |
|---|---|
| `chagher.ir`، `www.chagher.ir` | تقریباً همه‌چیز از gunicorn: سایتِ معرفی، `/admin/`، `/api/`، `/team/`، `/portfolio/`، پنلِ وبِ `/panel/…`. استثناها را خودِ nginx می‌دهد: `/static/` و `/media/` (فایلِ مستقیم)، `/chagherpanel/` (کپیِ قدیمیِ وبِ فلاتر از `frontend/web`)، `/healthz` (فقط روی پورتِ ۸۰) و `/chagher/…` (ریدایرکتِ ۳۰۱ به ریشه) |
| `panel.chagher.ir` | ریشه = اپِ فلاتر (`frontend/web`)؛ مسیرهای `/api/`، `/panel/`، `/exercise/`، `/exercises/`، `/form-check/` به gunicorn |
| `app.chagher.ir` | لندینگِ ورزشکارِ شخصی (B2C) |
| `my.chagher.ir` | پنلِ ورزشکارِ شخصی؛ ریشه‌اش مستقیم به `/panel/` می‌رود |

تشخیصِ B2C/B2B را `app/middleware_b2c.py` (`B2CHostMiddleware`) از روی هدرِ Host انجام می‌دهد و `request.is_b2c` / `request.b2b_host` را می‌گذارد. فهرستِ میزبان‌ها در `gym/settings.py` (`B2C_HOSTS`، `B2C_PANEL_HOST`، `B2B_HOST`) است.

### ۳.۱ نکته‌های حساسِ nginx (پیش از ویرایشِ vhost بخوانید)

فایل‌ها: `zz-chagher.conf` (سه گروه میزبان: chagher.ir/www، app/my، panel) و `zz-chagher-ip.conf` (آی‌پیِ سرور)؛ نسخهٔ کپی‌شان در `deploy/` است (آن پوشه را اسکریپتِ autopush می‌نویسد، دستی ویرایش نکنید). تغییرِ vhost با `nginx -t` و سپس reload اعمال می‌شود؛ به کدِ Django ربطی ندارد.

1. **مسیرِ `next-otp` / `mark-sent` عمداً جدا و پیش از ریدایرکت‌هاست.** در `zz-chagher.conf` (هر دو بلوکِ `:80` و `:443` ِ chagher.ir) و در `zz-chagher-ip.conf` یک `location ~ ^/(?:chagher/)?api/(next-otp|mark-sent)/?$` هست که مستقیم به gunicorn پروکسی می‌کند. دلیل: اپِ گوشیِ فرستندهٔ پیامک ریدایرکت (۳۰۱) را دنبال نمی‌کند؛ اگر این مسیر به https یا به ریشه ریدایرکت شود، `mark-sent` (POST) هرگز نمی‌رسد و همان پیامک دوباره و دوباره فرستاده می‌شود. این location را حذف نکنید، آن را زیرِ `location /` نبرید و پیشوندِ اختیاریِ قدیمیِ `/chagher/` را هم نگه دارید (گوشی هنوز می‌تواند `http://<آی‌پی>/chagher/api/next-otp` را بخواند؛ روی آی‌پی فقط همین دو مسیر جواب مستقیم می‌گیرند و بقیهٔ `/chagher/…` به دامنه ریدایرکت می‌شوند).
2. **`/chagher/` پیشوندِ قدیمی است.** روی chagher.ir و app/my با `rewrite … permanent` به ریشه می‌رود (لینک‌های چاپ‌شدهٔ قدیمی)؛ روی panel.chagher.ir برعکس به gunicorn پروکسی می‌شود. در `settings_server.py` `FORCE_SCRIPT_NAME` عمداً خالی است.
3. **`/chagherpanel/`** (فقط روی chagher.ir:443) نسخهٔ قدیمیِ وبِ فلاتر را از `/www/wwwroot/Cheghar/frontend/web` سرو می‌کند؛ مسیرِ فعلیِ پنل همان panel.chagher.ir است.
4. **`/healthz`** (فقط پورتِ ۸۰ ِ chagher.ir) را خودِ nginx جواب می‌دهد (`ok-direct`) و سلامتِ gunicorn را نمی‌سنجد؛ آن کار را نگهبانِ سرور (`chagher-watchdog.sh`) می‌کند.
5. پورتِ ۸۰ ِ chagher.ir هر درخواست را به https ریدایرکت می‌کند، مگر یکی از استثناهای بالا باشد. (chgpolish ۱۴۰۵/۰۹/۲۸: `map` ِ `$chagher_need_https` حالا روی «`$realip_remote_addr:$http_x_forwarded_proto`» است؛ هدرِ `X-Forwarded-Proto: https` فقط از سرورِ قبلی ‎185.239.3.189‎ پذیرفته می‌شود و هدرِ فرستادهٔ کلاینت دیگر ریدایرکت را دور نمی‌زند. نصب/برگشت: `backend/gym/app/deploy/chgpolish-nginx-xfp.sh`.)
6. `set_real_ip_from 185.239.3.189`: آی‌پیِ سرورِ قبلی؛ وقتی آن سرور درخواست را پروکسی می‌کرد، `X-Real-IP` ش پذیرفته می‌شد (باقیِ دورانِ انتقالِ DNS؛ بی‌ضرر).
7. `proxy_read_timeout 330s` برای تولیدِ برنامهٔ AI است و باید با `--timeout` ِ gunicorn (۳۳۰) هم‌خوان بماند؛ `client_max_body_size 25m` برای عکسِ اسکن/رسید.
8. `/static/` و `/media/` با `alias` مستقیم از دیسک سرو می‌شوند؛ `private_media/` (رسیدها) هرگز در nginx نیست و فقط از راهِ Django با احراز هویت داده می‌شود.

---

## ۴) بخش‌های بک‌اند

| پوشه | نقش |
|---|---|
| `backend/gym/gym/` | تنظیماتِ پروژه: `settings.py`، `settings_server.py` (تولید)، `urls.py`، `wsgi.py`، `asgi.py` |
| `backend/gym/app/` | **اپِ اصلی**: مدل‌ها (`models.py`)، API (`views*.py` + `urls.py`)، سریالایزرها، ادمین (`admin.py`)، پرداخت، پیامک، برنامهٔ دستی، اسکن، فرم‌چک، پنلِ وب، سایتِ معرفی |
| `backend/gym/accounting/` | حسابداریِ دوطرفه (سرفصل، شرکا، سالِ مالی، سند) فقط برای ادمین |
| `backend/gym/portfolio/` | رزومه و نمونه‌کارِ تیم (`/team/`, `/portfolio/`) |
| `backend/gym/chagher_insight/` | اتصالِ چغر به بستهٔ `nm_insight` («کنترل بازدید و بازخورد مارکتینگ» در ادمین): هویتِ دستگاهِ اپ، رویدادهای ثبت‌نام/ورود/سفارش/خرید، آداپتورها، تنظیمِ اولیه، تایمرهای systemd — بخشِ ۱۵ |
| `backend/gym/field_marketing/` | بازاریابانِ میدانی: حسابِ بازاریاب (کمیسیون، دستمزدِ هر مشتری، ماتریسِ دسترسی)، پنلِ جدای `/marketer/`، لینک و QR ِ ارجاع (`/m/<کد>/`)، دفترِ تغییرات، صفِ تعارض، برنامهٔ مارکتینگ، درآمد و گزارش — بخشِ ۱۶ |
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
- `payment_gateway.py` — درگاه‌ها؛ `sms_service.py`/`sms_hook.py`/`sms_gateway.py` — پیامک (روشِ قبلی)؛ `sms_provider.py`، `smsir.py`، `sms_bulk.py`، `models_sms.py`، `admin_sms.py` — انتخابِ روش، sms.ir و پیامکِ انبوه؛ `sms_stats.py`، `admin_sms_dash.py` — داشبوردِ پیامک (بخشِ ۱۷).
- `ai_bridge.py` — «پلِ شنونده» (کارگرِ محلی کارهای AI را از سرور می‌گیرد).
- `pricing.py` — قاعده‌های قیمت؛ `branding.py` — مهرِ برندِ لوگو؛ `permissions.py`/`throttling.py` — دسترسی و محدودیتِ نرخ.
- `admin.py`، `admin_layout.py` — ادمین و چیدمانِ گروه‌بندیِ منو.
- `checks.py` — بررسی‌های `manage.py check --deploy` (فونتِ PDF، پوشهٔ خصوصی، درگاهِ تستی).

---

## ۵) جریانِ یک درخواست (Request flow)

1. مرورگر/اپ به `https://chagher.ir/api/...` می‌رود؛ nginx آن را به `127.0.0.1:8001` پروکسی می‌کند (هدرهای `X-Forwarded-Proto` و `X-Real-IP` را می‌گذارد).
2. gunicorn (`gym.wsgi:application`) درخواست را به Django می‌دهد. زنجیرهٔ middleware (به ترتیبِ `settings.MIDDLEWARE`): `ForceHttpsMiddleware` (فقط روی سرور؛ http ⇒ https برای `app.`/`my.`) → CORS → Security → Session → Common → CSRF → Authentication → Messages → `B2CHostMiddleware` → XFrame → `ChagherInsightMiddleware` (ثبتِ بازدید؛ بدونِ دیتابیس، بخشِ ۱۵).
3. `gym/urls.py` مسیر را می‌خواند: `/admin/`، `/api/` (⇒ `app/urls.py`)، `/api/docs/` (Swagger)، صفحه‌های سایت، `/panel/...`، `/team/...`.
4. در `/api/` احرازِ هویتِ DRF = **`TokenAuthentication`** (هدرِ `Authorization: Token <کلید>`)؛ پیش‌فرضِ دسترسی `IsAuthenticated`. نقش‌ها در `app/permissions.py` (`IsCoach`، `IsGymClient`، `IsCoachOrPersonal`). مسیرهای حساس `SensitiveScopedRateThrottle` دارند (`login` ۱۰/دقیقه، `password_reset` ۵/ساعت، `client_access` ۳۰/ساعت).
5. ویو (`views*.py`) ورودی را با **سریالایزر** (`serializers.py`) می‌سنجد، مدل‌ها را می‌خواند/می‌نویسد، در صورتِ نیاز توکن کم می‌کند و پاسخ JSON می‌دهد.
6. صفحه‌های وب (`/panel/…`) با **نشستِ Django** کار می‌کنند؛ اپِ فلاتر با `POST /panel/sso/` (توکن ⇒ نشستِ وب) آن‌ها را بدونِ فرمِ ورود باز می‌کند.

لاگ‌ها: `logs/gym.log` (چرخشی ۵×۵MB) + خروجیِ gunicorn در journalِ systemd.

---

## ۶) جریان‌های اصلیِ داده

### ۶.۱ ثبت‌نام و ورود
- ثبت‌نام: `POST /api/auth/send-register-code/` ⇒ سقفِ نرخِ هر شماره/آی‌پی (`otp_guard.check_send`؛ ۴۲۹ اگر پر باشد) ⇒ کدِ ۴ رقمی در کش (`sms_hook.issue_registration_code`) و در صفِ `SMSOutbox` ⇒ **گوشیِ فرستنده** با `GET /api/next-otp` کد را برمی‌دارد (با کلیدِ گیت‌وی؛ `sms_gateway.py`)، پیامک می‌زند و `mark-sent` می‌زند (کدِ ردیف پاک می‌شود) ⇒ `POST /api/auth/register/` (یا `register-personal/`) کد را با `verify_registration_code` می‌سنجد (۵ حدسِ غلط ⇒ کد باطل؛ سقفِ هر آی‌پی) و کاربر را می‌سازد. **کد هیچ‌وقت در پاسخِ API نیست و ابزارِ peek روی سرور ۴۰۴ است**؛ جزئیات و کلیدها: `docs/SECURITY-fa.md`.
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
| بازگشتِ توکنِ رزروشدهٔ منقضی | `manage.py reclaim_expired_tokens` | ⚠ **زمان‌بندی نشده**؛ فقط دستی (یا اکشنِ ادمین). مهلت: `PlatformSettings.pending_token_expiry_days` (پیش‌فرض ۳۰ روز) |
| تولیدِ موازیِ برنامه (خاموش: `PARALLEL_BOTH=False`) | `ThreadPoolExecutor` داخلِ درخواست | هنگامِ تولیدِ «هر دو» (در صورتِ روشن‌شدن) |
| پیامکِ انبوه (ارسالِ دسته‌ها، تحویل، اعتبار) | `cheghar-sms-worker.timer` ⇒ `manage.py sms_worker` (فقط وقتی کاری هست؛ `app/deploy/`) | هر دقیقه |
| ارسالِ پیامک | گوشیِ فرستنده، polling روی `/api/next-otp` | پیوسته |
| «کنترل بازدید»: انتقالِ صف به دیتابیس (`cheghar-insight-flush.timer`) | systemd، کاربرِ `www` | هر ۳۰ ثانیه |
| «کنترل بازدید»: هشدارِ تلگرام + یادآوریِ سفارش (`cheghar-insight-minutely.timer`) | systemd | هر دقیقه (هر دو پیش‌فرض خاموش) |
| «کنترل بازدید»: تحلیلِ رفتار + پاکسازی (`cheghar-insight-nightly.timer`) | systemd | هر شب ۰۳:۰۵ |
| بازاریابانِ میدانی: `fm_sync` (انتسابِ دیرهنگام + درآمدِ جاافتاده؛ `cheghar-fm-sync.timer`، chgfield2) | systemd | هر ۱۵ دقیقه |
| «کنترل بازدید»: پاک‌سازیِ دستیِ «بازدیدکنندهٔ شبح» (یک بار؛ `chagher_insight/deploy/ghost_cleanup.sh`، آزمایشی تا `--apply`؛ اول پشتیبانِ sqlite3-backup در `/root/backups/chg_lofix-<تاریخ>/`) | دستی، root ← کاربرِ `www` | یک بار (۱٫۱٫۵) |
| «کنترل بازدید»: پایگاهِ GeoIP — فایلِ **مشترک** `/var/lib/nm-insight-geoip/dbip-city-lite.mmdb` (NM + چغر + InstAI؛ چغر فقط می‌خواند)؛ تنها به‌روزرسانی‌کننده `nm-insight-geoip.timer` ِ سرور است | systemd | ماهی یک بار |

> ⚠ **بازگشتِ توکنِ رزروشده خودکار نیست.** روی سرور هیچ cron (کاربرِ root یا `/etc/cron.d`)، systemd timer یا کدِ دیگری `reclaim_expired_tokens` را صدا نمی‌زند (۱۴۰۵/۰۹/۱۱ وارسی شد). پس توکنِ رزروشدهٔ کدهای فعال‌نشده بعد از مهلت هم برنمی‌گردد، مگر مدیر دستور را اجرا کند یا در ادمینِ «مشتریانِ باشگاه» اکشنِ «بازگرداندن توکن‌های رزروشده به مربی» را بزند. متنِ راهنمای ادمین و `help_text` ِ فیلدِ مهلت («خودکار برمی‌گردند») بدونِ این زمان‌بندی دقیق نیست. برای خودکارشدن یک cron ِ روزانه بسازید (نمونه در docstringِ `app/management/commands/reclaim_expired_tokens.py`)؛ ساختنِ cron یک تصمیمِ عملیاتی است و در این مستندسازی انجام نشده.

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
- **رنگ و تم**: رنگ‌ها فقط در `colors.dart` (توکن‌های رنگ) تعریف می‌شوند و صفحه‌ها مستقیم از آن می‌خوانند. ⚠ `theme/app_theme.dart` (`buildAppTheme()`) نوشته شده ولی **به `MaterialApp` وصل نیست**: در `main.dart` فقط `debugShowCheckedModeBanner`، `scrollBehavior` و `home` به `MaterialApp` داده شده و `buildAppTheme()` هیچ‌جا صدا زده نمی‌شود؛ پس ویرایشِ `app_theme.dart` فعلاً هیچ اثری ندارد. تمِ سراسری، `locale` و جهتِ راست‌به‌چپ هم روی `MaterialApp` تنظیم نشده: هر صفحه خودش با `Directionality(textDirection: TextDirection.rtl)` راست‌به‌چپ می‌شود و ابزارهای مربی یک `ThemeData` ِ محلی دارند (`_coachToolsTheme` در `coach_tools/widgets/coach_tools_common.dart`). برای وصل‌کردنِ تمِ سراسری `theme: buildAppTheme()` را به `MaterialApp` ِ `MyApp` اضافه کنید (تغییرِ کد است؛ ظاهرِ همهٔ صفحه‌ها را آزمایش کنید).
- **آزمون‌ها**: `app/test/` (جزئیات در بخشِ ۱۳).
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

**آن‌هایی که کد واقعاً می‌خواند** (با grep روی همهٔ کدِ پایتون وارسی شده، ۱۴۰۵/۰۹/۱۱):

| متغیر | کجا خوانده می‌شود / اثر |
|---|---|
| `DJANGO_SETTINGS_MODULE` | `manage.py`، `wsgi.py`، `asgi.py` (پیش‌فرض `gym.settings`)؛ روی سرور `gym.settings_server` |
| `DJANGO_SECRET_KEY` | `settings.py` — **الزامی روی سرور**: نبودنش (یا مقدارِ «فقط توسعه»/`django-insecure…`) `settings_server.py` را با `ImproperlyConfigured` متوقف می‌کند؛ روی رایانهٔ توسعه کلیدِ علنیِ «فقط توسعه» می‌نشیند |
| `DJANGO_PRIVATE_MEDIA_ROOT` | `settings.py` — پوشهٔ فایل‌های خصوصی (رسید) |
| `DJANGO_ALLOW_MOCK_GATEWAY` | `settings.py` — اجازهٔ درگاهِ تستی (پیش‌فرض خاموش) |
| `DJANGO_SCRIPT_NAME` | `settings_server.py` — پیشوندِ مسیر؛ باید خالی بماند |
| `GYM_PDF_FONT_PATH` | `pdf_generator/pdf_gen.py` — فونتِ فارسیِ PDF |
| `B2C_HOSTS`، `B2C_PANEL_HOST`، `B2B_HOST` | `settings.py` — میزبان‌های دنیای ورزشکار/باشگاه |
| `PUBLIC_BASE_URL` | `settings.py` — آدرسِ عمومی برای لینک‌های داخلِ PDF (پیش‌فرض آدرسِ chagher.ir) |
| `SMS_CODE_TTL` | `settings.py` — عمرِ کدِ پیامکی (ثانیه) |
| `SMS_RETURN_CODE_IN_RESPONSE` | `settings.py` — برگرداندنِ کد در پاسخِ API؛ **فقط توسعهٔ محلی**. روی سرور `settings_server.py` آن را همیشه False می‌کند (env و یونیت نادیده گرفته می‌شوند) |
| `SMS_EMERGENCY_CODE`، `SMS_EMERGENCY_APPROVAL_TTL` | `settings.py` — کدِ اضطراریِ ثبت‌نام؛ **بدونِ پیش‌فرض** و **حداقل ۸ نویسه** (`sms_hook.EMERGENCY_MIN_LENGTH`)؛ فقط با تأییدِ کارمند برای همان شماره (ادمین ← صف پیامک)، یک‌بار، ۳۰ دقیقه |
| `SMS_GATEWAY_KEY`، `SMS_GATEWAY_ENFORCE` | `settings.py` ⇒ `sms_gateway.py` — کلیدِ مشترکِ گوشیِ پیامک؛ خالی = باز، با مقدار و ENFORCE=0 «نرم» (گوشیِ بی‌کلید فقط کدهای ثبت‌نام را می‌گیرد؛ «فراموشیِ رمز» فقط با کلید)، ENFORCE=1 اجباری |
| `SMS_TEST_PHONE_PREFIX` | `settings.py` ⇒ `sms_gateway.rows_for_gateway` — پیشوندِ شماره‌های آزمون (پیش‌فرض `0000`) که ردیفشان هرگز به گوشی داده نمی‌شود (بازبینِ زندهٔ بی‌پیامک)؛ خالی = خاموش |
| `SMS_SEND_COOLDOWN`، `SMS_SEND_PER_PHONE_HOUR`، `SMS_SEND_PER_IP_HOUR`، `SMS_VERIFY_MAX_ATTEMPTS`، `SMS_VERIFY_FAIL_PER_IP_HOUR` | `settings.py` ⇒ `otp_guard.py`/`sms_hook.py` — سقفِ ارسال و حدسِ غلطِ کدِ پیامکی (پیش‌فرض ۴۵ ثانیه، ۵/ساعتِ شماره، ۳۰/ساعتِ آی‌پی، ۵ حدس، ۴۰ حدسِ غلط/ساعتِ آی‌پی) |
| `CHAGHER_SECURE_COOKIES`، `CHAGHER_HSTS_SECONDS`، `CHAGHER_FORCE_HTTPS` | `settings_server.py` — کوکیِ Secure (۱)، HSTS (۸۶۴۰۰ ثانیه، بدونِ زیردامنه/preload)، ریدایرکتِ http⇒https در جنگو (۱)؛ هر کدام با `0` خاموش می‌شود |
| `CHAGHER_CORS_EXTRA_ORIGINS`، `CHAGHER_CORS_ALLOW_LOCALHOST`، `CHAGHER_CSRF_EXTRA_ORIGINS` | `settings.py` — مبدأهای اضافه (فقط https) و localhostِ توسعه برای CORS؛ فهرستِ پایه پنج مبدأِ https ِ چغر است |
| `CHAGHER_INSIGHT` | `settings_server.py` — `0` کلِ «کنترل بازدید» را خاموش می‌کند (پیش‌فرض ۱؛ فقط اگر بستهٔ nm_insight نصب باشد) |
| `CHAGHER_INSIGHT_REDIS_URL`، `CHAGHER_INSIGHT_PREFIX`، `CHAGHER_INSIGHT_DATA_DIR` | `settings_server.py` — صفِ ردیس (پیش‌فرض db 6، `chg:insight:`) و پوشهٔ دادهٔ GeoIPِ اختصاصیِ چغر (`/var/lib/cheghar-insight`، باید بیرونِ درختِ گیت باشد؛ از ۱٫۱٫۱ فایلِ مشترکِ `CHAGHER_INSIGHT_GEOIP_SHARED` پیش از آن خوانده می‌شود) |
| `CHAGHER_INSIGHT_USER_LABEL`، `_SKIP_LOCAL`، `_SMS_OUTBOX`، `_SMS_CODE` | `settings_server.py` ⇒ `chagher_insight/conf.py` — برچسبِ کاربر در گزارش‌ها، ثبت‌نکردنِ درخواستِ محلی، یادآوریِ پیامکیِ پیش‌فرض‌خاموش |
| `SMSIR_BASE_URL`، `SMSIR_CONNECT_TIMEOUT`، `SMSIR_READ_TIMEOUT`، `SMS_SECRET_KEY`، `SMS_RESET_ASYNC` | `settings.py` ⇒ `app/smsir.py`، `sms_crypto.py`، `sms_provider.py` — همه اختیاری؛ کلیدِ API در env نیست (رمزشده در دیتابیس) |
| `SMS_HOOK_URL`، `SMS_HOOK_TIMEOUT` | فقط در `settings.py` خوانده می‌شوند و **هیچ کدی از آن‌ها استفاده نمی‌کند** (ارسالِ پیامک از راهِ صفِ `SMSOutbox` و گوشیِ فرستنده است) |

**نام‌هایی که در `/etc/cheghar/cheghar.env` و `backend/gym/README.md` ِ قدیمی دیده می‌شوند ولی هیچ کدی نمی‌خواند — اثری ندارند:** `DJANGO_DEBUG`، `DJANGO_CSRF_TRUSTED_ORIGINS`، `DJANGO_CORS_ALLOWED_ORIGINS` (و فقط در README ِ قدیمی: `DJANGO_ALLOWED_HOSTS`، `DJANGO_SECURE_SSL_REDIRECT`، `DJANGO_BEHIND_TLS_PROXY`، `DJANGO_HSTS_*`). در عمل در `gym/settings.py`: `DEBUG = False` ثابت است و `ALLOWED_HOSTS` فهرستِ ثابتِ داخلِ کد است. (از ۱۴۰۵/۰۹/۲۱ CORS یک فهرستِ صریحِ پنج‌مبدأیِ https است و `CSRF_TRUSTED_ORIGINS` همان پنج مبدأ؛ تغییرشان فقط با `CHAGHER_CORS_EXTRA_ORIGINS`/`CHAGHER_CSRF_EXTRA_ORIGINS` یا ویرایشِ settings ِ.py؛ متغیرِ قدیمیِ `DJANGO_CORS_ALLOWED_ORIGINS` هنوز خوانده نمی‌شود.)
`DISABLE_API_THROTTLING` متغیرِ محیطی نیست؛ یک setting ِ جنگوست که فقط آزمون‌ها با `override_settings` می‌گذارند.
مقدارِ واقعیِ هیچ‌کدام را در مخزن ننویسید.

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
| روشِ کدِ ورود یا انبوه، کدهای خطای sms.ir، سقفِ بازاریاب | `docs/SMS-fa.md`؛ کد: `app/sms_provider.py`، `app/smsir.py`، `app/sms_bulk.py`، `field_marketing/sms.py` |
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
| رنگ‌های اپ | `app/lib/colors.dart` (صفحه‌ها رنگ را مستقیم از همین‌جا می‌خوانند) |
| تمِ سراسریِ اپ (ThemeData) | ⚠ `theme/app_theme.dart` نوشته شده ولی به `MaterialApp` وصل نیست؛ برای اثر باید `theme: buildAppTheme()` در `app/lib/main.dart` اضافه شود (بخشِ ۹) |
| زمان‌بندیِ بازگشتِ توکنِ رزروشده | cron ِ سرور برای `manage.py reclaim_expired_tokens` (فعلاً ندارد، بخشِ ۸)؛ کد: `app/management/commands/reclaim_expired_tokens.py` و `GymClient.reclaim_pending_tokens` در `app/models.py` |
| کدِ پیامکی: سقفِ نرخ، کدِ اضطراری، کلیدِ گیت‌وی، CORS، کوکیِ Secure، HSTS، کلیدِ جنگو | `docs/SECURITY-fa.md` (همه‌چیز و برگشت)؛ کد: `app/otp_guard.py`، `app/sms_hook.py`، `app/sms_gateway.py`، `app/middleware_secure.py`، `gym/settings.py`، `gym/settings_server.py` |
| ابزارهای سرورِ امنیتِ پیامک (بازبینِ زنده، کلیدِ گیت‌وی، برگشتِ chgsec، اصلاحِ nginx و وضعیتِ گوشی) | `app/deploy/` — `chgsec-live-check.sh` (UA ِ خودش، بی env در argv)، `chgsec-gateway-key.sh` (`--setup`: راهنمای https)، `chgsec-rollback.sh` (وصلهٔ معکوس)، `chgpolish-nginx-xfp.sh` (کامنتِ فارسیِ map؛ `--render`)، `chgpolish-fix-gateway-seen.sh`، `chgpolish-rollback.sh` (برگشتِ chgpolish با وصلهٔ معکوس، insightup)، `run_with_env_stdin.py`؛ توضیح: `docs/SECURITY-fa.md` بخشِ ۸ |
| مسیرهای `next-otp`/`mark-sent` یا ریدایرکت‌های nginx | `deploy/zz-chagher.conf` و `zz-chagher-ip.conf` — **اول بخشِ ۳.۱ را بخوانید**؛ کدِ سمتِ جنگو: `app/sms_gateway.py` |
| ثبتِ یک رویدادِ کسب‌وکارِ تازه برای «کنترل بازدید» | `chagher_insight/events.py` (جدولِ `ROUTES`) + آزمون در `chagher_insight/tests/test_events.py` (بخشِ ۱۵) |
| پنلِ «مارکتینگ» صفحهٔ کاربر، فیلترِ کمپین روی کاربران/خریدها، ثبت‌نام و پرداختِ هر کمپین، خط زمانیِ کاربر | `chagher_insight/admin.py` و `chagher_insight/conversions.py` (قلاب‌های `CAMPAIGN_CONVERSIONS`/`TIMELINE_EXTRA` در `settings_server.py`)؛ خودِ لینک‌ها و نقشهٔ حرارتی در بستهٔ `nm_insight` ۱٫۱٫۲ — `INSIGHT-fa.md` بخشِ ۱۲ |
| لینک/QR کمپین، قیف، هشدار، یادآوری، ضبطِ نشست | ادمین ← «📈 کنترل بازدید و بازخورد مارکتینگ» (بدونِ کد)؛ ساختِ اولیه: `manage.py chagher_insight_setup` — راهنما: `docs/INSIGHT-fa.md` |
| تایمرها / برچسبِ ردیاب در صفحه‌ها | `chagher_insight/deploy/` (`install_timers.sh`) / `app/templates/app/base.html` (تگِ `chagher_insight_script`) |
| آزمونِ اپِ فلاتر | `app/test/*.dart` (بخشِ ۱۳) |
| آدرسِ سرورِ اپ | `core/network/api_config.dart` |
| ابزارهای مربی (برنامه‌سازِ دستی…) | `app/lib/coach_tools/` (پوشهٔ `pages`، `widgets`، `models`، `data`) |
| فرمِ ساختِ برنامهٔ AI | `app/lib/pages/new_program.dart` |
| پنلِ مشتریِ باشگاه | `app/lib/varzeshkar_side/input.dart` |
| استقرارِ وب | `flutter build web` ⇒ `frontend/web/`؛ nginx: `deploy/zz-chagher.conf` |
| بازاریابِ میدانی: کمیسیون/دستمزد/سقف، فیلدهای قابلِ ویرایش، پرچم‌های «چه ببیند»، حسابِ چغر و کلیدهای شارژ/کدِ تخفیف (chgfield3) | ادمین ← «🧭 بازاریابانِ میدانی» (بدونِ کد)؛ کد: `field_marketing/models.py`، `permissions.py`، `earnings.py` (بخشِ ۱۶) |
| قاعدهٔ انتسابِ مشتری به بازاریاب (لینک/QR، شماره، nm_insight، تعارض) | `field_marketing/attribution.py` + آزمونِ `field_marketing/tests/test_attribution.py` |
| صفحه‌های پنلِ بازاریاب / گزارش‌ها و خروجی‌ها | `field_marketing/views.py`، `templates/field_marketing/*` / `reports.py`، `charts.py`، `exports.py`، `templates/admin/field_marketing/report.html` |

---

## ۱۳) آزمون‌ها

- بک‌اند: `python manage.py test app accounting portfolio` (آزمون‌ها آفلاین‌اند: AI، PDF و درگاه mock می‌شوند؛ rate-limit خاموش است). پوشهٔ `app/tests/` هر موضوع یک فایل `test_*.py` دارد؛ `accounting/tests.py` و `portfolio/tests.py` برای آن اپ‌ها.
- ⚠ چند آزمونِ قدیمی از پیش شکست‌خورده بودند (محیطِ سرور)؛ پیش از تغییر، وضعیتِ پایه را ثبت کنید.
- `DISABLE_API_THROTTLING` فقط در آزمون‌ها (`app/tests/utils.py`، `BaseAPITestCase`) روشن می‌شود؛ سقف‌های کدِ پیامکی (`otp_guard`) هم با آن خاموش می‌شوند ولی «۵ حدسِ غلط برای هر کد» هیچ‌وقت خاموش نمی‌شود. آزمون‌های امنیتی: `app/tests/test_security_otp.py` (کد در پاسخ نیست، peek ۴۰۴، سقف‌ها، کدِ اضطراری، کلیدِ گیت‌وی، بی‌لاگِ کد) و `test_security_settings.py` (تنظیمات در پروسهٔ جدا، CORS).
- فلاتر: `flutter analyze` و `flutter test` (از پوشهٔ `app/`). آزمون‌ها در `app/test/`: `api_config_test.dart` (آدرسِ API و آدرسِ رسانه)، `coach_tools_models_test.dart` (مدل‌های ابزارِ مربی، پیش‌نویسِ برنامهٔ دستی و تمپلیت)، `coach_tools_responsive_test.dart` (واکنش‌گراییِ ابزارهای مربی)، `widget_test.dart` (پیش‌نویسِ تازهٔ برنامهٔ دستی). ⚠ روی سرور Dart/Flutter نصب نیست؛ این آزمون‌ها را روی رایانهٔ توسعه اجرا کنید.

---

## ۱۴) قاعده‌های مستندنویسی (برای هر تغییر)

- هر فایلِ جدید: سرِ فایل توضیحِ فارسیِ کوتاه (کار، کلاس‌ها/تابع‌های اصلی، چه کسی صدایش می‌زند)؛ هر کلاس/تابع/متد: docstring (پایتون) یا `///` (Dart).
- **خطِ اولِ توضیحِ سرِ فایل = یک جملهٔ کاملِ «این فایل چه می‌کند»** (به نقطه ختم شود)؛ فقط همان خط به `docs/FILES-fa.md` می‌رود. بقیهٔ توضیح (دلیل، قاعده‌ها، نقلِ خواستِ مالک) از خطِ دوم به بعد.
- بعد از تغییر: `python tools/gen_files_doc.py > docs/FILES-fa.md` فهرست را از روی توضیحِ سرِ فایل‌ها بازمی‌سازد؛ `python tools/gen_files_doc.py --check` ردیف‌های ناقص (خطِ اولِ ناتمام یا بلندتر از ۳۶۰ نویسه) را فهرست می‌کند و اگر موردی باشد با کدِ ۱ تمام می‌شود.
- توضیح باید **راست** باشد: «خودکار»، «روزانه»، «اعمال می‌شود» را فقط وقتی بنویسید که واقعاً زمان‌بندی/اتصال وجود دارد (نمونه‌هایی که اشتباه نوشته شده بودند: بازگشتِ توکن که cron ندارد و `app_theme.dart` که به `MaterialApp` وصل نیست). اگر چیزی در کد ناتمام یا کهنه است همان‌جا با «⚠» بنویسید.
- docstringِ ویوهای API در `/api/docs/` و `/api/schema/` **عمومی** نمایش داده می‌شود (drf-spectacular)؛ در آن‌ها از نقلِ گزارشِ مالک، شمارهٔ باگ و نامِ داخلیِ کلاس‌ها استفاده نکنید و کدِ پاسخ‌ها را دقیق بنویسید.
- اگر فقط توضیح عوض کردید: `python tools/check_comments_only.py --git HEAD` ثابت می‌کند رفتارِ کد تغییر نکرده است.
- پیشرفتِ مستندسازی: [`DOCS-PROGRESS.md`](DOCS-PROGRESS.md).

---

## ۱۵) کنترل بازدید و بازخورد مارکتینگ (nm_insight)

بخشِ «📈 کنترل بازدید و بازخورد مارکتینگ» در ادمین (گروهِ بعد از «سایت و محتوا»؛ `app/admin_layout.py`): بازدید و رفتارِ کاربرانِ وب و اپ، لینک و QR کمپین، قیف، اتریبیوشن، A/B، امتیازِ سرنخ، نقشهٔ حرارتی/ضبطِ نشستِ صفحه‌های وب، هشدار، تشخیصِ ربات، GeoIP. راهنمای کاملِ فارسی: [`INSIGHT-fa.md`](INSIGHT-fa.md).

- **بسته**: `nm_insight` (خصوصی، از `/opt/nm-insight/dist`؛ در گیت نیست؛ نسخهٔ سنجیده‌شده ۱٫۲٫۴). **اتصالِ چغر**: `backend/gym/chagher_insight/`.
- **مسیرِ داده**: `ChagherInsightMiddleware` (بعد از ویو؛ بدونِ دیتابیس) ⇒ لیستِ ردیس `chg:insight:q` (db 6) ⇒ تایمرِ systemd هر ۳۰ ثانیه `nm_insight_flush` ⇒ جدول‌های `nm_insight_*` در همان SQLite ⇒ گزارش‌های ادمین.
- **فقط وقتی فعال است** که بسته در venv باشد و `CHAGHER_INSIGHT=0` نباشد؛ وگرنه `settings_server.py` چیزی اضافه نمی‌کند، `urls.py` آدرسی نمی‌گذارد و تگِ قالب رشتهٔ خالی می‌دهد (چغر دقیقاً مثلِ قبل).
- **اپِ فلاتر**: بدونِ تغییرِ اپ، هر تماسِ API ثبت و کاربر از توکن شناخته می‌شود؛ شناسهٔ دستگاه از روی توکن مشتق می‌شود (`identity.py`). نقشهٔ حرارتی، اسکرول و بازپخش فقط برای صفحه‌های وب است. کدِ پیشنهادیِ اپ: `INSIGHT-fa.md` بخشِ ۶.
- **رویدادها** از ویوهای چغر بدونِ دست‌زدن به آن‌ها: `chagher_insight/events.py` (ثبت‌نام، ورود، سفارش = `add_to_cart`، رسید = `checkout`، ساختِ برنامه…) و `signals.py` (`purchase` وقتی `TokenPurchase` واقعاً `paid` شد).
- **نگهبانِ سرور** و آزمون‌ها (درخواستِ محلی بدونِ `X-Real-IP`) عمداً ثبت نمی‌شوند؛ مسیرهای پرتکرارِ بی‌ارزش (`/api/next-otp`، `/api/mark-sent`، `/api/ai-bridge/`، static، media، ادمین) هم حذف شده‌اند.
- **هیچ پیام/ایمیل/تلگرامی** ارسال نمی‌شود مگر مالک در ادمین روشن کند؛ پیامکِ یادآوری از گیت‌وی فعلی فقط «کد» می‌تواند بفرستد (محدودیت در `INSIGHT-fa.md` بخشِ ۸).
- **ارتباطِ داده‌ها (۱٫۱٫۲، ۱۴۰۵/۰۹/۱۴)**: `Visitor/Session/Event/ReminderLog.user` کلیدِ خارجی به `CustomUser` (همان ستونِ `user_id`، بی‌قیدِ دیتابیسی)، `Event.page`/`PerfSample.page` به `Page`، `Session.campaign`/`Event.campaign`/`Visitor.first_campaign` به لینکِ کمپین؛ سابقهٔ ناشناسِ هر مرورگر پس از اولین ورود به کاربر وصل می‌شود. در ادمین: پنلِ «📈 مارکتینگ» در صفحهٔ کاربر (`chagher_insight/admin.py`)، «منبعِ جذبِ خریدار» در خریدِ توکن، و در صفحهٔ هر کمپین ثبت‌نام/پرداختِ واقعیِ چغر (`chagher_insight/conversions.py`). نقشه و راهنما: `INSIGHT-fa.md` بخشِ ۱۲.
- **یک سامانهٔ متصل (از ۱٫۱٫۴، ۱۴۰۵/۰۹/۱۵)**: همهٔ ۳۱ ورودیِ منوی «کنترل بازدید» از هر دو سو لینک دارند؛ رابطه‌های تازه `ClientError.page/sessions`، `Visitor.analysis_run`، `ReminderLog.cart_event`؛ پنل‌های «ارتباط‌ها» (`nm_insight/hub.py`) و فیلترهای نشانی‌محور (`admin_filters.py`)؛ نقشه و جدولِ قبل/بعد: `docs/INSIGHT-fa.md` بخشِ ۱۳.
- **«عدد == ردیف‌ها» و پرداختِ کمپین (۱٫۱٫۶، ۱۴۰۵/۰۹/۱۵)**: هر عددِ لینک‌دار فهرستی با همان تعدادِ ردیف باز می‌کند (`data-n` + آزمونِ خزنده)؛ لینک‌های سفارش/رسید/پرداختِ صفحهٔ کمپین فقط خریدارانِ همان کمپین را می‌آورند (`?buyer_campaign=`؛ تعریفِ مشترکِ `conversions.campaign_buyer_ids`)؛ همهٔ مدل‌ها `__str__` فارسی دارند؛ جزئیات: `docs/INSIGHT-fa.md` بخشِ ۱۴.
- **دورِ سوم (۱٫۱٫۷، ۱۴۰۵/۰۹/۲۱)**: ستون‌های «نشست‌ها/رویدادها»ی فهرستِ بازدیدکننده‌ها ردیف‌های واقعی را با `data-n` نشان می‌دهند (شمارندهٔ ذخیره‌شدهٔ همهٔ عمر کنارش)؛ داشبورد ساعتِ ساختِ خودش را می‌گوید و پس از ۱۰ دقیقه «کهنه شده» می‌گوید؛ کلیدِ کشِ آمارِ قانونِ امتیاز دیگر `CacheKeyWarning` نمی‌دهد؛ فرمانِ فقط‌خواندنیِ `nm_insight_check_counts` (و `chagher_insight/deploy/check_counts.sh`) همان خزندهٔ آزمون را روی دیتابیسِ زنده می‌زند؛ جزئیات: `docs/INSIGHT-fa.md` بخشِ ۱۵.
- **فیلترِ یکپارچه (۱٫۲٫۰، ۱۴۰۵/۰۹/۲۲)**: یک نوارِ فیلتر و یک تعریف در همهٔ ۳۳ ورودی (`nm_insight/filters.py`؛ بازه و مقایسه، کاربر، دستگاه، عرضِ صفحه، صفحه و بخشِ صفحه، کلیکِ خشمگین/بی‌اثر، کمپین، کانال/UTM، شهر، تازه/بازگشتی، سگمنت، A/B، ربات)؛ فیلتر با لینک‌ها و پنلِ «ارتباط‌ها» همراه می‌رود و «عدد == ردیف‌ها» می‌ماند؛ نقشهٔ حرارتی با لایه‌ها، بخش‌های صفحه، عرضِ دستگاه و مقایسهٔ کنارِ هم؛ `chagher_insight/scoped.py` = همان فیلترها فقط برای مشتری‌های یک بازاریاب (JSON، بی‌نشانیِ ادمین). جزئیات: `INSIGHT-fa.md` بخشِ ۱۶.
- **آزمون**: `python manage.py test chagher_insight` (۱۲۴ آزمون، فقط وقتی بسته نصب است).

---

## ۱۶) بازاریابانِ میدانی (field_marketing)

مالک در ادمین (گروهِ «🧭 بازاریابانِ میدانی»؛ `app/admin_layout.py`) بازاریاب می‌سازد: نامِ کاربری و رمز، درصدِ سود از هر پرداخت، دستمزدِ جذبِ هر مشتری (با ثبت‌نام یا اولین پرداخت)، سقف‌های ماهانه و ماتریسِ دسترسی (کدام فیلدِ مشتری را بعد از ثبت عوض کند، چه چیزی را ببیند). بازاریاب در **`/marketer/`** (پنلِ جدا، نه ادمین، نه پنلِ مربی) لینک و QR، مشتری‌ها، دادهٔ «کنترل بازدید» ِ فقط مشتری‌های خودش، برنامهٔ مارکتینگ، درآمد و گزارش دارد. راهنمای کامل: [`FIELD-MARKETERS-fa.md`](FIELD-MARKETERS-fa.md).

- **مدل‌ها:** `FieldMarketer` (کاربرِ چغر نیست؛ رمزِ هش‌شده و نشستِ جدا در `auth.py`)، `FieldCustomer` (پروندهٔ بازاریاب؛ قیدِ «هر کاربرِ چغر حداکثر یک بازاریابِ پذیرفته»)، `FieldCustomerNote`، `FieldChangeLog` (قبلی/تازه، آی‌پی، دستگاه)، `AttributionConflict`، `MarketingPlan`، `EarningEntry` (یکتایی: یک کمیسیون برای هر خرید، یک دستمزد برای هر پرونده)، `Payout`، `MarketerLoginAudit`، و از chgfield3 `MarketerTopUp` (درخواستِ شارژ) و `MarketerDiscountCode` (مالکیتِ کدِ تخفیف).
- **جریانِ ارجاع:** `/go/fm-<کد>/` (لینکِ کمپینِ nm_insight که خودکار برای هر بازاریاب ساخته می‌شود) ⇒ `/m/<کد>/` (کوکیِ `chg_fm`، ۶۰ روز، اولین لمس) ⇒ صفحهٔ مقصد ⇒ ثبت‌نام ⇒ گیرندهٔ `request_started` + `post_save` ِ کاربر (پس از commit) پرونده را می‌سازد؛ همچنین تطبیقِ شمارهٔ سرنخ، `user_logged_in` و `sweep` از `Visitor.first_campaign` (حداکثر هر ۵ دقیقه هنگامِ باز شدنِ صفحه‌ها، یا `manage.py fm_sync`).
- **تعارض:** شمارهٔ بازاریابِ دیگر یا کاربرِ قدیمیِ چغر ⇒ پروندهٔ «در انتظار» + ردیفِ صفِ تعارض؛ مالک «به مدعی بده» یا «رد کن» (`attribution.award/reject`)؛ تا تصمیم، دادهٔ تحلیلی و درآمدی به مدعی نمی‌رسد. از chgfield2 «تغییرِ شماره» هم همین مسیر را دارد (`attribution.review_phone_change`، `send_to_review`)، و پنلِ بازاریاب «در انتظار» را خنثی («ثبت‌شده») نشان می‌دهد (`reports.marketer_claim`).
- **درآمد:** گیرندهٔ `post_save(TokenPurchase)` پس از commit (`earnings.on_purchase_saved`)؛ گردشِ «در انتظار ⇒ تأییدشده ⇒ پرداخت‌شده» با اکشن‌های ادمین؛ سامانه پول جابه‌جا نمی‌کند.
- **ایزوله‌سازی:** هر ویوی پنل رکورد را با `marketer=خودش` می‌گیرد (غیرِ آن ۴۰۴)؛ دادهٔ تحلیلی فقط با شناسهٔ کاربرِ همان پروندهٔ پذیرفته (`analytics.py`)؛ ردیاب روی `/marketer/` و `/m/` خاموش است (`EXCLUDE_PREFIXES`).
- **فیلترِ یکپارچهٔ «کنترل بازدید» (nm_insight ≥ ۱٫۲):** صفحهٔ هر مشتری، نقشهٔ حرارتی و بلوکِ «فقط مشتری‌های من» در گزارش‌ها از `chagher_insight/scoped.py` (دیوارِ بسته روی شمارهٔ کاربرانِ مشتری‌های پذیرفتهٔ همان بازاریاب) با همان پارامترهای نوار (`days`، `cmp`، `f_dev`، `f_wb`، `f_page`، `f_sec`، `f_camp`، `f_ch`، `f_city`، `f_br`، `f_nr`، `f_temp`، `f_ck`) ساخته می‌شوند؛ `f_user`/`f_vis`/`f_ses` از نشانیِ بازاریاب پذیرفته نمی‌شود. با نسخهٔ قدیمی‌ترِ بسته، لایهٔ پایه (days/device/platform/path/campaign) کار می‌کند.
- **شارژِ حساب، قیمتِ توکن و کدهای تخفیف (chgfield3):** بازاریاب یک حسابِ چغرِ وصل‌شده دارد (`FieldMarketer.chagher_user`). «توکن و شارژ» (`/marketer/wallet/`) قیمت را از `TokenPackage`/`PlatformSettings` ِ زنده نشان می‌دهد و درخواستِ شارژ می‌گیرد؛ مالک در «درخواست‌های شارژ» تأیید می‌کند ⇒ `TokenPurchase` ِ کارت‌به‌کارت + `_complete_purchase` (کیفِ توکن، `LedgerEntry`، حسابداری و گزارش‌ها یکی می‌مانند). «کدهای تخفیف» (`/marketer/codes/`) همان `app.DiscountCode` با سقف‌های ماتریسِ دسترسی (`max_uses` ِ تازه در `can_use`) است؛ کدِ استفاده‌شده فقط غیرفعال می‌شود. کد: `field_marketing/wallet.py`، `codes.py`.
- **هیچ پیامک/ایمیل/تلگرامی** فرستاده نمی‌شود؛ «پیامِ معرفی» متنی است که بازاریاب کپی می‌کند.
- **آزمون:** `python manage.py test field_marketing`.

## ۱۷) پیامک: انتخابِ روش، sms.ir و انبوه (chgsms)

راهنمای کاملِ مالک و توسعه‌دهنده: `docs/SMS-fa.md`.

```
کدِ ثبت‌نام / فراموشیِ رمز ─ otp_guard (سقف‌ها) ─ sms_provider ─┬─ «روشِ قبلی»: SMSOutbox ⇄ گوشی (یا SMSConfig برای فراموشیِ رمز)
                                                              └─ «sms.ir»: smsir.verify  (شکست ⇒ پیامِ فارسی؛ یا گوشی اگر گزینه‌اش روشن است)
ادمین / پنلِ بازاریاب ─ پیش‌نویس ⇒ تأیید ⇒ SMSCampaign(queued) ─ تایمرِ هر دقیقه ─ sms_bulk.run ─ smsir.bulk / likeToLike ─ وضعیتِ تحویل
```

- **جدول‌ها:** `SMSSettings` (یک ردیف: روش‌ها، کلیدِ رمزشده، قالب، خط، اعتبار، آخرین خطا)، `SMSCampaign`، `SMSBatch` (هر درخواست)، `SMSRecipient` (یکتا در هر ارسال)،
  `SMSOptOut`، `SMSProviderLog` (بی‌کد، شمارهٔ ماسک)، `field_marketing.MarketerSMS` (پیوندِ بازاریاب)، و `CustomUser.no_marketing_sms`.
- **قاعده:** هیچ ارسالِ انبوهی در درخواستِ وب نیست؛ دستهٔ بی‌پاسخ «نامعلوم» می‌ماند و خودکار تکرار نمی‌شود؛ فهرستِ لغو و مالکیتِ مشتری پیش از هر دسته دوباره سنجیده می‌شود.
- **پیش از رفتنِ کدِ ورود به sms.ir** فرمِ تنظیمات قالب را با `sms_provider.read_template` می‌خواند؛ تأییدنشده ⇒ انتخاب رد می‌شود. زمانِ گذشته (`sms_bulk.is_late`) در تأیید/ادامه تصمیمِ روشن می‌خواهد و
  هزینهٔ نامعلوم تیکِ جدا. `SMSSettings.phone_stalled` خوابیدنِ برنامهٔ گوشی را در صفحه و منوی ادمین نشان می‌دهد.
- **داشبورد (chgsmsdash):** `/admin/sms/` (`admin_sms_dash.py`) و `/marketer/sms/` (`field_marketing/views_sms.py`) هر دو از `app/sms_stats.py` می‌خوانند؛ برشِ داده یک `Scope` است و عدد و ردیف‌هایش یک کوئری‌اند (عددهای صف و سقف با `Scope.only`، فقط ادمین). زمانِ رسیدنِ کد از `SMSProviderLog.created_at` (لحظهٔ پیش از درخواست به sms.ir) حساب می‌شود.
  برشِ بازاریاب همیشه از نشست به خودش قفل می‌شود. کارگر وضعیتِ تحویلِ کد و انبوه را (فقط GET، تا ۴۸ ساعت) و `SMSCreditSnapshot` را می‌نویسد؛ صفحه‌ها هیچ درخواستِ شبکه‌ای ندارند.
