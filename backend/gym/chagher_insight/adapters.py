"""آداپتورهای چغر برای nm_insight: شناساییِ کاربر از درخواست (بدون دیتابیس)، برچسبِ کاربر، «پیام نده» و پیامکِ یادآوری (پیش‌فرض خاموش).

مسیرِ این توابع در settings_server.py در NM_INSIGHT نوشته شده (USER_RESOLVER، OPTOUT_CHECKER، SMS_ADAPTER).
تلگرام و ایمیل آداپتور ندارند: تلگرام با نشانیِ پروکسی در ادمین (پیش‌فرض خاموش)؛ چغر سرویسِ ایمیل ندارد.
"""
import logging
import re

from django.utils.functional import LazyObject, empty

from . import conf

log = logging.getLogger('chagher_insight')

_PHONE_RE = re.compile(r'^09\d{9}$')
_TYPE_FA = {'coach': 'مربی', 'gym_client': 'ورزشکار باشگاه', 'personal': 'کاربر شخصی'}


def label_for(pk, phone='', account_type=''):
    """برچسبِ کاربر در گزارش‌ها، بر پایهٔ تنظیمِ USER_LABEL: phone | masked | id."""
    mode = conf.get('USER_LABEL')
    phone = str(phone or '')
    if mode == 'id':
        return 'کاربر %s' % pk
    if mode == 'masked' and len(phone) >= 8:
        return '%s•••%s' % (phone[:4], phone[-4:])
    return phone or 'کاربر %s' % pk


class LabelUser:
    """کاربرِ سبک (شناسه + برچسب) برای nm_insight.tracking.track(user=…) وقتی شیءِ واقعیِ کاربر در دست نیست (مثلاً از پاسخِ API)."""

    def __init__(self, pk, phone='', account_type=''):
        """شناسه، شماره و نوعِ حساب را نگه می‌دارد."""
        self.pk = pk
        self.phone = phone
        self.account_type = account_type

    def get_username(self):
        """برچسبِ نمایشیِ کاربر (همان که nm_insight به‌عنوان user_label می‌نویسد)."""
        return label_for(self.pk, self.phone, self.account_type)


def resolve_user(request):
    """USER_RESOLVER: (شناسه، برچسب) کاربرِ واردشده یا None؛ هرگز به دیتابیس نمی‌رود.

    کاربرِ DRF (توکن) بعد از اجرای ویو روی همین درخواست گذاشته می‌شود؛ نشستِ جنگو فقط وقتی خوانده می‌شود که
    قبلاً ارزیابی شده باشد (وگرنه خواندنِ نشست یک کوئری می‌زد).
    """
    u = request.__dict__.get('user')
    if u is None:
        return None
    if isinstance(u, LazyObject):
        if u._wrapped is empty:
            u = request.__dict__.get('_cached_user')
            if u is None:
                return None
        else:
            u = u._wrapped
    if not getattr(u, 'is_authenticated', False):
        return None
    return u.pk, label_for(u.pk, getattr(u, 'phone_number', ''), getattr(u, 'account_type', ''))


def optout_checker(user_id):
    """OPTOUT_CHECKER: True یعنی «به این کاربر پیام نده» (حسابِ غیرفعال/کارمند، ورزشکارِ باشگاه با شمارهٔ ساختگی، شمارهٔ نامعتبر، کاربرِ ناموجود، یا لغوِ پیامکِ تبلیغاتی)."""
    from app.models import CustomUser
    from app.models_sms import opted_out
    row = (CustomUser.objects.filter(pk=user_id)
           .values('is_active', 'is_staff', 'account_type', 'phone_number').first())
    if not row:
        return True
    if not row['is_active'] or row['is_staff'] or row['account_type'] == CustomUser.ACCOUNT_TYPE_GYM_CLIENT:
        return True
    phone = row['phone_number'] or ''
    return not _PHONE_RE.match(phone) or bool(opted_out([phone]))          # chgsms: لغوِ پیامکِ تبلیغاتی


def sms_adapter(user_id, text, **ctx):
    """SMS_ADAPTER: پیامکِ یادآوریِ سبدِ رهاشده را در صفِ SMSOutbox می‌گذارد؛ True اگر صف شد. پیش‌فرض خاموش.

    ⚠ گیت‌وی (گوشیِ فرستنده) فقط «شماره + کدِ کوتاه (تا ۱۰ نویسه)» می‌گیرد و متنِ پیامک را قالبِ خودِ گوشی می‌سازد
    (فیلدِ smsTemplate در اپِ گوشی). پس متنِ آزادِ قانونِ یادآوری از این راه نمی‌رسد؛ فقط «کد» (CHAGHER_INSIGHT['SMS_CODE'])
    صف می‌شود. تا مالک دو شرطِ SMS_OUTBOX=True و SMS_CODE را ننویسد، این تابع هیچ‌چیز نمی‌فرستد (False برمی‌گرداند).
    """
    if not conf.get('SMS_OUTBOX'):
        log.info('یادآوریِ پیامکی صف نشد: CHAGHER_INSIGHT[SMS_OUTBOX] خاموش است')
        return False
    code = str(conf.get('SMS_CODE') or '').strip()[:10]
    if not code:
        log.warning('یادآوریِ پیامکی صف نشد: CHAGHER_INSIGHT[SMS_CODE] خالی است')
        return False
    from app.models import CustomUser, SMSOutbox
    phone = (CustomUser.objects.filter(pk=user_id, is_active=True)
             .values_list('phone_number', flat=True).first())
    if not phone or not _PHONE_RE.match(phone):
        return False
    SMSOutbox.enqueue(phone, code, purpose='reminder', ttl_seconds=int(conf.get('SMS_TTL_SECONDS')))
    return True
