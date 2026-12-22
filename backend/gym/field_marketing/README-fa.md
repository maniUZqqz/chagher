# `gym/field_marketing` — بازاریابانِ میدانی

حسابِ بازاریاب (که مالک در ادمین می‌سازد)، پنلِ جدای `/marketer/` برای خودِ بازاریاب، لینک و QR ِ ارجاع، مشتری‌ها با ویرایشِ محدود به اجازه، دفترِ تغییرات (قبلی/تازه)، صفِ تعارضِ انتساب، برنامهٔ مارکتینگ (دادنِ مالک / پیشنهادِ بازاریاب)، دفترِ درآمد (دستمزدِ جذب + کمیسیون) و گزارش‌های کلی/هفتگی/ماهانه با اکسل و PDF. راهنمای کامل برای مالک و بازاریاب: [`docs/FIELD-MARKETERS-fa.md`](../../../docs/FIELD-MARKETERS-fa.md).

| فایل | کار |
|---|---|
| `models.py` | `FieldMarketer`، `FieldCustomer`، `FieldCustomerNote`، `FieldChangeLog`، `AttributionConflict`، `MarketingPlan`، `EarningEntry`، `Payout`، `MarketerLoginAudit`، `MarketerTopUp` و `MarketerDiscountCode` (chgfield3) و پروکسیِ `MarketerReport` |
| `wallet.py` | chgfield3: جدولِ «قیمتِ توکن» از تعرفه و تنظیماتِ زندهٔ مالک، درخواستِ شارژ/لغو، تأییدِ مالک (⇒ `TokenPurchase` ِ کارت‌به‌کارت + `_complete_purchase`)، رد، وصلِ حسابِ چغرِ هم‌شماره |
| `codes.py` | chgfield3: کدهای تخفیفِ خودِ بازاریاب روی `app.DiscountCode` (ساخت/ویرایش/حذف یا غیرفعال‌سازی، سقف‌ها، آمارِ استفاده) |
| `permissions.py` | فیلدهای قابلِ ویرایش (هویتی/پیگیری)، پرچم‌های «چه ببیند»، `editable_for`، `mask_phone` |
| `auth.py` | نشستِ جدای بازاریاب، قفلِ تلاش، ثبتِ ورود، `marketer_required` |
| `attribution.py` | کوکیِ ارجاع، لینکِ کمپینِ nm_insight، `claim`/`link`/`award`/`reject`، انتساب در ثبت‌نام و ورود، `sweep` |
| `earnings.py` | دستمزد و کمیسیون با سقف، باطل‌کردن، تأیید، ثبتِ پرداخت، `backfill_all` |
| `changelog.py` | ثبتِ دفترِ تغییرات (آی‌پی، دستگاه، قبلی/تازه) |
| `services.py` | ثبتِ مشتری، ویرایشِ محدود، یادداشت، گردشِ برنامه |
| `analytics.py` | دادهٔ «کنترل بازدید» فقط برای یک مشتری با فیلترها؛ نقشهٔ حرارتی و ضبط |
| `reports.py` / `charts.py` / `exports.py` | گزارش‌ها، نمودارِ SVG، اکسل/PDF/QR |
| `forms.py`، `views.py`، `urls.py`، `templates/field_marketing/` | پنلِ بازاریاب و لینکِ `/m/<کد>/` |
| `admin.py`، `templates/admin/field_marketing/` | بخشِ مالک در ادمین (دکمه‌های تصمیمِ تعارض و برنامه، صفحهٔ گزارش، صفِ «درخواست‌های شارژ» با تأیید/رد، «کدهای تخفیفِ بازاریابان») |
| `signals.py`، `apps.py` | گیرنده‌های ثبت‌نام، ورود، خرید و شروع/پایانِ درخواست |
| `fmt.py`، `templatetags/fm_tags.py` | رقمِ فارسی، مبلغ، تاریخِ جلالی |
| `management/commands/fm_sync.py` | هم‌گام‌سازیِ دستی/زمان‌بندی‌شده (انتسابِ دیرهنگام + درآمدِ جاافتاده) |
| `deploy/` | تایمرِ systemd ِ `fm_sync` (هر ۱۵ دقیقه) و `install_timer.sh` (chgfield2) |
| `tests/` | آزمون‌ها (مدل، ورود، انتساب، تعارض، درآمد، پنل و ایزوله‌سازی، دفترِ تغییرات، ادمین، برنامه، گزارش) |

خارج از این پوشه (chgfield3): `max_uses` روی `app.DiscountCode` (مهاجرتِ `app/0046`، سنجش در `DiscountCode.can_use`، فیلد در ادمینِ کدهای تخفیف) و دو مدلِ تازه در گروهِ ادمین با عددِ «درخواستِ شارژِ منتظر» در `app/admin_layout.py`.

خارج از این پوشه: یک خط در `gym/settings.py` (`INSTALLED_APPS`)، `'/marketer/', '/m/'` در `EXCLUDE_PREFIXES` ِ `gym/settings_server.py`، `include('field_marketing.urls')` در `gym/urls.py` و گروهِ «🧭 بازاریابانِ میدانی» در `app/admin_layout.py`.

## اجرای آزمون‌ها

```bash
cd /www/wwwroot/Cheghar/backend/gym
sudo -u www venv/bin/python manage.py test field_marketing
```

## هم‌گام‌سازی

```bash
sudo -u www venv/bin/python manage.py fm_sync            # یا --dry-run
```

از chgfield2 یک تایمرِ systemd هر ۱۵ دقیقه همین دستور را اجرا می‌کند (پیش‌تر فقط با باز شدنِ صفحه‌ها):
`deploy/cheghar-fm-sync.service`، `deploy/cheghar-fm-sync.timer` و نصب با `bash deploy/install_timer.sh` (حذف: `--remove`).

## قاعده‌های chgfield2 (اصلاحِ یافته‌های بازبین)

- **تغییرِ شماره هرگز خودکار وصل نمی‌کند:** اگر بازاریاب (با اجازهٔ ویرایشِ شماره) شمارهٔ پرونده را به شمارهٔ یک کاربرِ موجودِ چغر یا مشتریِ
  بازاریابِ دیگر عوض کند، `attribution.review_phone_change` پرونده را «در انتظار» و یک `AttributionConflict` ِ باز می‌سازد (بی‌دستمزدِ جذب)؛
  همان در `claim` وقتی سرنخِ خودش با شمارهٔ کاربرِ قدیمی دوباره ثبت شود. تغییرِ شمارهٔ پروندهٔ «در انتظار»: تعارضِ کهنه «بسته» و بررسی با شمارهٔ تازه.
- **پیامِ خنثی:** ثبتِ مشتری همیشه «مشتری ثبت شد…» است و در پنل، فهرست، داشبورد، گزارش و خروجی‌ها «در انتظار» همان «ثبت‌شده» دیده می‌شود
  (`reports.marketer_claim`، `marketer_view=True`)؛ ردیف‌های `action=claim` ِ دفتر فقط برای مالک است.
- **نمایش:** درصد با `fmt.percent` (۱۰ نه 1E+1) — در قالب‌ها با فیلترِ `|percent` ِ `fm_tags` (صفحهٔ درآمد، جدولِ ردیف‌ها) و در ادمین ستون‌های «درصدِ سود» ِ فهرستِ بازاریابان و «درصد» ِ دفترِ درآمد؛ هرگز `.normalize` مستقیم (۱۰٫۰۰ ⇒ «۱E+۱»)، مقدارهای دفترِ تغییرات با `fmt.log_value` (۵۰٬۰۰۰ تومان)، منوی پنل روی گوشی چندردیفه.
- آزمون‌ها: `tests/test_chgfield2.py`، `tests/test_deploy_timer.py`.

## قاعده‌های chgfield3 (شارژِ حساب، قیمتِ توکن، کدهای تخفیف — خواستِ مالک ۱۴۰۵/۰۹/۲۹)

- **پولِ موازی نیست:** بازاریاب یک «حسابِ چغرِ خودِ بازاریاب» دارد (`FieldMarketer.chagher_user`؛ مالک در ادمین یا با اکشنِ «حسابِ چغرِ هم‌شماره را وصل کن» وصل می‌کند؛ کاربری ساخته نمی‌شود).
  درخواستِ شارژ (`MarketerTopUp`) تا تأییدِ مالک هیچ اثری ندارد؛ تأیید یک `TokenPurchase` ِ کارت‌به‌کارت برای همان حساب می‌سازد و با `_complete_purchase` ِ چغر تکمیل می‌کند ⇒ کیفِ توکن، `LedgerEntry` (درآمد + شارژ)، سیگنال‌های حسابداری/«کنترل بازدید» و گزارش‌ها مثلِ هر خریدِ دیگر.
  مالک می‌تواند پیش از تأیید توکن/مبلغِ واقعیِ دریافتی را عوض کند. خرید/شارژِ حسابِ خودِ بازاریاب هرگز برای خودش کمیسیون نمی‌سازد (`earnings.record_commission`).
- **قیمتِ توکن** (`wallet.price_sheet`): بسته‌های فعالِ `TokenPackage` (همان که مسیرِ خرید برمی‌دارد، `pricing.toman_per_token`) و هزینهٔ توکنیِ هر کار از `PlatformSettings` ِ فعال — هیچ عددِ ثابتی در کد نیست.
- **کدهای تخفیف** همان `app.DiscountCode` اند (کمیسیونِ سازنده صفر، یک بار برای هر خریدار، سازنده = حسابِ چغرِ بازاریاب)؛ `MarketerDiscountCode` فقط مالکیت را نگه می‌دارد. سقف‌ها از ماتریسِ دسترسی:
  `can_create_discount_codes`، `max_discount_percent`، `max_code_uses` (سقفِ `DiscountCode.max_uses` که مسیرِ خرید در `can_use` می‌سنجد)، `max_active_codes`. کدِ استفاده‌شده یا آمده در سفارش پاک نمی‌شود؛ «حذف» غیرفعالش می‌کند و متنش قفل می‌شود.
- **ایزوله‌سازی:** درخواست/کدِ بازاریابِ دیگر ⇒ ۴۰۴ (`_topup`، `_mcode` در `views.py`). هر درخواست/لغو/تأیید/رد/ساخت/ویرایش/حذف/غیرفعال‌سازی با قبلی/تازه در `FieldChangeLog` (نوعِ رکورد `topup` / `discount`).
- **ادمین:** «۱۰. درخواست‌های شارژِ حساب» (دکمه‌های «✔ تأیید و شارژِ حساب» / «✖ رد»، اکشن‌های دسته‌ای، عددِ «درخواستِ شارژِ منتظر» در منو) و «۱۱. کدهای تخفیفِ بازاریابان». پیامکی فرستاده نمی‌شود.
- **پنل:** «توکن و شارژ» (`/marketer/wallet/`) و «کدهای تخفیف» (`/marketer/codes/`)؛ کارت‌های «شارژهای حسابِ من» و «استفاده از کدهای تخفیفِ من» در درآمد و گزارش‌ها و دو برگهٔ تازه در اکسل.
- آزمون‌ها: `tests/test_chgfield3.py`.

## پیامکِ انبوه (chgsms)

`sms.py` (قاعده‌ها، سقف، ثبت)، `forms_sms.py`، `views_sms.py` و قالب‌های `sms*.html`؛ مدلِ `MarketerSMS` فقط پیوندِ `app.SMSCampaign` به بازاریاب و تصمیمِ مالک است و ارسال را `app/sms_bulk.py` انجام می‌دهد.
گیرنده فقط `claim_state=accepted` ِ خودِ بازاریاب؛ `MarketerSMS.guard` پیش از هر دسته دوباره می‌سنجد. پیش‌فرض: `can_send_bulk_sms=False`، `sms_needs_approval=True`. آزمون: `field_marketing.tests.test_sms`، `field_marketing.tests.test_sms_dash`.

داشبورد (chgsmsdash): `views_sms.sms_list`، `sms_rows` و `sms_people` از `app/sms_stats.py` می‌خوانند و همیشه به بازاریابِ نشست قفل‌اند. `sms.phone_view` شمارهٔ کسی را که دیگر مشتریِ او نیست ماسک می‌کند؛ `see_sms_credit` نمایشِ اعتبار را روشن/خاموش می‌کند.
