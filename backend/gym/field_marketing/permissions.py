"""ماتریسِ دسترسیِ هر بازاریاب: کدام فیلدِ مشتری را می‌تواند بعد از ثبت عوض کند و چه چیزهایی را می‌تواند ببیند.

قاعده‌ها (خواستِ مالک ۱۴۰۵/۰۹/۲۲):
  * ساختنِ مشتریِ تازه و افزودنِ یادداشت به‌طورِ پیش‌فرض مجاز است (پرچم‌های can_add_customers و can_add_notes).
  * فیلدهای هویتی (نام، شماره، نقش، باشگاه، شهر) به‌طورِ پیش‌فرض قفل‌اند؛ فیلدهای پیگیری (وضعیت، برچسب، پیگیریِ بعدی) باز.
  * مالک برای هر بازاریاب در ادمین تیک می‌زند؛ هر ویرایش (مجاز) با مقدارِ قبلی/بعدی در دفترِ تغییرات ثبت می‌شود.
  * سمتِ سرور دوباره چک می‌شود (`editable_for`)؛ فرستادنِ فیلدِ قفل در درخواست نادیده گرفته و در دفتر «ردشده» ثبت می‌شود.
"""

#: فیلدهای مشتری که مالک می‌تواند ویرایششان را به بازاریاب بدهد: (کلید، برچسبِ فارسی، هویتی؟)
CUSTOMER_FIELDS = [
    ('full_name', 'نام و نام خانوادگی', True),
    ('phone', 'شمارهٔ موبایل', True),
    ('role', 'نقش (مربی/ورزشکار/باشگاه)', True),
    ('gym_name', 'باشگاه / مجموعه', True),
    ('city', 'شهر', True),
    ('status', 'وضعیتِ پیگیری', False),
    ('tags', 'برچسب‌ها', False),
    ('next_follow_up', 'تاریخِ پیگیریِ بعدی', False),
]

#: برچسبِ فارسیِ هر فیلد (برای فرم‌ها و دفترِ تغییرات)
FIELD_LABELS = {k: label for k, label, _ in CUSTOMER_FIELDS}
FIELD_LABELS.update({'notes': 'یادداشت', 'claim_state': 'وضعیتِ انتساب', 'marketer': 'بازاریاب', 'user': 'حسابِ چغر',
                     'source': 'راهِ جذب', 'fee_eligible': 'دستمزدِ جذب دارد', 'commission_from': 'کمیسیون از'})

#: کلیدهای مجاز (برای اعتبارسنجیِ JSON ِ ذخیره‌شده)
FIELD_KEYS = [k for k, _, _ in CUSTOMER_FIELDS]

#: پرچم‌های «چه چیزی را ببیند» روی مدلِ بازاریاب: (نامِ فیلد، برچسب، پیش‌فرض)
VISIBILITY_FLAGS = [
    ('see_analytics', 'دادهٔ «کنترل بازدید» مشتری‌هایش (بازدید، نشست، صفحه، رویداد، قیف)', True),
    ('see_heatmap', 'نقشهٔ حرارتیِ کلیک و اسکرولِ مشتری‌هایش', True),
    ('see_replay', 'پخشِ ضبطِ نشستِ مشتری‌هایش', False),
    ('see_payments', 'مبلغِ خریدهای مشتری‌هایش', True),
    ('see_phone', 'شمارهٔ کاملِ مشتری (وگرنه وسطش پوشیده می‌شود)', True),
]


def default_editable_fields():
    """پیش‌فرضِ «فیلدهای قابلِ ویرایش» برای بازاریابِ تازه: فقط فیلدهای پیگیری (هویتی‌ها قفل). خروجی: فهرستِ تازه (برای JSONField)."""
    return [k for k, _, identity in CUSTOMER_FIELDS if not identity]


def editable_for(marketer):
    """فهرستِ کلیدهای قابلِ ویرایش برای یک بازاریاب (فقط کلیدهای شناخته‌شده، به ترتیبِ CUSTOMER_FIELDS)؛ بازاریابِ غیرفعال ⇒ هیچ."""
    if marketer is None or not marketer.is_active:
        return []
    chosen = set(marketer.editable_fields or [])
    return [k for k in FIELD_KEYS if k in chosen]


def can_edit(marketer, field):
    """آیا این بازاریاب اجازهٔ ویرایشِ این فیلدِ مشتری را دارد؟"""
    return field in editable_for(marketer)


def mask_phone(phone):
    """شماره را با پوشاندنِ وسطش نشان می‌دهد: 0912***4567 (برای بازاریابی که see_phone ندارد)."""
    p = str(phone or '')
    if len(p) < 7:
        return '***' if p else ''
    return p[:4] + '***' + p[-4:]
