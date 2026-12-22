# -*- coding: utf-8 -*-
"""لایهٔ انتخابِ روشِ «کدِ ورود»: روشِ قبلی (صفِ SMSOutbox و برنامهٔ گوشی، یا سرویسِ SMSConfig) یا sms.ir، طبقِ SMSSettings ِ ادمین.

  send_registration_code ⇒ از sms_hook.queue_registration_code صدا زده می‌شود.
  send_reset_code        ⇒ از PasswordResetRequestView، در نخِ جدا (تا زمانِ پاسخ لو ندهد شماره حساب دارد یا نه).
سقف‌های نرخ، یک‌بارمصرف‌بودن و ۵ حدس در otp_guard/sms_hook/PasswordResetOTP همان‌اند که بودند؛ این فایل فقط راهِ رسیدنِ پیامک را عوض می‌کند.
وقتی sms.ir انتخاب شده، کد در صفِ گوشی **نمی‌رود** مگر گزینهٔ «اگر sms.ir نشد…» روشن باشد و ارسال شکست بخورد. خودِ کد هیچ‌جا لاگ نمی‌شود.
"""
import logging
import threading
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from .models_sms import METHOD_SMSIR, SMSProviderLog, SMSSettings
from .otp_guard import mask_phone, note_send_failed
from .sms_text import parts
from .smsir import TEMPLATE_APPROVED, TEMPLATE_FA, SmsIrClient, SmsIrError

logger = logging.getLogger(__name__)

_DOWN_KEY = 'smsir:otp-down'
_DOWN_SECONDS = 60
UNAVAILABLE = 'فرستادنِ پیامک الان ممکن نیست؛ چند دقیقهٔ دیگر دوباره امتحان کنید.'
_USER_MESSAGES = {
    104: 'این شمارهٔ موبایل درست نیست؛ آن را بررسی کنید.',
    115: 'پیامک به این شماره ممکن نیست (شماره در فهرستِ سیاهِ پیامک است)؛ با پشتیبانیِ چغر تماس بگیرید.',
}
UNCERTAIN = 'پاسخِ سامانهٔ پیامک نرسید. اگر تا یک دقیقهٔ دیگر کد نیامد، دوباره درخواست کنید.'


class SMSSendError(Exception):
    """کد فرستاده نشد؛ message پیامِ فارسیِ قابلِ نمایش به کاربر است (بی‌جزئیاتِ حساب)."""

    def __init__(self, message):
        """پیام را نگه می‌دارد."""
        super().__init__(message)
        self.message = message


def otp_via_smsir(phone):
    """آیا کدِ این شماره باید با sms.ir برود؟ شماره‌های آزمون (SMS_TEST_PHONE_PREFIX) هیچ‌وقت به sms.ir نمی‌روند."""
    from .sms_gateway import test_phone_prefix
    prefix = test_phone_prefix()
    if prefix and str(phone).startswith(prefix):
        return False
    return SMSSettings.get_solo().otp_method == METHOD_SMSIR


def _enqueue_phone(phone, code, purpose, ttl):
    """کد را در صفِ برنامهٔ گوشی (SMSOutbox) می‌گذارد؛ همان رفتارِ قبلی."""
    from .models import SMSOutbox
    return SMSOutbox.enqueue(phone, code, purpose=purpose, ttl_seconds=ttl)


def _log(kind, phone, asked, **values):
    """یک ردیفِ گزارشِ sms.ir با شمارهٔ ماسک‌شده؛ خطای ثبت کارِ اصلی را خراب نمی‌کند.

    asked: زمانِ پیش از درخواست به sms.ir؛ همان created_at ِ ردیف می‌شود، پس «زمانِ رسیدنِ کد» معطلیِ پاسخِ sms.ir را هم دارد."""
    try:
        SMSProviderLog.objects.create(kind=kind, phone=mask_phone(phone), created_at=asked, **values)
    except Exception as exc:  # noqa: BLE001 — گزارش نباید ورودِ کاربر را بشکند
        logger.error('گزارشِ sms.ir ثبت نشد (%s)', type(exc).__name__)


def _error_state(exc):
    """حالتِ ردیفِ گزارش از روی خطا: نامعلوم، فهرستِ سیاه (۱۱۵) یا ناموفق."""
    return SMSProviderLog.UNCERTAIN if exc.uncertain else SMSProviderLog.BLACKLIST if exc.status == 115 else SMSProviderLog.FAILED


def _first_poll(message_id):
    """فیلدهای ردیفِ پذیرفته‌شده: حالتِ «فرستاده شد» و اولین زمانِ پرسیدنِ تحویل (بی‌شناسه ⇒ پرسیده نمی‌شود)."""
    from .sms_bulk import POLL_MINUTES
    return {'state': SMSProviderLog.SENT,
            'next_poll_at': timezone.now() + timedelta(minutes=POLL_MINUTES[0]) if message_id else None}


def _send_smsir(phone, code, kind, ttl):
    """کد را با قالبِ verify می‌فرستد؛ شکست ⇒ ثبت برای مالک، بعد برنامهٔ گوشی (اگر گزینه‌اش روشن است) یا SMSSendError."""
    st, asked = SMSSettings.get_solo(), timezone.now()
    try:
        problem = st.otp_problem()
        if problem:
            raise SmsIrError(problem, account=True)
        res = st.client().verify(phone, st.verify_template_id, {st.verify_param.strip(): code})
    except SmsIrError as exc:
        st.note_error(exc.message)
        if st.fallback_to_phone:
            _enqueue_phone(phone, code, kind, ttl)
            _log(kind, phone, asked, ok=False, fallback=True, status_code=exc.status, error=exc.message, state=_error_state(exc))
            return
        _log(kind, phone, asked, ok=False, status_code=exc.status, error=exc.message, state=_error_state(exc))
        note_send_failed(phone, 'reset' if kind == 'password_reset' else 'register')
        message = _USER_MESSAGES.get(exc.status) or (UNCERTAIN if exc.uncertain else UNAVAILABLE)
        if exc.status not in _USER_MESSAGES:
            cache.set(_DOWN_KEY, message, _DOWN_SECONDS)
        raise SMSSendError(message) from None
    cache.delete(_DOWN_KEY)
    st.note_ok(res['cost'])
    _log(kind, phone, asked, ok=True, status_code=1, message_id=res['message_id'], cost=res['cost'], **_first_poll(res['message_id']))


def send_registration_code(phone, code, ttl):
    """کدِ ثبت‌نام با روشِ انتخاب‌شده. خروجی: ردیفِ صف (روشِ قبلی) یا None (sms.ir)؛ شکستِ sms.ir ⇒ SMSSendError."""
    if not otp_via_smsir(phone):
        return _enqueue_phone(phone, code, 'register', ttl)
    return _send_smsir(phone, code, 'register', ttl)


def reset_unavailable():
    """اگر sms.ir انتخاب شده و کار نمی‌کند (تنظیمِ ناقص یا شکستِ همین یک دقیقه)، پیامِ فارسی؛ وگرنه ''.

    پیش از نگاه‌کردن به وجودِ حساب و برای همهٔ شماره‌ها یکسان صدا زده می‌شود، پس چیزی دربارهٔ وجودِ حساب لو نمی‌دهد."""
    st = SMSSettings.get_solo()
    if st.otp_method != METHOD_SMSIR or st.fallback_to_phone:
        return ''
    if st.otp_problem():
        st.note_error(st.otp_problem())
        return UNAVAILABLE
    return cache.get(_DOWN_KEY) or ''


def send_reset_code(phone, code, ttl):
    """کدِ فراموشیِ رمز را با sms.ir در نخِ جدا می‌فرستد و بی‌درنگ برمی‌گردد (settings.SMS_RESET_ASYNC=False ⇒ همان‌جا؛ برای آزمون)."""
    def work():
        """ارسال؛ شکست برای مالک ثبت شده و کاربر در درخواستِ بعدی پیامِ روشن می‌بیند."""
        try:
            _send_smsir(phone, code, 'password_reset', ttl)
        except SMSSendError:
            pass

    if not getattr(settings, 'SMS_RESET_ASYNC', True):
        return work()

    def threaded():
        """همان کار در نخِ جدا؛ اتصالِ دیتابیسِ نخ در پایان بسته می‌شود."""
        from django.db import connection
        try:
            work()
        except Exception as exc:  # noqa: BLE001 — نخ نباید بی‌صدا بمیرد
            logger.error('ارسالِ کدِ فراموشیِ رمز نشد (%s)', type(exc).__name__)
        finally:
            connection.close()
    threading.Thread(target=threaded, name='sms-reset').start()


# ---------------------------------------------------------------- دکمه‌های ادمین
def read_template(api_key, template_id, param):
    """قالبِ کدِ ورود را از sms.ir می‌خواند (بی‌ارسال) و مقدارِ فیلدهای template_* ِ SMSSettings را برمی‌گرداند.

    template_problem خالی یعنی قالب تأییدشده و پارامترش درست است؛ وگرنه دلیلِ فارسی. هیچ خطایی بالا نمی‌رود و چیزی ذخیره نمی‌شود."""
    out = {'template_checked_id': template_id, 'template_status': None, 'template_title': '', 'template_problem': '',
           'template_checked_at': timezone.now()}
    try:
        t = SmsIrClient(api_key).template(template_id)
    except SmsIrError as exc:
        out['template_problem'] = ('وضعیتِ قالب از sms.ir خوانده نشد؛ چند دقیقهٔ دیگر دوباره امتحان کنید.' if exc.uncertain or exc.retryable
                                   else exc.message)
        return out
    out.update(template_status=t['status'], template_title=t['title'])
    if t['status'] != TEMPLATE_APPROVED:
        out['template_problem'] = 'قالب هنوز قابلِ استفاده نیست: %s%s' % (
            TEMPLATE_FA.get(t['status'], 'وضعیتِ نامعلوم'), ' — دلیل: %s' % t['reason'] if t['reason'] else '')
    elif t['params'] != [param]:
        out['template_problem'] = 'پارامترِ قالب با «نامِ پارامترِ قالب» یکی نیست؛ در sms.ir: %s' % ('، '.join(t['params']) or 'هیچ')
    return out


def test_connection():
    """«آزمایشِ اتصال»: فقط اعتبار، خط‌ها و وضعیتِ قالب را می‌خواند و ذخیره می‌کند (هیچ پیامکی نمی‌رود). خروجی: (اعتبار، خط‌ها)؛ شکست ⇒ SmsIrError."""
    st = SMSSettings.get_solo()
    try:
        client = st.client()
        credit, lines = client.credit(), client.lines()
    except SmsIrError as exc:
        st.note_error(exc.message)
        raise
    values = {'known_lines': lines}
    if st.line_number is None and len(lines) == 1:
        values['line_number'] = lines[0]
    if st.verify_template_id:
        values.update(read_template(st.api_key(), st.verify_template_id, st.verify_param.strip()))
    SMSSettings.objects.filter(pk=st.pk).update(**values)
    st.note_credit(credit)
    st.note_ok()
    cache.delete(_DOWN_KEY)
    return credit, lines


#: متنِ «پیامکِ آزمایشی» از خطِ انبوه؛ هزینهٔ همین پیامک «هزینهٔ هر بخش» را یاد می‌دهد
TEST_TEXT = 'پیامکِ آزمایشیِ چغر'


def send_test(phone, kind):
    """«پیامکِ آزمایشی» به شماره‌ای که مالک نوشته: kind='verify' (قالبِ کد با کدِ نمونهٔ ۱۲۳۴) یا 'bulk' (یک متنِ کوتاه از خط).

    خروجی: دیکشنریِ نتیجه؛ شکست ⇒ SmsIrError. در گزارشِ ارسال ثبت می‌شود؛ نوعِ bulk هزینهٔ هر بخش را هم برای برآوردِ انبوه یاد می‌گیرد."""
    st, asked = SMSSettings.get_solo(), timezone.now()
    try:
        if kind == 'bulk':
            if not st.line_number:
                raise SmsIrError('شمارهٔ خط انتخاب نشده است.', account=True)
            res = st.client().bulk(st.line_number, TEST_TEXT, [phone])
            first = (res['message_ids'] or [None])[0]
            if res['message_ids'] and not first:
                raise SmsIrError('شماره در فهرستِ سیاه است.' if first == 0 else 'شماره یا متن پذیرفته نشد.')
            res['message_id'] = first
        else:
            if st.otp_problem():
                raise SmsIrError(st.otp_problem(), account=True)
            res = st.client().verify(phone, st.verify_template_id, {st.verify_param.strip(): '1234'})
    except SmsIrError as exc:
        st.note_error(exc.message)
        _log('test', phone, asked, ok=False, status_code=exc.status, error=exc.message, state=_error_state(exc))
        raise
    st.note_ok(res['cost'])
    if kind == 'bulk' and res['cost']:
        SMSSettings.objects.filter(pk=st.pk).update(learned_part_cost=(res['cost'] / parts(TEST_TEXT)[0]).quantize(Decimal('0.001')))
    _log('test', phone, asked, ok=True, status_code=1, message_id=res['message_id'], cost=res['cost'], **_first_poll(res['message_id']))
    return res
