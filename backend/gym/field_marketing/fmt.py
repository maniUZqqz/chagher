"""قالب‌بندیِ نمایشیِ پنل و گزارش‌های بازاریاب: رقمِ فارسی، مبلغ با جداکننده، تاریخِ جلالی و مدت؛ بی‌وابستگی به nm_insight."""
from datetime import date, datetime

from django.utils import timezone

_FA = str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹')


def fa(value):
    """رقم‌های لاتین را فارسی می‌کند (None ⇒ '')."""
    return '' if value is None else str(value).translate(_FA)


def money(value):
    """مبلغِ صحیح با جداکنندهٔ هزارگان و رقمِ فارسی (مثلاً ۱٬۲۵۰٬۰۰۰)."""
    try:
        return fa('{:,}'.format(int(value or 0))).replace(',', '٬')
    except (TypeError, ValueError):
        return fa(value)


def jdate(value, with_time=False):
    """تاریخ/زمان ⇒ «۱۴۰۵/۰۹/۲۲» (و «۱۴:۳۰» اگر with_time) به وقتِ تهران؛ خالی ⇒ '—'."""
    if not value:
        return '—'
    from accounting import jalali
    if isinstance(value, datetime):
        if timezone.is_aware(value):
            value = timezone.localtime(value)
        return fa(jalali.fmt_datetime(value) if with_time else jalali.fmt(value.date()))
    if isinstance(value, date):
        return fa(jalali.fmt(value))
    return fa(value)


def duration(seconds):
    """مدت به‌صورتِ «۳ دقیقه و ۱۲ ثانیه» یا «۱ ساعت و ۵ دقیقه»."""
    s = int(seconds or 0)
    h, r = divmod(s, 3600)
    m, sec = divmod(r, 60)
    if h:
        return '%s ساعت و %s دقیقه' % (fa(h), fa(m))
    if m:
        return '%s دقیقه و %s ثانیه' % (fa(m), fa(sec))
    return '%s ثانیه' % fa(sec)


def pct(part, whole):
    """درصدِ part از whole (عددِ صحیح؛ مخرجِ صفر ⇒ ۰)."""
    try:
        return int(round(100.0 * float(part) / float(whole))) if whole else 0
    except (TypeError, ValueError):
        return 0
