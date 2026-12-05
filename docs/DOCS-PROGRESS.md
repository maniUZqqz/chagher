# پیشرفتِ مستندسازیِ چغر

آخرین به‌روزرسانی: ۱۴۰۵/۰۹/۱۱ (۲۰۲۶-۱۲-۰۲). هدف: هر فایل سرِ خودش توضیح دارد و هر کلاس/تابع/متد یک docstring (پایتون) یا `///` (Dart) تا بدونِ Claude Code هم بشود روی پروژه کار کرد.
**اثبات «فقط توضیح»:** `python tools/check_comments_only.py --git HEAD` (پایتون: ast.dump بدونِ docstring؛ Dart: دنبالهٔ توکن بدونِ کامنت) برای همهٔ فایل‌های تغییریافته OK شد.

## پوشه‌های انجام‌شده

| پوشه | فایل‌ها | اعلان‌های دارای توضیح |
|---|---|---|
| `backend/gym/gym` (تنظیمات) | ۶ | همه |
| `backend/gym/app` (کد) | ۴۹ | همه |
| `backend/gym/app/tests` | ۳۳ | همه |
| `backend/gym/accounting` | ۱۶ + `tests.py` | همه |
| `backend/gym/portfolio` | ۱۱ + `tests.py` | همه |
| `backend/gym/ai_engine` | ۴ | همه (دو فایلِ `*_Old` هم برچسبِ «قدیمی» دارند) |
| `backend/gym/pdf_generator` | ۱ | همه |
| `backend/gym/manage.py`، `translate_steps.py` | ۲ | همه |
| `backend/gym/**/migrations` | ۵۱ | فقط توضیحِ یک‌خطیِ سرِ فایل (خودکار ساخته می‌شوند) |
| `app/lib` (فلاتر) | ۵۴ | همه (≈۱۰۸۰ کلاس/تابع/متد/getter، با توابعِ تودرتو؛ `initState`/`dispose`/کلاس‌های `State` توضیحِ اختصاصیِ خودشان را دارند؛ فقط `createState` استاندارد است) |
| `app/test` (آزمون‌های فلاتر) | ۴ | توضیحِ سرِ فایل (بدونِ تغییرِ کد) |
| `backend/gym/chagher_insight` (اتصالِ «کنترل بازدید»، ۱۴۰۵/۰۹/۱۱) | ۱۷ (کد + آزمون) | همه |

مستندات: `docs/ARCHITECTURE-fa.md`، `docs/FILES-fa.md` (خودکار از توضیحِ سرِ فایل‌ها)، `README-fa.md` در هر اپ/پوشهٔ اصلی (جمعاً ۱۵ فایل).

## عمداً پوشش داده نشد
- فایل‌های ساخته‌شده/وندور: `backend/gym/static/**`، `frontend/web/**` (خروجیِ فلاتر)، قفل‌ها، دادهٔ `dataset/`.
- پوستهٔ پلتفرم‌های فلاتر (`app/web`، `android`، `ios`، `linux`، `macos`، `windows`) — تولیدِ خودکار.
- `flutter_patch/` (کدِ آمادهٔ کپی که هنوز در اپ نیست؛ README خودش دارد).
- فایل‌های `*.bak-*` (نسخه‌های پشتیبانِ قدیمی).
- متدِ تو‌در‌توی `Migration` در مایگریشن‌ها.

## دورِ اصلاح (۱۴۰۵/۰۹/۱۱، پس از بازبینی)
بازبینی چند ادعای نادرست و کمبود پیدا کرد؛ همه فقط با تغییرِ توضیح/مستند اصلاح شد (کد دست‌نخورده؛ `check_comments_only.py` برای همهٔ فایل‌های کد OK است):
- **بازگشتِ توکنِ رزروشده** (`reclaim_expired_tokens`) زمان‌بندی ندارد و «cron روزانه» نادرست بود ⇒ ARCHITECTURE بخشِ ۸، docstringِ دستور، `README.md` ِ قدیمی و یادداشتِ کنارِ `help_text`/توضیحِ ادمین (متنِ خودِ ادمین چون کد/مایگریشن است عوض نشد).
- **متغیرهای محیطی**: `DJANGO_DEBUG`، `DJANGO_CSRF_TRUSTED_ORIGINS`، `DJANGO_CORS_ALLOWED_ORIGINS` (و چند نامِ README ِ قدیمی) خوانده نمی‌شوند ⇒ ARCHITECTURE بخشِ ۱۱ با فهرستِ واقعی، یادداشت در `settings.py` و `README.md`.
- **اپِ فلاتر**: `MaterialApp` تمِ چغر/locale/RTL ندارد و `buildAppTheme()` صدا زده نمی‌شود ⇒ `main.dart`، `app_theme.dart`، ARCHITECTURE بخش‌های ۹ و ۱۲، `README-fa.md`.
- `PeekRegisterCodeView.get`: در حالتِ خاموش ۴۰۳ می‌دهد (نه ۴۰۴).
- **FILES-fa.md**: ردیف‌ها دیگر وسطِ جمله بریده نمی‌شوند؛ فقط «خطِ اولِ توضیحِ سرِ فایل» می‌آید (باید یک جملهٔ کامل باشد) و `gen_files_doc.py --check` ردیفِ ناقص را می‌گیرد. خطِ اولِ ۲۰ فایلِ پایتون بازنویسی و برای ۴ آزمونِ فلاتر نوشته شد (از جمله `admin_layout.py`، `ai_bridge.py`، `branding.py` که نقلِ گزارشِ مالک بودند). آزمون‌های فلاتر (`app/test`) هم به فهرست آمدند.
- نکته‌های nginx (ریدایرکتِ `/chagher/`، `/chagherpanel/`، مسیرِ جدای `next-otp`/`mark-sent`) در ARCHITECTURE بخشِ ۳.۱.
- توضیح‌های کهنه: آدرسِ سرورِ قبلی (185.239.3.189) در `settings.py`، `settings_server.py`، `pdf_gen.py` و بلوکِ «فعلاً HTTP» در `settings_server.py` با یادداشتِ «کهنه» علامت خورد.
- ۸ تابعِ تودرتوی Dart توضیح گرفتند؛ ۲۶ `initState`، ۲۴ `dispose` و ۴۰ کلاسِ `State` متنِ اختصاصی گرفتند.
- docstringِ ویوهای API که در `/api/docs/` عمومی دیده می‌شوند از عبارت‌های داخلی («باگِ اولِ گزارشِ مالک»، نامِ داخلیِ کلاس‌ها، `select_for_update`) پاک شدند.

## نگهداری (قاعدهٔ همیشگی)
۱. فایل/کلاس/تابعِ تازه ⇒ توضیحِ فارسیِ کوتاه (کار، ورودی/خروجی، اثرِ جانبی).
۲. `python tools/gen_files_doc.py > docs/FILES-fa.md` بعد از تغییرِ توضیحِ سرِ فایل‌ها (و `--check` برای دیدنِ ردیف‌های ناقص؛ خطِ اولِ توضیحِ هر فایل باید یک جملهٔ کامل باشد).
۳. تغییرِ فقط‌توضیح را با `tools/check_comments_only.py` بسنجید.
۴. اگر ساختار/جریانِ مهمی عوض شد `docs/ARCHITECTURE-fa.md` (جدولِ «اگر خواستید X را عوض کنید») را به‌روز کنید.

## دورِ اصلاحِ دوم (۱۴۰۵/۰۹/۱۲)
بازبینی دوباره ۷ توضیحِ نادرستِ Dart پیدا کرد: تابعِ کمکیِ `_resolveDeviceType` در صفحه‌های `app/lib/pages/*.dart`، `dashboard/dashboard.dart` و `varzeshkar_side/input.dart` می‌گفت «از کوتاه‌ترین ضلعِ صفحه» ولی کد `MediaQuery.sizeOf(context).width` (عرض) را می‌خواند (فقط `responsive.dart` واقعاً `shortestSide` می‌خواند). هر ۹ نسخه (۷ نادرستِ گزارش‌شده + ۲ نسخهٔ هم‌متن) درست شد؛ فقط توضیح (`check_comments_only.py` OK).
