"""حسابِ درآمدِ بازاریاب: دستمزدِ جذبِ هر مشتری (با ثبت‌نام یا اولین پرداخت) و کمیسیونِ هر پرداختِ واقعیِ مشتری‌هایش، با سقفِ ماهانه.

قاعده‌ها:
  * فقط پروندهٔ «پذیرفته» ِ وصل به حسابِ چغر درآمد می‌سازد؛ بازاریابِ غیرفعال درآمدِ تازه نمی‌گیرد.
  * کمیسیون = مبلغِ نهاییِ خریدِ پرداخت‌شده × درصدِ بازاریاب ÷ ۱۰۰ (گردِ تومان)؛ فقط پرداخت‌های بعد از «کمیسیون از» ِ پرونده و
    (اگر مالک گذاشته) تا N ماه بعد از آن. هر خرید حداکثر یک کمیسیون دارد (قیدِ یکتایی) ⇒ اجرای دوباره بی‌خطر است.
  * دستمزدِ جذب برای هر پرونده حداکثر یک بار؛ برای کاربرِ قدیمیِ واگذارشده فقط اگر مالک «دستمزد بگیرد» را زده باشد.
  * سقف‌ها در ماهِ شمسیِ زمانِ کسب حساب می‌شوند؛ ردیفِ بیرون از سقف ثبت می‌شود ولی مبلغش صفر/کم‌شده و دلیلش در «توضیح» است.
  * نرخ و مبلغ هنگامِ ساخت کپی می‌شوند؛ تغییرِ بعدیِ نرخ تاریخچه را عوض نمی‌کند.
  * سامانه پول جابه‌جا نمی‌کند: مالک تأیید می‌کند و پرداختِ واقعی را (روش، شمارهٔ پیگیری) خودش ثبت می‌کند.
"""
import logging
from datetime import datetime, time as dtime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum
from django.utils import timezone

from . import changelog, fmt          # fmt: رقمِ فارسی و ۱۲٬۳۴۵ در توضیح‌ها و دفترِ تغییرات (chgfield2)
from .models import EarningEntry, FieldCustomer, Payout

log = logging.getLogger('field_marketing')


def paid_time(purchase):
    """زمانِ تقریبیِ پرداختِ یک خرید (مدلِ خرید ستونِ جدایی ندارد): زمانِ بررسیِ مدیر، وگرنه آخرین تغییر، وگرنه ساخت."""
    return purchase.reviewed_at or purchase.updated_at or purchase.created_at


def month_window(when):
    """بازهٔ ماهِ شمسیِ شاملِ when ⇒ (آغاز، پایانِ انحصاری) به‌صورتِ زمانِ آگاه به منطقه."""
    from accounting import jalali
    local = timezone.localtime(when) if timezone.is_aware(when) else when
    first, last = jalali.month_bounds(local.date())
    tz = timezone.get_current_timezone()
    return (timezone.make_aware(datetime.combine(first, dtime.min), tz),
            timezone.make_aware(datetime.combine(last + timedelta(days=1), dtime.min), tz))


def _live(qs):
    """ردیف‌های باطل‌نشده."""
    return qs.exclude(status='void')


def _fee_with_cap(marketer, when):
    """مبلغِ دستمزدِ جذب با رعایتِ سقفِ تعدادِ ماهانه ⇒ (مبلغ، توضیح)."""
    amount, note = int(marketer.customer_fee or 0), ''
    if marketer.monthly_fee_cap is not None and amount > 0:
        start, end = month_window(when)
        used = _live(EarningEntry.objects.filter(marketer=marketer, kind=EarningEntry.KIND_FEE, earned_at__gte=start,
                                                 earned_at__lt=end, amount__gt=0)).count()
        if used >= marketer.monthly_fee_cap:
            amount, note = 0, 'سقفِ ماهانهٔ دستمزدِ جذب (%s مشتری) پر شده بود' % fmt.fa(marketer.monthly_fee_cap)   # chgfield2: رقمِ فارسی
    return amount, note


def commission_amount(base, rate):
    """کمیسیونِ خام: base × rate ÷ ۱۰۰ گردشده به نزدیک‌ترین تومان (نیم به بالا)."""
    return int((Decimal(int(base)) * Decimal(rate) / Decimal(100)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def _commission_with_cap(marketer, base, when):
    """کمیسیون با رعایتِ سقفِ مبلغِ ماهانه ⇒ (مبلغ، توضیح)."""
    amount, note = commission_amount(base, marketer.commission_percent or 0), ''
    if marketer.monthly_commission_cap is not None and amount > 0:
        start, end = month_window(when)
        used = _live(EarningEntry.objects.filter(marketer=marketer, kind=EarningEntry.KIND_COMMISSION, earned_at__gte=start,
                                                 earned_at__lt=end)).aggregate(s=Sum('amount'))['s'] or 0
        room = max(0, int(marketer.monthly_commission_cap) - int(used))
        if amount > room:
            note = 'سقفِ ماهانهٔ کمیسیون (%s تومان): از %s به %s کم شد' % (fmt.money(marketer.monthly_commission_cap),   # chgfield2: ۱٬۰۰۰
                                                                       fmt.money(amount), fmt.money(room))
            amount = room
    return amount, note


def _accepted_row_for_user(user_id):
    """پروندهٔ پذیرفتهٔ بازاریاب برای این کاربرِ چغر (یا None)."""
    return (FieldCustomer.objects.select_related('marketer')
            .filter(user_id=user_id, claim_state=FieldCustomer.CLAIM_ACCEPTED).first()) if user_id else None


def add_fee(row, when=None):
    """دستمزدِ جذبِ یک پرونده را (اگر شرایط دارد و هنوز نیست) می‌سازد. خروجی: ردیفِ درآمد یا None."""
    m = row.marketer
    if not (row.is_accepted and row.user_id and row.fee_eligible and m.is_active):
        return None
    if EarningEntry.objects.filter(customer=row, kind=EarningEntry.KIND_FEE).exists():
        return None
    when = when or timezone.now()
    amount, note = _fee_with_cap(m, when)
    try:
        with transaction.atomic():
            e = EarningEntry.objects.create(marketer=m, customer=row, kind=EarningEntry.KIND_FEE, base_amount=int(m.customer_fee or 0),
                                            amount=amount, note=note, earned_at=when)
    except IntegrityError:
        return None
    changelog.record(actor_kind='system', customer=row, object_type='earning', object_id=e.pk, action='create', field='amount',
                     field_label='دستمزدِ جذبِ مشتری', new='%s تومان' % fmt.money(amount))          # chgfield2: «۵۰٬۰۰۰ تومان»
    return e


def on_customer_linked(row):
    """پس از وصل‌شدنِ پرونده به حسابِ چغر: اگر دستمزد «با ثبت‌نام» است ساخته می‌شود و کمیسیونِ پرداخت‌های قبلی هم حساب می‌شود."""
    try:
        if row.marketer.fee_trigger == row.marketer.FEE_ON_SIGNUP:
            add_fee(row, when=row.attributed_at or timezone.now())
        backfill_customer(row)
    except Exception:
        log.exception('field_marketing: درآمدِ پروندهٔ %s ساخته نشد', row.pk)


def record_commission(purchase, when=None):
    """کمیسیونِ یک خریدِ پرداخت‌شده را (اگر مالِ مشتریِ یک بازاریاب است) می‌سازد؛ دستمزدِ «اولین پرداخت» و وضعیتِ «خرید کرد» هم همین‌جاست."""
    if purchase.status != 'paid':
        return None
    row = _accepted_row_for_user(purchase.user_id)
    if row is None or not row.marketer.is_active:
        return None
    m = row.marketer
    if m.chagher_user_id and m.chagher_user_id == purchase.user_id:
        return None             # chgfield3: خرید/شارژِ حسابِ خودِ بازاریاب هرگز برای خودش کمیسیون نمی‌سازد (حتی اگر خودش را مشتری ثبت کرده باشد)
    when = when or timezone.now()
    if row.commission_from and when < row.commission_from:
        return None
    if m.commission_months and row.commission_from and when > row.commission_from + timedelta(days=30 * m.commission_months):
        return None
    base = int(purchase.final_price or 0)
    amount, note = _commission_with_cap(m, base, when)
    entry = None
    if not EarningEntry.objects.filter(purchase=purchase, kind=EarningEntry.KIND_COMMISSION).exists():
        try:
            with transaction.atomic():
                entry = EarningEntry.objects.create(marketer=m, customer=row, purchase=purchase, kind=EarningEntry.KIND_COMMISSION,
                                                    base_amount=base, rate=m.commission_percent or 0, amount=amount, note=note,
                                                    earned_at=when)
        except IntegrityError:
            entry = None
    if m.fee_trigger == m.FEE_ON_FIRST_PAYMENT:
        add_fee(row, when=when)
    if row.status in ('lead', 'contacted', 'interested', 'signed_up', 'inactive'):
        old = row.get_status_display()
        row.status = 'paying'
        row.save(update_fields=['status', 'updated_at'])
        changelog.record(actor_kind='system', customer=row, action='status', field='status', old=old, new=row.get_status_display())
    return entry


def on_purchase_saved(purchase_id):
    """پس از commit ِ ذخیرهٔ یک خرید: پرداخت‌شده ⇒ کمیسیون؛ اگر از «پرداخت‌شده» بیرون رفته ⇒ کمیسیونِ پرداخت‌نشده‌اش باطل."""
    from app.models import TokenPurchase
    p = TokenPurchase.objects.filter(pk=purchase_id).first()
    if p is None:
        return None
    if p.status == 'paid':
        return record_commission(p)
    EarningEntry.objects.filter(purchase=p, kind=EarningEntry.KIND_COMMISSION, status__in=('pending', 'approved')).update(
        status='void', note='خرید دیگر «پرداخت‌شده» نیست (%s)' % p.get_status_display())
    return None


def backfill_customer(row):
    """کمیسیونِ همهٔ خریدهای پرداخت‌شدهٔ کاربرِ این پرونده که هنوز ثبت نشده‌اند (با زمانِ پرداختِ واقعی‌شان). خروجی: تعدادِ تازه‌ها."""
    from app.models import TokenPurchase
    if not (row.is_accepted and row.user_id):
        return 0
    n = 0
    done = set(EarningEntry.objects.filter(customer__user_id=row.user_id, kind=EarningEntry.KIND_COMMISSION)
               .values_list('purchase_id', flat=True))
    for p in TokenPurchase.objects.filter(user_id=row.user_id, status='paid').order_by('created_at'):
        if p.pk in done:
            continue
        if record_commission(p, when=paid_time(p)) is not None:
            n += 1
    return n


def backfill_all():
    """برای همهٔ پرونده‌های پذیرفتهٔ وصل‌شده: دستمزدِ «با ثبت‌نام» ِ جاافتاده و کمیسیون‌های جاافتاده (دستورِ fm_sync). خروجی: تعدادِ ردیف‌های تازه."""
    n = 0
    for row in FieldCustomer.objects.select_related('marketer').filter(claim_state=FieldCustomer.CLAIM_ACCEPTED, user__isnull=False):
        if row.marketer.fee_trigger == row.marketer.FEE_ON_SIGNUP and add_fee(row, when=row.attributed_at or row.created_at):
            n += 1
        n += backfill_customer(row)
    return n


# ---------------------------------------------------------------- کارهای مالک
def approve(entries, by_label=''):
    """ردیف‌های «در انتظار» را «تأییدشده» می‌کند. خروجی: تعداد."""
    return entries.filter(status='pending').update(status='approved', approved_at=timezone.now(), approved_by=by_label[:120])


def void(entries, by_label=''):
    """ردیف‌های پرداخت‌نشده را باطل می‌کند (پرداخت‌شده‌ها دست نمی‌خورند). خروجی: تعداد."""
    return entries.filter(status__in=('pending', 'approved')).update(status='void', note='باطل به دستِ %s' % (by_label or 'مالک')[:200])


def make_payouts(entries, by_label='', method='', reference=''):
    """برای ردیف‌های «تأییدشده»، به ازای هر بازاریاب یک «پرداخت» با جمعِ مبلغ می‌سازد و ردیف‌ها را «پرداخت‌شده» می‌کند. خروجی: فهرستِ پرداخت‌ها."""
    out = []
    with transaction.atomic():
        approved = list(entries.filter(status='approved').select_related('marketer'))
        by_m = {}
        for e in approved:
            by_m.setdefault(e.marketer_id, []).append(e)
        for mid, items in by_m.items():
            total = sum(int(e.amount) for e in items)
            p = Payout.objects.create(marketer=items[0].marketer, amount=total, method=method, reference=reference,
                                      created_by=by_label[:120], note='%s ردیفِ درآمد' % fmt.fa(len(items)))
            EarningEntry.objects.filter(pk__in=[e.pk for e in items]).update(status='paid', payout=p)
            changelog.record(actor_kind='owner', actor_label=by_label, marketer=items[0].marketer, object_type='earning', object_id=p.pk,
                             action='status', field='status', field_label='پرداخت به بازاریاب', old='تأییدشده',
                             new='پرداخت‌شده: %s تومان' % fmt.money(total))
            out.append(p)
    return out


def totals(qs):
    """جمعِ مبلغ به تفکیکِ وضعیت برای یک queryset از ردیف‌های درآمد ⇒ dict با pending/approved/paid/void/earned (= غیرِ باطل)."""
    out = {k: 0 for k in ('pending', 'approved', 'paid', 'void')}
    for r in qs.values('status').annotate(s=Sum('amount')):
        out[r['status']] = int(r['s'] or 0)
    out['earned'] = out['pending'] + out['approved'] + out['paid']
    out['unpaid'] = out['pending'] + out['approved']
    return out
