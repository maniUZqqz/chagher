"""دادهٔ کسب‌وکارِ چغر برای صفحه‌های «کنترل بازدید»: ثبت‌نام و پرداختِ هر کمپین، خط زمانیِ کاربر و پنلِ «مارکتینگ» صفحهٔ کاربر.

سه قلاب که در settings_server.py به NM_INSIGHT وصل شده‌اند (همه فقط می‌خوانند، هیچ‌چیزی نمی‌نویسند و هرگز خطا بالا نمی‌دهند):
  CAMPAIGN_CONVERSIONS = chagher_insight.conversions.campaign_conversions(campaign, user_ids) ⇒ ردیف‌های «ثبت‌نام / سفارش / پرداخت» کمپین
  TIMELINE_EXTRA       = chagher_insight.conversions.timeline_extra(user_id)                    ⇒ ثبت‌نام، سفارش‌ها و برنامه‌های کاربر روی خط زمانی
و تابعِ user_business_html(user) که پنلِ ادمینِ کاربر کنارِ خلاصهٔ مارکتینگِ بسته می‌گذارد.

تعریفِ «از این کمپین»: کاربرِ پروژه‌ای که یکی از بازدیدکننده‌هایش (یا نشست‌هایش) با لینک/QR همین کمپین آمده؛ اولین لمس = اولین نشستِ کمپین.
ثبت‌نام «بعد از کمپین» یعنی date_joined پس از اولین لمس.

«خریدارانِ این کمپین» (۱٫۱٫۶، یک تعریفِ مشترک): کاربری که یکی از بازدیدکننده‌هایش اولین‌بار با این کمپین آمده (`Visitor.first_campaign`). همین تعریف
هم فیلترِ «خریدار از کدام کمپین آمده» (`?buyer_campaign=`) در فهرستِ خریدها را می‌سازد (`campaign_buyer_ids`) و هم ردیف‌های «سفارش/رسید/پرداخت» صفحهٔ کمپین را
می‌شمارد؛ پس عددِ هر ردیف دقیقاً با ردیف‌های لینکش برابر است (آزمون: `tests/test_campaign_payments.py`).
"""
import logging

from django.db.models import Min, Q, Sum
from django.urls import NoReverseMatch, reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe

log = logging.getLogger('chagher_insight')

#: بیشینهٔ شناسه‌های کاربر در نشانیِ `?id__in=` (نشانیِ بلندتر از ~۸ کیلوبایت را nginx رد می‌کند)؛ بیشتر از این فهرست با فیلترِ «از کدام کمپین آمده» باز می‌شود
MAX_ID_LINK = 800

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


def campaign_buyer_ids(campaign_id):
    """زیرپرسشِ شناسهٔ کاربرانِ «خریدارانِ این کمپین»: کاربرانی که بازدیدکننده‌ای با `first_campaign` = همین کمپین دارند (هر کاربر یک بار، بدونِ join تکراری).

    ورودی: شناسهٔ کمپین (عدد یا رشتهٔ عددی). خروجی: queryset از user_id برای `TokenPurchase.objects.filter(user_id__in=...)`. تنها منبعِ تعریفِ «خریدارِ کمپین» است
    و هم ادمینِ خرید (`PurchaseCampaignFilter`) و هم `campaign_conversions` از آن می‌خوانند. فقط می‌خواند."""
    from nm_insight.models import Visitor
    return Visitor.objects.filter(first_campaign_id=int(campaign_id), user_id__isnull=False).values('user_id')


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

    ورودی: campaign (CampaignLink) و فهرستِ شناسهٔ کاربرهایی که از آن آمده‌اند. خروجی: {"rows": [{label, value, url, n}], "users": [...]} که `n` (اختیاری) تعدادِ ردیف‌هایی است
    که لینکِ ردیف باید نشان بدهد؛ بسته آن را در `data-n` می‌گذارد و آزمون‌ها «n == ردیف‌های لینک» را می‌سنجند (۱٫۱٫۶).
    """
    from app.models import CustomUser, TokenPurchase
    # «کاربرانِ کمپین» از نشست‌های ۳۶۵ روزِ اخیر می‌آیند (user_ids)؛ «خریدارانِ کمپین» از اولین کمپینِ بازدیدکننده‌اند و به آن بازه بسته نیستند، پس ردیف‌های خرید همیشه ساخته می‌شوند
    touch = first_touch_by_user(campaign, user_ids) if user_ids else {}
    users = {u.pk: u for u in CustomUser.objects.filter(pk__in=user_ids)} if user_ids else {}
    after = [uid for uid, u in users.items() if uid in touch and u.date_joined >= touch[uid]]
    list_url = _admin_url('admin:app_customuser_changelist')
    rows = [_user_row('کاربرِ چغر که از این کمپین آمده (ثبت‌نام‌شده یا واردشده)', sorted(users), list_url, campaign.pk),
            _user_row('ثبت‌نامِ جدید پس از اولین کلیکِ کمپین', sorted(after), list_url, campaign.pk)]
    # سفارش/رسید/پرداخت: «خریدارانِ این کمپین» با همان تعریفِ فیلترِ buyer_campaign؛ لینک همان فیلتر (+ وضعیت) است، پس عدد == ردیف‌ها
    pur_url = _admin_url('admin:app_tokenpurchase_changelist')
    qs = TokenPurchase.objects.filter(user_id__in=campaign_buyer_ids(campaign.pk))
    n_all = qs.count()
    n_review = qs.filter(status='under_review').count()
    paid = qs.filter(status='paid')
    n_paid = paid.count()
    paid_sum = paid.aggregate(s=Sum('final_price'))['s'] or 0
    base = '%s?buyer_campaign=%d' % (pur_url, campaign.pk) if pur_url else None
    rows += [{'label': 'سفارشِ توکنِ خریدارانِ این کمپین (هر وضعیت)', 'value': _fa(n_all), 'url': base if n_all else None, 'n': n_all},
             {'label': 'رسیدِ کارت‌به‌کارتِ منتظرِ تأییدِ خریدارانِ این کمپین', 'value': _fa(n_review), 'url': '%s&status__exact=under_review' % base if base and n_review else None,
              'n': n_review},
             {'label': 'پرداختِ موفقِ خریدارانِ این کمپین (تعداد)', 'value': _fa(n_paid), 'url': '%s&status__exact=paid' % base if base and n_paid else None, 'n': n_paid},
             {'label': 'مبلغِ پرداخت‌های موفقِ خریدارانِ این کمپین', 'value': '%s تومان' % _fa(paid_sum), 'url': None}]
    return {'rows': rows, 'users': sorted(users)}


def _user_row(label, ids, list_url, campaign_id):
    """یک ردیفِ «کاربرانِ کمپین» با لینک به فهرستِ کاربران (`?id__in=`)؛ اگر شناسه‌ها از MAX_ID_LINK بیشتر باشند لینک به فیلترِ «از کدام کمپین آمده» می‌رود و `n` نمی‌گذارد
    (آن فیلتر فقط اولین‌ورودها را می‌شمارد، پس با عددِ این ردیف یکی نیست؛ برچسب هم می‌گوید). ورودی: برچسب، شناسه‌های مرتب، نشانیِ فهرست، شناسهٔ کمپین. خروجی: dict ردیف."""
    if not ids or not list_url:
        return {'label': label, 'value': _fa(len(ids)), 'url': None, 'n': len(ids)}
    if len(ids) <= MAX_ID_LINK:
        return {'label': label, 'value': _fa(len(ids)), 'url': '%s?id__in=%s' % (list_url, ','.join(str(i) for i in ids)), 'n': len(ids)}
    return {'label': label + ' (پیوند: فقط کسانی که اولین‌بار از این کمپین آمدند)', 'value': _fa(len(ids)), 'url': '%s?mkt_campaign=%d' % (list_url, campaign_id), 'n': None}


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
