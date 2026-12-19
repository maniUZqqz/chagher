"""ثبتِ دفترِ تغییراتِ بازاریابان: هر ساخت/ویرایش/یادداشت/تصمیم با فیلد، مقدارِ قبلی و تازه، انجام‌دهنده، آی‌پی و دستگاه.

مالک در ادمین («دفترِ تغییرات») همه را با فیلتر می‌بیند؛ بازاریاب در صفحهٔ هر مشتری فقط تاریخچهٔ همان مشتری را.
هیچ تابعی این‌جا خطا بالا نمی‌دهد که کارِ اصلی (ذخیرهٔ مشتری) را خراب کند؛ خطای ثبت فقط در لاگ می‌رود.
"""
import datetime as _dt
import logging
from decimal import Decimal

from .models import FieldChangeLog
from .permissions import FIELD_LABELS

log = logging.getLogger('field_marketing')

_LOOPBACK = ('127.0.0.1', '::1')


def client_ip(request):
    """آی‌پیِ واقعیِ کاربر: پشتِ nginx ِ همین سرور (REMOTE_ADDR محلی) از X-Real-IP، وگرنه REMOTE_ADDR؛ نامعتبر ⇒ None."""
    if request is None:
        return None
    meta = request.META
    ip = (meta.get('REMOTE_ADDR') or '').strip()
    if ip in _LOOPBACK:
        real = (meta.get('HTTP_X_REAL_IP') or '').strip()
        if real:
            ip = real
    try:
        import ipaddress
        return str(ipaddress.ip_address(ip))
    except ValueError:
        return None


def device_label(user_agent):
    """برچسبِ کوتاهِ فارسیِ دستگاه از User-Agent («موبایل · Android · Chrome»)؛ اگر nm_insight باشد از تجزیه‌گرِ همان، وگرنه تشخیصِ ساده."""
    ua = (user_agent or '')[:400]
    if not ua:
        return ''
    try:
        from nm_insight.ua import parse_ua
        info = parse_ua(ua)
        kind = 'تبلت' if info.get('is_tablet') else ('موبایل' if info.get('is_mobile') else 'رایانه')
        parts = [kind, info.get('os_family') or '', info.get('browser_family') or '']
        return ' · '.join(p for p in parts if p)[:120]
    except Exception:
        pass
    low = ua.lower()
    kind = 'تبلت' if ('ipad' in low or 'tablet' in low) else ('موبایل' if 'mobi' in low or 'android' in low or 'iphone' in low else 'رایانه')
    os_name = next((n for k, n in (('android', 'Android'), ('iphone', 'iOS'), ('ipad', 'iOS'), ('windows', 'Windows'),
                                   ('mac os', 'macOS'), ('linux', 'Linux')) if k in low), '')
    br = next((n for k, n in (('edg/', 'Edge'), ('opr/', 'Opera'), ('chrome', 'Chrome'), ('firefox', 'Firefox'), ('safari', 'Safari'))
               if k in low), '')
    return ' · '.join(p for p in (kind, os_name, br) if p)


def show(value):
    """مقدار را برای دفترِ تغییرات به متن تبدیل می‌کند: تاریخ ⇒ جلالی، None ⇒ خالی، بقیه str."""
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'بله' if value else 'خیر'
    if isinstance(value, (_dt.date, _dt.datetime)):
        from accounting import jalali
        return jalali.fmt_datetime(value) if isinstance(value, _dt.datetime) else jalali.fmt(value)
    if isinstance(value, (list, tuple)):
        return '، '.join(str(v) for v in value)
    if isinstance(value, Decimal):
        return format(value.normalize(), 'f')          # ۱۰٫۰۰ و ۱۰ یکی‌اند: «10»
    return str(value)


def record(*, actor_kind, actor_label='', marketer=None, customer=None, object_type='customer', object_id=None, action='update',
           field='', field_label='', old='', new='', request=None):
    """یک ردیفِ دفترِ تغییرات می‌سازد و برمی‌گرداند (یا None اگر نشد). مقدارها با show() متن می‌شوند؛ آی‌پی و دستگاه از request."""
    try:
        ua = (request.META.get('HTTP_USER_AGENT', '') if request is not None else '')[:300]
        return FieldChangeLog.objects.create(
            marketer=marketer if marketer is not None else (customer.marketer if customer is not None else None),
            customer=customer, actor_kind=actor_kind, actor_label=(actor_label or '')[:120], object_type=object_type,
            object_id=object_id if object_id is not None else (customer.pk if customer is not None and object_type == 'customer' else None),
            action=action, field=field[:40], field_label=(field_label or FIELD_LABELS.get(field, field))[:80],
            old_value=show(old), new_value=show(new), ip=client_ip(request), device=device_label(ua), user_agent=ua)
    except Exception:
        log.exception('field_marketing: ثبتِ دفترِ تغییرات نشد')
        return None


def record_diff(obj, before, fields, *, actor_kind, actor_label='', request=None, object_type='customer', marketer=None, customer=None):
    """فیلدهایی را که بینِ before (dict مقدارهای قبلی) و obj فرق کرده‌اند یکی‌یکی ثبت می‌کند. خروجی: فهرستِ کلیدهای عوض‌شده."""
    changed = []
    for f in fields:
        old, new = before.get(f), getattr(obj, f, None)
        if show(old) == show(new):
            continue
        changed.append(f)
        record(actor_kind=actor_kind, actor_label=actor_label, marketer=marketer, customer=customer, object_type=object_type,
               object_id=obj.pk, action='update', field=f, field_label=_label_of(obj, f), old=_display(obj, f, old),
               new=_display(obj, f, new), request=request)
    return changed


def snapshot(obj, fields):
    """مقدارهای فعلیِ چند فیلد (برای مقایسه بعد از ذخیره)."""
    return {f: getattr(obj, f, None) for f in fields}


def _label_of(obj, f):
    """برچسبِ فارسیِ فیلد: اول از فهرستِ دسترسی‌ها، بعد verbose_name ِ مدل."""
    if f in FIELD_LABELS:
        return FIELD_LABELS[f]
    try:
        return str(obj._meta.get_field(f).verbose_name)
    except Exception:
        return f


def _display(obj, f, value):
    """مقدارِ فیلدِ انتخابی (choices) را با برچسبِ فارسی‌اش برمی‌گرداند؛ کلیدِ خارجی ⇒ str ِ رکورد."""
    try:
        field = obj._meta.get_field(f)
    except Exception:
        return value
    if getattr(field, 'choices', None) and value not in (None, ''):
        return '%s' % dict(field.flatchoices).get(value, value)
    if field.is_relation and value is not None and not hasattr(value, '_meta'):
        try:
            return str(field.related_model.objects.filter(pk=value).first() or value)
        except Exception:
            return value
    return value
