"""صفحه‌های «پیامکِ انبوه» در پنلِ بازاریاب (chgsms): فهرست، نوشتن، پیش‌نمایش و تأییدِ نهایی، لغو. پیامکِ بازاریابِ دیگر ⇒ ۴۰۴.

کلیدِ خاموش (پیش‌فرض) ⇒ فقط پیامِ «مالک روشن کند»؛ هیچ‌کدام خودشان پیامک نمی‌فرستند، کارگر می‌فرستد."""
from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from app import sms_bulk
from app.models_sms import SMSSettings

from . import auth, sms
from .forms_sms import MarketerSMSForm
from .models import MarketerSMS
from .permissions import mask_phone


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
    """فهرستِ پیامک‌های خودِ بازاریاب با سقفِ مانده."""
    rows = MarketerSMS.objects.filter(marketer=request.fm_marketer).select_related('campaign').order_by('-pk')[:100]
    return render(request, 'field_marketing/sms.html', _ctx(request, rows=rows))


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
    if not link.marketer.see_phone:
        s['samples'] = [(mask_phone(p), t) for p, t in s['samples']]
    rows = [(r.name or '—', r.phone if link.marketer.see_phone else mask_phone(r.phone), r.get_state_display())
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
