"""فیلترهای قالبِ پنل و گزارش‌های بازاریاب: fa (رقمِ فارسی)، money (مبلغ)، jd/jdt (تاریخ/زمانِ جلالی)، bar (عرضِ نوارِ پیشرفت)."""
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
