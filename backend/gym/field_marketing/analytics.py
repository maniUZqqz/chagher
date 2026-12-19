"""دادهٔ «📈 کنترل بازدید و بازخورد مارکتینگ» فقط برای مشتری‌های یک بازاریاب (حسابِ چغرِ وصل‌شده)، با همان فیلترهای nm_insight.

ایزوله‌سازی: هر تابع فقط با شناسهٔ کاربرانِ پرونده‌های پذیرفتهٔ همان بازاریاب کار می‌کند؛ ویوها پیش از صدا زدن مالکیت را چک کرده‌اند.
پروندهٔ «در انتظار/رد» یا بی‌حساب هیچ دادهٔ تحلیلی ندارد.
دو لایه:
  * «فیلترِ یکپارچه» (nm_insight ≥ ۱٫۲ با `chagher_insight/scoped.py`): همان نوارِ فیلترِ بخشِ «کنترل بازدید» (بازه و مقایسه، نوعِ دستگاه،
    عرضِ صفحه، صفحه، بخشِ صفحه، کمپین/QR، کانال، شهر، مرورگر، تازه/بازگشتی، دما، نوعِ کلیک) با همان نامِ پارامترها (days، cmp، f_*)
    و دیوارِ «فقط این مشتری‌ها» ِ خودِ بسته — `unified_*`.
  * لایهٔ پایه (هر نسخهٔ nm_insight): days (۷/۳۰/۹۰/۳۶۵/۰=همه)، device (mobile/desktop)، platform (web/app)، path (پیشوندِ بخشِ سایت)، campaign.
اگر nm_insight نصب/فعال نباشد خروجی None است.
"""
from datetime import timedelta

from django.db.models import Count, Max, Min, Q, Sum
from django.utils import timezone

from . import fmt

#: بخش‌های سایتِ چغر برای فیلترِ «بخش» (پیشوندِ مسیر)
SECTIONS = [('', 'همهٔ بخش‌ها'), ('/', 'صفحهٔ اول'), ('/panel/', 'پنلِ وب'), ('/api/', 'اپِ چغر (API)'), ('/blog/', 'بلاگ'),
            ('/exercises/', 'کتابخانهٔ حرکت‌ها'), ('/features/', 'امکانات'), ('/about/', 'دربارهٔ ما'), ('/contact/', 'تماس'),
            ('/team/', 'تیم و نمونه‌کار')]
DAYS = [(7, '۷ روز'), (30, '۳۰ روز'), (90, '۹۰ روز'), (365, 'یک سال'), (0, 'همه')]
DEVICES = [('', 'همهٔ دستگاه‌ها'), ('mobile', 'موبایل'), ('desktop', 'رایانه')]
PLATFORMS = [('', 'وب و اپ'), ('web', 'وب'), ('app', 'اپ')]


def parse_filters(params):
    """فیلترهای نشانی را می‌خواند و امن می‌کند ⇒ dict با days، device، platform، path، campaign (مقدارِ نامعتبر ⇒ پیش‌فرض)."""
    try:
        days = int(params.get('days', 90))
    except (TypeError, ValueError):
        days = 90
    if days not in {d for d, _ in DAYS}:
        days = 90
    device = params.get('device', '') if params.get('device') in ('mobile', 'desktop') else ''
    platform = params.get('platform', '') if params.get('platform') in ('web', 'app') else ''
    path = (params.get('path') or '').strip()
    if not path.startswith('/') or len(path) > 200 or '..' in path:
        path = ''
    try:
        campaign = int(params.get('campaign') or 0) or None
    except (TypeError, ValueError):
        campaign = None
    return {'days': days, 'device': device, 'platform': platform, 'path': path, 'campaign': campaign}


def query_string(f, **override):
    """فیلترها را (با جایگزینیِ override) به رشتهٔ نشانی برمی‌گرداند (برای لینک‌های داخلِ صفحه و خروجی)."""
    from urllib.parse import urlencode
    d = dict(f, **override)
    clean = {k: v for k, v in d.items() if v not in (None, '', 0) or (k == 'days' and v == 0)}
    return urlencode(clean)


def available():
    """آیا nm_insight فعال است؟"""
    from .attribution import insight_installed
    return insight_installed()


# ---------------------------------------------------------------- فیلترِ یکپارچه (nm_insight ≥ ۱٫۲)
#: ابعادی از نوارِ فیلترِ «کنترل بازدید» که پنلِ بازاریاب نشان می‌دهد (کاربر/بازدیدکننده/نشست عمداً نه: دیوار همان مشتری‌هاست)
UNIFIED_DIMS = ('f_dev', 'f_wb', 'f_page', 'f_sec', 'f_ck', 'f_camp', 'f_ch', 'f_city', 'f_br', 'f_nr', 'f_temp')
#: پارامترهایی که به بسته داده می‌شوند (بقیهٔ نشانی، مثلِ export، نادیده)
UNIFIED_PARAMS = ('days', 'cmp') + UNIFIED_DIMS
UNIFIED_DAYS = [('7', '۷ روز'), ('30', '۳۰ روز'), ('90', '۹۰ روز'), ('365', 'یک سال')]


def unified_available():
    """آیا «فیلترِ یکپارچه» (nm_insight ≥ ۱٫۲ و پلِ chagher_insight.scoped) در دسترس است؟ بی‌اثرِ جانبی؛ هرگز خطا نمی‌دهد."""
    if not available():
        return False
    try:
        from chagher_insight import scoped
        return bool(scoped.available())
    except Exception:
        return False


def unified_params(params):
    """فقط پارامترهای مجازِ فیلترِ یکپارچه (dict ِ ساده) از request.GET یا dict."""
    return {k: params.get(k) for k in UNIFIED_PARAMS if params.get(k) not in (None, '')}


def unified_report(user_ids, params, parts):
    """گزارشِ «فقط مشتری‌های من» از پلِ chagher_insight.scoped (دیوارِ بسته: فهرستِ خالی ⇒ هیچ داده). خروجی: dict یا None اگر در دسترس نیست."""
    if not unified_available():
        return None
    from chagher_insight import scoped
    data = scoped.report(list(user_ids), unified_params(params), parts=parts)
    return data if data.get('available') else None


def unified_bar(options, params):
    """نوارِ فیلترِ پنل از گزینه‌های بسته (فقط دادهٔ همین مشتری‌ها): [{'key','label','choices':[(مقدار، برچسب)],'value'}]؛ بُعدِ بی‌گزینه حذف."""
    from nm_insight.filters import DIM_LABEL
    bar = [{'key': 'days', 'label': 'بازه', 'choices': UNIFIED_DAYS, 'value': str(params.get('days') or '30'), 'blank': False},
           {'key': 'cmp', 'label': 'مقایسه با', 'choices': [tuple(c) for c in (options or {}).get('cmp', [])], 'value': params.get('cmp') or '',
            'blank': True}]
    for key in UNIFIED_DIMS:
        choices = [tuple(c) for c in (options or {}).get(key, [])]
        if choices:
            bar.append({'key': key, 'label': DIM_LABEL.get(key, key), 'choices': choices, 'value': params.get(key) or '', 'blank': True})
    return bar


HM_LAYERS = [('click', 'کلیک'), ('rage', 'کلیکِ خشمگین'), ('dead', 'کلیکِ بی‌اثر'), ('move', 'حرکتِ ماوس')]


def unified_heatmap(user_id, path, params, layer='click'):
    """نقشهٔ حرارتیِ یک صفحه فقط برای همین مشتری با فیلترِ یکپارچه (لایه‌ها، بخش‌های صفحه، عرضِ دستگاه) + نشانیِ قاب و برچسب‌ها برای heatmap.js ِ ۱٫۲."""
    from chagher_insight import scoped
    from nm_insight import conf as nconf
    data = scoped.heatmap([user_id], path, unified_params(params), layer if layer in dict(HM_LAYERS) else 'click')
    data['frame'] = path + ('&' if '?' in path else '?') + nconf.get('HEATMAP_FRAME_PARAM') + '=1'
    data['labels'] = {'clicks': 'کلیک', 'reached': 'از نشست‌ها تا این‌جا رسیدند', 'moves': 'حرکت', 'section': 'بخش', 'reach': 'رسیدند'}
    return data


def unified_kpis(summary, see_payments=True):
    """کارت‌های شاخص از خلاصهٔ بسته (+ تغییر نسبت به دورهٔ مقایسه): [{'label','value','delta','up'}]؛ مبلغ فقط با اجازه."""
    k = (summary or {}).get('kpis') or {}
    deltas = ((summary or {}).get('compare') or {}).get('deltas') or {}
    spec = [('visits', 'بازدید (نشست)', fmt.fa), ('visitors', 'بازدیدکنندهٔ یکتا', fmt.fa), ('pageviews', 'صفحهٔ دیده‌شده', fmt.fa),
            ('avg_duration', 'میانگینِ مدت', fmt.duration), ('bounce_rate', 'نرخِ پرش٪', fmt.fa), ('conversion_rate', 'نرخِ تبدیل٪', fmt.fa),
            ('purchases', 'خرید', fmt.fa)]
    if see_payments:
        spec.append(('revenue', 'مبلغِ خرید (تومان)', fmt.money))
    out = []
    for key, label, show in spec:
        d = deltas.get(key) or {}
        out.append({'label': label, 'value': show(k.get(key, 0)), 'delta': fmt.fa(d['pct']) if d.get('pct') is not None else '',
                    'up': d.get('up')})
    return out


def _since(f):
    """آغازِ بازهٔ زمانیِ فیلتر (None = همه)."""
    return timezone.now() - timedelta(days=f['days']) if f.get('days') else None


def scoped_sessions(user_id, f):
    """نشست‌های این کاربر (خودش یا بازدیدکننده‌هایش) با فیلترها؛ ربات‌ها بیرون."""
    from nm_insight.models import Session
    from nm_insight.related import visitors_of_user
    qs = Session.objects.filter(Q(user_id=user_id) | Q(visitor__in=visitors_of_user(user_id)), is_bot=False)
    since = _since(f)
    if since:
        qs = qs.filter(started_at__gte=since)
    if f.get('device') == 'mobile':
        qs = qs.filter(Q(device__is_mobile=True) | Q(device__is_tablet=True))
    elif f.get('device') == 'desktop':
        qs = qs.filter(device__is_mobile=False, device__is_tablet=False)
    if f.get('platform') == 'web':
        qs = qs.filter(platform='web')
    elif f.get('platform') == 'app':
        qs = qs.exclude(platform='web')
    if f.get('campaign'):
        qs = qs.filter(campaign_id=f['campaign'])
    if f.get('path'):
        from nm_insight.models import Event
        qs = qs.filter(Q(entry_path__startswith=f['path']) |
                       Q(pk__in=Event.objects.filter(path__startswith=f['path']).values('session_id')))
    return qs


def scoped_events(user_id, f):
    """رویدادهای این کاربر با همان فیلترها (دستگاه برای رویداد از پهنای نمایشگر: ≤۷۶۸ = موبایل، مثلِ نقشهٔ حرارتیِ nm_insight)."""
    from nm_insight.models import Event
    from nm_insight.related import visitors_of_user
    qs = Event.objects.filter(Q(user_id=user_id) | Q(visitor__in=visitors_of_user(user_id)))
    since = _since(f)
    if since:
        qs = qs.filter(ts__gte=since)
    if f.get('path'):
        qs = qs.filter(path__startswith=f['path'])
    if f.get('device') == 'mobile':
        qs = qs.filter(Q(vw__lte=768) | Q(session__device__is_mobile=True))
    elif f.get('device') == 'desktop':
        qs = qs.filter(Q(vw__gt=768) | Q(vw__isnull=True, session__device__is_mobile=False))
    if f.get('platform') == 'web':
        qs = qs.filter(session__platform='web')
    elif f.get('platform') == 'app':
        qs = qs.exclude(session__platform='web')
    if f.get('campaign'):
        qs = qs.filter(Q(campaign_id=f['campaign']) | Q(session__campaign_id=f['campaign']))
    return qs


def customer_analytics(row, f, *, see_payments=True, see_heatmap=True, see_replay=False):
    """همهٔ دادهٔ تحلیلیِ یک پروندهٔ پذیرفتهٔ وصل‌شده با فیلترها. خروجی: dict برای قالب یا None (بی‌nm_insight / بی‌حساب / پذیرفته‌نشده)."""
    if not (row.is_accepted and row.user_id and available()):
        return None
    from nm_insight.models import EVENT_TYPE_LABELS, CampaignLink, Funnel
    from nm_insight.related import user_activity
    uid = row.user_id
    sessions = scoped_sessions(uid, f)
    events = scoped_events(uid, f)
    agg = sessions.aggregate(n=Count('id'), dur=Sum('duration_s'), first=Min('started_at'), last=Max('ended_at'))
    act = user_activity(uid, recent=0)
    s_rows = []
    for s in sessions.select_related('device', 'campaign', 'source').order_by('-started_at')[:50]:
        s_rows.append({'id': s.pk, 'when': fmt.jdate(s.started_at, True), 'duration': fmt.duration(s.duration_s), 'pages': fmt.fa(s.pageviews),
                       'device': str(s.device) if s.device_id else '', 'city': s.city or '', 'entry': s.entry_path, 'exit': s.exit_path,
                       'campaign': s.campaign.name if s.campaign_id else '', 'platform': 'وب' if s.platform == 'web' else 'اپ',
                       'source': s.source.get_channel_display() if s.source_id else 'مستقیم'})
    pages = [{'path': r['path'] or '/', 'n': fmt.fa(r['n'])}
             for r in events.filter(type='pageview').values('path').annotate(n=Count('id')).order_by('-n')[:20]]
    ev_rows = []
    # کلیک‌ها جدا (شمارنده + نقشهٔ حرارتی) نشان داده می‌شوند؛ این فهرست فقط کارهای معنادار است (ثبت‌نام، ورود، سفارش، خرید، رویدادِ سفارشی، کلیکِ لینکِ کمپین)
    for e in events.exclude(type__in=('pageview', 'scroll', 'api_call', 'click')).order_by('-ts').values('type', 'name', 'path', 'ts',
                                                                                                         'value')[:60]:
        val = ''
        if e['value'] is not None and see_payments:
            val = fmt.money(e['value'])
        ev_rows.append({'when': fmt.jdate(e['ts'], True), 'type': EVENT_TYPE_LABELS.get(e['type'], e['type']), 'name': e['name'] or '',
                        'path': e['path'] or '', 'value': val})
    by_type = {r['type']: r['n'] for r in events.values('type').annotate(n=Count('id'))}
    funnels = _funnel_progress(uid)
    campaigns = [{'id': c.pk, 'name': c.name} for c in CampaignLink.objects.filter(pk__in=sessions.exclude(campaign__isnull=True)
                                                                                      .values('campaign_id').distinct())[:30]]
    out = {
        'filters': f, 'sessions_n': agg['n'] or 0, 'duration': fmt.duration(agg['dur'] or 0), 'first': fmt.jdate(agg['first'], True),
        'last': fmt.jdate(agg['last'], True), 'pageviews': by_type.get('pageview', 0), 'clicks': by_type.get('click', 0),
        'events_n': sum(by_type.values()), 'sessions': s_rows, 'pages': pages, 'events': ev_rows, 'funnels': funnels,
        'campaigns': campaigns,
        'first_campaign': act['campaign'].name if act.get('campaign') else '',
        'first_source': act['source'].get_channel_display() if act.get('source') else '',
        'platforms': ['وب' if p == 'web' else 'اپ' for p in act.get('platforms', [])],
        'lead': {'temperature': {'hot': 'داغ', 'warm': 'گرم', 'cold': 'سرد'}.get(act['lead']['temperature'], act['lead']['temperature'])}
        if act.get('lead') else None,
        'heat_paths': [], 'replays': [],
    }
    if see_heatmap:
        out['heat_paths'] = heatmap_paths(uid, f)
    if see_replay:
        out['replays'] = replay_sessions(uid)
    return out


def basic_activity(marketer, user_ids, days=30):
    """لایهٔ پایه (nm_insight قدیمی‌تر از ۱٫۲): بازدیدِ هر مشتریِ پذیرفتهٔ این بازاریاب در days روزِ اخیر ⇒ [{'pk','label','sessions','pageviews','last'}]."""
    from .models import FieldCustomer
    from .permissions import mask_phone
    f = {'days': days, 'device': '', 'platform': '', 'path': '', 'campaign': None}
    out = []
    for c in FieldCustomer.objects.filter(marketer=marketer, claim_state=FieldCustomer.CLAIM_ACCEPTED, user_id__in=list(user_ids))[:300]:
        s = scoped_sessions(c.user_id, f).aggregate(n=Count('id'), last=Max('started_at'), pv=Sum('pageviews'))
        out.append({'pk': c.pk, 'label': '%s · %s' % (c.full_name or 'بی‌نام', c.phone if marketer.see_phone else mask_phone(c.phone)),
                    'sessions': s['n'] or 0, 'pageviews': s['pv'] or 0, 'last': fmt.jdate(s['last'], True) if s['last'] else '—'})
    out.sort(key=lambda r: -r['sessions'])
    return out


def _funnel_progress(user_id):
    """پیشرفتِ کاربر در قیف‌های فعال: [{'name', 'done', 'total', 'pct'}] (بهترین بازدیدکننده/نشستِ خودش)."""
    from nm_insight.analysis.funnels import progress_of
    from nm_insight.models import Funnel, Session
    from nm_insight.related import visitors_of_user
    vids = list(visitors_of_user(user_id).values_list('pk', flat=True)[:20])
    sids = list(Session.objects.filter(Q(user_id=user_id) | Q(visitor_id__in=vids)).order_by('-started_at').values_list('pk', flat=True)[:20])
    out = []
    for fn in Funnel.objects.filter(is_active=True).prefetch_related('steps'):
        best, total = 0, 0
        for sid in (vids if fn.scope != 'session' else sids):
            try:
                done, total = progress_of(fn, sid)
            except Exception:
                continue
            best = max(best, done)
        if total:
            out.append({'name': fn.name, 'done': fmt.fa(best), 'total': fmt.fa(total), 'pct': fmt.pct(best, total)})
    return out


def heatmap_paths(user_id, f):
    """صفحه‌هایی که این کاربر رویشان کلیک/اسکرول داشته (از nm_insight.reports با scope ِ user)."""
    from nm_insight import reports
    end = timezone.now() + timedelta(minutes=1)
    start = end - timedelta(days=f.get('days') or 3650)
    rows = reports.heatmap_paths(start, end, user=user_id)
    if f.get('path'):
        rows = [r for r in rows if (r['path'] or '').startswith(f['path'])]
    return rows


def heatmap(user_id, path, f):
    """دادهٔ نقشهٔ حرارتیِ یک صفحه فقط برای این کاربر (نقطه‌ها، عمقِ اسکرول، عنصرهای پرکلیک) + نشانیِ قاب."""
    from nm_insight import conf as nconf, reports
    end = timezone.now() + timedelta(minutes=1)
    start = end - timedelta(days=f.get('days') or 3650)
    device = f.get('device') or 'all'
    hm = reports.heatmap_data(path, device, start, end, user=user_id)
    frame = path + ('&' if '?' in path else '?') + nconf.get('HEATMAP_FRAME_PARAM') + '=1'
    return hm, dict(hm, frame=frame, device=device, labels={'clicks': 'کلیک', 'reached': 'از نشست‌ها تا این‌جا رسیدند'})


def replay_sessions(user_id):
    """نشست‌های ضبط‌شدهٔ این کاربر (فقط شناسه، زمان، مدت، دستگاه) بدونِ لینکِ ادمین."""
    from nm_insight import reports
    return [{'id': s['id'], 'when': s['when'], 'duration': s['duration'], 'pages': s['pages'], 'device': s['device'], 'city': s['city']}
            for s in reports.replay_sessions(limit=60, user=user_id)]


def replay_events(user_id, session_id):
    """رویدادهای ضبطِ یک نشست، فقط اگر آن نشست واقعاً مالِ همین کاربر باشد؛ وگرنه None."""
    from nm_insight import reports
    from nm_insight.models import Session
    from nm_insight.related import visitors_of_user
    ok = Session.objects.filter(pk=session_id).filter(Q(user_id=user_id) | Q(visitor__in=visitors_of_user(user_id))).exists()
    return reports.replay_events(session_id) if ok else None
