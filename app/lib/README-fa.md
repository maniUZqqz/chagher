# `app/lib` — سورسِ اپِ فلاتر چغر

مسیرِ اجرا: `main.dart` ⇒ `core/session/session_bootstrap.dart` ⇒ (مربی) `dashboard/` ، (مشتریِ باشگاه) `varzeshkar_side/` ، یا صفحهٔ ورود `rigester-login/`.

| پوشه / فایل | کار |
|---|---|
| `main.dart` | نقطهٔ ورود |
| `core/` | آدرس و مسیرهای API، نشست، ذخیره/باز کردنِ PDF (وب و موبایل) |
| `rigester-login/` | ورود/ثبت‌نام + `ApiService` (هستهٔ تماس با سرور) |
| `dashboard/`، `sidbar/`، `pages/` | پنلِ مربی: قاب، ناوبری، صفحه‌ها |
| `coach_tools/` | ابزارهای مربی: برنامه‌سازِ دستی، حرکات، تمپلیت، ورزشکارها |
| `varzeshkar_side/` | پنلِ مشتریِ باشگاه (ورزشکار) |
| `theme/`، `colors.dart`، `responsive.dart` | رنگ‌ها (`colors.dart`؛ صفحه‌ها مستقیم از آن می‌خوانند)، واکنش‌گرایی، و `theme/app_theme.dart` (⚠ ThemeData ِ آماده ولی هنوز به `MaterialApp` وصل نیست) |
| `loging_system/`، `cookis/` | لاگ و لایهٔ نشستِ مرورگر |

قواعد: مسیرِ API فقط در `core/network/server_endpoints.dart`؛ تماس با سرور فقط از `ApiService`/`AthleteApi`/`CoachToolsApi`؛ رنگ فقط از `colors.dart`. جزئیات: [`docs/ARCHITECTURE-fa.md`](../../docs/ARCHITECTURE-fa.md) و [`docs/FILES-fa.md`](../../docs/FILES-fa.md).
