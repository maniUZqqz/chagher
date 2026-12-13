# `gym/chagher_insight` — اتصالِ چغر به «کنترل بازدید و بازخورد مارکتینگ»

این پوشه بستهٔ `nm_insight` (که فقط روی سرور نصب می‌شود) را به دادهٔ واقعیِ چغر می‌چسباند. جدول و مایگریشن ندارد (جدول‌ها و مایگریشن‌ها در بستهٔ nm_insight‌اند). راهنمای کاملِ فارسی (برای مالک و مدیر سرور): [`docs/INSIGHT-fa.md`](../../../docs/INSIGHT-fa.md).

> این اپ فقط وقتی در `INSTALLED_APPS` می‌آید که `nm_insight` قابلِ import باشد و `CHAGHER_INSIGHT=0` نباشد (`gym/settings_server.py`). روی نسخهٔ توسعه (`gym/settings.py`) و بدونِ بسته هیچ اثری ندارد.

| فایل | کار |
|---|---|
| `middleware.py` | `ChagherInsightMiddleware`: زیرکلاسِ `InsightMiddleware` با سه افزوده (هویتِ دستگاه از توکن، رویدادهای کسب‌وکار، حذفِ درخواستِ محلی) |
| `identity.py` | شناسهٔ دستگاه از `Authorization: Token …` (HMAC)، تشخیصِ درخواستِ محلی؛ بدونِ دیتابیس |
| `events.py` | جدولِ `ROUTES` (نامِ مسیر ⇒ رویداد) و نامِ فارسیِ رویدادهای سفارشی؛ `emit()` |
| `signals.py` | رویدادِ `purchase` وقتی `TokenPurchase` پرداخت‌شده شد؛ پاک‌کردنِ دادهٔ تحلیلیِ کاربرِ حذف‌شده؛ سیگنالِ ورودِ بدونِ شمارهٔ خام |
| `adapters.py` | `resolve_user` (USER_RESOLVER)، `optout_checker`، `sms_adapter` (پیش‌فرض خاموش)، برچسبِ کاربر |
| `admin.py` | ادمینِ چغر ⇄ «کنترل بازدید»: پنلِ «📈 مارکتینگ» در صفحهٔ هر کاربر، ستونِ «آخرین بازدید»، فیلترهای «بازدید ثبت‌شده» و «از کدام کمپین»، و «مارکتینگِ خریدار» در خریدِ توکن (ارثبری از ادمین‌های `app`) |
| `scoped.py` | (۱٫۲٫۰؛ اصلاحِ ۱٫۲٫۱) «فقط مشتری‌های من» برای پنلِ بازاریابِ میدانی: `report(user_ids, request.GET, parts=…)` و `heatmap(user_ids, path, …)` با همان فیلترهای نوار؛ JSON، بی‌نشانیِ ادمین؛ هیچ پارامتری از دیوارِ مشتری‌ها بیرون نمی‌رود |
| `conversions.py` | قلاب‌های فقط‌خواندنیِ `CAMPAIGN_CONVERSIONS` (ثبت‌نام/سفارش/پرداختِ هر کمپین؛ سفارش و پرداخت فقط خریدارانِ همان کمپین با `campaign_buyer_ids`، و هر ردیفِ لینک‌دار `n` = تعدادِ ردیف‌های لینکش را دارد) و `TIMELINE_EXTRA` (ثبت‌نام، سفارش، برنامه روی خط زمانیِ کاربر) و جدولِ کسب‌وکارِ پنلِ کاربر |
| `conf.py` | تنظیماتِ `CHAGHER_INSIGHT` با پیش‌فرضِ امن |
| `apps.py` | وصل‌کردنِ سیگنال‌ها در `ready()` |
| `management/commands/chagher_insight_setup.py` | ساختِ قیف‌ها، امتیازِ سرنخ، قانون‌های هشدار/یادآوری (غیرفعال) و (با `--examples`) سه لینکِ کمپین |
| `templates/admin/nm_insight/` | سه قالبِ همنامِ بسته (نقشهٔ حرارتی، بازپخش، سرعت) با یادداشتِ «فقط برای صفحه‌های وب، نه اپ»؛ برای همین `chagher_insight` باید پیش از `nm_insight` در `INSTALLED_APPS` باشد |
| `deploy/` | هشت فایلِ systemd (چهار سرویس + چهار تایمر)، `install_timers.sh` و (۱٫۱٫۵) `ghost_cleanup.sh` — پاک‌سازیِ دستیِ «بازدیدکنندهٔ شبح»: آزمایشی؛ `--apply` اول نسخهٔ sqlite3-backup در `/root/backups/chg_lofix-<تاریخ>/` می‌گیرد؛ (۱٫۱٫۷) `check_counts.sh` — بازبینیِ فقط‌خواندنیِ «عدد == ردیف‌ها» روی دیتابیسِ زنده |
| `tests/` | ۱۲۴ آزمون (`test_filters_scoped.py`: فیلترِ یکپارچه در ۳۳ ورودی، نقشهٔ حرارتی با بخشِ صفحه و پنلِ «فقط مشتری‌های من»؛ شناسه، middleware، رویدادها، سیگنال‌ها، آداپتورها، setup، صفحه‌ها و ادمین، مسیرِ کاملِ مشتری، `test_marketing_links.py`: ارتباط‌های ادمین، `test_all_entries.py`: خزندهٔ همهٔ ۳۳ ورودیِ منو، `test_campaign_payments.py`: پرداختِ صفحهٔ کمپین فقط خریدارانِ همان کمپین و عدد == ردیف‌ها، `test_seeded_counts.py`: دنیای ساختگیِ کامل (آزمایش، خطا، هشدار، یادآوری، ضبط، آمار) با «عدد == ردیف‌ها» در همهٔ ورودی‌ها، `test_docs_consistent.py`: شمارِ آزمون و نسخهٔ نوشته‌شده در مستندات) |

خارج از این پوشه (تغییرهای کوچک در فایل‌های موجود): `gym/settings_server.py` (بلوکِ nm_insight)، `gym/urls.py` (`include('nm_insight.urls')` فقط اگر بسته نصب است)، `app/admin_layout.py` (گروهِ «کنترل بازدید» در منوی ادمین)، `app/templates/app/base.html` (یک خط: تگِ ردیاب)، `app/templatetags/chagher_insight_tags.py`.

## اجرای آزمون‌ها

```bash
cd /www/wwwroot/Cheghar/backend/gym
sudo -u www venv/bin/python manage.py test chagher_insight          # فقط وقتی nm_insight نصب است
```
آزمون‌ها صفِ درون‌پروسه‌ای دارند (ردیسِ سرور را لمس نمی‌کنند) و درخواست را مثلِ nginx با `X-Real-IP` می‌فرستند (`tests/base.py`).

## چطور یک رویدادِ تازه اضافه کنم؟

۱) نامِ مسیر (`name=` در `app/urls.py`) را پیدا کنید. ۲) در `events.py` یک سازنده (مثلِ `_custom('نام فارسی')`) و یک ردیف در `ROUTES` بنویسید: `'url_name': ('POST', 201, 201, سازنده)`. ۳) اگر قیف یا امتیازِ سرنخ می‌خواهد، در `chagher_insight_setup.py` اضافه و دستور را دوباره اجرا کنید (فقط چیزهای نبوده را می‌سازد). ۴) آزمون در `tests/test_events.py`.
