# `gym/pdf_generator` — ساختِ PDF

`pdf_gen.py`: متنِ برنامه (یا مدلِ ساخت‌یافتهٔ برنامهٔ دستی) را تجزیه، به ستون/جدول تبدیل و با **WeasyPrint** PDF می‌کند؛ در نبودِ آن **ReportLab** (راست‌به‌چپ با `arabic-reshaper` و `python-bidi`).

- ورودی‌های اصلی: `generate_pdf`، `generate_workout_pdf`، `generate_meal_pdf` (از `app/views.py`).
- لوگوی چغر و لوگوی باشگاه بالای صفحه؛ هر حرکت لینکِ `/exercise/<id>/`.
- فونتِ فارسی: `GYM_PDF_FONT_PATH` یا فونتِ سیستم. دارایی‌ها: `assets/`.
- آزمون: `app/tests/test_pdf_layout.py`.
