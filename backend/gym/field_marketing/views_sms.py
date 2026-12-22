"""صفحه‌های «پیامکِ انبوه» در پنلِ بازاریاب (chgsms): فهرست، نوشتن، پیش‌نمایش و تأییدِ نهایی، لغو. پیامکِ بازاریابِ دیگر ⇒ ۴۰۴.

کلیدِ خاموش (پیش‌فرض) ⇒ فقط پیامِ «مالک روشن کند»؛ هیچ‌کدام خودشان پیامک نمی‌فرستند، کارگر می‌فرستد."""
from urllib.parse import parse_qsl, urlencode

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from app import sms_bulk, sms_stats
from app.models_sms import SMSSettings

from . import auth, fmt, sms
from .forms_sms import MarketerSMSForm
from .models import MarketerSMS


def _own(request, pk):
    """پیامکِ خودِ بازاریاب یا ۴۰۴."""
    return get_object_or_404(MarketerSMS.objects.select_related('campaign', 'marketer'), pk=pk, marketer=request.fm_marketer)


def _ctx(request, **extra):
    """زمینهٔ مشترک: بازاریاب، زبانهٔ فعال و مصرفِ سقف."""
    m = request.fm_marketer
    return dict(m=m, page='sms', usage=sms.usage(m), why='' if m.can_send_bulk_sms else sms.OFF, **extra)


@never_cache
@auth.marketer_required
def sms_list(request):
    """داشبوردِ پیامکِ بازاریاب (chgsmsdash): سقف، اعتبار (با اجازهٔ مالک)، نتیجه و نمودار در بازه، پیامک‌ها و مشتری‌ها؛ همه فقط مالِ خودش و از دیتابیس."""
    m = request.fm_marketer
    sc, key = sms_stats.scope_from({'period': request.GET.get('period', '')}, marketer=m)
    if sc.start is None:
        sc, key = sms_stats.scope_from({}, marketer=m)
    t, everything = sms_stats.totals(sc), sms_stats.Scope(type='bulk', marketer=m)
    camps, n_camps = sms_stats.campaigns(everything, limit=30)
    for c in camps:
        c.links, c.sent_url = _links(c.stat, everything, campaign=c.pk), _rows_url(everything, campaign=c.pk)
    ctx = _ctx(request, t=t, t_links=_links(t, sc), t_href=_rows_url(sc), camps=camps, n_camps=n_camps, n_in=sms.people(m).count(),
               n_out=sms.people(m, out=True).count(), periods=[(k, label, k == key) for k, label in sms_stats.PERIODS],
               chart=sms_stats.stacked_chart(sms_stats.daily(sc), lambda p, b: _rows_url(sc, start=p['start'], end=p['end'], status=b)))
    if m.see_sms_credit:
        acc = sms_stats.account()
        ctx['acc'] = {k: acc[k] for k in ('credit', 'credit_at', 'low', 'parts_left')}          # بقیهٔ حساب (خط، قالب، خطا، کلید) به قالب نمی‌رسد
    for kind, cap in (('day', m.sms_daily_cap), ('month', m.sms_monthly_cap)):
        ctx[kind + '_pct'] = min(100, 100 * ctx['usage'][kind] // cap) if cap else 100
    return render(request, 'field_marketing/sms.html', ctx)


def _rows_url(sc, **over):
    """نشانیِ ردیف‌های یک برش در پنلِ بازاریاب؛ شناسهٔ بازاریاب در نشانی نمی‌آید (سمتِ سرور از نشست قفل می‌شود)."""
    pairs = [(k, v) for k, v in parse_qsl(sms_stats.query(sc, **over)) if k != 'marketer']
    return '%s?%s' % (reverse('field_marketing:sms_rows'), urlencode(pairs))


def _links(s, sc, **over):
    """سطل‌های یک جمع با نشانیِ ردیف‌ها."""
    return [{'key': k, 'label': label, 'n': s[k], 'href': _rows_url(sc, status=k, **over)} for k, label, _ in sms_stats.BUCKETS]


@never_cache
@auth.marketer_required
def sms_rows(request):
    """ردیف‌های پشتِ یک عدد (فقط پیامک‌های خودش)؛ campaign ِ بازاریابِ دیگر یا ناموجود ⇒ ۴۰۴."""
    m = request.fm_marketer
    sc, _ = sms_stats.scope_from(request.GET, marketer=m)
    link = MarketerSMS.objects.filter(campaign_id=sc.campaign, marketer=m).select_related('campaign').first() if sc.campaign else None
    if request.GET.get('campaign') and link is None:
        raise Http404
    page = Paginator(sms_stats.rows(sc), 50).get_page(request.GET.get('p'))
    what = [link.campaign.title] if link else ['پیامک‌های من']
    what += [sms_stats.BUCKET_LABEL[sc.status]] if sc.status else []
    if sc.start:
        what.append(fmt.jdate(sc.start) if sc.start == sc.end else '%s تا %s' % (fmt.jdate(sc.start), fmt.jdate(sc.end)))
    return render(request, 'field_marketing/sms_rows.html', _ctx(
        request, pager=page, items=sms_stats.load(page.object_list, sms.phone_view(m)), t=sms_stats.totals(sc), what=' · '.join(what),
        qs=_rows_url(sc).split('?', 1)[1]))


@never_cache
@auth.marketer_required
def sms_people(request):
    """مشتری‌های خودش که پیامک می‌گیرند (show=in) یا نمی‌خواهند (show=out)."""
    m, show = request.fm_marketer, 'out' if request.GET.get('show') == 'out' else 'in'
    page, phone = Paginator(sms.people(m, show == 'out'), 50).get_page(request.GET.get('p')), sms.phone_view(m)
    return render(request, 'field_marketing/sms_people.html', _ctx(request, pager=page, show=show, people=[(c, phone(c.phone)) for c in page]))


@never_cache
@auth.marketer_required
def sms_new(request):
    """نوشتنِ پیامک و انتخابِ مشتری ⇒ پیش‌نویس ⇒ صفحهٔ پیش‌نمایش."""
    m = request.fm_marketer
    if not m.can_send_bulk_sms:
        messages.error(request, sms.OFF)
        return redirect('field_marketing:sms')
    form = MarketerSMSForm(m, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        try:
            link = sms.create(m, title=d['title'], text=d['text'], chosen=d['ids'], scheduled_at=d['scheduled_at'], request=request)
        except sms_bulk.BulkError as e:
            form.add_error(None, str(e))
        else:
            return redirect('field_marketing:sms_detail', pk=link.pk)
    return render(request, 'field_marketing/sms_form.html', _ctx(request, form=form))


@never_cache
@auth.marketer_required
def sms_detail(request, pk):
    """پیش‌نمایش (پیش‌نویس) یا پیشرفتِ یک پیامکِ خودش."""
    link = _own(request, pk)
    s = sms_bulk.summary(link.campaign)
    phone = sms.phone_view(link.marketer)          # شماره‌ای که دیگر مشتریِ او نیست هم ماسک می‌شود
    s['samples'] = [(phone(p), t) for p, t in s['samples']]
    rows = [(r.name or '—', phone(r.phone), r.get_state_display())
            for r in link.campaign.recipients.all()[:500]]
    problem = SMSSettings.get_solo().bulk_problem() if link.campaign.status == 'draft' else ''
    return render(request, 'field_marketing/sms_detail.html', _ctx(
        request, link=link, c=link.campaign, s=s, rows=rows, not_ready=bool(problem) and not link.marketer.sms_needs_approval))


@require_POST
@auth.marketer_required
def sms_submit(request, pk):
    """تأییدِ نهایی (با تیک): منتظرِ تأییدِ مالک یا صفِ ارسال."""
    link = _own(request, pk)
    try:
        if not request.POST.get('sure'):
            raise sms_bulk.BulkError('تیکِ «متن و گیرنده‌ها را دیدم» را بزنید.')
        sms.submit(link, request=request)
    except sms_bulk.BulkError as e:
        messages.error(request, str(e))
    else:
        messages.success(request, 'برای تأییدِ مالک فرستاده شد.' if link.campaign.status == 'approval' else 'به صفِ ارسال رفت.')
    return redirect('field_marketing:sms_detail', pk=link.pk)


@require_POST
@auth.marketer_required
def sms_cancel(request, pk):
    """لغوِ پیامکِ خودش (فقط آن‌چه هنوز نرفته)."""
    link = _own(request, pk)
    try:
        sms.cancel(link, request=request)
        messages.success(request, 'لغو شد؛ پیامک‌های رفته برنمی‌گردند.')
    except sms_bulk.BulkError as e:
        messages.error(request, str(e))
    return redirect('field_marketing:sms_detail', pk=link.pk)
