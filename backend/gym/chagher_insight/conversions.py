"""دادهٔ کسب‌وکارِ چغر برای صفحه‌های «کنترل بازدید»: ثبت‌نام و پرداختِ هر کمپین، خط زمانیِ کاربر و پنلِ «مارکتینگ» صفحهٔ کاربر.

سه قلاب که در settings_server.py به NM_INSIGHT وصل شده‌اند (همه فقط می‌خوانند، هیچ‌چیزی نمی‌نویسند و هرگز خطا بالا نمی‌دهند):
  CAMPAIGN_CONVERSIONS = chagher_insight.conversions.campaign_conversions(campaign, user_ids) ⇒ ردیف‌های «ثبت‌نام / سفارش / پرداخت» کمپین
  TIMELINE_EXTRA       = chagher_insight.conversions.timeline_extra(user_id)                    ⇒ ثبت‌نام، سفارش‌ها و برنامه‌های کاربر روی خط زمانی
و تابعِ user_business_html(user) که پنلِ ادمینِ کاربر کنارِ خلاصهٔ مارکتینگِ بسته می‌گذارد.

تعریفِ «از این کمپین»: کاربرِ پروژه‌ای که یکی از بازدیدکننده‌هایش (یا نشست‌هایش) با لینک/QR همین کمپین آمده؛ اولین لمس = اولین نشستِ کمپین.
ثبت‌نام «بعد از کمپین» یعنی date_joined پس از اولین لمس؛ پرداخت = TokenPurchase با وضعیتِ paid که پس از اولین لمس ساخته شده.
"""
import logging

from django.db.models import Min, Q, Sum
from django.urls import NoReverseMatch, reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe

log = logging.getLogger('chagher_insight')

#: فهرستِ وضعیت‌های خرید برای نمایش (همان برچسب‌های مدل)
PURCHASE_LABELS = {'pending': 'در انتظار پرداخت', 'awaiting_receipt': 'در انتظار رسید', 'under_review': 'رسید در انتظار تأیید', 'paid': 'پرداخت‌شده',
                   'rejected': 'رسید رد شد', 'failed': 'ناموفق', 'cancelled': 'لغو شده'}


def _fa(n):
    """عددِ صحیح با جداکنندهٔ هزارگان و رقم‌های فارسی."""
    from nm_insight.util import fa_digits
    try:
        return fa_digits('{:,}'.format(int(n or 0)))
    except (TypeError, ValueError):
        return fa_digits(n)


def _admin_url(name, *args):
    """reverse امنِ یک نشانیِ ادمین (None اگر نبود)."""
    try:
        return reverse(name, args=args)
    except NoReverseMatch:
        return None


def first_touch_by_user(campaign, user_ids):
    """{شناسهٔ کاربر: زمانِ اولین نشستِ این کمپین} برای کاربرهای داده‌شده؛ از نشستِ خودِ کاربر یا نشستِ بازدیدکننده‌هایش."""
    from nm_insight.models import Session
    out = {}
    base = Session.objects.filter(campaign=campaign, is_bot=False)
    for uid, t in base.filter(user_id__in=user_ids).values('user_id').annotate(t=Min('started_at')).values_list('user_id', 't'):
        out[uid] = t
    for uid, t in (base.filter(visitor__user_id__in=user_ids).values('visitor__user_id').annotate(t=Min('started_at'))
                   .values_list('visitor__user_id', 't')):
        if uid not in out or t < out[uid]:
            out[uid] = t
    return out


def campaign_conversions(campaign, user_ids):
    """قلابِ CAMPAIGN_CONVERSIONS: ثبت‌نام، سفارش و پرداختِ واقعیِ چغر برای کاربرهای یک کمپین.

    ورودی: campaign (CampaignLink) و فهرستِ شناسهٔ کاربرهایی که از آن آمده‌اند. خروجی: {"rows": [{label, value, url}], "users": [...]}.
    """
    from app.models import CustomUser, TokenPurchase
    if not user_ids:
        return {'rows': [{'label': 'کاربرِ ثبت‌نام‌شده/واردشده از این کمپین', 'value': '۰', 'url': None}], 'users': []}
    touch = first_touch_by_user(campaign, user_ids)
    users = {u.pk: u for u in CustomUser.objects.filter(pk__in=user_ids)}
    after = [uid for uid, u in users.items() if uid in touch and u.date_joined >= touch[uid]]
    list_url = _admin_url('admin:app_customuser_changelist')
    rows = [{'label': 'کاربرِ چغر که از این کمپین آمده (ثبت‌نام‌شده یا واردشده)', 'value': _fa(len(users)),
             'url': '%s?id__in=%s' % (list_url, ','.join(str(i) for i in sorted(users))) if list_url and users else None},
            {'label': 'ثبت‌نامِ جدید پس از اولین کلیکِ کمپین', 'value': _fa(len(after)),
             'url': '%s?id__in=%s' % (list_url, ','.join(str(i) for i in sorted(after))) if list_url and after else None}]
    pur_url = _admin_url('admin:app_tokenpurchase_changelist')
    buyers = set(users)
    qs = TokenPurchase.objects.filter(user_id__in=buyers)
    ordered = paid_n = 0
    paid_sum = 0
    review = 0
    for p in qs.only('user_id', 'status', 'final_price', 'created_at'):
        t0 = touch.get(p.user_id)
        if t0 is None or p.created_at < t0:
            continue
        ordered += 1
        if p.status == 'paid':
            paid_n += 1
            paid_sum += p.final_price or 0
        elif p.status == 'under_review':
            review += 1
    rows += [{'label': 'سفارشِ توکن پس از اولین کلیک (هر وضعیت)', 'value': _fa(ordered), 'url': pur_url},
             {'label': 'رسیدِ کارت‌به‌کارتِ منتظرِ تأیید', 'value': _fa(review), 'url': '%s?status__exact=under_review' % pur_url if pur_url and review else None},
             {'label': 'پرداختِ موفق (تعداد)', 'value': _fa(paid_n), 'url': '%s?status__exact=paid' % pur_url if pur_url and paid_n else None},
             {'label': 'مبلغِ پرداخت‌های موفق', 'value': '%s تومان' % _fa(paid_sum), 'url': None}]
    return {'rows': rows, 'users': sorted(users)}


def timeline_extra(user_id):
    """قلابِ TIMELINE_EXTRA: واقعیت‌های کسب‌وکارِ چغر برای خط زمانیِ یک کاربر (ثبت‌نام، سفارش‌های توکن، برنامه‌ها)."""
    from app.models import ClientProgram, CustomUser, TokenPurchase
    out = []
    user = CustomUser.objects.filter(pk=user_id).first()
    if user is None:
        return out
    out.append({'ts': user.date_joined, 'kind': 'signup', 'icon': '🆕', 'title': 'ثبت‌نام در چغر',
                'detail': dict(CustomUser.ACCOUNT_TYPE_CHOICES).get(user.account_type, ''), 'url': _admin_url('admin:app_customuser_change', user.pk)})
    for p in TokenPurchase.objects.filter(user_id=user_id).order_by('-created_at')[:100]:
        out.append({'ts': p.created_at, 'kind': 'purchase', 'icon': '💳', 'title': 'سفارش توکن: %s' % PURCHASE_LABELS.get(p.status, p.status),
                    'detail': '%s توکن · %s تومان' % (_fa(p.token_amount), _fa(p.final_price)), 'url': _admin_url('admin:app_tokenpurchase_change', p.pk)})
    for pr in ClientProgram.objects.filter(user_id=user_id).order_by('-created_at')[:100]:
        out.append({'ts': pr.created_at, 'kind': 'program', 'icon': '🏋', 'title': 'ساخت برنامه', 'detail': pr.name or '',
                    'url': _admin_url('admin:app_clientprogram_change', pr.pk)})
    return out


def user_business_html(user):
    """جدولِ «چغر» برای پنلِ مارکتینگِ صفحهٔ کاربر: نوع حساب، توکن، سفارش‌ها و برنامه‌ها + مسیرِ جذب (کمپین/منبع).

    ورودی: شیءِ CustomUser. خروجی: HTMLِ امن (خطا ⇒ رشتهٔ خالی). فقط می‌خواند.
    """
    try:
        from app.models import ClientProgram, TokenPurchase
        from nm_insight.models import Session
        purchases = TokenPurchase.objects.filter(user=user)
        paid = purchases.filter(status='paid').aggregate(n=Sum('token_amount'), money=Sum('final_price'))
        n_paid = purchases.filter(status='paid').count()
        last = list(purchases.order_by('-created_at')[:5])
        rows = format_html(
            '<tr><th>نوع حساب</th><td>{}</td><th>موجودی توکن</th><td>{}</td></tr>'
            '<tr><th>سفارش‌های توکن</th><td>{} (پرداخت‌شده: {})</td><th>مجموعِ پرداخت‌شده</th><td>{} توکن · {} تومان</td></tr>'
            '<tr><th>برنامه‌های ساخته‌شده</th><td>{}</td><th>تاریخ ثبت‌نام</th><td>{}</td></tr>',
            user.get_account_type_display(), _fa(user.token_balance), _fa(purchases.count()), _fa(n_paid), _fa(paid['n']), _fa(paid['money']),
            _fa(ClientProgram.objects.filter(user=user).count()), _jdate(user.date_joined))
        body = format_html('<h4>در چغر</h4><table class="nmi-rel-t"><tbody>{}</tbody></table>', rows)
        if last:
            items = mark_safe(''.join(
                str(format_html('<tr><td>{}</td><td>{}</td><td>{} توکن · {} تومان</td><td>{}</td></tr>', _jdate(p.created_at), PURCHASE_LABELS.get(p.status, p.status),
                                _fa(p.token_amount), _fa(p.final_price),
                                format_html('<a class="nmi-chip" href="{}">باز کردن</a>', _admin_url('admin:app_tokenpurchase_change', p.pk))))
                for p in last))
            body += format_html('<h4>آخرین سفارش‌های توکن</h4><table class="nmi-rel-t"><tbody>{}</tbody></table>', items)
        first = Session.objects.filter(Q(user_id=user.pk) | Q(visitor__user_id=user.pk)).order_by('started_at').select_related('campaign', 'source').first()
        if first is not None and first.started_at <= user.date_joined:
            how = first.campaign.name if first.campaign_id else (str(first.source) if first.source_id else 'مستقیم')
            body += format_html('<p class="nmi-dim">مسیرِ جذب: اولین بازدیدِ ثبت‌شده پیش از ثبت‌نام از «{}» بود ({}).</p>', how, _jdate(first.started_at))
        return body
    except Exception:
        log.exception('chagher_insight: جدولِ کسب‌وکارِ پنلِ مارکتینگ ساخته نشد (نادیده گرفته شد)')
        return ''


def _jdate(d):
    """تاریخ و ساعتِ شمسی."""
    from nm_insight.util import jdate
    return jdate(d, with_time=True) if d else '-'
