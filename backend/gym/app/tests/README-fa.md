# `gym/app/tests` — آزمون‌های اپِ app

اجرا: `python manage.py test app` (یا یک فایل: `python manage.py test app.tests.test_tokens`). آزمون‌ها آفلاین‌اند: AI، PDF و درگاهِ پرداخت mock می‌شوند و rate-limit خاموش است (`BaseAPITestCase` در `utils.py`).

| فایل | موضوع |
|---|---|
| `utils.py` | پایهٔ آزمون‌های API (ورود با توکن) |
| `test_auth.py` | ثبت‌نام، ورود، بازیابیِ رمز (OTP)، تغییرِ رمز، throttle، پروفایل |
| `test_models.py`، `test_wallet_sync.py` | مدل‌ها و کیفِ توکن |
| `test_tokens.py`، `test_card_payment.py`، `test_payment_*.py`، `test_admin_charge.py` | خرید توکن، درگاه، کارت‌به‌کارت، رسید، دفتر |
| `test_ai_*.py`، `test_unit_economics.py` | زنجیرهٔ ارائه‌دهنده‌های AI، سهمیه، پلِ شنونده، هزینه و سود |
| `test_programs.py`، `test_share_code.py`، `test_manual_program.py`، `test_coach_*.py` | برنامه، کدِ اشتراک، برنامهٔ دستی، ابزارهای مربی |
| `test_pdf_layout.py` | چیدمانِ PDF |
| `test_b2c*.py`، `test_app_bridge.py` | ورزشکارِ شخصی، میزبان‌های B2C، پلِ اپ ⇄ وب |
| `test_equipment_scan.py`، `test_form_check.py`، `test_unified_library.py`، `test_suggestions.py` | اسکن، فرم‌چک، کتابخانه، پیشنهاد |
| `test_sms_gateway*.py`، `test_content.py` | دروازهٔ پیامک، محتوای سایت |
| `test_chgpolish.py` | (chgpolish ۱۴۰۵/۰۹/۲۸) تماسِ بازبینِ زنده وضعیتِ «آخرین تماسِ گوشی» را عوض نمی‌کند؛ لودرِ env از stdin (هیچ مقداری در argv)؛ اسکریپت‌های deploy بی env در خطِ فرمان و بی جعلِ UA ِ گوشی؛ راهنمای https ِ کلیدِ گیت‌وی و `--setup`؛ برگشتِ chgsec با وصلهٔ معکوس و امتناع در تداخل؛ `chgpolish-nginx-xfp.sh --check` (فقط روی سرور) |
| `test_insightup.py` | (insightup ۱۴۰۵/۰۹/۲۹) `chgpolish-rollback.sh` روی درختِ ساختگی: فقط تکه‌های chgpolish برمی‌گردند، کارِ بعدی و rollback ِ امنِ chgsec می‌مانند، فقط map ِ nginx عوض می‌شود، تداخل ⇒ امتناع؛ کامنتِ فارسیِ map (`--render`)؛ کامنتِ فارسیِ همهٔ تابع‌های پوستهٔ chgpolish. |
| `test_security_otp.py` | امنیتِ کدِ پیامکی: کد در پاسخ نیست و peek ۴۰۴ است، سقفِ ارسال/حدس (شماره و آی‌پی)، کدِ اضطراریِ تأییدشده، کلیدِ گیت‌وی (باز/نرم/اجباری)، webhook، «هیچ کدی در لاگ نیست»، ریدایرکتِ https |
| `test_security_settings.py` | تنظیماتِ امنیتی در پروسهٔ جدا (کلیدِ جنگو، پرچمِ تولید، کوکیِ Secure، HSTS، فهرستِ CORS/CSRF) و رفتارِ واقعیِ هدرهای CORS |
