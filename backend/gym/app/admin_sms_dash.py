# -*- coding: utf-8 -*-
"""صفحه‌های «داشبوردِ پیامک» در ادمین (chgsmsdash): /admin/sms/ (داشبورد)، /admin/sms/rows/ (ردیف‌های پشتِ هر عدد) و /admin/sms/export/ (اکسل).

فقط خواندن از دیتابیس؛ هیچ درخواستی به sms.ir نمی‌رود. دسترسی: دیدنِ تنظیمات، پیامک‌های انبوه و گزارشِ کدها. شماره‌ها همه‌جا ماسک‌اند
(شمارهٔ کاملِ گیرنده در صفحهٔ خودِ پیامکِ انبوه هست) و کدِ ورود هیچ‌جا نیست.
"""
from dataclasses import replace
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import admin
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from field_marketing import exports, fmt

from . import sms_stats
from .models_sms import SMSCampaign, SMSCreditSnapshot, SMSSettings

PANEL_URL = 'https://sms.ir/panel/'
#: سقفِ ردیفِ برگهٔ «پیامک‌ها» در اکسل (حافظهٔ سرور کم است)
EXPORT_MAX = 20000
PERMS = ('app.view_smssettings', 'app.view_smscampaign', 'app.view_smsproviderlog')


def allowed(user):
    """آیا این کارمند اجازهٔ دیدنِ داشبوردِ پیامک را دارد؟"""
    return user.has_perms(PERMS)


def _check(request):
    """بی‌اجازه ⇒ ۴۰۳."""
    if not allowed(request.user):
        raise PermissionDenied


def rows_url(sc, **over):
    """نشانیِ فهرستِ ردیف‌های یک برش."""
    return '%s?%s' % (reverse('admin:sms_rows'), sms_stats.query(sc, **over))


def _campaigns_url(**lookup):
    """نشانیِ فهرستِ پیامک‌های انبوهِ ادمین با یک فیلتر (مثلِ status__in یا id__in)."""
    return '%s?%s' % (reverse('admin:app_smscampaign_changelist'), urlencode(lookup))


def _health_links(h):
    """به خروجیِ sms_stats.health نشانیِ ردیف‌های هر عدد را اضافه می‌کند (صف، مانده، گزارشِ در راه، عقب‌افتاده‌ها، گوشی) و همان را برمی‌گرداند."""
    h['queued_href'] = _campaigns_url(status__in=','.join(SMSCampaign.ACTIVE))
    h['pending_href'] = rows_url(sms_stats.Scope(type='bulk', only='pending'))
    h['waiting_href'] = rows_url(sms_stats.Scope(only='waiting'))
    h['phone_href'] = rows_url(sms_stats.Scope(type='phone', only='stalled'))
    for x in h['late']:
        x['href'] = rows_url(sms_stats.Scope(only='late')) if x['ids'] is None else _campaigns_url(id__in=','.join(map(str, x['ids'])))
    return h


def _bucket_links(s, sc, **over):
    """سطل‌های یک جمع با نشانیِ ردیف‌ها: [{'key','label','n','href'}]؛ سطلی که فیلترِ وضعیت بیرون گذاشته پیوند ندارد (عددش ۰ ِ فیلتر است)."""
    return [{'key': k, 'label': label, 'n': s[k], 'href': rows_url(sc, status=k, **over) if sc.status in ('', k) else ''} for k, label, _ in sms_stats.BUCKETS]


def _filters(sc, key, params):
    """دادهٔ نوارِ فیلتر: دوره‌ها با نشانی، گزینه‌های نوع/وضعیت/بازاریاب و تاریخ‌های فعلی."""
    from field_marketing.models import FieldMarketer
    keep = {k: v for k, v in params.items() if k in ('type', 'status', 'marketer') and v}
    who = sc.marketer if sc.marketer in (None, sms_stats.OWNER) else str(sc.marketer.pk)
    return {'periods': [(k, label, '?' + urlencode(dict(keep, period=k)), k == key) for k, label in sms_stats.PERIODS], 'key': key,
            'from': fmt.jdate(sc.start) if sc.start else '', 'to': fmt.jdate(sc.end) if sc.end else '',
            'types': sms_stats.TYPES, 'statuses': [('', 'همه')] + [(k, label) for k, label, _ in sms_stats.BUCKETS],
            'marketers': [('', 'همه'), (sms_stats.OWNER, 'خودِ مالک')] + [(str(pk), name) for pk, name in
                                                                           FieldMarketer.objects.order_by('full_name').values_list('pk', 'full_name')],
            'type': sc.type, 'status': sc.status, 'marketer': who or ''}


@require_GET
@never_cache
def dashboard(request):
    """صفحهٔ اصلی: حساب و سلامت، سه کارتِ ثابت، و بخشِ فیلتردار (جمع، نمودارِ روزانه، اعتبار، کدِ ورود، ارسال‌ها، بازاریابان)."""
    _check(request)
    st = SMSSettings.get_solo()
    sc, key = sms_stats.scope_from(request.GET)
    if sc.start is None or sc.type == 'phone':
        sc, key = sms_stats.scope_from({'period': '90'})
    acc = sms_stats.account(st)
    t = sms_stats.totals(sc)
    codes = sms_stats.otp_health(sc)
    ocs = sms_stats.Scope(sc.start, sc.end, 'otp')
    for r in codes['reasons']:
        r['href'] = rows_url(ocs, reason=r['reason'])
    for r in codes['kinds']:
        r['href'] = rows_url(ocs, kind=r['kind'])
    camps, n_camps = sms_stats.campaigns(sc)
    every = sms_stats.Scope(type='bulk')
    for c in camps:
        c.links = _bucket_links(c.stat, every, campaign=c.pk)
        c.sent_url = rows_url(every, campaign=c.pk)
        c.aim_url = rows_url(every, campaign=c.pk, only='aim')
    usage = sms_stats.marketer_usage(sc)
    for u in usage:
        u['links'] = _bucket_links(u['s'], sc, type='bulk', marketer=u['m'])
        u['href'] = rows_url(sc, type='bulk', marketer=u['m'])
        u['day_href'], u['month_href'] = (rows_url(every, marketer=u['m'], only=k) for k in ('day', 'month'))
    views = sms_stats.overview()
    for card in views:
        a, b, _ = sms_stats.read_period({'period': card['key']})
        base = sms_stats.Scope(a, b)
        card['all'] = [dict(card['cols'][k], href=rows_url(base, type=k)) for k in ('otp', 'bulk', 'test')]
        card['lines'] = [{'key': b_key, 'label': label, 'cells': [{'n': card['cols'][k][b_key], 'href': rows_url(base, type=k, status=b_key)}
                                                                  for k in ('otp', 'bulk', 'test')]} for b_key, label, _ in sms_stats.BUCKETS]
    out_list, out_users = sms_stats.optouts()
    ctx = dict(
        admin.site.each_context(request), title='داشبوردِ پیامک', now=timezone.now(), panel_url=PANEL_URL, acc=acc, health=_health_links(sms_stats.health(st)),
        views=views, f=_filters(sc, key, request.GET), t=t, t_links=_bucket_links(t, sc), t_href=rows_url(sc),
        chart=sms_stats.stacked_chart(sms_stats.daily(sc), lambda p, b: rows_url(sc, start=p['start'], end=p['end'], status=b or sc.status)),
        credit=sms_stats.credit_chart(sc.start, sc.end, st.low_credit), codes=codes, codes_href=rows_url(ocs), codes_links=_bucket_links(codes['t'], ocs),
        accepted_href=rows_url(ocs, only='accepted'), fallback_href=rows_url(ocs, only='fallback'),
        phone_links={k: rows_url(ocs, type='phone', status='' if k == 'all' else k) for k in codes['phone']},
        camps=camps, n_camps=n_camps, usage=usage, out_list=out_list, out_users=out_users,
        export='%s?%s' % (reverse('admin:sms_export'), sms_stats.query(sc)),
        can_test=request.user.has_perm('app.change_smssettings'), can_add=request.user.has_perm('app.add_smscampaign'))
    return TemplateResponse(request, 'admin/app/sms/dashboard.html', ctx)


@require_GET
@never_cache
def rows(request):
    """ردیف‌های پشتِ یک عدد (همان برش، ۵۰ تا در صفحه) با جمعِ هزینه."""
    _check(request)
    sc, key = sms_stats.scope_from(request.GET)
    page = Paginator(sms_stats.rows(sc), 50).get_page(request.GET.get('p'))
    camp = SMSCampaign.objects.filter(pk=sc.campaign).first() if sc.campaign else None
    plain = sc.type == 'phone' or sc.only in sms_stats.QUEUE          # هزینه و اکسل ندارند
    ctx = dict(admin.site.each_context(request), title='ردیف‌های پیامک', pager=page, items=sms_stats.load(page.object_list), sc=sc, camp=camp,
               t=None if plain else sms_stats.totals(sc), qs=sms_stats.query(sc), what=describe(sc, camp),
               export=None if plain else '%s?%s' % (reverse('admin:sms_export'), sms_stats.query(sc)))
    return TemplateResponse(request, 'admin/app/sms/rows.html', ctx)


def describe(sc, camp=None):
    """شرحِ فارسیِ برش برای بالای صفحهٔ ردیف‌ها و برگهٔ خلاصهٔ اکسل."""
    out = [{'phone': 'کدها با برنامهٔ گوشی', '': 'همهٔ پیامک‌ها'}.get(sc.type) or dict(sms_stats.TYPES)[sc.type]]
    if sc.kind:
        out.append(sms_stats.WAY_LABEL[sc.kind])
    if sc.status:
        out.append({'sent': 'گوشی فرستاد', 'failed': 'گوشی نفرستاد', 'wait': 'در صفِ گوشی'}[sc.status] if sc.type == 'phone' else sms_stats.BUCKET_LABEL[sc.status])
    if sc.only:
        out.append(sms_stats.ONLY[sc.only])
    if sc.marketer is not None:
        out.append('خودِ مالک' if sc.marketer == sms_stats.OWNER else 'بازاریاب: %s' % sc.marketer.full_name)
    if camp:
        out.append('پیامکِ «%s»' % camp.title)
    if sc.reason is not None:
        out.append('دلیل: %s' % (sc.reason or 'نامشخص'))
    if sc.start and sc.only not in sms_stats.QUEUE + ('stalled',):          # این برش‌ها بازه نمی‌گیرند
        out.append(fmt.jdate(sc.start) if sc.start == sc.end else '%s تا %s' % (fmt.jdate(sc.start), fmt.jdate(sc.end)))
    return ' · '.join(out)


@require_GET
@never_cache
def export(request):
    """اکسلِ همان برش: خلاصه، روزانه، پیامک‌ها (ماسک، حداکثر EXPORT_MAX)، ارسال‌های انبوه، بازاریابان و تاریخچهٔ اعتبار."""
    _check(request)
    sc, _ = sms_stats.scope_from(request.GET)
    if sc.type == 'phone':
        sc = replace(sc, type='otp', status='', only='')
    if sc.only in sms_stats.QUEUE + ('stalled',):
        sc = replace(sc, only='')
    names = [label for _, label, _ in sms_stats.BUCKETS]
    acc, t, q = sms_stats.account(), sms_stats.totals(sc), sms_stats.rows(sc)

    def cells(s):
        """ستون‌های مشترکِ یک جمع."""
        return [s['total']] + [s[k] for k in sms_stats.BUCKET_LABEL] + [s['rate'], s['cost']]
    head = ['کل'] + names + ['نرخِ تحویل ٪', 'هزینه']
    keys, items = list(q[:EXPORT_MAX]), []
    for i in range(0, len(keys), 500):
        items += [[r['at'], r['kind'], r['phone'], r['state'], r['note'], r['cost'], None if r['took'] is None else int(r['took']),
                   r['campaign'].title if r['campaign'] else '', r['marketer'].full_name if r['marketer'] else ''] for r in sms_stats.load(keys[i:i + 500])]
    summary = [['برش', describe(sc)], ['ساخته‌شده', timezone.now()], ['اعتبارِ حساب', acc['credit']], ['زمانِ خواندنِ اعتبار', acc['credit_at']]]
    summary += [[a, b] for a, b in zip(head, cells(t))]
    if t['total'] > EXPORT_MAX:
        summary.append(['توجه', 'برگهٔ «پیامک‌ها» فقط %d ردیفِ تازه‌تر را دارد.' % EXPORT_MAX])
    sheets = [('خلاصه', ['عنوان', 'مقدار'], summary)]
    if sc.start:
        sheets.append(('روزانه', ['روز'] + head, [[p['label']] + cells(p) for p in sms_stats.daily(sc)]))
    sheets.append(('پیامک‌ها', ['زمان', 'نوع', 'شماره (ماسک)', 'وضعیت', 'توضیح', 'هزینه', 'زمانِ رسیدن (ثانیه)', 'پیامکِ انبوه', 'بازاریاب'], items))
    camps, _ = sms_stats.campaigns(sc, limit=1000)
    sheets.append(('پیامک‌های انبوه', ['عنوان', 'سازنده', 'ساخته‌شده', 'وضعیت', 'گیرنده'] + head, [
        [c.title, c.owner_link.marketer.full_name if c.owner_link else c.maker, c.created_at, c.get_status_display(), c.aim] + cells(c.stat) for c in camps]))
    sheets.append(('بازاریابان', ['بازاریاب'] + head + ['مصرفِ امروز', 'سقفِ روز', 'مصرفِ این ماه', 'سقفِ ماه'], [
        [u['m'].full_name] + cells(u['s']) + [u['day'], u['m'].sms_daily_cap, u['month'], u['m'].sms_monthly_cap] for u in sms_stats.marketer_usage(sc)]))
    snaps = SMSCreditSnapshot.objects.order_by('-at')
    if sc.start:
        snaps = snaps.filter(at__gte=sms_stats.midnight(sc.start), at__lt=sms_stats.midnight(sc.end + timedelta(days=1)))
    sheets.append(('اعتبار', ['زمان', 'اعتبار'], [list(r) for r in snaps.values_list('at', 'credit')[:EXPORT_MAX]]))
    return exports.download(exports.xlsx(sheets), 'chagher-sms-%s.xlsx' % timezone.localdate().isoformat(), exports.XLSX_TYPE)


def menu_item():
    """ردیفِ «داشبوردِ پیامک» برای منوی ادمین (admin_layout آن را اولِ گروهِ «✉️ پیامک» می‌گذارد)."""
    return {'name': '📊 داشبوردِ پیامک', 'object_name': 'SMSDashboard', 'admin_url': reverse('admin:sms_dashboard'), 'add_url': None,
            'view_only': True, 'perms': {'add': False, 'change': False, 'delete': False, 'view': True}}


def install():
    """سه نشانیِ بالا را به admin.site اضافه می‌کند (یک بار، هنگامِ بار شدنِ ادمین)."""
    previous, wrap = admin.site.get_urls, admin.site.admin_view

    def get_urls():
        """نشانی‌های داشبورد و بعد همهٔ نشانی‌های قبلی."""
        return [path('sms/', wrap(dashboard), name='sms_dashboard'), path('sms/rows/', wrap(rows), name='sms_rows'),
                path('sms/export/', wrap(export), name='sms_export')] + previous()
    admin.site.get_urls = get_urls
