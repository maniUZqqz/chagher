"""پیامکِ انبوهِ بازاریاب (chgsms): فقط به مشتری‌های پذیرفتهٔ خودش، با سقفِ روز/ماه و (پیش‌فرض) تأییدِ مالک. ارسال را همان موتورِ app/sms_bulk.py انجام می‌دهد.

گردش: ساختِ پیش‌نویس ⇒ پیش‌نمایش ⇒ فرستادن (تأییدِ مالک یا مستقیم به صف) ⇒ کارگر. پیش از هر دسته MarketerSMS.guard دوباره کلید و مالکیت را می‌سنجد.
هر گام در دفترِ تغییرات (object_type = sms) ثبت می‌شود.
"""
from datetime import datetime, time

from django.db import transaction
from django.utils import timezone

from accounting import jalali
from app import sms_bulk
from app.models_sms import SMSCampaign, SMSRecipient, opted_out

from . import changelog, fmt
from .models import FieldCustomer, FieldMarketer, MarketerSMS
from .permissions import mask_phone

BulkError = sms_bulk.BulkError
OFF = 'ارسالِ پیامکِ انبوه برای شما روشن نیست؛ مالک آن را در ادمین روشن می‌کند.'


def customers(marketer):
    """مشتری‌های قابلِ پیامکِ این بازاریاب: پذیرفته و دارای شماره."""
    return FieldCustomer.objects.filter(marketer=marketer, claim_state=FieldCustomer.CLAIM_ACCEPTED).exclude(phone='')


def phone_view(marketer):
    """تابعِ نمایشِ شماره برای این بازاریاب: کامل فقط اگر see_phone دارد و شماره هنوز مشتریِ پذیرفتهٔ خودِ اوست؛ وگرنه ماسک (chgsmsdash)."""
    mine = set(customers(marketer).values_list('phone', flat=True)) if marketer.see_phone else set()
    return lambda phone: phone if phone in mine else mask_phone(phone)


def people(marketer, out=False):
    """مشتری‌های قابلِ پیامک: out=False آن‌ها که پیامک می‌گیرند، out=True آن‌ها که نمی‌خواهند (فهرستِ لغو یا تیکِ کاربر). خروجی: کوئری به ترتیبِ نام."""
    qs = customers(marketer).order_by('full_name', 'pk')
    no = opted_out(qs.values_list('phone', flat=True))
    return qs.filter(phone__in=no) if out else qs.exclude(phone__in=no)


def _start_of(kind):
    """شروعِ امروز یا اولِ ماهِ شمسی به وقتِ تهران."""
    day = timezone.localdate()
    if kind == 'month':
        day = jalali.month_bounds(day)[0]
    return timezone.make_aware(datetime.combine(day, time.min), timezone.get_current_timezone())


def usage(marketer):
    """مصرف و ماندهٔ سقف‌ها: {'day', 'month', 'day_left', 'month_left', 'left'}؛ گیرنده‌های در صف، رفته و نامعلوم حساب‌اند، لغوشده و ناموفق نه."""
    base = SMSRecipient.objects.filter(campaign__marketer_link__marketer=marketer, state__in=SMSRecipient.COUNTED)
    day = base.filter(campaign__submitted_at__gte=_start_of('day')).count()
    month = base.filter(campaign__submitted_at__gte=_start_of('month')).count()
    dl, ml = max(0, marketer.sms_daily_cap - day), max(0, marketer.sms_monthly_cap - month)
    return {'day': day, 'month': month, 'day_left': dl, 'month_left': ml, 'left': min(dl, ml)}


def log(marketer, link, action, new, *, actor_kind='marketer', actor_label='', old='', request=None):
    """یک ردیفِ دفترِ تغییرات برای پیامکِ انبوه (متنِ پیامک در خودِ رکورد می‌ماند)."""
    changelog.record(actor_kind=actor_kind, actor_label=actor_label or marketer.full_name, marketer=marketer, object_type='sms', object_id=link.pk,
                     action=action, field='sms', field_label='پیامکِ انبوه', old=old, new=new, request=request)


def create(marketer, *, title, text, chosen, scheduled_at=None, request=None):
    """پیش‌نویس از مشتری‌های انتخاب‌شده (chosen: کوئری یا فهرستِ شناسه؛ همیشه دوباره به مشتری‌های پذیرفتهٔ خودش محدود می‌شود). خروجی: MarketerSMS."""
    if not (marketer.is_active and marketer.can_send_bulk_sms):
        raise BulkError(OFF)
    rows = list(customers(marketer).filter(pk__in=chosen).values_list('phone', 'full_name'))
    if not rows:
        raise BulkError('هیچ مشتریِ پذیرفته‌ای انتخاب نشده است.')
    with transaction.atomic():
        c = sms_bulk.create_draft(title=title, text=text, entries=rows, audience='مشتری‌های بازاریاب', created_by=marketer.username,
                                  scheduled_at=scheduled_at)
        link = MarketerSMS.objects.create(marketer=marketer, campaign=c)
        log(marketer, link, 'create', 'پیش‌نویسِ «%s» برای %s مشتری' % (c.title, fmt.fa(c.recipients.count())), request=request)
    return link


def submit(link, request=None):
    """تأییدِ نهاییِ بازاریاب: سقف‌ها زیرِ قفلِ نوشتن دوباره شمرده می‌شوند، بعد «منتظرِ تأیید» یا صفِ ارسال."""
    with transaction.atomic():
        # نوشتنِ بی‌اثر روی ردیفِ بازاریاب: در SQLite قفلِ نوشتن را می‌گیرد تا دو ارسالِ هم‌زمان با هم از سقف رد نشوند
        FieldMarketer.objects.filter(pk=link.marketer_id).update(sms_daily_cap=link.marketer.sms_daily_cap)
        m = FieldMarketer.objects.get(pk=link.marketer_id)
        if not (m.is_active and m.can_send_bulk_sms):
            raise BulkError(OFF)
        c = link.campaign
        n, left = c.recipients.filter(state=SMSRecipient.PENDING).count(), usage(m)
        if n > left['left']:
            raise BulkError('تعدادِ گیرنده (%s) از ماندهٔ سقفِ شما بیشتر است: امروز %s، این ماه %s.' % (
                fmt.fa(n), fmt.fa(left['day_left']), fmt.fa(left['month_left'])))
        sms_bulk.submit(c, needs_approval=m.sms_needs_approval)
        log(m, link, 'request' if m.sms_needs_approval else 'status', '%s: %s گیرنده · %s' % (c.title, fmt.fa(n), c.get_status_display()),
            request=request)
    return link


def cancel(link, request=None):
    """لغوِ پیامکِ خودِ بازاریاب (پیش‌نویس، منتظرِ تأیید، در صف، در حالِ ارسال یا متوقف)."""
    old = link.campaign.get_status_display()
    sms_bulk.cancel(link.campaign)
    log(link.marketer, link, 'cancel', link.campaign.get_status_display(), old=old, request=request)
    return link


def pending_count():
    """شمارِ پیامک‌های بازاریابان که منتظرِ تأییدِ مالک‌اند (برای نشانِ منوی ادمین)."""
    return MarketerSMS.objects.filter(campaign__status=SMSCampaign.APPROVAL).count()
