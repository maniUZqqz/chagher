# -*- coding: utf-8 -*-
"""موتورِ پیامکِ انبوه: ساختِ پیش‌نویس، تأیید/توقف/لغو، و کارگری که دسته‌های ۱۰۰تایی را بیرون از درخواستِ وب می‌فرستد (دستورِ sms_worker).

ضمانت‌ها:
  * هرگز دوبار: گیرنده پیش از درخواستِ شبکه در یک تراکنش به SMSBatch(sending) گره می‌خورد. دستهٔ sending ِ مانده از اجرای قبلی (قطعِ برق، kill)
    «نامعلوم» می‌شود و تکرار نمی‌شود. قفلِ فایل نمی‌گذارد دو کارگر هم‌زمان کار کنند.
  * تکرارِ خودکار فقط وقتی حتماً نرفته (وصل‌نشدن، ۴۲۹، کدِ ۲۰) با فاصلهٔ بیشترشونده؛ خطای حساب (اعتبار، کلید، خط) ⇒ توقف تا مالک درستش کند.
  * فهرستِ لغو و (برای بازاریاب) مالکیتِ مشتری درست پیش از هر دسته دوباره بررسی می‌شود.
زمان‌بندی: تا ۲ ساعت مانده، همین‌جا نگه داشته می‌شود (قابلِ توقف و لغو)؛ بعد با sendDateTime به sms.ir سپرده می‌شود (API دستِ‌کم ۱ ساعت می‌خواهد)؛
اگر کمتر از ۱ ساعت مانده باشد خودِ کارگر سرِ وقت می‌فرستد.
"""
import logging
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from datetime import timezone as _tz
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.db.models import Count, Sum
from django.utils import timezone

from .models_sms import (METHOD_PHONE, METHOD_SMSIR, SMSBatch, SMSCampaign, SMSCreditSnapshot, SMSProviderLog, SMSRecipient, SMSSettings,
                         opted_out)
from .sms_text import is_personal, normalize, parts, render
from .smsir import DELIVERY_FA, MAX_BATCH, SmsIrError, to_int

logger = logging.getLogger(__name__)

#: بیشترین بخشِ مجاز برای یک پیامک (جلوگیری از هزینهٔ ناخواسته)
MAX_PARTS = 8
MIN_AHEAD = timedelta(hours=1)
#: ارسالِ زمان‌بندی‌شده‌ای که بیش از این دیر شده و هنوز شروع نشده (خوابیدنِ کارگر یا سرور) خودکار نمی‌رود؛ متوقف می‌شود تا مالک تصمیم بگیرد
LATE = timedelta(hours=1)
#: فاصلهٔ سپردن به sms.ir: بینِ ۲ ساعت و ۶۵ دقیقه مانده به موعد
HANDOFF_FROM, HANDOFF_UNTIL = timedelta(hours=2), timedelta(minutes=65)
MAX_ATTEMPTS = 6
#: دقیقه‌های پرسیدنِ وضعیتِ تحویل پس از ارسال (انبوه و کدِ ورود)؛ آخرین بار ۴۸ ساعت بعد، دیگر نمی‌پرسد
POLL_MINUTES = (2, 15, 60, 360, 1440, 2880)
CREDIT_EVERY = timedelta(hours=6)
#: اگر از آخرین خواندنِ اعتبار کدی فرستاده شده باشد، پس از این مدت دوباره خوانده می‌شود
CREDIT_AFTER_CODE = timedelta(minutes=30)
C, B, R = SMSCampaign, SMSBatch, SMSRecipient


class BulkError(ValueError):
    """کارِ درخواستی روی این پیامکِ انبوه ممکن نیست؛ متنش فارسی و قابلِ نمایش است."""


# ====================================================================== ساخت و پیش‌نمایش
def check_text(text):
    """متن را می‌سنجد: خالی یا بیش از MAX_PARTS بخش ⇒ BulkError."""
    n = parts(render(text))[0]
    if not str(text or '').strip():
        raise BulkError('متنِ پیامک خالی است.')
    if n > MAX_PARTS:
        raise BulkError('متن خیلی بلند است (%d بخش)؛ حداکثر %d بخش.' % (n, MAX_PARTS))


def check_schedule(when):
    """زمانِ ارسال: خالی، یا بینِ ۱ ساعت تا ۳۶۵ روزِ بعد (شرطِ sms.ir)؛ وگرنه BulkError."""
    if when is not None and not (MIN_AHEAD <= when - timezone.now() <= timedelta(days=365)):
        raise BulkError('زمانِ ارسال باید دستِ‌کم یک ساعت و حداکثر یک سال بعد باشد.')


def create_draft(*, title, text, entries, audience='', created_by='', scheduled_at=None, excluded=None):
    """پیش‌نویس با گیرنده‌های یکدست، بی‌تکرار و بی‌لغوکرده‌ها می‌سازد (چیزی فرستاده نمی‌شود).

    entries: فهرستِ (شماره، نام)؛ excluded: شمارِ کنارگذاشته‌های مرحلهٔ قبل. نبودِ گیرنده ⇒ BulkError. خروجی: SMSCampaign."""
    check_text(text)
    check_schedule(scheduled_at)
    excluded = dict(excluded or {})
    rows = {}
    for raw, name in entries:
        phone = normalize(raw)
        if not phone:
            excluded['invalid'] = excluded.get('invalid', 0) + 1
        elif phone in rows:
            excluded['duplicate'] = excluded.get('duplicate', 0) + 1
        else:
            rows[phone] = (name or '').strip()[:120]
    blocked = opted_out(rows)
    if blocked:
        excluded['optout'] = len(blocked)
    rows = {p: n for p, n in rows.items() if p not in blocked}
    if not rows:
        raise BulkError('هیچ گیرندهٔ مجازی نمانده است (شمارهٔ نادرست، تکراری یا لغوکرده کنار رفت).')
    with transaction.atomic():
        c = C.objects.create(title=title.strip()[:120] or 'پیامکِ انبوه', text=text.strip(), audience=audience[:300],
                             created_by=created_by[:120], scheduled_at=scheduled_at, excluded=excluded)
        R.objects.bulk_create([R(campaign=c, phone=p, name=n, parts=parts(render(c.text, n))[0]) for p, n in rows.items()], batch_size=500)
    return c


def summary(c):
    """خلاصهٔ نمایشی: شمارِ هر وضعیت، کلِ گیرنده و بخش، برآوردِ هزینه، هزینهٔ واقعی، کفایتِ اعتبار و چند نمونهٔ متن."""
    st = SMSSettings.get_solo()
    counts = dict(c.recipients.values_list('state').annotate(n=Count('id')))
    agg = c.recipients.exclude(state__in=(R.OPTOUT, R.CANCELLED)).aggregate(n=Count('id'), p=Sum('parts'))
    unit = st.cost_per_part()
    total_parts = agg['p'] or 0
    estimate = (unit * total_parts).quantize(Decimal('0.1')) if unit is not None else None
    n_parts, chars, uni = parts(render(c.text))
    return {
        'states': [(label, counts[k]) for k, label in R.STATE_CHOICES if counts.get(k)], 'counts': counts,
        'total': agg['n'] or 0, 'parts': total_parts, 'text_parts': n_parts, 'chars': chars, 'unicode': uni, 'estimate': estimate,
        'cost': c.batches.aggregate(s=Sum('cost'))['s'], 'credit': st.credit, 'credit_at': st.credit_at,
        'short': bool(estimate is not None and st.credit is not None and st.bulk_method == METHOD_SMSIR and estimate > st.credit),
        'samples': [(r.phone, render(c.text, r.name)) for r in c.recipients.all()[:3]], 'personal': is_personal(c.text),
        'handed': c.batches.filter(status=B.ACCEPTED, send_at__gt=timezone.now()).aggregate(s=Sum('size'))['s'] or 0,
    }


# ====================================================================== تصمیم‌ها (همه با شرطِ وضعیت، پس دوبار زدنِ دکمه بی‌اثر است)
def _move(c, allowed, **values):
    """وضعیت را فقط اگر هنوز در allowed است عوض می‌کند (اتمیک)؛ وگرنه BulkError. نمونه تازه می‌شود."""
    if not C.objects.filter(pk=c.pk, status__in=allowed).update(**values):
        c.refresh_from_db()
        raise BulkError('این کار در وضعیتِ «%s» ممکن نیست.' % c.get_status_display())
    c.refresh_from_db()
    return c


def _queue_values():
    """روش و خطِ فعلی برای رفتن به صف؛ آماده‌نبودنِ روش ⇒ BulkError با دلیل."""
    st = SMSSettings.get_solo()
    problem = st.bulk_problem()
    if problem:
        raise BulkError(problem)
    return {'status': C.QUEUED, 'method': st.bulk_method, 'line_number': st.line_number if st.bulk_method == METHOD_SMSIR else None,
            'attempts': 0, 'next_try_at': None, 'last_error': ''}


def submit(c, needs_approval=False):
    """تأییدِ نهاییِ پیش‌نویس: به صف می‌رود یا منتظرِ تأییدِ مالک می‌ماند."""
    check_schedule(c.scheduled_at)
    values = {'status': C.APPROVAL} if needs_approval else _queue_values()
    return _move(c, (C.DRAFT,), submitted_at=timezone.now(), **values)


def is_late(c):
    """آیا زمانِ برنامه‌ریزی‌شدهٔ این پیامک گذشته است؟"""
    return bool(c.scheduled_at and c.scheduled_at <= timezone.now())


def _when_values(c, send_now, new_time):
    """زمانِ ارسال هنگامِ تأیید/ادامه: زمانِ گذشته بی‌تصمیمِ روشن ⇒ BulkError (تا پیامکِ عصر ساعتِ ۳ صبح نرود).

    send_now: همین حالا برود؛ new_time: زمانِ تازه (بازهٔ مجازِ check_schedule). خروجی: مقدارِ تازهٔ scheduled_at یا {} اگر زمان سرِ جایش است."""
    if new_time is not None:
        check_schedule(new_time)
        return {'scheduled_at': new_time}
    if not is_late(c):
        return {}
    if not send_now:
        raise BulkError('زمانِ برنامه‌ریزی‌شدهٔ این پیامک گذشته است؛ «همین حالا بفرست» را تیک بزنید یا زمانِ تازه بنویسید.')
    return {'scheduled_at': None}


def approve(c, send_now=False, new_time=None):
    """تأییدِ مالک برای پیامکِ منتظر ⇒ صفِ ارسال؛ اگر زمانش گذشته، send_now یا new_time لازم است."""
    return _move(c, (C.APPROVAL,), **_when_values(c, send_now, new_time), **_queue_values())


def _drop_pending(c):
    """گیرنده‌های هنوز نرفته را «لغو شد» می‌کند."""
    c.recipients.filter(state=R.PENDING).update(state=R.CANCELLED)


def reject(c):
    """ردِ پیامکِ منتظرِ تأیید."""
    with transaction.atomic():
        _move(c, (C.APPROVAL,), status=C.REJECTED, finished_at=timezone.now())
        _drop_pending(c)
    return c


def pause(c, message=''):
    """توقف: دستهٔ بعدی فرستاده نمی‌شود (دسته‌ای که همین لحظه در راه است تمام می‌شود)."""
    return _move(c, C.ACTIVE, status=C.PAUSED, last_error=message[:300])


def resume(c, send_now=False, new_time=None):
    """ادامه از همان‌جا با روش و خطِ فعلی؛ فقط گیرنده‌های «در صف». اگر زمانش گذشته، send_now یا new_time لازم است."""
    return _move(c, (C.PAUSED,), **_when_values(c, send_now, new_time), **_queue_values())


def cancel(c):
    """لغو: گیرنده‌های نرفته کنار می‌روند؛ بسته‌های زمان‌بندی‌شدهٔ سپرده‌شده به sms.ir را کارگر در همان دقیقه لغو می‌کند (تا ۳ دقیقه پیش از موعد)."""
    with transaction.atomic():
        _move(c, (C.DRAFT, C.APPROVAL, C.QUEUED, C.SENDING, C.PAUSED), status=C.CANCELLED, finished_at=timezone.now())
        _drop_pending(c)
    return c


def cancel_handed(c):
    """لغوِ ارسالی که «پایان‌یافته» است ولی بسته‌هایش هنوز نزدِ sms.ir منتظرِ موعدند."""
    if not c.batches.filter(status=B.ACCEPTED, send_at__gt=timezone.now()).exists():
        raise BulkError('بستهٔ منتظری نزدِ sms.ir نیست.')
    return _move(c, (C.DONE,), status=C.CANCELLED)


def retry_failed(c, send_now=False, new_time=None):
    """گیرنده‌های «ناموفقِ قطعی» را دوباره به صف می‌برد (نامعلوم‌ها و فهرستِ سیاه هرگز). خروجی: شمارشان.

    ارسالِ «متوقف» ِ دیرشده مثلِ «ادامه» تصمیمِ زمان می‌خواهد (بقیهٔ صف هم با آن می‌رود)؛ «پایان‌یافته» همان لحظه تکرار می‌شود."""
    values = dict(_queue_values(), **(_when_values(c, send_now, new_time) if c.status == C.PAUSED else {}))
    with transaction.atomic():
        n = c.recipients.filter(state=R.FAILED).update(state=R.PENDING, error='', **_UNSENT)
        if not n:
            raise BulkError('گیرندهٔ ناموفقی برای تکرار نیست.')
        _move(c, (C.DONE, C.PAUSED), finished_at=None, **values)
    return n


# ====================================================================== کارگر
@contextmanager
def worker_lock():
    """قفلِ تک‌کارگر روی فایل؛ yield True اگر گرفته شد. با مردنِ پروسه خودبه‌خود آزاد می‌شود (روی ویندوز ِ توسعه قفلی نیست)."""
    try:
        import fcntl
    except ImportError:
        yield True
        return
    with open(getattr(settings, 'SMS_WORKER_LOCK', None) or str(settings.BASE_DIR / 'db.sqlite3.sms-worker.lock'), 'a') as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True


def run(budget=50):
    """یک دورِ کارگر (حدودِ budget ثانیه): بازیابی، لغوِ زمان‌بندی‌ها، ارسال، پرسیدنِ تحویل، اعتبار. فقط زیرِ worker_lock صدا زده شود. خروجی: شمارها."""
    deadline = time.monotonic() + budget
    out = {'recovered': _recover(), 'cancelled': _cancel_handed_packs(), 'batches': 0}
    live = list(C.objects.filter(status__in=C.ACTIVE).order_by('submitted_at', 'id'))
    while live and time.monotonic() < deadline:          # نوبتی: از هر ارسال یک دسته، تا ارسالِ بزرگ بقیه را معطل نکند
        for c in list(live):
            if time.monotonic() >= deadline:
                break
            if not _step(c):
                live.remove(c)
                continue
            out['batches'] += 1
            _throttle(c)
    out['polled'] = _poll_deliveries(deadline)
    out['codes'] = _poll_codes(deadline)
    out['credit'] = _refresh_credit(bool(out['batches']))
    SMSProviderLog.objects.filter(created_at__lt=timezone.now() - timedelta(days=180)).delete()
    SMSCreditSnapshot.objects.filter(at__lt=timezone.now() - timedelta(days=730)).delete()
    SMSSettings.objects.filter(pk=1).update(worker_at=timezone.now())
    return out


def _throttle(c):
    """مکثِ بینِ دسته‌ها: عددِ مالک برای sms.ir؛ ۰٫۳ ثانیه برای سرویس‌های قبلی که تکی می‌فرستند."""
    time.sleep(SMSSettings.get_solo().batch_pause if c.method == METHOD_SMSIR else 0.3)


def _recover():
    """دسته‌های «در حالِ فرستادن» ِ اجرای مرده ⇒ «نامعلوم» (تکرار نمی‌شوند) و توقفِ ارسال تا مالک ببیند. خروجی: شمار."""
    stuck = list(B.objects.filter(status=B.SENDING).select_related('campaign'))
    for b in stuck:
        _uncertain(b, 'کارگر وسطِ فرستادنِ این دسته قطع شد؛ معلوم نیست رفته یا نه.')
    return len(stuck)


def _uncertain(b, message, status_code=None):
    """دسته و گیرنده‌هایش «نامعلوم» و ارسال متوقف؛ مالک در پنلِ sms.ir می‌بیند رفته یا نه، بعد «ادامه» فقط بقیه را می‌فرستد."""
    with transaction.atomic():
        B.objects.filter(pk=b.pk).update(status=B.UNCERTAIN, error=message[:300], status_code=status_code)
        b.recipients.filter(state=R.SENDING).update(state=R.UNCERTAIN, error='معلوم نیست رفته یا نه')
        C.objects.filter(pk=b.campaign_id, status__in=C.ACTIVE).update(
            status=C.PAUSED, last_error=('%s %d گیرنده نامعلوم ماند و دوباره فرستاده نمی‌شود؛ «ادامه» فقط بقیه را می‌فرستد.' % (message, b.size))[:300])


def _timing(c, now):
    """(آیا الان نوبت است؟، زمانی که باید به sms.ir سپرده شود یا None)."""
    if c.next_try_at and c.next_try_at > now:
        return False, None
    if c.scheduled_at is None or c.scheduled_at <= now:
        return True, None
    left = c.scheduled_at - now
    if c.method == METHOD_SMSIR and HANDOFF_UNTIL <= left <= HANDOFF_FROM:
        return True, c.scheduled_at
    return False, None


def _guard(c, phones):
    """قاعده‌های بازاریاب (اگر ارسال مالِ اوست): (دلیلِ توقف یا ''، مجموعهٔ شماره‌های ناروا)."""
    link = getattr(c, 'marketer_link', None)
    return link.guard(phones) if link is not None else ('', set())


def _step(c):
    """یک دستهٔ این ارسال را می‌فرستد؛ True اگر درخواستی رفت و شاید باز هم کاری مانده، False اگر فعلاً کاری نیست."""
    c.refresh_from_db()
    due, send_at = _timing(c, timezone.now())
    if c.status not in C.ACTIVE or not due:
        return False
    if c.scheduled_at and c.started_at is None and timezone.now() - c.scheduled_at > LATE:
        C.objects.filter(pk=c.pk, status__in=C.ACTIVE).update(
            status=C.PAUSED, last_error='زمانِ ارسال بیش از یک ساعت گذشته بود و خودکار فرستاده نشد؛ خودتان زمانِ تازه بدهید یا همین حالا بفرستید.')
        return False
    size = MAX_BATCH if c.method == METHOD_SMSIR else 1
    while True:
        rows = list(c.recipients.filter(state=R.PENDING).order_by('id')[:size])
        if not rows:
            C.objects.filter(pk=c.pk, status__in=C.ACTIVE).update(status=C.DONE, finished_at=timezone.now(), last_error='')
            return False
        phones = [r.phone for r in rows]
        reason, denied = _guard(c, phones)
        if reason:
            C.objects.filter(pk=c.pk, status__in=C.ACTIVE).update(status=C.PAUSED, last_error=reason[:300])
            return False
        blocked = opted_out(phones)
        if not blocked and not denied:
            break
        ids = {r.phone: r.pk for r in rows}
        R.objects.filter(pk__in=[ids[p] for p in blocked]).update(state=R.OPTOUT)
        R.objects.filter(pk__in=[ids[p] for p in denied - blocked]).update(state=R.CANCELLED, error='دیگر مشتریِ پذیرفتهٔ این بازاریاب نیست')
    return _send_rows(c, rows, send_at)


def _claim(c, rows, send_at):
    """گیرنده‌ها را در یک تراکنش به دستهٔ تازهٔ «در حالِ فرستادن» گره می‌زند؛ None اگر ارسال در این فاصله متوقف/لغو شده یا گیرنده‌ای گرفته شده."""
    with transaction.atomic():
        now = timezone.now()
        if not C.objects.filter(pk=c.pk, status__in=C.ACTIVE).update(status=C.SENDING, started_at=c.started_at or now):
            return None
        c.started_at = c.started_at or now
        b = B.objects.create(campaign=c, size=len(rows), parts=sum(r.parts for r in rows), send_at=send_at)
        if R.objects.filter(pk__in=[r.pk for r in rows], state=R.PENDING).update(state=R.SENDING, batch=b, sent_at=send_at or now) != len(rows):
            transaction.set_rollback(True)
            return None
    return b


def _send_rows(c, rows, send_at):
    """یک دسته را می‌فرستد و نتیجه را ثبت می‌کند؛ True = ادامه بده، False = این ارسال فعلاً بایستد."""
    b = _claim(c, rows, send_at)
    if b is None:
        return False
    if c.method == METHOD_PHONE:
        return _send_legacy(c, b, rows[0])
    st = SMSSettings.get_solo()
    try:
        client, mobiles = st.client(), [r.phone for r in rows]
        if is_personal(c.text):
            res = client.like_to_like(c.line_number, [render(c.text, r.name) for r in rows], mobiles, send_at)
        else:
            res = client.bulk(c.line_number, c.text, mobiles, send_at)
    except SmsIrError as exc:
        return _failed(c, b, rows, send_at, exc, st)
    _accepted(c, b, rows, send_at, res, st)
    return True


def _accepted(c, b, rows, send_at, res, st):
    """پاسخِ موفق: هر messageId به گیرندهٔ هم‌ردیفش (۰ = فهرستِ سیاه، null = شماره/متنِ نپذیرفته)؛ هزینه و زمانِ پرسیدنِ تحویل ثبت می‌شود."""
    ids = res['message_ids'] if len(res['message_ids']) == len(rows) else None
    good = 0
    for i, r in enumerate(rows):
        r.state = R.SENT
        if ids is not None:
            r.message_id = to_int(ids[i]) or None
            if r.message_id is None:
                r.state, r.error = (R.BLACKLIST, '') if to_int(ids[i]) == 0 else (R.FAILED, 'شمارهٔ نادرست یا متنِ بلند')
        if r.state == R.SENT:
            good += r.parts
    split_cost(rows, res['cost'])
    with transaction.atomic():
        R.objects.bulk_update(rows, ['state', 'message_id', 'error', 'cost'], batch_size=100)
        B.objects.filter(pk=b.pk).update(
            status=B.ACCEPTED, pack_id=res['pack_id'], cost=res['cost'], status_code=1,
            next_poll_at=(send_at or timezone.now()) + timedelta(minutes=POLL_MINUTES[0]) if res['pack_id'] else None)
        C.objects.filter(pk=c.pk).update(attempts=0, next_try_at=None)
    st.note_ok(res['cost'])
    if res['cost'] and good:
        SMSSettings.objects.filter(pk=st.pk).update(learned_part_cost=(res['cost'] / good).quantize(Decimal('0.001')))


def split_cost(rows, cost):
    """هزینهٔ دسته را به نسبتِ بخش بینِ گیرنده‌های پذیرفته‌شده (state=sent) پخش می‌کند؛ جمعِ سهم‌ها دقیقاً همان هزینه است (باقیماندهٔ گردکردن با آخری).

    اثر: فقط r.cost را در حافظه می‌گذارد. هیچ گیرندهٔ پذیرفته‌ای نبود ⇒ بینِ همه؛ cost خالی ⇒ همه None."""
    good = [r for r in rows if r.state == R.SENT] or list(rows)
    for r in rows:
        r.cost = None
    if cost is None or not good:
        return
    total, left = sum(r.parts for r in good) or 1, cost
    for r in good:
        r.cost = (cost * r.parts / total).quantize(Decimal('0.001'))
        left -= r.cost
    good[-1].cost += left


def _failed(c, b, rows, send_at, exc, st):
    """شکستِ یک دسته بر پایهٔ نوعِ خطا: نامعلوم ⇒ توقفِ بی‌تکرار؛ نرفتهٔ قطعی ⇒ صف با تأخیر؛ حساب ⇒ صف و توقف؛ شمارهٔ بد ⇒ نصف‌کردنِ دسته."""
    st.note_error(exc.message)
    if exc.uncertain:
        _uncertain(b, exc.message, exc.status)
        return False
    back = exc.retryable or exc.account
    split = not back and exc.status in (104, 115) and len(rows) > 1
    with transaction.atomic():
        B.objects.filter(pk=b.pk).update(status=B.RETRY if back or split else B.FAILED, status_code=exc.status, error=exc.message[:300])
        if back or split:
            b.recipients.filter(state=R.SENDING).update(state=R.PENDING, **_UNSENT)
        else:
            b.recipients.filter(state=R.SENDING).update(state=R.BLACKLIST if exc.status == 115 else R.FAILED, error=exc.message[:200])
        if back:
            tries = c.attempts + 1
            stop = exc.account or tries >= MAX_ATTEMPTS
            C.objects.filter(pk=c.pk, status__in=C.ACTIVE).update(
                status=C.PAUSED if stop else C.SENDING, attempts=tries, last_error=exc.message[:300],
                next_try_at=None if stop else timezone.now() + timedelta(minutes=min(2 ** (tries - 1), 30)))
        if C.objects.filter(pk=c.pk, status=C.CANCELLED).exists():
            _drop_pending(c)                    # وسطِ راه لغو شده؛ چیزی در صف نماند
    if split:
        half = len(rows) // 2
        for part in (rows[:half], rows[half:]):
            _throttle(c)
            if not _send_rows(c, part, send_at):
                return False
    return not back


def _send_legacy(c, b, r):
    """روشِ قبلی: سرویسِ فعالِ SMSConfig (کاوه‌نگار و …) برای یک گیرنده. متنِ خطای آن سرویس‌ها ممکن است کلید داشته باشد، پس ذخیره نمی‌شود."""
    from .sms_service import SMSService
    service = SMSService.get_active_service()
    if service is None:
        exc = SmsIrError('در «تنظیمات SMS» سرویسِ فعالی نیست.', account=True)
        with transaction.atomic():
            B.objects.filter(pk=b.pk).update(status=B.RETRY, error=exc.message)
            b.recipients.update(state=R.PENDING, **_UNSENT)
            C.objects.filter(pk=c.pk, status__in=C.ACTIVE).update(status=C.PAUSED, last_error=exc.message)
        return False
    res = service.send_sms(r.phone, render(c.text, r.name))
    if not res.get('success') and str(res.get('error', '')).startswith('خطا در ارسال پیامک'):
        _uncertain(b, 'ارتباط با سرویسِ پیامک قطع شد.')          # آن سرویس‌ها استثنا را این‌طور برمی‌گردانند
        return False
    ok = bool(res.get('success'))
    with transaction.atomic():
        B.objects.filter(pk=b.pk).update(status=B.ACCEPTED if ok else B.FAILED, error='' if ok else 'سرویسِ پیامک نپذیرفت')
        b.recipients.update(state=R.SENT if ok else R.FAILED, message_id=to_int(res.get('message_id')) if ok else None,
                            error='' if ok else 'سرویسِ پیامک نپذیرفت')
    return True


def _cancel_handed_packs():
    """بسته‌های زمان‌بندی‌شدهٔ ارسال‌های لغوشده را نزدِ sms.ir لغو می‌کند (مهلت: ۳ دقیقه پیش از موعد). خروجی: شمارِ لغوشده."""
    todo = B.objects.filter(campaign__status=C.CANCELLED, status=B.ACCEPTED, error='', send_at__gt=timezone.now()).exclude(pack_id='')
    n = 0
    for b in todo:
        st = SMSSettings.get_solo()
        try:
            st.client().cancel_scheduled(b.pack_id)
        except SmsIrError as exc:
            st.note_error(exc.message)
            if not (exc.retryable or exc.uncertain):
                B.objects.filter(pk=b.pk).update(error=('لغو نشد: %s' % exc.message)[:300])
            continue
        with transaction.atomic():
            B.objects.filter(pk=b.pk).update(status=B.CANCELLED, next_poll_at=None, cost=None)
            b.recipients.filter(state=R.SENT).update(state=R.CANCELLED, sent_at=None, cost=None)
        n += 1
    if n:
        SMSSettings.objects.update(credit_at=None)          # اعتبار برگشته؛ دوباره خوانده شود
    return n


#: گیرنده‌ای که به صف برمی‌گردد هیچ نشانی از ارسالِ قبلی ندارد
_UNSENT = {'batch': None, 'message_id': None, 'sent_at': None, 'delivered_at': None, 'delivery': None, 'cost': None}
_DELIVERY_STATE = {1: R.DELIVERED, 2: R.UNDELIVERED, 4: R.UNDELIVERED, 6: R.UNDELIVERED, 7: R.BLACKLIST}


def _poll_deliveries(deadline):
    """وضعیتِ تحویلِ بسته‌ها را در زمان‌های POLL_MINUTES می‌پرسد و گیرنده‌ها را به‌روز می‌کند. خروجی: شمارِ بسته‌های پرسیده‌شده."""
    n = 0
    for b in B.objects.filter(status=B.ACCEPTED, next_poll_at__lte=timezone.now()).order_by('next_poll_at')[:40]:
        if time.monotonic() > deadline:
            break
        st = SMSSettings.get_solo()
        try:
            messages = st.client().pack(b.pack_id)
        except SmsIrError as exc:
            st.note_error(exc.message)
            messages = []
            if exc.account or exc.retryable:
                B.objects.filter(pk=b.pk).update(next_poll_at=timezone.now() + timedelta(minutes=30))
                break
        _apply_delivery(b, messages)
        n += 1
    return n


def _apply_delivery(b, messages):
    """وضعیتِ هر پیام را با messageId (یا اگر نبود شماره) به گیرنده می‌زند و زمانِ پرسیدنِ بعدی را می‌گذارد؛ همه نهایی ⇒ دیگر نمی‌پرسد."""
    by_id = {to_int(m.get('messageId')): m for m in messages}
    by_phone = {normalize(m.get('mobile')): m for m in messages}
    rows, changed = list(b.recipients.filter(state__in=(R.SENT, R.UNDELIVERED))), []
    for r in rows:
        m = by_id.get(r.message_id) if r.message_id else by_phone.get(r.phone)
        code = to_int(m.get('deliveryState')) if m else None
        if code is None or code == r.delivery:
            continue
        r.delivery, r.state = code, _DELIVERY_STATE.get(code, r.state)
        r.error = '' if code == 1 else DELIVERY_FA.get(code, '')
        r.delivered_at = delivered_time(m, r.sent_at) if code == 1 else None
        changed.append(r)
    polls = b.polls + 1
    open_rows = any(r.state == R.SENT for r in rows)
    base = b.send_at or b.created_at
    nxt = next_poll(base) if open_rows else None
    with transaction.atomic():
        R.objects.bulk_update(changed, ['state', 'delivery', 'error', 'delivered_at'], batch_size=100)
        B.objects.filter(pk=b.pk).update(polls=polls, next_poll_at=nxt)


def next_poll(base):
    """زمانِ پرسیدنِ بعدی: اولین عددِ POLL_MINUTES پس از ارسال که هنوز نرسیده؛ از ۴۸ ساعت گذشته ⇒ None (دیگر نپرس)."""
    soon = timezone.now() + timedelta(minutes=1)
    return next((t for t in (base + timedelta(minutes=m) for m in POLL_MINUTES) if t > soon), None)


def delivered_time(m, sent_at):
    """deliveryDateTime (UnixTime) ِ یک گزارش ⇒ datetime؛ نه در آینده. نبود/نامعتبر ⇒ None.

    ساعتِ sms.ir ثانیه‌ای است، پس تا یک ثانیه پیش از فرستادن همان لحظهٔ فرستادن است؛ زودتر از آن یعنی ساعت‌ها نمی‌خوانند
    ⇒ None (زمان نامعلوم)، نه «صفر ثانیه» ِ ساختگی."""
    ts = to_int(m.get('deliveryDateTime'))
    if not ts or ts <= 0:
        return None
    try:
        when = datetime.fromtimestamp(ts, tz=_tz.utc)
    except (OverflowError, OSError, ValueError):
        return None
    if sent_at and when < sent_at:
        if sent_at - when > timedelta(seconds=1):
            return None
        when = sent_at
    return min(when, timezone.now())


def _adopt_logs():
    """ردیف‌های گزارشِ بی‌حالت (نوشتهٔ نسخهٔ پیش از chgsmsdash) را حالت‌دار می‌کند؛ پذیرفته‌شده‌ها نوبتِ پرسیدنِ تحویل می‌گیرند."""
    L = SMSProviderLog
    rows = L.objects.filter(state='')
    rows.filter(ok=True, message_id__isnull=False).update(state=L.SENT, next_poll_at=timezone.now())
    rows.filter(ok=True).update(state=L.SENT)
    rows.filter(status_code=115).update(state=L.BLACKLIST)
    rows.filter(error__contains='معلوم نیست').update(state=L.UNCERTAIN)
    rows.update(state=L.FAILED)


def _poll_codes(deadline):
    """وضعیتِ تحویلِ کدهای ورود و آزمایشی را (فقط GET) می‌پرسد و ثبت می‌کند؛ متنِ پیامک هیچ‌جا نمی‌ماند. خروجی: شمارِ پرسیده‌شده.

    خطای حساب/شبکه/نرخ ⇒ همهٔ نوبت‌های رسیده نیم ساعت عقب می‌روند؛ «پیدا نشد» یا پاسخِ نامفهوم ⇒ نوبتِ بعدیِ همان ردیف."""
    L, n = SMSProviderLog, 0
    _adopt_logs()
    due = L.objects.filter(next_poll_at__lte=timezone.now())
    for row in due.order_by('next_poll_at')[:60]:
        if time.monotonic() > deadline:
            break
        st = SMSSettings.get_solo()
        try:
            m = st.client().message(row.message_id)
        except SmsIrError as exc:
            if exc.account or exc.retryable:
                st.note_error(exc.message)
                due.update(next_poll_at=timezone.now() + timedelta(minutes=30))
                break
            m = None
        code = to_int(m.get('deliveryState')) if m else None
        state = _DELIVERY_STATE.get(code, L.SENT)
        L.objects.filter(pk=row.pk).update(
            state=state, delivery=code, delivered_at=delivered_time(m, row.created_at) if code == 1 else None,
            error=DELIVERY_FA.get(code, '') if state not in (L.SENT, L.DELIVERED) else '',
            next_poll_at=next_poll(row.created_at) if state == L.SENT else None)
        n += 1
    return n


def _refresh_credit(force):
    """اعتبار را پس از ارسال، پس از کدِ ورود (CREDIT_AFTER_CODE) یا هر CREDIT_EVERY می‌خواند (فقط اگر sms.ir انتخاب و کلید وارد شده). خروجی: آیا خوانده شد."""
    st = SMSSettings.get_solo()
    if st.credit_at and st.credit_at < timezone.now() - CREDIT_AFTER_CODE:
        force = force or SMSProviderLog.objects.filter(ok=True, created_at__gt=st.credit_at).exists()
    if not st.uses_smsir or not st.smsir_key_enc or not (force or st.credit_at is None or st.credit_at < timezone.now() - CREDIT_EVERY):
        return False
    try:
        st.note_credit(st.client().credit())
        st.note_ok()
        return True
    except SmsIrError as exc:
        st.note_error(exc.message)
        SMSSettings.objects.filter(pk=st.pk).update(credit_at=timezone.now())      # هر دقیقه نپرس
        return False
