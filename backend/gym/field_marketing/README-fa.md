# `gym/field_marketing` — بازاریابانِ میدانی

حسابِ بازاریاب (که مالک در ادمین می‌سازد)، پنلِ جدای `/marketer/` برای خودِ بازاریاب، لینک و QR ِ ارجاع، مشتری‌ها با ویرایشِ محدود به اجازه، دفترِ تغییرات (قبلی/تازه)، صفِ تعارضِ انتساب، برنامهٔ مارکتینگ (دادنِ مالک / پیشنهادِ بازاریاب)، دفترِ درآمد (دستمزدِ جذب + کمیسیون) و گزارش‌های کلی/هفتگی/ماهانه با اکسل و PDF. راهنمای کامل برای مالک و بازاریاب: [`docs/FIELD-MARKETERS-fa.md`](../../../docs/FIELD-MARKETERS-fa.md).

| فایل | کار |
|---|---|
| `models.py` | `FieldMarketer`، `FieldCustomer`، `FieldCustomerNote`، `FieldChangeLog`، `AttributionConflict`، `MarketingPlan`، `EarningEntry`، `Payout`، `MarketerLoginAudit` و پروکسیِ `MarketerReport` |
| `permissions.py` | فیلدهای قابلِ ویرایش (هویتی/پیگیری)، پرچم‌های «چه ببیند»، `editable_for`، `mask_phone` |
| `auth.py` | نشستِ جدای بازاریاب، قفلِ تلاش، ثبتِ ورود، `marketer_required` |
| `attribution.py` | کوکیِ ارجاع، لینکِ کمپینِ nm_insight، `claim`/`link`/`award`/`reject`، انتساب در ثبت‌نام و ورود، `sweep` |
| `earnings.py` | دستمزد و کمیسیون با سقف، باطل‌کردن، تأیید، ثبتِ پرداخت، `backfill_all` |
| `changelog.py` | ثبتِ دفترِ تغییرات (آی‌پی، دستگاه، قبلی/تازه) |
| `services.py` | ثبتِ مشتری، ویرایشِ محدود، یادداشت، گردشِ برنامه |
| `analytics.py` | دادهٔ «کنترل بازدید» فقط برای یک مشتری با فیلترها؛ نقشهٔ حرارتی و ضبط |
| `reports.py` / `charts.py` / `exports.py` | گزارش‌ها، نمودارِ SVG، اکسل/PDF/QR |
| `forms.py`، `views.py`، `urls.py`، `templates/field_marketing/` | پنلِ بازاریاب و لینکِ `/m/<کد>/` |
| `admin.py`، `templates/admin/field_marketing/` | بخشِ مالک در ادمین (دکمه‌های تصمیمِ تعارض و برنامه، صفحهٔ گزارش) |
| `signals.py`، `apps.py` | گیرنده‌های ثبت‌نام، ورود، خرید و شروع/پایانِ درخواست |
| `fmt.py`، `templatetags/fm_tags.py` | رقمِ فارسی، مبلغ، تاریخِ جلالی |
| `management/commands/fm_sync.py` | هم‌گام‌سازیِ دستی/زمان‌بندی‌شده (انتسابِ دیرهنگام + درآمدِ جاافتاده) |
| `deploy/` | تایمرِ systemd ِ `fm_sync` (هر ۱۵ دقیقه) و `install_timer.sh` (chgfield2) |
| `tests/` | آزمون‌ها (مدل، ورود، انتساب، تعارض، درآمد، پنل و ایزوله‌سازی، دفترِ تغییرات، ادمین، برنامه، گزارش) |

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
