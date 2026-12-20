"""chgfield3 — کدهای تخفیفِ خودِ بازاریاب: ساخت، ویرایش، حذف (یا غیرفعال‌سازی) و آمارِ استفاده، فقط در حدِ اجازهٔ مالک.

کد همان «کدِ تخفیف» ِ معمولیِ چغر (app.DiscountCode) است تا مسیرِ خرید، اعتبارسنجی، «استفاده‌های کد تخفیف» و «دفتر حساب» دست نخورند؛
MarketerDiscountCode فقط مالکیت را نگه می‌دارد. قاعده‌ها:
  * بازاریاب فقط کدهای خودش را می‌بیند/ویرایش/حذف می‌کند (ویو با marketer=خودش می‌گیرد؛ این‌جا هم دوباره چک می‌شود).
  * درصد ≤ «سقفِ درصدِ تخفیف»، سقفِ استفاده ≤ «سقفِ دفعاتِ استفاده» و تعدادِ کدهای فعال ≤ «سقفِ کدهای فعال» ِ ماتریسِ دسترسی.
  * کدی که مشتری استفاده کرده یا در سفارشی آمده پاک نمی‌شود: «حذف» آن را غیرفعال می‌کند (پیامِ فارسی)؛ نامش هم دیگر عوض نمی‌شود.
  * کمیسیونِ «سازندهٔ کد» برای کدِ بازاریاب صفر است: درآمدِ بازاریاب فقط از دفترِ درآمدِ خودش می‌آید (دوبار پرداخت نشود).
  * هر ساخت/ویرایش/حذف/غیرفعال‌سازی با مقدارِ قبلی و تازه در دفترِ تغییرات ثبت می‌شود.
"""
import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from . import changelog, fmt
from .models import MarketerDiscountCode
from .permissions import mask_phone

#: الگوی کد: حروفِ لاتین، عدد، خط تیره و زیرخط؛ ۴ تا ۳۰ نویسه (بزرگ‌حرف ذخیره می‌شود، مثلِ ادمینِ چغر)
CODE_RE = re.compile(r'^[A-Z0-9_\-]{4,30}$')
#: فیلدهایی از کد که در دفترِ تغییرات می‌آیند (کلید ⇒ برچسب)
LOGGED = [('code', 'متنِ کد'), ('discount_percent', 'درصدِ تخفیف'), ('max_uses', 'سقفِ دفعاتِ استفاده'), ('is_active', 'فعال')]


def normalize(code):
    """متنِ کد را مثلِ ادمینِ چغر یکسان می‌کند: بی‌فاصله و بزرگ‌حرف."""
    return re.sub(r'\s+', '', code or '').upper()


def blocker(marketer):
    """چرا این بازاریاب الان نمی‌تواند کد بسازد؟ متنِ فارسی یا '' اگر می‌تواند (سقفِ کدهای فعال جدا در create سنجیده می‌شود)."""
    if not marketer.is_active:
        return 'حسابِ بازاریابیِ شما غیرفعال است.'
    if not marketer.can_create_discount_codes:
        return 'مالک اجازهٔ ساختِ کدِ تخفیف را برای شما باز نکرده است.'
    if marketer.chagher_user_id is None:
        return 'هنوز حسابِ چغرِ شما به پنلِ بازاریابی وصل نشده است؛ از مالک بخواهید وصلش کند.'
    return ''


def _own(marketer, mcode):
    """اگر کد مالِ این بازاریاب نیست ⇒ PermissionDenied."""
    if mcode.marketer_id != marketer.pk:
        raise PermissionDenied('not yours')


def is_used(discount):
    """آیا مشتری‌ای این کد را استفاده کرده یا سفارشی (حتی پرداخت‌نشده) به آن اشاره می‌کند؟ (پس حذفِ واقعی ممنوع)"""
    return bool(discount.used_count) or discount.usages.exists() or discount.purchases.exists()


def active_count(marketer, exclude_pk=None):
    """شمارِ کدهای فعالِ این بازاریاب (به‌جز exclude_pk)."""
    qs = MarketerDiscountCode.objects.filter(marketer=marketer, discount__is_active=True)
    if exclude_pk:
        qs = qs.exclude(pk=exclude_pk)
    return qs.count()


def check_limits(marketer, percent, max_uses, will_be_active, exclude_pk=None):
    """درصد، سقفِ استفاده و تعدادِ کدهای فعال را با ماتریسِ دسترسی می‌سنجد. خطا ⇒ ValidationError (dict ِ فیلد ⇒ پیامِ فارسی)."""
    errors = {}
    cap = int(marketer.max_discount_percent or 0)
    if percent is None or percent < 1 or percent > cap:
        errors['discount_percent'] = 'درصدِ تخفیف باید بینِ ۱ و %s باشد (سقفی که مالک گذاشته).' % fmt.fa(cap)
    if marketer.max_code_uses is not None:
        if max_uses is None:
            errors['max_uses'] = 'سقفِ دفعاتِ استفاده را بنویسید (حداکثر %s).' % fmt.fa(marketer.max_code_uses)
        elif max_uses > marketer.max_code_uses:
            errors['max_uses'] = 'سقفِ دفعاتِ استفاده حداکثر %s است.' % fmt.fa(marketer.max_code_uses)
    if max_uses is not None and max_uses < 1:
        errors['max_uses'] = 'سقفِ دفعاتِ استفاده دست‌کم ۱ است.'
    if will_be_active and marketer.max_active_codes is not None and active_count(marketer, exclude_pk) >= marketer.max_active_codes:
        errors['is_active'] = 'حداکثر %s کدِ فعالِ هم‌زمان مجاز است؛ اول یکی را غیرفعال کنید.' % fmt.fa(marketer.max_active_codes)
    if errors:
        raise ValidationError(errors)


def create(marketer, code, percent, max_uses=None, note='', request=None):
    """کدِ تازهٔ بازاریاب (فعال، یک‌بار برای هر کاربر، کمیسیونِ سازنده صفر) به نامِ حسابِ چغرِ او. خروجی: MarketerDiscountCode.

    خطاها: PermissionDenied (بی‌اجازه/بی‌حساب) و ValidationError (کدِ نامعتبر/تکراری یا بیرون از سقف‌ها). اثرِ جانبی: ردیف‌های «ساخت» در دفتر."""
    from app.models import DiscountCode
    why = blocker(marketer)
    if why:
        raise PermissionDenied(why)
    code = normalize(code)
    if not CODE_RE.match(code):
        raise ValidationError({'code': 'کد فقط حروفِ لاتین، عدد، خط تیره و زیرخط (۴ تا ۳۰ نویسه).'})
    check_limits(marketer, percent, max_uses, True)
    if DiscountCode.objects.filter(code__iexact=code).exists():
        raise ValidationError({'code': 'این کد از قبل در چغر هست؛ کدِ دیگری بنویسید.'})
    try:
        with transaction.atomic():
            d = DiscountCode.objects.create(code=code, discount_percent=percent, is_active=True, single_use_per_user=True,
                                            creator=marketer.chagher_user, commission_percent=0, max_uses=max_uses)
            mc = MarketerDiscountCode.objects.create(marketer=marketer, discount=d, note=(note or '').strip()[:200])
    except IntegrityError:
        raise ValidationError({'code': 'این کد از قبل در چغر هست؛ کدِ دیگری بنویسید.'})
    changelog.record(actor_kind='marketer', actor_label=marketer.full_name, marketer=marketer, object_type='discount', object_id=mc.pk,
                     action='create', field='discount', field_label='کدِ تخفیفِ تازه', old='',
                     new='%s · %s٪ · سقف %s' % (code, percent, max_uses if max_uses is not None else 'بی‌سقف'), request=request)
    return mc


def update(marketer, mcode, data, request=None):
    """ویرایشِ کدِ خودِ بازاریاب: درصد، سقفِ استفاده، فعال‌بودن و (فقط اگر هنوز استفاده نشده) متنِ کد. خروجی: فهرستِ برچسبِ تغییرها.

    خطاها: PermissionDenied (کدِ دیگری/بی‌اجازه) و ValidationError. اثرِ جانبی: هر تغییر با قبلی/تازه در دفترِ تغییرات."""
    from app.models import DiscountCode
    _own(marketer, mcode)
    if not marketer.is_active or not marketer.can_create_discount_codes:
        raise PermissionDenied('مالک اجازهٔ ویرایشِ کدِ تخفیف را برای شما باز نکرده است.')
    with transaction.atomic():
        d = DiscountCode.objects.select_for_update().get(pk=mcode.discount_id)
        before = {k: getattr(d, k) for k, _ in LOGGED}
        new_code = normalize(data.get('code', d.code)) or d.code
        percent = data.get('discount_percent', d.discount_percent)
        max_uses = data.get('max_uses', d.max_uses)
        active = bool(data.get('is_active', d.is_active))
        if new_code != d.code:
            if is_used(d):
                raise ValidationError({'code': 'این کد استفاده شده است؛ متنش دیگر عوض نمی‌شود (برای کدِ تازه یکی بسازید).'})
            if not CODE_RE.match(new_code):
                raise ValidationError({'code': 'کد فقط حروفِ لاتین، عدد، خط تیره و زیرخط (۴ تا ۳۰ نویسه).'})
            if DiscountCode.objects.filter(code__iexact=new_code).exclude(pk=d.pk).exists():
                raise ValidationError({'code': 'این کد از قبل در چغر هست؛ کدِ دیگری بنویسید.'})
        check_limits(marketer, percent, max_uses, active and not d.is_active, exclude_pk=mcode.pk)
        d.code, d.discount_percent, d.max_uses, d.is_active = new_code, percent, max_uses, active
        d.save(update_fields=['code', 'discount_percent', 'max_uses', 'is_active', 'updated_at'])
        if active and mcode.deactivated_at:
            mcode.deactivated_at = None
            mcode.save(update_fields=['deactivated_at'])
    changed = []
    for key, label in LOGGED:
        old, new = before[key], getattr(d, key)
        if changelog.show(old) == changelog.show(new):
            continue
        changed.append(label)
        changelog.record(actor_kind='marketer', actor_label=marketer.full_name, marketer=marketer, object_type='discount',
                         object_id=mcode.pk, action='update', field=key, field_label='%s (کدِ %s)' % (label, d.code)[:80],
                         old='بی‌سقف' if (key == 'max_uses' and old is None) else old,
                         new='بی‌سقف' if (key == 'max_uses' and new is None) else new, request=request)
    return changed


def delete(marketer, mcode, request=None, actor_kind='marketer', actor_label=None):
    """«حذف» ِ کد: اگر استفاده‌نشده و بی‌سفارش است واقعاً پاک می‌شود؛ وگرنه فقط غیرفعال می‌شود تا تاریخچهٔ خریدها بماند.

    خروجی: 'deleted' یا 'deactivated'. اثرِ جانبی: ردیفِ «حذف» یا «غیرفعال به‌جای حذف» در دفترِ تغییرات."""
    from app.models import DiscountCode
    _own(marketer, mcode)
    if actor_kind == 'marketer' and not marketer.is_active:
        raise PermissionDenied('حسابِ بازاریابیِ شما غیرفعال است.')
    who = actor_label or marketer.full_name
    with transaction.atomic():
        d = DiscountCode.objects.select_for_update().get(pk=mcode.discount_id)
        label = '%s · %s٪' % (d.code, d.discount_percent)
        if is_used(d):
            was_active = d.is_active
            d.is_active = False
            d.save(update_fields=['is_active', 'updated_at'])
            if not mcode.deactivated_at:
                mcode.deactivated_at = timezone.now()
                mcode.save(update_fields=['deactivated_at'])
            result = 'deactivated'
        else:
            pk = mcode.pk
            d.delete()                       # MarketerDiscountCode با CASCADE پاک می‌شود
            result = 'deleted'
    if result == 'deleted':
        changelog.record(actor_kind=actor_kind, actor_label=who, marketer=marketer, object_type='discount', object_id=pk, action='delete',
                         field='discount', field_label='حذفِ کدِ تخفیف', old=label, new='(پاک شد؛ هرگز استفاده نشده بود)', request=request)
    else:
        changelog.record(actor_kind=actor_kind, actor_label=who, marketer=marketer, object_type='discount', object_id=mcode.pk,
                         action='disable', field='is_active', field_label='فعال (کدِ %s)' % d.code,
                         old='بله' if was_active else 'خیر', new='خیر (استفاده شده؛ به‌جای حذف غیرفعال شد)', request=request)
    return result


#: پیامِ فارسیِ نتیجهٔ «حذف» برای پنل
DELETE_MESSAGES = {
    'deleted': 'کد پاک شد.',
    'deactivated': 'این کد را مشتری‌ها استفاده کرده‌اند (یا در سفارشی آمده)، پس برای حفظِ تاریخچهٔ خریدها پاک نمی‌شود؛ '
                   'به‌جایش غیرفعال شد و دیگر پذیرفته نمی‌شود.',
}


def rows(marketer):
    """فهرستِ کدهای بازاریاب برای پنل: کد، درصد، سقف/استفاده، وضعیت، جمعِ خرید و تخفیف، و اینکه حذفش واقعی است یا غیرفعال‌سازی."""
    out = []
    for mc in MarketerDiscountCode.objects.filter(marketer=marketer).select_related('discount'):
        d = mc.discount
        usages = list(d.usages.all())
        out.append({'pk': mc.pk, 'code': d.code, 'percent': d.discount_percent, 'max_uses': d.max_uses, 'used': d.used_count,
                    'left': (max(d.max_uses - d.used_count, 0) if d.max_uses is not None else None), 'active': d.is_active,
                    'deactivated_at': mc.deactivated_at, 'created_at': mc.created_at, 'note': mc.note,
                    'sales': sum(int(u.purchase_amount or 0) for u in usages), 'discounts': sum(int(u.discount_amount or 0) for u in usages),
                    'used_ever': is_used(d)})
    return out


def usage_rows(marketer, see_phone=True, limit=200):
    """ریزِ استفاده‌های کدهای بازاریاب (زمان، کد، خریدار با شمارهٔ پوشیده اگر اجازه ندارد، مبلغِ خرید و تخفیف)."""
    from app.models import DiscountCodeUsage
    qs = (DiscountCodeUsage.objects.filter(discount_code__field_marketer_code__marketer=marketer)
          .select_related('discount_code', 'user').order_by('-used_at')[:limit])
    out = []
    for u in qs:
        phone = u.user.phone_number if u.user_id else ''
        out.append({'when': u.used_at, 'code': u.discount_code.code, 'buyer': phone if see_phone else mask_phone(phone),
                    'amount': int(u.purchase_amount or 0), 'discount': int(u.discount_amount or 0)})
    return out


def summary(marketer):
    """خلاصهٔ کدها برای گزارش/درآمد: تعدادِ کدها و فعال‌ها، دفعاتِ استفاده، جمعِ خرید و تخفیف."""
    rs = rows(marketer)
    return {'codes': len(rs), 'active': sum(1 for r in rs if r['active']), 'uses': sum(int(r['used'] or 0) for r in rs),
            'sales': sum(r['sales'] for r in rs), 'discounts': sum(r['discounts'] for r in rs), 'rows': rs}
