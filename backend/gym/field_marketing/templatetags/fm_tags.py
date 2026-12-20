"""فیلترهای قالبِ پنل و گزارش‌های بازاریاب: fa (رقمِ فارسی)، money (مبلغ)، percent (درصد)، jd/jdt (تاریخ/زمانِ جلالی)، bar (عرضِ نوار)."""
from django import template

from field_marketing import fmt

register = template.Library()


@register.filter
def fa(value):
    """رقم‌های لاتین ⇒ فارسی."""
    return fmt.fa(value)


@register.filter
def money(value):
    """مبلغ با جداکنندهٔ هزارگان و رقمِ فارسی."""
    return fmt.money(value)


@register.filter
def percent(value):
    """درصد (Decimal/عدد) با رقمِ فارسی و بی‌نمادِ علمی: ۱۰٫۰۰ ⇒ «۱۰»، ۱۲٫۵۰ ⇒ «۱۲٫۵» (chgfield2-fix؛ جای `.normalize|fa` که «۱E+۱» می‌داد)."""
    return fmt.percent(value)


@register.filter
def jd(value):
    """تاریخِ جلالی (بی‌ساعت)."""
    return fmt.jdate(value)


@register.filter
def jdt(value):
    """تاریخ و ساعتِ جلالی."""
    return fmt.jdate(value, True)


@register.filter
def bar(value):
    """درصد را برای عرضِ نوار به ۰..۱۰۰ می‌بُرد (None ⇒ ۰)."""
    try:
        return max(0, min(100, int(value or 0)))
    except (TypeError, ValueError):
        return 0
