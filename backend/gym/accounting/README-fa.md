# `gym/accounting` — حسابداریِ دوطرفه (فقط ادمین)

سرفصل‌های سه‌سطحی، شرکا، سالِ مالی، سندِ حسابداری (پیش‌نویس ⇐ قطعی ⇐ برگشتی) و گزارش‌ها. **جدا از دفترِ توکنیِ `LedgerEntry` در app.**

| فایل | کار |
|---|---|
| `models.py` | `Account`، `Partner`، `FiscalYear`، `JournalEntry`، `JournalLine`، `AccountingSettings` |
| `services.py` | **همهٔ نوشتن‌ها از اینجا** (`create_entry`، `post_entry`، `reverse_entry`، `record_*`، `close_year`، `import_payments`) |
| `reports.py` | سود و زیان، ترازنامه، تراز آزمایشی، دفتر، شرکا، نقد، داشبورد |
| `views.py`، `forms.py`، `admin.py` | صفحه‌ها، فرم‌های ساده (هزینه، درآمد، آورده، برداشت، انتقال)، ادمین |
| `db.py` | تریگرهای SQLite که سندِ قطعی را در دیتابیس قفل می‌کنند |
| `jalali.py` | تقویمِ جلالی؛ `seed.py` سرفصل‌های پیش‌فرض؛ `templatetags/` تگ‌های قالب |
| `management/commands/accounting_import_payments.py` | واردکردنِ پرداخت‌ها به سند |
| `templates/admin/accounting/` | قالب‌های صفحه‌ها |

قاعده: سندِ قطعی تغییر/حذف نمی‌شود؛ اصلاح = «سندِ برگشتی». مبلغ‌ها عددِ صحیح‌اند. آزمون: `python manage.py test accounting`.
