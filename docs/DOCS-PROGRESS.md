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
| `app/lib` (فلاتر) | ۵۴ | همه (≈۱۰۸۰ کلاس/تابع/متد/getter؛ متدهای تکراریِ `createState/initState/dispose` و کلاس‌های `State` توضیحِ استاندارد دارند) |

مستندات: `docs/ARCHITECTURE-fa.md`، `docs/FILES-fa.md` (خودکار از توضیحِ سرِ فایل‌ها)، `README-fa.md` در هر اپ/پوشهٔ اصلی (جمعاً ۱۵ فایل).

## عمداً پوشش داده نشد
- فایل‌های ساخته‌شده/وندور: `backend/gym/static/**`، `frontend/web/**` (خروجیِ فلاتر)، قفل‌ها، دادهٔ `dataset/`.
- پوستهٔ پلتفرم‌های فلاتر (`app/web`، `android`، `ios`، `linux`، `macos`، `windows`) — تولیدِ خودکار.
- `flutter_patch/` (کدِ آمادهٔ کپی که هنوز در اپ نیست؛ README خودش دارد) و `app/test/`.
- فایل‌های `*.bak-*` (نسخه‌های پشتیبانِ قدیمی).
- متدِ تو‌در‌توی `Migration` در مایگریشن‌ها.

## نگهداری (قاعدهٔ همیشگی)
۱. فایل/کلاس/تابعِ تازه ⇒ توضیحِ فارسیِ کوتاه (کار، ورودی/خروجی، اثرِ جانبی).
۲. `python tools/gen_files_doc.py > docs/FILES-fa.md` بعد از تغییرِ توضیحِ سرِ فایل‌ها.
۳. تغییرِ فقط‌توضیح را با `tools/check_comments_only.py` بسنجید.
۴. اگر ساختار/جریانِ مهمی عوض شد `docs/ARCHITECTURE-fa.md` (جدولِ «اگر خواستید X را عوض کنید») را به‌روز کنید.
