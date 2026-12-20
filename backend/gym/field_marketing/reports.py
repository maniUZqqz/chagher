"""گزارش‌های بازاریابانِ میدانی: خلاصهٔ هر بازاریاب، سری‌های هفتگی/ماهانه، جدولِ مشتری‌ها، گزارشِ کاملِ یک مشتری و جدولِ کلیِ مالک.

تعریف‌ها (همه از دادهٔ واقعی؛ فقط می‌خوانند):
  مشتریِ تازه   = پرونده‌ای که در بازه ساخته شده (هر وضعیتِ انتساب جز «رد»)
  ثبت‌نام       = پروندهٔ پذیرفته‌ای که در بازه به حسابِ چغر وصل شده
  خریدار تازه   = پروندهٔ پذیرفته‌ای که اولین خریدِ پرداخت‌شده‌اش (بعد از «کمیسیون از») در بازه است
  فروش          = جمعِ مبلغِ نهاییِ خریدهای پرداخت‌شدهٔ همان مشتری‌ها (بعد از «کمیسیون از»)، به زمانِ پرداخت
  درآمد         = جمعِ ردیف‌های غیرِباطلِ دفترِ درآمد به زمانِ کسب
هفته از شنبه شروع می‌شود؛ ماه، ماهِ شمسی است. برچسب‌ها با تاریخِ جلالی‌اند.
"""
from collections import defaultdict
from datetime import datetime, time as dtime, timedelta

from django.db.models import Count, Q, Sum
from django.utils import timezone

from . import fmt
from .earnings import paid_time, totals
from .models import EarningEntry, FieldCustomer, MarketingPlan


def _aware(d):
    """تاریخ ⇒ نیمه‌شبِ آن روز به وقتِ تهران (آگاه به منطقه)."""
    return timezone.make_aware(datetime.combine(d, dtime.min), timezone.get_current_timezone())


def week_start(d):
    """شنبهٔ هفتهٔ شاملِ تاریخِ d (هفتهٔ ایرانی)."""
    return d - timedelta(days=(d.weekday() - 5) % 7)


def buckets(kind='week', count=12, today=None):
    """بازه‌های هفتگی یا ماهانه تا امروز ⇒ [{'label', 'start', 'end'}] قدیمی به جدید (end انحصاری، آگاه به منطقه)."""
    from accounting import jalali
    today = today or timezone.localdate()
    out = []
    if kind == 'month':
        first, _ = jalali.month_bounds(today)
        starts = [first]
        for _ in range(count - 1):
            prev_first, _ = jalali.month_bounds(starts[-1] - timedelta(days=1))
            starts.append(prev_first)
        for s in reversed(starts):
            _, last = jalali.month_bounds(s)
            jy, jm, _ = jalali.to_jalali(s)
            out.append({'label': jalali.month_title(jy, jm).replace(str(jy), fmt.fa(jy)), 'start': _aware(s), 'end': _aware(last + timedelta(days=1)),
                        'short': fmt.fa('%02d/%02d' % (jy % 100, jm))})
    else:
        ws = week_start(today)
        for i in range(count - 1, -1, -1):
            s = ws - timedelta(days=7 * i)
            out.append({'label': 'هفتهٔ %s' % fmt.jdate(s), 'start': _aware(s), 'end': _aware(s + timedelta(days=7)),
                        'short': fmt.jdate(s)[5:]})
    return out


#: chgfield2 — وضعیتِ انتساب در پنلِ بازاریاب: «پذیرفته» و «در انتظارِ مالک» هر دو «ثبت‌شده» دیده می‌شوند، تا از ثبتِ یک شماره
#: نشود فهمید که مالِ یک کاربرِ موجودِ چغر یا مشتریِ بازاریابِ دیگری است (جزئیاتِ تعارض فقط در ادمینِ مالک). «رد» همان «رد شد» است.
MARKETER_CLAIM_CHOICES = [('accepted', 'ثبت‌شده'), ('rejected', 'رد شد')]


def marketer_claim(row):
    """(کلید، برچسب) ِ وضعیتِ انتسابِ پرونده برای پنل و خروجی‌های بازاریاب: رد ⇒ ('rejected', 'رد شد')؛ پذیرفته یا در انتظار ⇒ ('accepted', 'ثبت‌شده')."""
    if row.claim_state == FieldCustomer.CLAIM_REJECTED:
        return 'rejected', 'رد شد'
    return 'accepted', 'ثبت‌شده'


def _customers(marketers):
    """پرونده‌های غیرِرد ِ این بازاریاب‌ها (queryset)."""
    return FieldCustomer.objects.filter(marketer__in=marketers).exclude(claim_state=FieldCustomer.CLAIM_REJECTED)


def _paid_purchases(rows):
    """خریدهای پرداخت‌شدهٔ پرونده‌های پذیرفته (بعد از «کمیسیون از») ⇒ [(row_id, marketer_id, مبلغ، زمانِ پرداخت)]."""
    from app.models import TokenPurchase
    accepted = {r.user_id: r for r in rows if r.is_accepted and r.user_id}
    out = []
    if not accepted:
        return out
    for p in TokenPurchase.objects.filter(user_id__in=list(accepted), status='paid'):
        r = accepted[p.user_id]
        t = paid_time(p)
        if r.commission_from and t < r.commission_from:
            continue
        out.append((r.pk, r.marketer_id, int(p.final_price or 0), t))
    return out


def series(marketers, kind='week', count=12):
    """سری‌های زمانیِ چند بازاریاب (جمعِ همه) ⇒ فهرستِ بازه‌ها با new، signups، paying، revenue، earned (عدد) و برچسب."""
    bks = buckets(kind, count)
    if not bks:
        return []
    start = bks[0]['start']
    rows = list(_customers(marketers))
    pays = _paid_purchases(rows)
    first_pay = {}
    for rid, _, _, t in pays:
        if rid not in first_pay or t < first_pay[rid]:
            first_pay[rid] = t
    ent = list(EarningEntry.objects.filter(marketer__in=marketers, earned_at__gte=start).exclude(status='void')
               .values_list('amount', 'earned_at'))

    def idx(t):
        """شمارهٔ بازهٔ شاملِ زمانِ t یا None."""
        if t is None or t < start:
            return None
        for i, b in enumerate(bks):
            if b['start'] <= t < b['end']:
                return i
        return None
    acc = [defaultdict(int) for _ in bks]
    for r in rows:
        i = idx(r.created_at)
        if i is not None:
            acc[i]['new'] += 1
        if r.is_accepted and r.attributed_at:
            i = idx(r.attributed_at)
            if i is not None:
                acc[i]['signups'] += 1
    for rid, t in first_pay.items():
        i = idx(t)
        if i is not None:
            acc[i]['paying'] += 1
    for _, _, amount, t in pays:
        i = idx(t)
        if i is not None:
            acc[i]['revenue'] += amount
    for amount, t in ent:
        i = idx(t)
        if i is not None:
            acc[i]['earned'] += int(amount)
    out = []
    for b, a in zip(bks, acc):
        out.append({'label': b['label'], 'short': b['short'], 'start': b['start'], 'end': b['end'], 'new': a['new'], 'signups': a['signups'],
                    'paying': a['paying'], 'revenue': a['revenue'], 'earned': a['earned']})
    return out


def summary(marketer, start=None, end=None, marketer_view=False):
    """خلاصهٔ یک بازاریاب (کلِ دوره یا بازهٔ start..end) ⇒ dict با شمارِ مشتری‌ها، تبدیل‌ها، فروش و درآمد به تفکیکِ وضعیت.

    marketer_view=True (پنل و خروجیِ خودِ بازاریاب، chgfield2): پرونده‌های «در انتظارِ مالک» مثلِ سرنخِ ثبت‌شدهٔ بی‌حساب شمرده می‌شوند
    (pending = ۰، در accepted و leads می‌آیند) تا وجودِ تعارض لو نرود؛ مالک (ادمین) همیشه شمارِ واقعی را می‌بیند."""
    rows = list(_customers([marketer]))
    pays = _paid_purchases(rows)

    def inside(t):
        """آیا زمانِ t در بازه است؟"""
        return t is not None and (start is None or t >= start) and (end is None or t < end)
    accepted = [r for r in rows if r.is_accepted]
    signed = [r for r in accepted if r.user_id]
    first_pay = {}
    for rid, _, _, t0 in pays:
        if rid not in first_pay or t0 < first_pay[rid]:
            first_pay[rid] = t0
    paying_ids = {rid for rid, t0 in first_pay.items() if inside(t0)} if (start or end) else set(first_pay)
    ent = EarningEntry.objects.filter(marketer=marketer)
    if start is not None:
        ent = ent.filter(earned_at__gte=start)
    if end is not None:
        ent = ent.filter(earned_at__lt=end)
    t = totals(ent)
    by_kind = {r['kind']: int(r['s'] or 0) for r in ent.exclude(status='void').values('kind').annotate(s=Sum('amount'))}
    pending_n = len([r for r in rows if r.claim_state == FieldCustomer.CLAIM_PENDING])
    leads_n = len([r for r in accepted if not r.user_id])
    accepted_n = len(accepted)
    if marketer_view:                       # chgfield2: «در انتظار» برای بازاریاب همان سرنخِ ثبت‌شده است
        accepted_n, leads_n, pending_n = accepted_n + pending_n, leads_n + pending_n, 0
    return {
        'customers': len([r for r in rows if inside(r.created_at)]) if (start or end) else len(rows),
        'accepted': accepted_n, 'pending': pending_n,
        'leads': leads_n,
        'signups': len([r for r in signed if inside(r.attributed_at)]) if (start or end) else len(signed),
        'paying': len(paying_ids),
        'revenue': sum(a for _, _, a, t2 in pays if inside(t2)),
        'conversion': fmt.pct(len(signed), accepted_n), 'pay_conversion': fmt.pct(len(paying_ids), len(signed)),
        'fees': by_kind.get('fee', 0), 'commission': by_kind.get('commission', 0), 'adjust': by_kind.get('adjust', 0),
        'earned': t['earned'], 'pending_amount': t['pending'], 'approved_amount': t['approved'], 'paid_amount': t['paid'],
        'unpaid_amount': t['unpaid'],
    }


def customer_rows(marketer, see_phone=True, see_payments=True, marketer_view=False):
    """جدولِ مشتری‌های یک بازاریاب (همهٔ پرونده‌هایش، با وضعیت، ثبت‌نام، خرید، فروش و درآمد از هر کدام).

    marketer_view=True (chgfield2): ستونِ «انتساب» با marketer_claim (در انتظار ⇒ «ثبت‌شده»)؛ مالک برچسبِ واقعی را می‌بیند."""
    from .permissions import mask_phone
    rows = list(FieldCustomer.objects.filter(marketer=marketer).order_by('-created_at'))
    pays = _paid_purchases(rows)
    rev, cnt = defaultdict(int), defaultdict(int)
    for rid, _, a, _ in pays:
        rev[rid] += a
        cnt[rid] += 1
    earned = {r['customer_id']: int(r['s'] or 0) for r in EarningEntry.objects.filter(customer__in=rows).exclude(status='void')
              .values('customer_id').annotate(s=Sum('amount'))}
    out = []
    for r in rows:
        claim_state, claim_label = marketer_claim(r) if marketer_view else (r.claim_state, r.get_claim_state_display())
        out.append({'id': r.pk, 'name': r.full_name or 'بی‌نام', 'phone': r.phone if see_phone else mask_phone(r.phone),
                    'role': r.get_role_display(), 'city': r.city, 'gym': r.gym_name, 'status': r.get_status_display(),
                    'claim': claim_label, 'claim_state': claim_state, 'source': r.get_source_display(),
                    'created': fmt.jdate(r.created_at), 'signed': fmt.jdate(r.attributed_at) if r.user_id and r.is_accepted else '—',
                    'purchases': cnt[r.pk], 'revenue': rev[r.pk] if see_payments else None, 'earned': earned.get(r.pk, 0),
                    'follow_up': fmt.jdate(r.next_follow_up) if r.next_follow_up else ''})
    return out


def customer_report(row, see_payments=True, marketer_view=False):
    """گزارشِ کاملِ یک پرونده: خریدها (اگر اجازه دارد)، درآمدهای بازاریاب از او، یادداشت‌ها و تاریخچهٔ تغییرات.

    درصدِ کمیسیون با fmt.percent (رقمِ فارسی، ممیزِ «٫»، بی‌نمادِ علمی؛ ۱۰٫۰۰ ⇒ «۱۰»، ۱۲٫۵۰ ⇒ «۱۲٫۵»؛ chgfield2).
    marketer_view=True: ردیف‌های «ارسال به صفِ تعارض» (action=claim) در تاریخچه نمی‌آیند (فقط مالک می‌بیند)؛ و رقم‌ها فارسی می‌شوند."""
    from app.models import TokenPurchase
    purchases = []
    if row.is_accepted and row.user_id:
        for p in TokenPurchase.objects.filter(user_id=row.user_id).order_by('-created_at')[:100]:
            purchases.append({'when': fmt.jdate(p.created_at, True), 'status': p.get_status_display(), 'tokens': fmt.fa(p.token_amount),
                              'amount': fmt.money(p.final_price) if see_payments else '',
                              'counted': bool(p.status == 'paid' and (not row.commission_from or paid_time(p) >= row.commission_from))})
    earnings = [{'when': fmt.jdate(e.earned_at, True), 'kind': e.get_kind_display(), 'base': fmt.money(e.base_amount) if see_payments else '',
                 'rate': fmt.percent(e.rate), 'amount': fmt.money(e.amount), 'status': e.get_status_display(),
                 'note': fmt.fa(e.note)}
                for e in row.earnings.all().order_by('-earned_at')]
    notes = [{'when': fmt.jdate(n.created_at, True), 'who': n.get_author_kind_display(), 'text': n.text} for n in row.notes.all()]
    entries = row.change_logs.all()
    if marketer_view:
        entries = entries.exclude(action='claim')
    logs = [{'when': fmt.jdate(c.created_at, True), 'who': '%s %s' % (c.get_actor_kind_display(), c.actor_label or ''),
             'action': c.get_action_display(), 'field': c.field_label, 'old': fmt.log_value(c.old_value), 'new': fmt.log_value(c.new_value)}
            for c in entries[:200]]
    return {'purchases': purchases, 'earnings': earnings, 'notes': notes, 'logs': logs}


def plan_progress(plan):
    """پیشرفتِ یک برنامه در بازهٔ خودش: مشتریِ تازه، ثبت‌نام، خریدار، فروش در برابرِ هدف‌ها (با درصد)."""
    start = _aware(plan.period_start)
    end = _aware(plan.period_end + timedelta(days=1))
    s = summary(plan.marketer, start, end)
    paying = s['paying']
    items = [('مشتریِ تازه', s['customers'], plan.target_customers, False), ('ثبت‌نام در چغر', s['signups'], plan.target_signups, False),
             ('مشتریِ خریدار', paying, plan.target_paying, False), ('فروش از مشتری‌ها (تومان)', s['revenue'], plan.target_revenue, True)]
    return [{'label': lbl, 'value': fmt.money(v) if money else fmt.fa(v), 'target': (fmt.money(t) if money else fmt.fa(t)) if t else '—',
             'pct': min(100, fmt.pct(v, t)) if t else None, 'raw_pct': fmt.pct(v, t) if t else None}
            for lbl, v, t, money in items]


def overall(marketers, start=None, end=None):
    """جدولِ کلیِ مالک: یک ردیف برای هر بازاریاب (summary در بازه) + ردیفِ جمع."""
    rows = []
    keys = ('customers', 'accepted', 'pending', 'signups', 'paying', 'revenue', 'fees', 'commission', 'earned', 'pending_amount',
            'approved_amount', 'paid_amount')
    total = {k: 0 for k in keys}
    for m in marketers:
        s = summary(m, start, end)
        rows.append({'marketer': m, **s})
        for k in keys:
            total[k] += s[k]
    return rows, total


def active_plans(marketer):
    """برنامه‌های فعالِ بازاریاب که امروز در بازه‌شان هستیم (برای داشبورد)."""
    today = timezone.localdate()
    return list(MarketingPlan.objects.filter(marketer=marketer, status='active', period_start__lte=today, period_end__gte=today))


def this_week(marketer, marketer_view=False):
    """خلاصهٔ همین هفته (از شنبه) برای داشبورد؛ marketer_view مثلِ summary (پنلِ بازاریاب ⇒ True)."""
    ws = _aware(week_start(timezone.localdate()))
    return summary(marketer, ws, None, marketer_view=marketer_view)


def counts_by_status(marketer):
    """تعدادِ پرونده‌های بازاریاب به تفکیکِ وضعیتِ پیگیری (برای داشبورد)."""
    labels = dict(FieldCustomer.STATUS_CHOICES)
    return [{'key': r['status'], 'label': labels.get(r['status'], r['status']), 'n': r['n']}
            for r in FieldCustomer.objects.filter(marketer=marketer).exclude(claim_state='rejected').values('status')
            .annotate(n=Count('id')).order_by('-n')]


def follow_ups(marketer, days=7):
    """پرونده‌هایی که پیگیریِ بعدی‌شان تا days روزِ آینده (یا عقب‌افتاده) است."""
    until = timezone.localdate() + timedelta(days=days)
    return list(FieldCustomer.objects.filter(marketer=marketer, next_follow_up__isnull=False, next_follow_up__lte=until)
                .exclude(Q(claim_state='rejected') | Q(status__in=('lost',))).order_by('next_follow_up')[:20])
