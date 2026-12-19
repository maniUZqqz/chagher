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
