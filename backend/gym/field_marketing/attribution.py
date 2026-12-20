"""انتسابِ مشتری به بازاریاب: لینک/QR ِ ارجاع، تطبیقِ شماره، دادهٔ دیرهنگامِ nm_insight، و صفِ تعارض با تصمیمِ مالک.

راه‌های رسیدنِ مشتری به بازاریاب:
  1. لینک/QR: لینکِ رسمی /go/fm-<کد>/ (لینکِ کمپینِ nm_insight، با UTM) ⇒ /m/<کد>/ ⇒ کوکیِ «chg_fm» (۶۰ روز) ⇒ صفحهٔ مقصد.
     همان درخواستی که حسابِ چغر را می‌سازد (ثبت‌نامِ وب یا API از همان مرورگر) کوکی را دارد؛ گیرندهٔ request_started آن را در
     یک ContextVar می‌گذارد و گیرندهٔ ساختِ کاربر (post_save) پس از commit انتساب را انجام می‌دهد.
  2. شماره: بازاریاب سرنخ را با شماره ثبت کرده و بعداً همان شماره در چغر ثبت‌نام می‌کند ⇒ خودکار وصل می‌شود.
  3. دیرهنگام (sweep): nm_insight بازدیدکنندهٔ ناشناس را هنگامِ ورود به کاربر وصل می‌کند؛ اگر اولین کمپینِ او لینکِ یک بازاریاب
     بوده و ثبت‌نامش «بعد از اولین کلیک» (و حداکثر ۶۰ روز بعد) است، همان‌جا انتساب می‌گیرد.
  4. مالک: در ادمین دستی یا با تصمیم در صفِ تعارض.
تعارض: اگر بازاریابِ دیگری همین شماره/کاربر را دارد، یا کاربر از قبل در چغر بوده (ثبتِ دستیِ کاربرِ قدیمی)، پروندهٔ تازه «در انتظار»
می‌ماند و یک ردیف در صفِ تعارض ساخته می‌شود؛ تا تصمیمِ مالک هیچ دادهٔ تحلیلی یا درآمدی به مدعی نمی‌رسد.
chgfield2: همین قاعده برای «تغییرِ شماره» هم هست — اگر بازاریاب شمارهٔ پرونده‌اش را به شمارهٔ یک کاربرِ موجودِ چغر یا مشتریِ بازاریابِ دیگری
عوض کند (review_phone_change) یا سرنخِ خودش را با شمارهٔ کاربرِ قدیمی دوباره ثبت کند، هرگز خودکار وصل نمی‌شود و به صفِ تعارض می‌رود.
پنلِ بازاریاب این را با پیامِ خنثی و برچسبِ «ثبت‌شده» نشان می‌دهد تا مالِ چه کسی بودنِ یک شماره لو نرود (جزئیات فقط برای مالک).
هیچ پیامک/ایمیل/تلگرامی فرستاده نمی‌شود.
"""
import contextvars
import logging
import re
import time
from datetime import datetime, timedelta
from datetime import timezone as dt_timezone
from http.cookies import SimpleCookie

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.db import IntegrityError, transaction
from django.db.models import Min, Q
from django.utils import timezone

from . import changelog
from .models import AttributionConflict, EarningEntry, FieldCustomer, FieldMarketer

log = logging.getLogger('field_marketing')

REF_COOKIE = 'chg_fm'
REF_MAX_AGE = 60 * 24 * 3600
REF_WINDOW = timedelta(days=60)
CAMPAIGN_PREFIX = 'fm-'
_CODE_RE = re.compile(r'^[a-z0-9_-]{3,24}$')
_DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')
_ACTIVE_CLAIMS = (FieldCustomer.CLAIM_ACCEPTED, FieldCustomer.CLAIM_PENDING)

#: ارجاعِ درخواستِ جاری: (کد، منبع، زمانِ کلیک) یا None — با گیرندهٔ request_started پر و با request_finished خالی می‌شود
_current_ref = contextvars.ContextVar('field_marketing_ref', default=None)


# ---------------------------------------------------------------- شماره و کوکی
def normalize_phone(raw):
    """هر شکلِ شماره (فارسی، با فاصله، +98، 0098، بی‌صفر) را به 09xxxxxxxxx می‌رساند؛ نامعتبر ⇒ ''."""
    s = re.sub(r'[^0-9+]', '', str(raw or '').strip().translate(_DIGITS))
    if s.startswith('+98'):
        s = '0' + s[3:]
    elif s.startswith('0098'):
        s = '0' + s[4:]
    elif s.startswith('98') and len(s) == 12:
        s = '0' + s[2:]
    elif s.startswith('9') and len(s) == 10:
        s = '0' + s
    return s if re.fullmatch(r'09\d{9}', s) else ''


def make_ref_cookie(code, source):
    """مقدارِ کوکیِ ارجاع: «کد.منبع.زمان» (زمان = ثانیهٔ یونیکسِ کلیک)."""
    return '%s.%s.%d' % (code, 'qr' if source == 'qr' else 'link', int(time.time()))


def parse_ref(value):
    """کوکیِ ارجاع را می‌خواند ⇒ (کد، منبع، زمان) یا None اگر شکلش درست نیست."""
    parts = str(value or '').split('.')
    if len(parts) != 3 or not _CODE_RE.match(parts[0]) or parts[1] not in ('link', 'qr') or not parts[2].isdigit():
        return None
    return parts[0], parts[1], int(parts[2])


def ref_from_cookies(cookies):
    """ارجاع از کوکی‌ها: اول chg_fm؛ وگرنه کوکیِ کمپینِ nm_insight (nmi_cl) اگر «fm-<کد>» باشد (منبع = link، زمان = اکنون)."""
    ref = parse_ref(cookies.get(REF_COOKIE))
    if ref:
        return ref
    slug = str(cookies.get('nmi_cl') or '')
    if slug.startswith(CAMPAIGN_PREFIX) and _CODE_RE.match(slug[len(CAMPAIGN_PREFIX):]):
        return slug[len(CAMPAIGN_PREFIX):], 'link', int(time.time())
    return None


def on_request_started(sender, environ=None, **kwargs):
    """گیرندهٔ request_started: کوکیِ ارجاعِ همین درخواست را (اگر بود) در ContextVar می‌گذارد. هرگز خطا نمی‌دهد."""
    try:
        raw = (environ or {}).get('HTTP_COOKIE', '')
        if REF_COOKIE not in raw and 'nmi_cl' not in raw:
            _current_ref.set(None)
            return
        jar = SimpleCookie()
        jar.load(raw)
        _current_ref.set(ref_from_cookies({k: m.value for k, m in jar.items()}))
    except Exception:
        _current_ref.set(None)


def on_request_finished(sender, **kwargs):
    """گیرندهٔ request_finished: ارجاعِ درخواستِ قبلی پاک می‌شود تا به درخواستِ بعدیِ همان کارگر نرسد."""
    _current_ref.set(None)


def current_ref():
    """ارجاعِ درخواستِ جاری (کد، منبع، زمان) یا None."""
    return _current_ref.get()


# ---------------------------------------------------------------- لینکِ کمپین (nm_insight)
def insight_installed():
    """آیا nm_insight در این اجرا فعال است؟ (کلیدِ CHAGHER_INSIGHT=0 آن را از INSTALLED_APPS برمی‌دارد)"""
    from django.apps import apps
    return apps.is_installed('nm_insight')


def ensure_campaign(marketer):
    """لینکِ کمپینِ nm_insight ِ بازاریاب را می‌سازد/به‌روز می‌کند (نامک fm-<کد>، مقصد /m/<کد>/، UTM ِ field/marketer). خروجی: نامک یا ''."""
    if not insight_installed():
        return ''
    try:
        from nm_insight.models import CampaignLink
        slug = CAMPAIGN_PREFIX + marketer.code
        defaults = {'name': 'بازاریابِ میدانی: %s' % marketer.full_name, 'target_url': marketer.referral_path(), 'channel': 'other',
                    'utm_source': 'field', 'utm_medium': 'marketer', 'utm_campaign': slug, 'utm_content': marketer.code,
                    'is_active': marketer.is_active,
                    'notes': 'ساخته‌شده خودکار برای بازاریابِ میدانی #%s؛ ویرایشِ دستی با ذخیرهٔ بعدیِ بازاریاب بازنویسی می‌شود.' % marketer.pk}
        CampaignLink.objects.update_or_create(slug=slug, defaults=defaults)
        if marketer.campaign_slug != slug:
            if marketer.campaign_slug and marketer.campaign_slug != slug:
                CampaignLink.objects.filter(slug=marketer.campaign_slug).update(is_active=False)
            FieldMarketer.objects.filter(pk=marketer.pk).update(campaign_slug=slug)
            marketer.campaign_slug = slug
        return slug
    except Exception:
        log.exception('field_marketing: ساختِ لینکِ کمپین نشد')
        return ''


def public_base(request=None):
    """آدرسِ پایهٔ عمومیِ سایت (https://chagher.ir) از تنظیمات؛ اگر نبود از خودِ درخواست."""
    base = getattr(settings, 'PUBLIC_BASE_URL', '') or ''
    if not base and request is not None:
        base = request.build_absolute_uri('/')
    return (base or 'https://chagher.ir').rstrip('/')


def share_url(marketer, request=None, qr=False):
    """لینکِ رسمیِ اشتراکِ بازاریاب: /go/fm-<کد>/ (کمپینِ nm_insight) یا اگر نصب نیست /m/<کد>/؛ برای QR با ?via=qr."""
    if marketer.campaign_slug and insight_installed():
        path = '/go/%s/' % marketer.campaign_slug
    else:
        path = marketer.referral_path()
    return public_base(request) + path + ('?via=qr' if qr else '')


# ---------------------------------------------------------------- انتساب
def _actor(created_by):
    """نوعِ انجام‌دهنده برای دفترِ تغییرات از روی «ثبت‌کننده»."""
    return {'marketer': 'marketer', 'owner': 'owner'}.get(created_by, 'system')


def link(row, user, *, new_signup, actor_kind='system', actor_label='', request=None):
    """پروندهٔ پذیرفتهٔ row را به حسابِ چغرِ user وصل می‌کند: زمانِ انتساب، «کمیسیون از» (ثبت‌نام یا اکنون)، وضعیت ⇒ ثبت‌نام کرد، و دستمزدِ جذب."""
    from . import earnings
    now = timezone.now()
    row.user = user
    row.attributed_at = now
    if row.commission_from is None:
        row.commission_from = user.date_joined if new_signup else now
    old_status = row.status
    if row.status in ('lead', 'contacted', 'interested'):
        row.status = 'signed_up'
    if not row.full_name:
        row.full_name = (('%s %s' % (user.first_name or '', user.last_name or '')).strip())[:120]
    if not row.gym_name and getattr(user, 'gym_name', None):
        row.gym_name = user.gym_name[:150]
    if not row.phone:
        row.phone = user.phone_number
    row.save()
    changelog.record(actor_kind=actor_kind, actor_label=actor_label, customer=row, action='link', field='user',
                     old='', new='حسابِ چغر #%s (%s)' % (user.pk, 'ثبت‌نامِ تازه' if new_signup else 'کاربرِ قبلی'), request=request)
    if old_status != row.status:
        changelog.record(actor_kind='system', customer=row, action='status', field='status',
                         old=dict(FieldCustomer.STATUS_CHOICES).get(old_status), new=row.get_status_display(), request=request)
    earnings.on_customer_linked(row)
    return row


def claim(marketer, phone, *, user=None, source='manual', created_by='marketer', data=None, new_signup=False, request=None,
          actor_label=''):
    """یک مشتری را برای بازاریاب ثبت/ادعا می‌کند و قاعده‌های تعارض را اجرا می‌کند.

    ورودی: بازاریاب، شماره (هر شکلی)، کاربرِ چغر (اگر معلوم است)، منبع (link/qr/manual/owner)، ثبت‌کننده، data (فیلدهای پرونده)،
    new_signup=True یعنی کاربر همین حالا (پس از کلیک/سرنخ) ثبت‌نام کرده است.
    خروجی: (پرونده، نتیجه) که نتیجه یکی از 'accepted' (پذیرفته)، 'exists' (همین بازاریاب از قبل داشت)، 'conflict' (به صفِ تعارض رفت).
    """
    User = get_user_model()
    phone = normalize_phone(phone) or (normalize_phone(user.phone_number) if user is not None else '')
    if user is None and phone:
        user = User.objects.filter(phone_number=phone).first()
    data = dict(data or {})
    with transaction.atomic():
        own = FieldCustomer.objects.select_for_update().filter(marketer=marketer, phone=phone).first() if phone else None
        if own is None and user is not None:
            own = FieldCustomer.objects.filter(marketer=marketer, user=user).first()
        if own is not None:
            if (user is not None and own.user_id is None and own.is_accepted
                    and not FieldCustomer.objects.filter(user=user, claim_state=FieldCustomer.CLAIM_ACCEPTED).exists()):
                if new_signup:
                    link(own, user, new_signup=True, request=request)
                else:
                    # chgfield2: پیش‌تر این‌جا هم بی‌درنگ link می‌شد؛ بازاریابی که اجازهٔ ویرایشِ شماره داشت، شمارهٔ سرنخِ خودش را به شمارهٔ
                    # یک کاربرِ قدیمیِ چغر عوض می‌کرد و با «مشتریِ تازه» همان شماره، کاربر را بی‌بررسیِ مالک (و با دستمزدِ جذب) می‌گرفت.
                    # حالا همان قاعدهٔ پروندهٔ تازه: کاربرِ موجود ⇒ صفِ تعارض (existing_user) تا تصمیمِ مالک.
                    send_to_review(own, user, kind='existing_user', actor_kind=_actor(created_by), actor_label=actor_label,
                                   request=request)
            return own, 'exists'
        rivals = FieldCustomer.objects.filter(claim_state__in=_ACTIVE_CLAIMS).exclude(marketer=marketer)
        rivals = rivals.filter(Q(phone=phone) | Q(user=user)) if user is not None else rivals.filter(phone=phone)
        rivals = list(rivals) if (phone or user is not None) else []
        holder = next((r for r in rivals if r.is_accepted), None)
        row = FieldCustomer(marketer=marketer, phone=phone, source=source, created_by=created_by, **data)
        kind = None
        if rivals:
            kind = 'already_attributed' if (holder is not None and holder.user_id) else 'two_marketers'
        elif user is not None and not new_signup:
            kind = 'existing_user'
        if kind:
            row.claim_state = FieldCustomer.CLAIM_PENDING
            row.user = user
            row.fee_eligible = new_signup
            row.save()
            # chgfield2: همان ردیفِ «ساختِ پرونده» که پروندهٔ پذیرفته هم دارد (بازاریاب از تاریخچه نفهمد شماره مالِ کیست؛ مالک ردیفِ «claim» را هم می‌بیند)
            changelog.record(actor_kind=_actor(created_by), actor_label=actor_label, customer=row, action='create', field='',
                             field_label='ساختِ پرونده', new=row.get_source_display(), request=request)
            conflict = AttributionConflict.objects.create(claimant=row, holder=holder, user=user, phone=phone, kind=kind,
                                                          grant_fee=new_signup)
            changelog.record(actor_kind=_actor(created_by), actor_label=actor_label, customer=row, action='claim', field='claim_state',
                             old='', new='در انتظارِ تصمیمِ مالک (%s)' % conflict.get_kind_display(), request=request)
            return row, 'conflict'
        row.claim_state = FieldCustomer.CLAIM_ACCEPTED
        if user is not None:
            row.save()
            changelog.record(actor_kind=_actor(created_by), actor_label=actor_label, customer=row, action='create', field='',
                             field_label='ساختِ پرونده', new=row.get_source_display(), request=request)
            link(row, user, new_signup=True, request=request)
        else:
            row.save()
            changelog.record(actor_kind=_actor(created_by), actor_label=actor_label, customer=row, action='create', field='',
                             field_label='ساختِ پرونده', new=row.get_source_display(), request=request)
        return row, 'accepted'


def send_to_review(row, user, *, kind, holder=None, actor_kind='system', actor_label='', request=None, reason=''):
    """پروندهٔ row ِ همین بازاریاب را به صفِ تعارض می‌فرستد (chgfield2): وضعیتِ انتساب ⇒ «در انتظار»، کاربرِ مورد ادعا روی پرونده
    (فقط برای مالک)، بی‌دستمزدِ جذب تا مالک خلافش را بخواهد (grant_fee=False)، و یک ردیفِ AttributionConflict ِ باز.

    ورودی: row (FieldCustomer)، user (کاربرِ چغر یا None برای «دو بازاریاب»)، kind (existing_user/two_marketers/already_attributed)،
    holder (پروندهٔ رقیب اگر هست)، انجام‌دهنده و request برای دفترِ تغییرات، reason (توضیحِ کوتاهِ علت، مثلاً «تغییرِ شماره»).
    خروجی: AttributionConflict. اثرِ جانبی: ذخیرهٔ پرونده و ردیفِ دفترِ تغییرات (action=claim؛ در پنلِ بازاریاب نشان داده نمی‌شود)."""
    old = row.get_claim_state_display()
    row.claim_state = FieldCustomer.CLAIM_PENDING
    row.user = user
    row.fee_eligible = False
    row.save(update_fields=['claim_state', 'user', 'fee_eligible', 'updated_at'])
    conflict = AttributionConflict.objects.create(claimant=row, holder=holder, user=user, phone=row.phone, kind=kind, grant_fee=False,
                                                  owner_note=reason[:500])
    changelog.record(actor_kind=actor_kind, actor_label=actor_label, customer=row, action='claim', field='claim_state', old=old,
                     new='در انتظارِ تصمیمِ مالک (%s)%s' % (conflict.get_kind_display(), (' · ' + reason) if reason else ''),
                     request=request)
    return conflict


def _reopen_as_lead(row, *, actor_label='', request=None):
    """پروندهٔ «در انتظار» ای که بازاریاب شماره‌اش را عوض کرد (chgfield2): تعارض‌های بازش (دربارهٔ شمارهٔ قبلی) «بسته» و خودِ پرونده
    سرنخِ پذیرفتهٔ بی‌حساب می‌شود (user=None، دستمزدِ جذب = پیش‌فرضِ مدل). ورودی: row. اثرِ جانبی: ذخیره + ردیفِ action=claim ِ دفتر."""
    AttributionConflict.objects.filter(claimant=row, status='open').update(
        status='closed', decided_at=timezone.now(), decided_by='تغییرِ شماره به دستِ بازاریاب')
    old = row.get_claim_state_display()
    row.claim_state = FieldCustomer.CLAIM_ACCEPTED
    row.user = None
    row.fee_eligible = FieldCustomer._meta.get_field('fee_eligible').default
    row.save(update_fields=['claim_state', 'user', 'fee_eligible', 'updated_at'])
    changelog.record(actor_kind='marketer', actor_label=actor_label, customer=row, action='claim', field='claim_state', old=old,
                     new='تعارضِ قبلی بسته شد (شماره عوض شد)؛ بررسیِ دوباره با شمارهٔ تازه', request=request)


def review_phone_change(row, *, actor_label='', request=None):
    """پس از تغییرِ شمارهٔ یک پرونده به دستِ بازاریاب (chgfield2): اگر شمارهٔ تازه مالِ یک کاربرِ موجودِ چغر است یا بازاریابِ دیگری
    پرونده‌ای فعال با همان شماره/کاربر دارد، پرونده هرگز خودکار وصل نمی‌شود و به همان صفِ تعارض (AttributionConflict) می‌رود.

    پروندهٔ «پذیرفته» ِ بی‌حساب بررسی می‌شود (پروندهٔ وصل‌شده با کاربرش شناخته می‌شود و شماره‌اش انتساب را عوض نمی‌کند).
    پروندهٔ «در انتظار»: تعارض‌های بازش دربارهٔ شمارهٔ قبلی بودند و کهنه شده‌اند ⇒ «بسته» می‌شوند (تصمیم‌گیرنده: «تغییرِ شماره به دستِ
    بازاریاب»)، پرونده به سرنخِ بی‌حسابِ پذیرفته برمی‌گردد و همان بررسی برای شمارهٔ تازه انجام می‌شود (شمارهٔ آزاد ⇒ سرنخِ عادی؛
    کاربرِ موجود/مشتریِ دیگران ⇒ تعارضِ تازه). همهٔ این ردیف‌ها action=claim دارند و در پنلِ بازاریاب دیده نمی‌شوند (خنثی).
    خروجی: AttributionConflict ِ ساخته‌شده یا None. هیچ پیامی به کسی فرستاده نمی‌شود."""
    if not row.phone or row.claim_state == FieldCustomer.CLAIM_REJECTED:
        return None
    if row.claim_state == FieldCustomer.CLAIM_PENDING:
        _reopen_as_lead(row, actor_label=actor_label, request=request)
    if row.user_id is not None or not row.is_accepted:
        return None
    User = get_user_model()
    user = User.objects.filter(phone_number=row.phone).first()
    rivals = FieldCustomer.objects.filter(claim_state__in=_ACTIVE_CLAIMS).exclude(marketer=row.marketer)
    rivals = list(rivals.filter(Q(phone=row.phone) | Q(user=user)) if user is not None else rivals.filter(phone=row.phone))
    if user is None and not rivals:
        return None
    holder = next((r for r in rivals if r.is_accepted), None)
    if rivals:
        kind = 'already_attributed' if (holder is not None and holder.user_id) else 'two_marketers'
    else:
        kind = 'existing_user'
    return send_to_review(row, user, kind=kind, holder=holder, actor_kind='marketer', actor_label=actor_label, request=request,
                          reason='شمارهٔ پرونده را بازاریاب عوض کرد')


def _void_unpaid(row, reason):
    """درآمدهای پرداخت‌نشدهٔ یک پرونده را باطل می‌کند (وقتی مشتری از بازاریاب گرفته می‌شود)؛ پرداخت‌شده‌ها دست نمی‌خورند."""
    EarningEntry.objects.filter(customer=row, status__in=('pending', 'approved')).update(status='void', note=reason[:250])


def award(conflict, *, by_label='', request=None):
    """تصمیمِ مالک: مشتری به مدعی می‌رسد؛ پرونده‌های رقیب «رد» و تعارض‌های مرتبطِ دیگر «بسته» می‌شوند. خروجی: پروندهٔ برنده."""
    with transaction.atomic():
        c = AttributionConflict.objects.select_for_update().get(pk=conflict.pk)
        if c.status != 'open':
            return c.claimant
        win = c.claimant
        q = Q(phone=win.phone) if win.phone else Q(pk__in=[])
        if c.user_id:
            q |= Q(user_id=c.user_id)
        for r in FieldCustomer.objects.filter(q, claim_state__in=_ACTIVE_CLAIMS).exclude(pk=win.pk):
            old = r.get_claim_state_display()
            r.claim_state = FieldCustomer.CLAIM_REJECTED
            r.save(update_fields=['claim_state', 'updated_at'])
            _void_unpaid(r, 'مشتری با تصمیمِ مالک به بازاریابِ دیگری رسید')
            changelog.record(actor_kind='owner', actor_label=by_label, customer=r, action='decide', field='claim_state',
                             old=old, new='رد شد (به بازاریابِ دیگری رسید)', request=request)
        same = Q(claimant__phone=win.phone) if win.phone else Q(pk__in=[])
        if c.user_id:
            same |= Q(user_id=c.user_id)
        AttributionConflict.objects.filter(same, status='open').exclude(pk=c.pk).update(status='closed', decided_at=timezone.now(),
                                                                                         decided_by=by_label[:120])
        win.claim_state = FieldCustomer.CLAIM_ACCEPTED
        win.fee_eligible = c.grant_fee
        win.save(update_fields=['claim_state', 'fee_eligible', 'updated_at'])
        changelog.record(actor_kind='owner', actor_label=by_label, customer=win, action='decide', field='claim_state',
                         old='در انتظارِ تصمیمِ مالک', new='پذیرفته', request=request)
        if c.user_id and win.attributed_at is None:
            link(win, c.user, new_signup=(c.kind != 'existing_user'), actor_kind='owner', actor_label=by_label, request=request)
        elif win.user_id:
            from . import earnings
            earnings.on_customer_linked(win)
        c.status, c.decided_at, c.decided_by = 'awarded', timezone.now(), by_label[:120]
        c.save(update_fields=['status', 'decided_at', 'decided_by'])
        return win


def reject(conflict, *, by_label='', request=None):
    """تصمیمِ مالک: ادعای مدعی رد می‌شود؛ اگر پروندهٔ موجود سرنخِ بی‌حساب است و کاربرِ تازه‌ای هست، به همان وصل می‌شود."""
    with transaction.atomic():
        c = AttributionConflict.objects.select_for_update().get(pk=conflict.pk)
        if c.status != 'open':
            return None
        claimant = c.claimant
        claimant.claim_state = FieldCustomer.CLAIM_REJECTED
        claimant.save(update_fields=['claim_state', 'updated_at'])
        _void_unpaid(claimant, 'ادعا با تصمیمِ مالک رد شد')
        changelog.record(actor_kind='owner', actor_label=by_label, customer=claimant, action='decide', field='claim_state',
                         old='در انتظارِ تصمیمِ مالک', new='رد شد', request=request)
        holder = c.holder
        if (holder is not None and holder.is_accepted and holder.user_id is None and c.user_id
                and not FieldCustomer.objects.filter(user_id=c.user_id, claim_state=FieldCustomer.CLAIM_ACCEPTED).exists()):
            link(holder, c.user, new_signup=(c.kind != 'existing_user'), actor_kind='owner', actor_label=by_label, request=request)
        c.status, c.decided_at, c.decided_by = 'rejected', timezone.now(), by_label[:120]
        c.save(update_fields=['status', 'decided_at', 'decided_by'])
        return holder


# ---------------------------------------------------------------- رویدادهای کاربر
def marketer_for_code(code):
    """بازاریابِ فعال با این کدِ ارجاع یا None."""
    if not code or not _CODE_RE.match(code):
        return None
    return FieldMarketer.objects.filter(code=code, is_active=True).first()


def on_user_created(user_id, ref):
    """پس از commit ِ ساختِ کاربرِ تازهٔ چغر: با ارجاعِ همان درخواست (اگر بود) یا با تطبیقِ شماره، به بازاریاب انتساب می‌دهد."""
    User = get_user_model()
    user = User.objects.filter(pk=user_id).first()
    if user is None:
        return None
    if FieldCustomer.objects.filter(user=user, claim_state__in=_ACTIVE_CLAIMS).exists():
        return None
    marketer = marketer_for_code(ref[0]) if ref else None
    if marketer is not None:
        return claim(marketer, user.phone_number, user=user, source=ref[1], created_by='system', new_signup=True)[0]
    phone = normalize_phone(user.phone_number)
    lead = (FieldCustomer.objects.filter(phone=phone, claim_state=FieldCustomer.CLAIM_ACCEPTED, user__isnull=True, marketer__is_active=True)
            .order_by('created_at').first()) if phone else None
    if lead is not None:
        try:
            with transaction.atomic():
                return link(lead, user, new_signup=True)
        except IntegrityError:
            return None
    return None


def on_login(request, user):
    """هنگامِ ورودِ کاربرِ چغر: اگر مرورگر کوکیِ ارجاع دارد، کاربر هنوز بازاریاب ندارد و «پس از کلیک» ثبت‌نام کرده، انتساب می‌گیرد."""
    ref = ref_from_cookies(getattr(request, 'COOKIES', {}) or {})
    if not ref or FieldCustomer.objects.filter(user=user, claim_state__in=_ACTIVE_CLAIMS).exists():
        return None
    marketer = marketer_for_code(ref[0])
    if marketer is None:
        return None
    clicked = datetime.fromtimestamp(ref[2], tz=dt_timezone.utc)
    if not (clicked - timedelta(minutes=5) <= user.date_joined <= clicked + REF_WINDOW):
        return None
    return claim(marketer, user.phone_number, user=user, source=ref[1], created_by='system', new_signup=True, request=request)[0]


def sweep(limit=500):
    """انتسابِ دیرهنگام از دادهٔ nm_insight: کاربرانی که اولین کمپینشان لینکِ یک بازاریاب بوده و پس از آن کلیک ثبت‌نام کرده‌اند. خروجی: تعدادِ انتساب‌ها."""
    if not insight_installed():
        return 0
    from nm_insight.models import CampaignLink, Session, Visitor
    by_slug = {m.campaign_slug: m for m in FieldMarketer.objects.filter(is_active=True).exclude(campaign_slug='')}
    if not by_slug:
        return 0
    links = {c.pk: by_slug[c.slug] for c in CampaignLink.objects.filter(slug__in=list(by_slug))}
    if not links:
        return 0
    taken = FieldCustomer.objects.filter(claim_state__in=_ACTIVE_CLAIMS, user__isnull=False).values('user_id')
    rows = (Visitor.objects.filter(user__isnull=False, first_campaign_id__in=list(links), is_bot=False).exclude(user_id__in=taken)
            .values_list('user_id', 'first_campaign_id').order_by('first_seen')[:limit])
    User = get_user_model()
    done, seen = 0, set()
    for uid, cid in rows:
        if uid in seen:
            continue
        seen.add(uid)
        user = User.objects.filter(pk=uid).first()
        if user is None:
            continue
        sess = Session.objects.filter(campaign_id=cid, is_bot=False).filter(Q(user_id=uid) | Q(visitor__user_id=uid))
        touch = sess.aggregate(t=Min('started_at'))['t']
        if touch is None or not (touch - timedelta(minutes=5) <= user.date_joined <= touch + REF_WINDOW):
            continue
        source = 'qr' if sess.filter(source__utm_medium='qr').exists() else 'link'
        try:
            claim(links[cid], user.phone_number, user=user, source=source, created_by='system', new_signup=True)
            done += 1
        except Exception:
            log.exception('field_marketing: انتسابِ دیرهنگامِ کاربر %s نشد', uid)
    return done


def maybe_sweep(every=300):
    """sweep را حداکثر هر every ثانیه یک بار اجرا می‌کند (برای صدا زدن در صفحه‌های پنل و ادمین)؛ خطا را می‌بلعد."""
    try:
        if cache.add('fm:sweep:lock', 1, every):
            return sweep()
    except Exception:
        log.exception('field_marketing: sweep خطا داد')
    return 0
