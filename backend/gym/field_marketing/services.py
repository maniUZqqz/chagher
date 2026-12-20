"""کارهای نوشتنیِ پنل و ادمینِ بازاریابان در یک‌جا: ثبتِ مشتری، ویرایشِ محدود به اجازه، یادداشت، و گردشِ برنامهٔ مارکتینگ (پیشنهاد/تأیید/رد/اصلاح).

هر تابع دفترِ تغییرات را خودش پر می‌کند (مقدارِ قبلی و تازه، انجام‌دهنده، آی‌پی و دستگاه از request).
ایزوله‌سازی: توابعِ سمتِ بازاریاب فرض می‌کنند ویو مالکیتِ پرونده/برنامه را چک کرده؛ خودشان هم دوباره چک می‌کنند و در صورتِ مغایرت PermissionDenied می‌دهند.
"""
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from . import attribution, changelog
from .models import FieldCustomer, FieldCustomerNote, MarketingPlan
from .permissions import FIELD_KEYS, FIELD_LABELS, editable_for

PLAN_FIELDS = ['title', 'period_start', 'period_end', 'goals', 'target_areas', 'segments', 'channels', 'materials', 'kpi_notes',
               'target_customers', 'target_signups', 'target_paying', 'target_revenue', 'marketer_note']


def _own(marketer, obj):
    """اگر رکورد مالِ این بازاریاب نیست ⇒ PermissionDenied."""
    if obj.marketer_id != marketer.pk:
        raise PermissionDenied('not yours')


# ---------------------------------------------------------------- مشتری
def create_customer(marketer, data, request=None):
    """مشتریِ تازه به دستِ بازاریاب (اگر اجازه دارد) با قاعده‌های تعارض؛ یادداشتِ اول هم ثبت می‌شود. خروجی: (پرونده، نتیجه)."""
    if not (marketer.is_active and marketer.can_add_customers):
        raise PermissionDenied('cannot add customers')
    fields = {k: data.get(k) for k in ('full_name', 'role', 'gym_name', 'city', 'status', 'tags', 'next_follow_up')}
    fields = {k: v for k, v in fields.items() if v not in (None, '')}
    row, result = attribution.claim(marketer, data['phone'], source='manual', created_by='marketer', data=fields, new_signup=False,
                                    request=request, actor_label=marketer.full_name)
    if result in ('accepted', 'conflict'):
        for k, v in fields.items():
            changelog.record(actor_kind='marketer', actor_label=marketer.full_name, customer=row, action='create', field=k,
                             old='', new=changelog._display(row, k, v), request=request)
        if (data.get('note') or '').strip() and marketer.can_add_notes:
            add_note(marketer, row, data['note'], request=request)
    return row, result


def apply_edit(marketer, customer, cleaned, posted_keys=(), request=None):
    """ویرایشِ بازاریاب: فقط کلیدهای مجاز ذخیره و هر تغییر ثبت می‌شود؛ کلیدِ ناروای فرستاده‌شده «ردشده» ثبت می‌شود. خروجی: فهرستِ تغییرها.

    chgfield2: اگر شماره عوض شد، attribution.review_phone_change بررسی می‌کند و شمارهٔ کاربرِ موجود/مشتریِ دیگران به صفِ تعارض می‌رود."""
    _own(marketer, customer)
    if customer.claim_state == FieldCustomer.CLAIM_REJECTED:
        raise PermissionDenied('rejected claim')
    allowed = editable_for(marketer)
    for key in posted_keys:
        if key in FIELD_KEYS and key not in allowed:
            changelog.record(actor_kind='marketer', actor_label=marketer.full_name, customer=customer, action='denied', field=key,
                             old=changelog._display(customer, key, getattr(customer, key, '')), new='(بی‌اجازه؛ ذخیره نشد)',
                             request=request)
    keys = [k for k in allowed if k in cleaned]
    if not keys:
        return []
    with transaction.atomic():
        before = changelog.snapshot(customer, keys)
        for k in keys:
            v = cleaned[k]
            setattr(customer, k, v if v is not None else (None if k == 'next_follow_up' else ''))
        customer.save()
        changed = changelog.record_diff(customer, before, keys, actor_kind='marketer', actor_label=marketer.full_name, request=request,
                                        customer=customer)
        if 'phone' in changed:
            # chgfield2: شمارهٔ تازه مالِ کاربرِ موجودِ چغر یا مشتریِ بازاریابِ دیگر است ⇒ صفِ تعارض، هرگز وصلِ خودکار
            attribution.review_phone_change(customer, actor_label=marketer.full_name, request=request)
        return changed


def add_note(marketer, customer, text, request=None):
    """یادداشتِ بازاریاب روی پروندهٔ خودش (اگر اجازه دارد) + ردیفِ دفترِ تغییرات. خروجی: یادداشت."""
    _own(marketer, customer)
    if not (marketer.is_active and marketer.can_add_notes):
        raise PermissionDenied('cannot add notes')
    text = (text or '').strip()[:4000]
    if not text:
        return None
    n = FieldCustomerNote.objects.create(customer=customer, author_kind='marketer', author_label=marketer.full_name, text=text)
    changelog.record(actor_kind='marketer', actor_label=marketer.full_name, customer=customer, action='note', field='notes',
                     new=text[:500], request=request)
    return n


def owner_note(customer, text, by_label, request=None):
    """یادداشتِ مالک روی پرونده (از ادمین)."""
    n = FieldCustomerNote.objects.create(customer=customer, author_kind='owner', author_label=by_label[:120], text=text.strip()[:4000])
    changelog.record(actor_kind='owner', actor_label=by_label, customer=customer, action='note', field='notes', new=n.text[:500],
                     request=request)
    return n


# ---------------------------------------------------------------- برنامهٔ مارکتینگ
def _plan_log(plan, actor_kind, actor_label, old, new, request=None, field='status', label='وضعیتِ برنامه'):
    """ثبتِ تغییرِ برنامه در دفترِ تغییرات."""
    changelog.record(actor_kind=actor_kind, actor_label=actor_label, marketer=plan.marketer, object_type='plan', object_id=plan.pk,
                     action='status' if field == 'status' else 'update', field=field, field_label=label, old=old, new=new, request=request)


def propose_plan(marketer, cleaned, based_on=None, request=None):
    """بازاریاب برنامهٔ تازه یا تغییرِ برنامهٔ فعالِ خودش را پیشنهاد می‌دهد ⇒ وضعیت «پیشنهاد» تا تصمیمِ مالک."""
    if based_on is not None:
        _own(marketer, based_on)
    plan = MarketingPlan(marketer=marketer, origin='marketer', status='proposed', based_on=based_on,
                         **{k: cleaned[k] for k in PLAN_FIELDS if k in cleaned})
    plan.save()
    _plan_log(plan, 'marketer', marketer.full_name, '', 'پیشنهاد%s: %s' % ('ِ تغییرِ «%s»' % based_on.title if based_on else '', plan.title),
              request)
    return plan


def update_proposal(marketer, plan, cleaned, request=None):
    """بازاریاب پیشنهادِ خودش را (فقط در «پیشنهاد» یا «اصلاح خواسته») ویرایش می‌کند ⇒ دوباره «پیشنهاد»؛ هر فیلدِ عوض‌شده ثبت می‌شود."""
    _own(marketer, plan)
    if plan.origin != 'marketer' or plan.status not in ('proposed', 'changes'):
        raise PermissionDenied('not editable')
    keys = [k for k in PLAN_FIELDS if k in cleaned]
    before = changelog.snapshot(plan, keys)
    old_status = plan.get_status_display()
    for k in keys:
        setattr(plan, k, cleaned[k])
    plan.status = 'proposed'
    plan.save()
    changelog.record_diff(plan, before, keys, actor_kind='marketer', actor_label=marketer.full_name, request=request, object_type='plan',
                          marketer=marketer)
    if old_status != plan.get_status_display():
        _plan_log(plan, 'marketer', marketer.full_name, old_status, plan.get_status_display(), request)
    return plan


def decide_plan(plan, decision, by_label, comment='', request=None):
    """تصمیمِ مالک روی برنامه: approve (فعال؛ برنامهٔ پایه «جایگزین» می‌شود)، reject، changes (اصلاح بخواه)، done (پایان). خروجی: برنامه."""
    target = {'approve': 'active', 'reject': 'rejected', 'changes': 'changes', 'done': 'done', 'activate': 'active'}[decision]
    with transaction.atomic():
        old = plan.get_status_display()
        if decision in ('approve', 'reject', 'changes') and plan.status not in ('proposed', 'changes'):
            return plan
        plan.status = target
        if comment:
            plan.owner_comment = comment
        plan.decided_at = timezone.now()
        plan.save()
        _plan_log(plan, 'owner', by_label, old, plan.get_status_display(), request)
        if comment:
            _plan_log(plan, 'owner', by_label, '', comment, request, field='owner_comment', label='نظرِ مالک')
        if decision == 'approve' and plan.based_on_id and plan.based_on.status == 'active':
            base = plan.based_on
            base.status = 'replaced'
            base.save(update_fields=['status', 'updated_at'])
            _plan_log(base, 'owner', by_label, 'فعال', 'جایگزین شد با «%s»' % plan.title, request)
    return plan


def field_label(key):
    """برچسبِ فارسیِ یک فیلدِ مشتری."""
    return FIELD_LABELS.get(key, key)
