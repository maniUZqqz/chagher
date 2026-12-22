"""قالب‌بندیِ نمایشیِ پنل و گزارش‌های بازاریاب: رقمِ فارسی، مبلغ با جداکننده، درصدِ اعشاری، تاریخِ جلالی و مدت؛ بی‌وابستگی به nm_insight."""
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from django.utils import timezone

_FA = str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹')
_PHONE = re.compile(r'^\+?\d{10,13}$')
_THOUSANDS = re.compile(r'(?<=\d),(?=\d{3}(?:\D|$))')


def percent(value):
    """درصد (Decimal/عدد/متن) به رقمِ فارسی با ممیزِ «٫» و بی‌صفرِ اضافه و بی‌نمادِ علمی (chgfield2؛ پیش‌تر ۱۰٫۰۰ «1E+1» می‌شد).

    نمونه: Decimal('10.00') ⇒ «۱۰»، Decimal('12.50') ⇒ «۱۲٫۵»، None ⇒ «۰». مقدارِ نامعتبر همان متن با رقمِ فارسی."""
    if value in (None, ''):
        return fa(0)
    try:
        s = format(Decimal(str(value)).normalize(), 'f')
    except (InvalidOperation, ValueError):
        return fa(value)
    if '.' in s:
        s = s.rstrip('0').rstrip('.')
    return fa(s or '0').replace('.', '٫')


def log_value(value):
    """مقدارِ قبلی/تازهٔ دفترِ تغییرات برای نمایش (chgfield2): رقم‌ها فارسی و جداکنندهٔ هزارگانِ «,» ⇒ «٬» (۵۰٬۰۰۰ تومان)؛
    شمارهٔ موبایل/تلفن همان‌طور که در بقیهٔ پنل (چپ‌به‌راست، رقمِ لاتین) دیده می‌شود دست نمی‌خورد. ورودی/خروجی: متن."""
    s = '' if value is None else str(value)
    if _PHONE.match(s.strip()):
        return s
    return fa(_THOUSANDS.sub('٬', s))


def fa(value):
    """رقم‌های لاتین را فارسی می‌کند (None ⇒ '')."""
    return '' if value is None else str(value).translate(_FA)


def money(value):
    """مبلغِ صحیح با جداکنندهٔ هزارگان و رقمِ فارسی (مثلاً ۱٬۲۵۰٬۰۰۰)."""
    try:
        return fa('{:,}'.format(int(value or 0))).replace(',', '٬')
    except (TypeError, ValueError):
        return fa(value)


def number(value, empty='نامعلوم'):
    """عددِ اعتبار/هزینه با رقمِ فارسی، جداکننده و حداکثر سه رقمِ اعشار (۱٬۲۳۴٫۵)؛ None ⇒ empty."""
    if value is None:
        return empty
    s = '{:,.3f}'.format(value).rstrip('0').rstrip('.')
    return fa(s.replace(',', '٬').replace('.', '٫'))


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
