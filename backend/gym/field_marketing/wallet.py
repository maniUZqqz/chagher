"""chgfield3 — قیمتِ توکن و «درخواستِ شارژِ حساب» برای بازاریابانِ میدانی (فقط با تأییدِ مالک).

اصل: هیچ سامانهٔ پولیِ موازی ساخته نمی‌شود.
  * قیمت: همان تعرفهٔ فعالِ «بسته‌های توکن» (app.TokenPackage) که مسیرِ خرید برمی‌دارد و همان نرخ‌های مصرفِ «تنظیمات سامانه»
    (PlatformSettings) که مالک در ادمین می‌گذارد؛ هیچ عددی این‌جا ساخته نمی‌شود.
  * شارژ: درخواستِ بازاریاب (MarketerTopUp) تا تأییدِ مالک هیچ اثری ندارد. با تأیید یک «خریدِ توکن» ِ کارت‌به‌کارت (app.TokenPurchase)
    برای حسابِ چغرِ بازاریاب ساخته و از همان تابعِ _complete_purchase ِ چغر تکمیل می‌شود: کیفِ توکن، «دفتر حساب» (LedgerEntry)،
    سیگنال‌های حسابداری/کنترل بازدید و گزارش‌ها دقیقاً مثلِ هر خریدِ دیگر به‌روز می‌شوند.
  * هر درخواست/تأیید/رد/لغو در دفترِ تغییراتِ بازاریابان (FieldChangeLog) با مقدارِ قبلی و تازه ثبت می‌شود. هیچ پیامکی فرستاده نمی‌شود.
"""
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from . import changelog, fmt
from .models import FieldMarketer, MarketerTopUp

#: کمینه و بیشینهٔ توکنِ یک درخواست (کمینه و مضرب مثلِ مسیرِ خریدِ چغر: ۵۰)
MIN_TOKENS, STEP_TOKENS, MAX_TOKENS = 50, 50, 100000
#: بیشترین درخواستِ بازِ هم‌زمانِ یک بازاریاب (تا صفِ مالک شلوغ نشود)
MAX_OPEN_REQUESTS = 3


def _toman(value):
    """Decimal/عدد ⇒ تومانِ صحیح (گردِ نیم به بالا)."""
    return int(Decimal(value or 0).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def active_package():
    """تعرفهٔ فعالی که مسیرِ خریدِ چغر پیش‌فرض برمی‌دارد (اولینِ فعال به ترتیبِ مدل) یا None."""
    from app.models import TokenPackage
    return TokenPackage.objects.filter(is_active=True).first()


def price_for(tokens):
    """قیمتِ تومانیِ این‌قدر توکن با تعرفهٔ فعال (همان calculate_price ِ مسیرِ خرید). خروجی: (مبلغ، تعرفه) یا (None, None)."""
    pkg = active_package()
    if pkg is None or not pkg.price_per_50_tokens:
        return None, None
    return _toman(pkg.calculate_price(int(tokens))), pkg


def price_sheet():
    """جدولِ «قیمتِ توکن» برای پنلِ بازاریاب: بسته‌های فعال، قیمتِ هر توکن و هزینهٔ توکنیِ هر کار از تنظیماتِ زندهٔ مالک.

    خروجی: dict با packages (فهرستِ بسته‌ها)، per_token (تومان یا None)، per_50، costs (فهرستِ (کار، توکن، تومان))، ai_free (برنامهٔ رایگانِ AI).
    هیچ عددِ ثابتی این‌جا نیست؛ نبودِ تعرفه ⇒ per_token = None و پنل می‌نویسد «تعرفه‌ای تعریف نشده»."""
    from app.models import PlatformSettings, TokenPackage
    from app.pricing import toman_per_token
    rate = toman_per_token()
    packages = []
    for p in TokenPackage.objects.filter(is_active=True):
        packages.append({'name': p.name, 'tokens': p.token_amount, 'per_50': _toman(p.price_per_50_tokens),
                         'price': _toman(p.calculate_price()), 'default': False})
    if packages:
        packages[0]['default'] = True
    st = PlatformSettings.get_solo()
    items = [('برنامهٔ کاملِ هوش مصنوعی (ورزشی + غذایی)', 'ai_tokens_both'),
             ('برنامهٔ هوش مصنوعی — فقط ورزشی', 'ai_tokens_workout'),
             ('برنامهٔ هوش مصنوعی — فقط غذایی', 'ai_tokens_meal'),
             ('ویرایشِ برنامه با هوش مصنوعی', 'ai_tokens_edit'),
             ('برنامهٔ دستی (پس از سهمِ رایگان)', 'manual_program_token_cost'),
             ('درخواستِ سریع از هوش مصنوعی در برنامهٔ غذاییِ دستی', 'manual_ai_prompt_token_cost'),
             ('محاسبهٔ هوشمندِ کالری و درشت‌مغذی‌ها', 'manual_smart_calc_token_cost'),
             ('بررسیِ فرمِ حرکت با دوربین', 'form_check_token_cost'),
             ('شناساییِ دستگاه‌های باشگاه با عکس', 'equipment_scan_token_cost')]
    costs = []
    for label, attr in items:
        if not hasattr(st, attr):
            continue
        tokens = int(getattr(st, attr) or 0)
        costs.append({'label': label, 'tokens': tokens, 'toman': _toman(Decimal(tokens) * rate) if rate is not None else None})
    return {'packages': packages, 'per_token': rate, 'per_50': _toman(rate * 50) if rate is not None else None, 'costs': costs,
            'ai_free': int(getattr(st, 'ai_free_programs', 0) or 0)}


def card_account():
    """کارتِ فعالِ کارت‌به‌کارتِ چغر (همان که به خریدارها نشان داده می‌شود) یا None."""
    from app.models import CardPaymentAccount
    return CardPaymentAccount.get_active()


def balance(marketer):
    """موجودیِ توکنِ حسابِ چغرِ وصل‌شدهٔ بازاریاب (با کیفِ باشگاه اگر دارد) یا None اگر حسابی وصل نیست."""
    u = marketer.chagher_user
    if u is None:
        return None
    try:
        return int(u.get_effective_token_balance())
    except Exception:
        return int(u.token_balance or 0)


def open_requests(marketer):
    """درخواست‌های منتظرِ تصمیمِ همین بازاریاب."""
    return MarketerTopUp.objects.filter(marketer=marketer, status=MarketerTopUp.ST_PENDING)


def blocker(marketer):
    """چرا این بازاریاب الان نمی‌تواند درخواستِ شارژ بدهد؟ متنِ فارسی یا '' اگر می‌تواند."""
    if not marketer.is_active:
        return 'حسابِ بازاریابیِ شما غیرفعال است.'
    if not marketer.can_request_topup:
        return 'مالک اجازهٔ درخواستِ شارژ را برای شما باز نکرده است.'
    if marketer.chagher_user_id is None:
        return 'هنوز حسابِ چغرِ شما به پنلِ بازاریابی وصل نشده است؛ با شمارهٔ موبایلِ خودتان در چغر ثبت‌نام کنید و از مالک بخواهید وصلش کند.'
    if active_package() is None:
        return 'مالک هنوز تعرفهٔ فعالِ توکن تعریف نکرده است.'
    if open_requests(marketer).count() >= MAX_OPEN_REQUESTS:
        return 'شما %s درخواستِ منتظرِ تأیید دارید؛ تا تصمیمِ مالک درخواستِ تازه نمی‌شود.' % fmt.fa(MAX_OPEN_REQUESTS)
    return ''


def validate_tokens(tokens):
    """تعدادِ توکن را می‌سنجد (عدد، ≥۵۰، مضربِ ۵۰، ≤ سقف). خطا ⇒ ValidationError با پیامِ فارسی."""
    try:
        tokens = int(tokens)
    except (TypeError, ValueError):
        raise ValidationError('تعدادِ توکن را به عدد بنویسید.')
    if tokens < MIN_TOKENS or tokens % STEP_TOKENS:
        raise ValidationError('تعدادِ توکن باید حداقل %s و مضربی از %s باشد.' % (fmt.fa(MIN_TOKENS), fmt.fa(STEP_TOKENS)))
    if tokens > MAX_TOKENS:
        raise ValidationError('بیشترین مقدارِ یک درخواست %s توکن است.' % fmt.money(MAX_TOKENS))
    return tokens


def request_topup(marketer, tokens, paid_reference='', note='', request=None):
    """درخواستِ شارژِ تازه از سوی بازاریاب (هیچ توکنی داده نمی‌شود تا مالک تأیید کند).

    ورودی: بازاریاب، تعدادِ توکن، شمارهٔ پیگیریِ واریز و توضیح. خروجی: MarketerTopUp ِ تازه.
    خطاها: PermissionDenied (بی‌اجازه/بی‌حساب/صفِ پر) و ValidationError (عددِ نادرست). اثرِ جانبی: ردیفِ «درخواست» در دفترِ تغییرات."""
    why = blocker(marketer)
    if why:
        raise PermissionDenied(why)
    tokens = validate_tokens(tokens)
    amount, pkg = price_for(tokens)
    if amount is None:
        raise PermissionDenied('مالک هنوز تعرفهٔ فعالِ توکن تعریف نکرده است.')
    t = MarketerTopUp.objects.create(marketer=marketer, token_amount=tokens, package_name=pkg.name[:100],
                                     price_per_50=_toman(pkg.price_per_50_tokens), amount=amount,
                                     paid_reference=(paid_reference or '').strip()[:100], marketer_note=(note or '').strip()[:2000])
    changelog.record(actor_kind='marketer', actor_label=marketer.full_name, marketer=marketer, object_type='topup', object_id=t.pk,
                     action='request', field='topup', field_label='درخواستِ شارژ', old='',
                     new='%s توکن · %s تومان%s' % (tokens, '{:,}'.format(amount),
                                                   (' · پیگیری %s' % t.paid_reference) if t.paid_reference else ''),
                     request=request)
    return t


def cancel(marketer, topup, request=None):
    """لغوِ درخواستِ منتظرِ خودِ بازاریاب. درخواستِ دیگری/تصمیم‌گرفته ⇒ PermissionDenied. اثرِ جانبی: ردیفِ «لغو» در دفتر."""
    if topup.marketer_id != marketer.pk:
        raise PermissionDenied('not yours')
    with transaction.atomic():
        t = MarketerTopUp.objects.select_for_update().get(pk=topup.pk)
        if t.status != MarketerTopUp.ST_PENDING:
            raise PermissionDenied('این درخواست دیگر منتظرِ تأیید نیست.')
        t.status = MarketerTopUp.ST_CANCELLED
        t.decided_at = timezone.now()
        t.decided_by = marketer.full_name[:120]
        t.save(update_fields=['status', 'decided_at', 'decided_by', 'updated_at'])
    changelog.record(actor_kind='marketer', actor_label=marketer.full_name, marketer=marketer, object_type='topup', object_id=t.pk,
                     action='cancel', field='status', field_label='وضعیتِ درخواستِ شارژ',
                     old=dict(MarketerTopUp.STATUS_CHOICES)[MarketerTopUp.ST_PENDING], new=t.get_status_display(), request=request)
    return t


def approve(topup, by_user=None, by_label='', note='', tokens=None, amount=None, request=None):
    """تأییدِ مالک: خریدِ توکنِ کارت‌به‌کارت برای حسابِ چغرِ بازاریاب ساخته و با _complete_purchase ِ چغر تکمیل می‌شود (یک‌بار، زیرِ قفل).

    ورودی: درخواست، کاربرِ ادمین (بررسی‌کنندهٔ خرید)، برچسبِ تصمیم‌گیرنده، یادداشت، و در صورتِ نیاز توکن/مبلغِ اصلاح‌شده.
    خروجی: همان درخواستِ تأییدشده. خطا: ValueError با پیامِ فارسی (تصمیم‌گرفته، بی‌حساب، عددِ نادرست).
    اثرِ جانبی: موجودیِ توکنِ حساب، سطرهای «دفتر حساب»، ردیف‌های «تأیید» در دفترِ تغییرات. هیچ پیامی فرستاده نمی‌شود."""
    from app.models import TokenPurchase
    from app.views_extended import _complete_purchase
    with transaction.atomic():
        t = MarketerTopUp.objects.select_for_update().select_related('marketer').get(pk=topup.pk)
        if t.status != MarketerTopUp.ST_PENDING:
            raise ValueError('این درخواست قبلاً «%s» شده است.' % t.get_status_display())
        m = FieldMarketer.objects.select_related('chagher_user').get(pk=t.marketer_id)
        if m.chagher_user is None:
            raise ValueError('حسابِ چغرِ این بازاریاب وصل نیست؛ اول در صفحهٔ بازاریاب «حسابِ چغرِ خودِ بازاریاب» را وصل کنید.')
        try:
            tokens = validate_tokens(tokens if tokens not in (None, '') else t.token_amount)
        except ValidationError as e:
            raise ValueError(' '.join(e.messages))
        amount = t.amount if amount in (None, '') else int(amount)
        if amount < 0:
            raise ValueError('مبلغِ دریافت‌شده نمی‌تواند منفی باشد.')
        now = timezone.now()
        purchase = TokenPurchase.objects.create(
            user=m.chagher_user, token_amount=tokens, original_price=Decimal(amount), discount_amount=Decimal('0'),
            final_price=Decimal(amount), status='under_review', payment_method=TokenPurchase.METHOD_CARD, card_account=card_account(),
            receipt_reference=(t.paid_reference or '')[:100] or None,
            receipt_note='درخواستِ شارژِ بازاریابِ میدانی #%s — %s' % (t.pk, m.full_name),
            reviewed_by=by_user if getattr(by_user, 'pk', None) else None, reviewed_at=now,
            review_note=(note or '').strip() or None)
        _complete_purchase(purchase, ref_id='FM-TOPUP-%s' % t.pk)
        old_status = t.get_status_display()
        t.status, t.purchase = MarketerTopUp.ST_APPROVED, purchase
        t.approved_tokens, t.received_amount = tokens, amount
        t.owner_note = (note or '').strip()
        t.decided_at, t.decided_by = now, (by_label or 'مالک')[:120]
        t.save()
    who = by_label or 'مالک'
    changelog.record(actor_kind='owner', actor_label=who, marketer=m, object_type='topup', object_id=t.pk, action='approve',
                     field='status', field_label='وضعیتِ درخواستِ شارژ', old=old_status, new=t.get_status_display(), request=request)
    changelog.record(actor_kind='owner', actor_label=who, marketer=m, object_type='topup', object_id=t.pk, action='approve',
                     field='credited', field_label='شارژِ حساب', old='%s توکن · %s تومان (درخواستی)' % (t.token_amount, '{:,}'.format(t.amount)),
                     new='%s توکن · %s تومان (خریدِ #%s)%s' % (tokens, '{:,}'.format(amount), purchase.pk,
                                                             (' · %s' % t.owner_note) if t.owner_note else ''),
                     request=request)
    return t


def reject(topup, by_label='', note='', request=None):
    """ردِ مالک (با یادداشتی که بازاریاب می‌بیند)؛ هیچ توکنی داده نمی‌شود. تصمیم‌گرفته ⇒ ValueError. اثرِ جانبی: ردیفِ «رد» در دفتر."""
    with transaction.atomic():
        t = MarketerTopUp.objects.select_for_update().select_related('marketer').get(pk=topup.pk)
        if t.status != MarketerTopUp.ST_PENDING:
            raise ValueError('این درخواست قبلاً «%s» شده است.' % t.get_status_display())
        old_status = t.get_status_display()
        t.status = MarketerTopUp.ST_REJECTED
        t.owner_note = (note or '').strip()
        t.decided_at, t.decided_by = timezone.now(), (by_label or 'مالک')[:120]
        t.save(update_fields=['status', 'owner_note', 'decided_at', 'decided_by', 'updated_at'])
    changelog.record(actor_kind='owner', actor_label=by_label or 'مالک', marketer=t.marketer, object_type='topup', object_id=t.pk,
                     action='reject', field='status', field_label='وضعیتِ درخواستِ شارژ', old=old_status,
                     new='%s%s' % (t.get_status_display(), (' · %s' % t.owner_note) if t.owner_note else ''), request=request)
    return t


def link_by_phone(marketer, by_label='', request=None):
    """حسابِ چغرِ هم‌شمارهٔ بازاریاب را (اگر هست و به بازاریابِ دیگری وصل نیست) وصل می‌کند؛ کاربری ساخته نمی‌شود.

    خروجی: (کاربر یا None، پیامِ فارسی). اثرِ جانبی: ردیفِ «وصل به حسابِ چغر» در دفترِ تغییرات."""
    from django.contrib.auth import get_user_model
    if marketer.chagher_user_id:
        return marketer.chagher_user, 'از قبل وصل است.'
    if not marketer.phone:
        return None, 'شمارهٔ موبایلِ بازاریاب خالی است.'
    u = get_user_model().objects.filter(phone_number=marketer.phone).first()
    if u is None:
        return None, 'حسابی با شمارهٔ %s در چغر نیست؛ بازاریاب اول با همین شماره ثبت‌نام کند.' % marketer.phone
    if FieldMarketer.objects.filter(chagher_user=u).exclude(pk=marketer.pk).exists():
        return None, 'این حساب به بازاریابِ دیگری وصل است.'
    marketer.chagher_user = u
    marketer.save(update_fields=['chagher_user', 'updated_at'])
    changelog.record(actor_kind='owner', actor_label=by_label or 'مالک', marketer=marketer, object_type='marketer', object_id=marketer.pk,
                     action='link', field='chagher_user', field_label='حسابِ چغرِ خودِ بازاریاب', old='', new=str(u), request=request)
    return u, 'وصل شد.'


def summary(marketer):
    """خلاصهٔ شارژهای یک بازاریاب برای گزارش/درآمد: تعداد و جمعِ توکن/مبلغِ تأییدشده، منتظرها، و ۵۰ درخواستِ آخر."""
    qs = MarketerTopUp.objects.filter(marketer=marketer)
    ok = [t for t in qs if t.status == MarketerTopUp.ST_APPROVED]
    return {'approved_count': len(ok), 'approved_tokens': sum(int(t.approved_tokens or 0) for t in ok),
            'approved_amount': sum(int(t.received_amount or 0) for t in ok),
            'pending_count': sum(1 for t in qs if t.status == MarketerTopUp.ST_PENDING), 'rows': list(qs[:50])}
