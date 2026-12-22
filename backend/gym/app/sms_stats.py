# -*- coding: utf-8 -*-
"""آمارِ داشبوردِ پیامک برای هر دو پنل (chgsmsdash): شمارش‌ها، نمودارها و فهرستِ ردیف‌ها، همه از دیتابیس و بی‌هیچ درخواستی به sms.ir.

قاعدهٔ «عدد == ردیف‌ها»: هر عدد و فهرستِ پشتش از یک کوئری (otp_rows / bulk_rows / phone_rows با همان Scope) درمی‌آیند.
سطل‌ها (BUCKETS) با هم همهٔ پیامک‌های فرستاده‌شده‌اند و هیچ پیامکی در دو سطل نیست. کدِ ورود هیچ‌وقت خوانده یا برگردانده نمی‌شود.
"""
from collections import OrderedDict
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta
from decimal import Decimal
from typing import Any, Optional
from urllib.parse import urlencode

from django.db.models import Avg, Count, DurationField, Exists, ExpressionWrapper, F, Max, Min, OuterRef, Q, Sum, Value
from django.db.models.functions import TruncDate
from django.utils import timezone

from accounting import jalali
from field_marketing import fmt

from .models_sms import (METHOD_SMSIR, SMSBatch, SMSCampaign, SMSCreditSnapshot, SMSOptOut, SMSProviderLog, SMSRecipient, SMSSettings)

R, L, C = SMSRecipient, SMSProviderLog, SMSCampaign

#: (کلید، برچسب، حالت‌های گیرنده/گزارش)؛ ترتیب همان ترتیبِ رنگ‌ها در نمودار است و عوض نمی‌شود
BUCKETS = [
    ('delivered', 'رسید', (R.DELIVERED,)),
    ('sent', 'در انتظارِ گزارش', (R.SENT, R.SENDING)),
    ('failed', 'ناموفق / نرسید', (R.FAILED, R.UNDELIVERED)),
    ('blacklist', 'فهرستِ سیاه', (R.BLACKLIST,)),
    ('unknown', 'نامعلوم', (R.UNCERTAIN,)),
]
BUCKET_LABEL = {k: label for k, label, _ in BUCKETS}
_STATES = {k: states for k, _, states in BUCKETS}
ALL_STATES = tuple(s for _, _, states in BUCKETS for s in states)
_BUCKET_OF = {s: k for k, _, states in BUCKETS for s in states}

TYPES = [('', 'همه'), ('otp', 'کدِ ورود'), ('bulk', 'انبوه'), ('test', 'آزمایشی')]
PERIODS = [('today', 'امروز'), ('7', '۷ روز'), ('30', '۳۰ روز'), ('month', 'این ماه'), ('90', '۹۰ روز')]
#: بلندترین بازهٔ دلخواه (روز)
MAX_DAYS = 366
#: نشانِ «پیامک‌های خودِ مالک» در فیلترِ بازاریاب
OWNER = 'owner'
#: برش‌های کمکی برای عددهایی که سطل نیستند (Scope.only)؛ فقط در ادمین
ONLY = {
    'accepted': 'sms.ir پذیرفت', 'fallback': 'با برنامهٔ گوشی جایگزین شد', 'waiting': 'گزارشِ تحویلِ در راه', 'late': 'گزارشِ تحویلِ عقب‌افتاده',
    'pending': 'گیرندهٔ مانده در صف', 'aim': 'همهٔ گیرنده‌ها', 'day': 'مصرفِ سقفِ امروز', 'month': 'مصرفِ سقفِ این ماه', 'stalled': 'گوشی هرگز نفرستاد',
}
#: از این‌ها آن‌هایی که گیرنده‌های هنوزنرفته را هم دارند (بی‌زمان و بی‌سطل ⇒ بی‌جمع و بی‌اکسل)
QUEUE = ('pending', 'aim', 'day', 'month')
#: کاری که این‌قدر از نوبتش گذشته «عقب‌افتاده» است
LATE = timedelta(minutes=10)
WAY_LABEL = {'register': 'کدِ ثبت‌نام', 'password_reset': 'فراموشیِ رمز', 'test': 'آزمایشی'}


@dataclass(frozen=True)
class Scope:
    """برشِ داده: بازه (تاریخِ محلی، هر دو سر شامل؛ None = بی‌حد)، نوع، سطل، بازاریاب (نمونه یا OWNER)، ارسالِ انبوه، نوعِ کد، دلیلِ خطا و برشِ کمکی (کلیدِ ONLY)."""
    start: Any = None
    end: Any = None
    type: str = ''
    status: str = ''
    marketer: Any = None
    campaign: Optional[int] = None
    kind: str = ''
    reason: Optional[str] = None
    only: str = ''


def midnight(day):
    """نیمه‌شبِ شروعِ یک روز به وقتِ تهران."""
    return timezone.make_aware(datetime.combine(day, time.min), timezone.get_current_timezone())


def _parse_day(text):
    """متنِ جلالی ⇒ date یا None."""
    try:
        return jalali.parse(text) if text else None
    except (ValueError, TypeError):
        return None


def read_period(params, default='30'):
    """بازه از پارامترهای نشانی: from/to (جلالی) یا period. خروجی: (start، end، کلیدِ دوره یا 'custom' یا 'all')."""
    today = timezone.localdate()
    a, b = _parse_day(params.get('from')), _parse_day(params.get('to'))
    if a or b:
        b = min(b or today, today)
        a = max(a or b, b - timedelta(days=MAX_DAYS - 1))
        return min(a, b), b, 'custom'
    key = params.get('period') or default
    if key == 'all':
        return None, None, 'all'
    if key == 'month':
        return jalali.month_bounds(today)[0], today, key
    days = {'today': 1, '7': 7, '30': 30, '90': 90}.get(key)
    if days is None:
        key, days = default, {'today': 1, '7': 7, '30': 30, '90': 90}[default]
    return today - timedelta(days=days - 1), today, key


def _window(qs, field, sc):
    """محدودکردنِ کوئری به بازه؛ هیچ‌وقت آینده (بستهٔ زمان‌بندی‌شدهٔ سپرده‌شده تا موعدش «فرستاده» نیست)."""
    qs = qs.filter(**{field + '__lte': timezone.now()})
    if sc.start:
        qs = qs.filter(**{field + '__gte': midnight(sc.start)})
    if sc.end:
        qs = qs.filter(**{field + '__lt': midnight(sc.end + timedelta(days=1))})
    return qs


def otp_rows(sc):
    """ردیف‌های تکی با sms.ir (کدِ ثبت‌نام، فراموشیِ رمز، آزمایشی) در این برش؛ فیلترِ بازاریاب/ارسال ⇒ هیچ (کدها بازاریاب ندارند)."""
    qs = _window(L.objects.order_by(), 'created_at', sc)
    if sc.marketer is not None or sc.campaign or sc.type not in ('', 'otp', 'test'):
        return qs.none()
    if sc.type:
        qs = qs.filter(kind='test') if sc.type == 'test' else qs.exclude(kind='test')
    if sc.kind:
        qs = qs.filter(kind=sc.kind)
    if sc.only:
        cond = {'accepted': {'ok': True}, 'fallback': {'fallback': True}, 'waiting': {'next_poll_at__isnull': False},
                'late': {'next_poll_at__lte': timezone.now() - LATE}}.get(sc.only)
        if cond is None:
            return qs.none()
        qs = qs.filter(**cond)
    if sc.reason is not None:
        qs = qs.filter(error=sc.reason, state__in=(L.FAILED, L.UNDELIVERED, L.BLACKLIST, L.UNCERTAIN))
    # ردیفِ بی‌حالت (نسخهٔ قبل؛ کارگر تا یک دقیقه بعد درستش می‌کند) از قلم نمی‌افتد: ok ⇒ فرستاده، وگرنه ناموفق
    if sc.status:
        q = Q(state__in=_STATES[sc.status])
        if sc.status in ('sent', 'failed'):
            q |= Q(state='', ok=sc.status == 'sent')
        qs = qs.filter(q)
    return qs


def bulk_rows(sc):
    """گیرنده‌های پیامکِ انبوه که واقعاً فرستاده شده‌اند (sent_at دارند) در این برش؛ برش‌های QUEUE نرفته‌ها را هم دارند و بازه نمی‌گیرند."""
    if sc.only in QUEUE:
        qs = _queue_rows(sc.only)
    else:
        qs = _window(R.objects.order_by().filter(state__in=_STATES[sc.status] if sc.status else ALL_STATES), 'sent_at', sc)
    if sc.type not in ('', 'bulk') or sc.kind or sc.only not in ('', 'waiting') + QUEUE:
        return qs.none()
    if sc.only == 'waiting':
        qs = qs.filter(state=R.SENT, batch__status=SMSBatch.ACCEPTED, batch__next_poll_at__isnull=False)
    if sc.campaign:
        qs = qs.filter(campaign_id=sc.campaign)
    if sc.marketer == OWNER:
        qs = qs.filter(campaign__marketer_link__isnull=True)
    elif sc.marketer is not None:
        qs = qs.filter(campaign__marketer_link__marketer=sc.marketer)
    if sc.reason is not None:
        qs = qs.filter(error=sc.reason)
    return qs


def _queue_rows(only):
    """گیرنده‌های یک برشِ QUEUE: مانده در صف، همهٔ گیرنده‌ها (جز لغوِ تبلیغات)، یا آنچه از سقفِ روز/ماهِ بازاریابان کم شده."""
    qs = R.objects.order_by()
    if only == 'pending':
        return qs.filter(state=R.PENDING, campaign__status__in=C.ACTIVE + (C.PAUSED,))
    if only == 'aim':
        return qs.exclude(state=R.OPTOUT)
    from field_marketing import sms
    return qs.filter(state__in=R.COUNTED, campaign__submitted_at__gte=sms._start_of(only), campaign__marketer_link__marketer__isnull=False)


def phone_rows(sc):
    """کدهای صفِ برنامهٔ گوشی (روشِ قبلی) در بازه، بی‌شماره‌های آزمون؛ status: '' همه، sent رفته، failed منقضی و نرفته، wait در صف؛ only='stalled' ⇒ همان ردیف‌های هشدارِ «گوشی کد نمی‌فرستد». ستونِ code خوانده نمی‌شود."""
    from .models import SMSOutbox
    from .sms_gateway import test_phone_prefix
    if sc.only == 'stalled':
        return SMSSettings.get_solo().stalled_rows().order_by().defer('code')
    qs = _window(SMSOutbox.objects.order_by().defer('code'), 'created_at', sc)
    prefix, now = test_phone_prefix(), timezone.now()
    if prefix:
        qs = qs.exclude(phone__startswith=prefix)
    return {'sent': qs.filter(sent=True), 'failed': qs.filter(sent=False, expires_at__lte=now),
            'wait': qs.filter(sent=False, expires_at__gt=now)}.get(sc.status, qs)


def rate(counts):
    """درصدِ تحویل از پیامک‌هایی که نتیجهٔ قطعی دارند (رسید، نرسید، فهرستِ سیاه)؛ بی‌نتیجه ⇒ None."""
    known = counts['delivered'] + counts['failed'] + counts['blacklist']
    return round(100.0 * counts['delivered'] / known, 1) if known else None


def _finish(counts, cost):
    """شمارِ سطل‌ها ⇒ همان به‌علاوهٔ total، rate و cost."""
    out = dict({k: 0 for k in BUCKET_LABEL}, **counts)
    out['total'] = sum(out[k] for k in BUCKET_LABEL)
    out['rate'], out['cost'] = rate(out), cost
    return out


def _fold(rows, key):
    """ردیف‌های گروه‌بندی‌شده (state، ok؟، n، cost) را بر پایهٔ key(row) در سطل‌ها جمع می‌کند. خروجی: {کلید: (شمارها، هزینه)}."""
    out = {}
    for r in rows:
        counts, cost = out.setdefault(key(r), [{}, None])
        b = _BUCKET_OF.get(r['state']) or ('sent' if r.get('ok') else 'failed')
        counts[b] = counts.get(b, 0) + r['n']
        if r['c'] is not None:
            out[key(r)][1] = (cost or Decimal(0)) + r['c']
    return out


def _group(qs, *fields):
    """گروه‌بندیِ کوئری بر حالت و فیلدهای داده‌شده با شمار و جمعِ هزینه."""
    extra = ('ok',) if qs.model is L else ()
    return qs.values('state', *extra, *fields).annotate(n=Count('pk'), c=Sum('cost'))


def totals(sc):
    """شمارِ هر سطل، کل، نرخِ تحویل و هزینهٔ یک برش (کدها + انبوه)."""
    counts, cost = {}, None
    for qs in (otp_rows(sc), bulk_rows(sc)):
        for part, c in _fold(_group(qs), lambda r: 0).values():
            for k, n in part.items():
                counts[k] = counts.get(k, 0) + n
            cost = cost if c is None else (cost or Decimal(0)) + c
    return _finish(counts, cost)


def overview():
    """سه کارتِ ثابتِ امروز / ۷ روز / ۳۰ روز؛ هر کدام برای کدِ ورود، انبوه و آزمایشی. از فیلترِ صفحه اثر نمی‌گیرد."""
    out = []
    for key, label in PERIODS[:3]:
        start, end, _ = read_period({'period': key})
        sc = Scope(start, end)
        codes = _fold(_group(otp_rows(sc), 'kind'), lambda r: 'test' if r['kind'] == 'test' else 'otp')
        bulk = _fold(_group(bulk_rows(sc)), lambda r: 'bulk')
        cols = {t: _finish(*dict(codes, **bulk).get(t, ({}, None))) for t in ('otp', 'bulk', 'test')}
        out.append({'key': key, 'label': label, 'from': fmt.jdate(start), 'to': fmt.jdate(end), 'cols': cols})
    return out


# ====================================================================== نمودارها
def daily(sc):
    """روزهای بازه (یا ماه‌های شمسی وقتی بازه بیش از ۹۲ روز است) با شمارِ هر سطل. خروجی: فهرستِ {'start','end','label','short', سطل‌ها، 'total','rate','cost'}."""
    tz, days = timezone.get_current_timezone(), OrderedDict()
    monthly = (sc.end - sc.start).days + 1 > 92
    d = sc.start
    while d <= sc.end:
        jy, jm, jd = jalali.to_jalali(d)
        key = (jy, jm) if monthly else d
        if key not in days:
            days[key] = {'start': d, 'label': jalali.month_title(jy, jm) if monthly else jalali.fmt(d), 'counts': {}, 'cost': None,
                         'short': jalali.MONTHS[jm - 1] if monthly else '%d/%d' % (jm, jd)}
        days[key]['end'] = d
        d += timedelta(days=1)
    for qs, field in ((otp_rows(sc), 'created_at'), (bulk_rows(sc), 'sent_at')):
        for day, (counts, cost) in _fold(_group(qs.annotate(day=TruncDate(field, tzinfo=tz)), 'day'), lambda r: r['day']).items():
            slot = days.get(jalali.to_jalali(day)[:2] if monthly else day)
            if slot is None:
                continue
            for k, n in counts.items():
                slot['counts'][k] = slot['counts'].get(k, 0) + n
            slot['cost'] = slot['cost'] if cost is None else (slot['cost'] or Decimal(0)) + cost
    return [dict(_finish(s['counts'], s['cost']), start=s['start'], end=s['end'], label=fmt.fa(s['label']), short=fmt.fa(s['short'])) for s in days.values()]


def _ceil(n):
    """سقفِ خوش‌خوانِ محور: ۱، ۲، ۴، ۵، ۱۰ ضربدر توانِ ده و دستِ‌کم خودِ n."""
    unit = 1
    while True:
        for k in (1, 2, 4, 5, 10):
            if k * unit >= n:
                return k * unit
        unit *= 10


def stacked_chart(points, link):
    """دادهٔ نمودارِ میله‌ایِ پشته‌ای برای قالبِ sms/_chart.html. link(point، سطل) ⇒ نشانیِ همان ردیف‌ها. درصدها متنِ آماده‌اند تا محلی‌سازی خرابشان نکند."""
    top, n = _ceil(max([p['total'] for p in points] or [0]) or 1), len(points)
    every = max(1, -(-n // 6))
    cols = []
    for i, p in enumerate(points):
        cols.append({'p': p, 'href': link(p, ''), 'side': 'l' if i < n / 3 else 'r' if i >= 2 * n / 3 else 'c', 'tick': (n - 1 - i) % every == 0,
                     'h': '%.2f' % (100.0 * p['total'] / top), 'thin': p['total'] < top * 0.12,
                     'segs': [{'key': k, 'label': label, 'n': p[k], 'grow': p[k]} for k, label, _ in BUCKETS if p[k]],
                     'cells': [{'n': p[k], 'href': link(p, k)} for k, _, _ in BUCKETS]})
    return {'cols': cols, 'top': top, 'half': top // 2 if top % 2 == 0 else None, 'buckets': [(k, label) for k, label, _ in BUCKETS],
            'any': any(p['total'] for p in points)}


def credit_chart(start, end, low=None):
    """نقطه‌های واقعیِ اعتبار در بازه برای قالبِ sms/_credit.html (خطِ SVG در جعبهٔ ۱۰۰×۱۰۰ و جدول). کمتر از دو نقطه ⇒ line خالی. تاریخچه ساخته نمی‌شود."""
    rows = list(SMSCreditSnapshot.objects.filter(at__gte=midnight(start), at__lt=midnight(end + timedelta(days=1))).values_list('at', 'credit'))
    out = {'n': len(rows), 'rows': rows[::-1][:60], 'line': '', 'dots': [], 'last': rows[-1] if rows else None, 'low': None}
    if len(rows) < 2:
        return out
    step = max(1, len(rows) // 200)                    # خواندن‌های خیلی زیاد (وسطِ ارسالِ انبوه) تُنُک می‌شوند؛ آخری همیشه می‌ماند
    rows = rows[::-1][::step][::-1]
    t0, t1 = rows[0][0], rows[-1][0]
    span = (t1 - t0).total_seconds() or 1
    top = float(_ceil(max(float(c) for _, c in rows) or 1))
    pts = [(100.0 * (t - t0).total_seconds() / span, 100 - 100.0 * max(0.0, float(c)) / top, t, c) for t, c in rows]
    path = 'M%.2f,%.2f' % pts[0][:2]
    for x, y, _, _ in pts[1:]:
        path += ' H%.2f V%.2f' % (x, y)                # پله‌ای: بینِ دو خواندن مقدار نامعلوم است، پس شیبِ ساختگی کشیده نمی‌شود
    show = pts if len(pts) <= 40 else [pts[0], pts[-1]]
    out.update(line=path, top=top, first=t0, end=t1, dots=[{'x': '%.2f' % x, 'y': '%.2f' % y, 'at': t, 'credit': c} for x, y, t, c in show])
    if low is not None and float(low) <= top:
        out['low'] = '%.2f' % (100 - 100.0 * float(low) / top)
    return out


# ====================================================================== حساب
def _unit_costs():
    """(هزینهٔ هر کد در ۳۰ روزِ اخیر یا None، هزینهٔ هر بخشِ انبوه یا None)."""
    since = timezone.now() - timedelta(days=30)
    code = L.objects.filter(created_at__gte=since, cost__gt=0).exclude(kind='test').aggregate(a=Avg('cost'))['a']
    return code, SMSSettings.get_solo().cost_per_part()


def account(st=None):
    """کارتِ حساب: اعتبار و زمانِ خواندنش، مصرفِ روزانه (۷ روزِ اخیر یا از اولین ارسال)، روزِ مانده، چند کد/چند بخش می‌شود، هشدارِ کمبود، روش‌ها، قالب، خط، ارتباط و خطا."""
    st = st or SMSSettings.get_solo()
    last = SMSCreditSnapshot.objects.order_by('-at').values_list('at', flat=True).first()
    now, spent, first = timezone.now(), Decimal(0), None
    for qs, field in ((L.objects.all(), 'created_at'), (R.objects.filter(state__in=ALL_STATES), 'sent_at')):
        agg = qs.filter(**{field + '__gte': now - timedelta(days=7), field + '__lte': now, 'cost__gt': 0}).aggregate(s=Sum('cost'), f=Min(field))
        spent += agg['s'] or 0
        first = min(filter(None, (first, agg['f'])), default=None)
    per_day = (spent / Decimal(max(1.0, (now - first).total_seconds() / 86400))).quantize(Decimal('0.01')) if first and spent else None
    code, part = _unit_costs()
    left = max(st.credit, Decimal(0)) if st.credit is not None else None
    ok, template = st.template_state()
    return {
        'st': st, 'credit': st.credit, 'credit_at': last or st.credit_at, 'low': st.is_low, 'threshold': st.low_credit,
        'per_day': per_day, 'days_left': int(left / per_day) if per_day and left is not None else None,
        'codes_left': int(left / code) if code and left is not None else None, 'parts_left': int(left / part) if part and left is not None else None,
        'template_ok': ok, 'template': template, 'line': st.line_number, 'last_ok': st.last_ok_at,
        'error': st.last_error, 'error_at': st.last_error_at, 'error_open': st.has_open_error,
        'otp_smsir': st.otp_method == METHOD_SMSIR, 'bulk_smsir': st.bulk_method == METHOD_SMSIR,
    }


def health(st=None):
    """سلامتِ صف و کارگر: آخرین اجرا، ارسال‌های در صف/متوقف/منتظرِ تأیید، گیرنده‌های مانده، گزارش‌های تحویلِ در انتظار و عقب‌افتاده.

    late: عقب‌افتاده‌ها جدا از هم ({'key','label','n','ids'}؛ ids = شناسهٔ ارسال‌ها یا None برای کدها)، late_credit: خواندنِ اعتبار عقب است؛ stuck جمعِ همه.

    کارگر فقط وقتی کاری هست اجرا می‌شود؛ پس «خوابیده» یعنی کاری بیش از ۱۰ دقیقه از نوبتش گذشته، نه این‌که آخرین اجرا قدیمی است."""
    st, now = st or SMSSettings.get_solo(), timezone.now()
    late = now - LATE
    by = dict(C.objects.order_by().values_list('status').annotate(n=Count('pk')))
    due = C.objects.filter(status__in=C.ACTIVE).filter(Q(next_try_at__isnull=True) | Q(next_try_at__lte=late)).filter(
        Q(scheduled_at__isnull=True, submitted_at__lte=late) | Q(scheduled_at__lte=late))
    # ارسالی که همین دقیقه‌ها دسته فرستاده یا منتظرِ دستهٔ بعدی است عقب نیست
    due = list(due.exclude(Exists(SMSBatch.objects.filter(campaign=OuterRef('pk'), created_at__gte=late))).order_by('pk').values_list('pk', flat=True))
    polls = list(SMSBatch.objects.filter(status=SMSBatch.ACCEPTED, next_poll_at__lte=late).order_by('campaign_id')
                 .values_list('campaign_id', flat=True).distinct())
    behind = [{'key': 'send', 'label': 'پیامکِ انبوه در نوبتِ ارسال', 'n': len(due), 'ids': due},
              {'key': 'report', 'label': 'پیامکِ انبوه در نوبتِ گزارشِ تحویل', 'n': len(polls), 'ids': polls},
              {'key': 'codes', 'label': 'کد در نوبتِ گزارشِ تحویل', 'n': rows(Scope(only='late')).count(), 'ids': None}]
    behind = [x for x in behind if x['n']]
    late_credit = bool(st.uses_smsir and st.smsir_key_enc and (st.credit_at is None or st.credit_at < now - timedelta(hours=6) - LATE))
    return {'worker_at': st.worker_at, 'stuck': sum(x['n'] for x in behind) + late_credit, 'late': behind, 'late_credit': late_credit, 'queued': by.get(C.QUEUED, 0) + by.get(C.SENDING, 0), 'paused': by.get(C.PAUSED, 0),
            'approval': by.get(C.APPROVAL, 0), 'pending': rows(Scope(type='bulk', only='pending')).count(),
            'waiting': rows(Scope(only='waiting')).count(), 'phone_stalled': st.phone_stalled}


def otp_health(sc):
    """سلامتِ کدِ ورود در بازه: درخواست (= هر بار که کدی به sms.ir سپرده شد یا خواست بشود)، پذیرفته، رسیده، میانگینِ زمانِ رسیدن، دلیل‌های شکست و سهمِ روشِ گوشی."""
    sc = Scope(sc.start, sc.end, 'otp')
    t = totals(sc)
    took = otp_rows(sc).filter(delivered_at__isnull=False).aggregate(
        a=Avg(ExpressionWrapper(F('delivered_at') - F('created_at'), output_field=DurationField())),
        m=Max(ExpressionWrapper(F('delivered_at') - F('created_at'), output_field=DurationField())))
    bad = otp_rows(sc).filter(state__in=(L.FAILED, L.UNDELIVERED, L.BLACKLIST, L.UNCERTAIN))
    reasons = [{'reason': r['error'], 'n': r['n']} for r in bad.values('error').annotate(n=Count('pk')).order_by('-n', 'error')[:12]]
    kinds = [dict(_finish(*v), kind=k, label=WAY_LABEL[k]) for k, v in _fold(_group(otp_rows(sc), 'kind'), lambda r: r['kind']).items() if k in WAY_LABEL]
    return {'t': t, 'accepted': otp_rows(replace(sc, only='accepted')).count(),
            'avg': took['a'].total_seconds() if took['a'] is not None else None, 'max': took['m'].total_seconds() if took['m'] is not None else None, 'reasons': reasons,
            'kinds': kinds, 'fallback': otp_rows(replace(sc, only='fallback')).count(),
            'phone': {k or 'all': phone_rows(replace(sc, status=k)).count() for k in ('', 'sent', 'failed', 'wait')}}


# ====================================================================== جدول‌ها
def campaigns(sc, limit=20):
    """ارسال‌های انبوهِ بازه (ساخته، تأیید یا فرستاده‌شده در بازه) با پیشرفت، تحویل و هزینهٔ کلِ همان ارسال. خروجی: (فهرست، شمارِ کل)."""
    from .otp_guard import mask_phone
    if sc.type not in ('', 'bulk'):
        return [], 0
    qs = C.objects.select_related('marketer_link__marketer')
    if sc.marketer == OWNER:
        qs = qs.filter(marketer_link__isnull=True)
    elif sc.marketer is not None:
        qs = qs.filter(marketer_link__marketer=sc.marketer)
    if sc.start:
        a, b = midnight(sc.start), midnight(sc.end + timedelta(days=1))
        qs = qs.filter(Q(created_at__gte=a, created_at__lt=b) | Q(submitted_at__gte=a, submitted_at__lt=b)
                       | Exists(_window(R.objects.filter(campaign=OuterRef('pk')), 'sent_at', sc)))
    if sc.status:
        qs = qs.filter(Exists(bulk_rows(replace(sc, marketer=None)).filter(campaign=OuterRef('pk'))))
    total, rows = qs.count(), list(qs.order_by('-created_at', '-id')[:limit])
    ids = [c.pk for c in rows]
    got = _fold(_group(bulk_rows(Scope()).filter(campaign_id__in=ids), 'campaign_id'), lambda r: r['campaign_id'])
    everyone = dict(_queue_rows('aim').filter(campaign_id__in=ids).values_list('campaign_id').annotate(n=Count('pk')))
    for c in rows:
        c.stat = _finish(*got.get(c.pk, ({}, None)))
        c.aim = everyone.get(c.pk, 0)
        c.progress = int(100 * c.stat['total'] / c.aim) if c.aim else 0
        c.owner_link = getattr(c, 'marketer_link', None)
        c.maker = mask_phone(c.created_by) if c.created_by.isdigit() else c.created_by or '—'          # نامِ کاربریِ ادمین همان شمارهٔ موبایل است
    return rows, total


def marketer_usage(sc):
    """مصرفِ هر بازاریاب در بازه (هر کس پیامکی فرستاده یا اجازه‌اش روشن است) با ماندهٔ سقفِ امروز و این ماه."""
    from field_marketing.models import FieldMarketer
    if sc.type not in ('', 'bulk') or sc.marketer == OWNER:
        return []
    key = 'campaign__marketer_link__marketer'
    got = _fold(_group(bulk_rows(sc).filter(**{key + '__isnull': False}), key), lambda r: r[key])
    used = {kind: dict(_queue_rows(kind).values_list(key).annotate(n=Count('pk'))) for kind in ('day', 'month')}
    qs = FieldMarketer.objects.filter(Q(pk__in=got) | Q(can_send_bulk_sms=True))
    if sc.marketer is not None:
        qs = qs.filter(pk=sc.marketer.pk)
    out = [{'m': m, 's': _finish(*got.get(m.pk, ({}, None))), 'day': used['day'].get(m.pk, 0), 'month': used['month'].get(m.pk, 0)} for m in qs]
    return sorted(out, key=lambda r: (-r['s']['total'], r['m'].full_name))


def optouts():
    """(شمارِ فهرستِ لغو، شمارِ کاربرانِ دارای تیکِ «پیامکِ تبلیغاتی نفرست»)؛ دو فهرستِ جدا و شاید هم‌پوشان."""
    from django.contrib.auth import get_user_model
    return SMSOptOut.objects.count(), get_user_model().objects.filter(no_marketing_sms=True).count()


# ====================================================================== ردیف‌های پشتِ هر عدد
def rows(sc):
    """کوئریِ ادغام‌شدهٔ (نوع، شناسه، زمان) ِ همهٔ ردیف‌های یک برش، تازه‌ترین بالا؛ type='phone' ⇒ صفِ گوشی. شمارش و صفحه‌بندی روی همین؛ بعد load."""
    def key(qs, src, field):
        """یک منبع به شکلِ مشترکِ سه‌ستونه."""
        return qs.annotate(src=Value(src), t=F(field)).values_list('src', 'pk', 't')
    if sc.type == 'phone':
        return key(phone_rows(sc), 'p', 'created_at').order_by('-t', '-pk')
    parts = [key(otp_rows(sc), 'o', 'created_at'), key(bulk_rows(sc), 'b', 'sent_at')]
    if sc.type in ('otp', 'test'):
        return parts[0].order_by('-t', '-pk')
    if sc.type == 'bulk' or sc.marketer is not None or sc.campaign or sc.only in QUEUE:
        return parts[1].order_by('-t', '-pk')
    return parts[0].union(parts[1], all=True).order_by('-t', '-pk')


def load(keys, phone=None):
    """کلیدهای rows() را به ردیفِ نمایشی تبدیل می‌کند (همان ترتیب). phone(شماره) شمارهٔ انبوه را برای نمایش می‌سازد؛ پیش‌فرض ماسک.

    خروجی: دیکشنری‌های at، kind، phone، name، bucket، state، note، cost، took، campaign، marketer. متن و کد در آن نیست."""
    from .models import SMSOutbox
    from .otp_guard import mask_phone
    phone = phone or mask_phone
    keys = list(keys)
    ids = {s: [k[1] for k in keys if k[0] == s] for s in 'obp'}
    found = {('o', x.pk): x for x in L.objects.filter(pk__in=ids['o'])}
    found.update({('b', x.pk): x for x in R.objects.filter(pk__in=ids['b']).select_related('campaign__marketer_link__marketer')})
    found.update({('p', x.pk): x for x in SMSOutbox.objects.defer('code').filter(pk__in=ids['p'])})
    out, now = [], timezone.now()
    for src, pk, at in keys:
        x = found.get((src, pk))
        if x is None:
            continue
        row = {'at': at, 'phone': '', 'name': '', 'note': '', 'cost': None, 'took': None, 'campaign': None, 'marketer': None}
        if src == 'p':
            b = 'sent' if x.sent else 'failed' if x.expires_at <= now else 'unknown'
            row.update(kind='%s (گوشی)' % x.get_purpose_display(), phone=mask_phone(x.phone), bucket=b,
                       state={'sent': 'گوشی فرستاد', 'failed': 'گوشی نفرستاد', 'unknown': 'در صفِ گوشی'}[b])
        else:
            state = x.state or (L.SENT if x.ok else L.FAILED)
            row.update(bucket=_BUCKET_OF.get(state, 'unknown'), state=dict(R.STATE_CHOICES).get(state, state), note=x.error, cost=x.cost,
                       took=(x.delivered_at - at).total_seconds() if x.delivered_at and at else None)
            if state == L.SENT and at and now - at > timedelta(hours=48):
                row['state'] = 'فرستاده شد؛ گزارشِ نهایی نیامد'
            if src == 'o':
                row.update(kind=x.get_kind_display(), phone=x.phone)
                if x.fallback:
                    row['note'] = ('%s · با برنامهٔ گوشی فرستاده شد' % x.error).strip(' ·')
            else:
                link = getattr(x.campaign, 'marketer_link', None)
                row.update(kind='انبوه', phone=phone(x.phone), name=x.name, campaign=x.campaign, marketer=link.marketer if link else None)
        out.append(row)
    return out


def query(sc, **over):
    """یک Scope ⇒ رشتهٔ پارامترِ نشانیِ صفحهٔ ردیف‌ها (و over برای عوض‌کردنِ چند فیلد)؛ scope_from همان را برمی‌گرداند."""
    sc = replace(sc, **over)
    m = sc.marketer
    pairs = [('type', sc.type), ('status', sc.status), ('marketer', getattr(m, 'pk', m) if m is not None else ''), ('campaign', sc.campaign or ''), ('kind', sc.kind)]
    pairs += [('from', jalali.fmt(sc.start)), ('to', jalali.fmt(sc.end))] if sc.start else [('period', 'all')]
    if sc.only:
        pairs.append(('only', sc.only))
    if sc.reason is not None:
        pairs.append(('reason', sc.reason or '-'))
    return urlencode([(k, v) for k, v in pairs if v != ''])


def scope_from(params, marketer=None, default='30'):
    """پارامترهای نشانی ⇒ (Scope، کلیدِ دوره)؛ مقدارِ ناشناخته نادیده گرفته می‌شود. marketer=نمونه ⇒ برش همیشه به همان بازاریاب قفل است و only (برش‌های ادمین) خوانده نمی‌شود."""
    start, end, key = read_period(params, default)
    kind, status = params.get('type', ''), params.get('status', '')
    only = params.get('only', '') if marketer is None and params.get('only') in ONLY else ''
    phone = kind == 'phone' and marketer is None
    if not phone and kind not in dict(TYPES):
        kind = ''
    if status not in (('sent', 'failed', 'wait') if phone else BUCKET_LABEL):
        status = ''
    if marketer is None:
        who = params.get('marketer', '')
        if who == OWNER:
            marketer = OWNER
        elif who.isascii() and who.isdigit():
            from field_marketing.models import FieldMarketer
            marketer = FieldMarketer.objects.filter(pk=int(who[:18])).first()
    camp, reason = params.get('campaign', ''), params.get('reason')
    return Scope(start, end, kind, status, marketer, int(camp[:18]) if camp.isascii() and camp.isdigit() else None,
                 params.get('kind', '') if params.get('kind') in WAY_LABEL else '', None if not reason else '' if reason == '-' else reason, only), key
