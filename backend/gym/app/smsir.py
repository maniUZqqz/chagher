# -*- coding: utf-8 -*-
"""کلاینتِ سادهٔ API ِ sms.ir (نسخهٔ v1) با requests: ورود با هدرِ X-API-KEY، مهلت‌های کوتاه، نگاشتِ فارسیِ کدهای وضعیت و دسته‌بندیِ خطاها.

مرجع: https://sms.ir/rest-api/ (خوانده‌شده در ۲۰۲۶-۱۲-۲۲). فقط چیزهایی که در همان مستند آمده به کار رفته‌اند.
امنیت: کلید فقط در هدر می‌رود (نه در نشانی)، ریدایرکت دنبال نمی‌شود، و هیچ متنِ خطا/لاگی کلید، شماره، کد یا بدنهٔ پاسخ را در خود ندارد.

مهم‌ترین تصمیم: هر خطا می‌گوید «پیامک حتماً نرفته»، یا «معلوم نیست» (SmsIrError.uncertain). مهلتِ خواندن، قطعِ وسطِ راه، HTTP ِ ۵۰۰ و پاسخِ
نامفهوم «معلوم نیست»‌اند و هرگز خودکار دوباره فرستاده نمی‌شوند؛ وصل‌نشدن و سقفِ نرخ (۴۲۹ / کدِ ۲۰) یعنی نرفته و تکرارشان بی‌خطر است.
"""
import logging
from datetime import timezone as _tz
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings

logger = logging.getLogger(__name__)

#: سقفِ گیرنده در هر درخواستِ bulk / likeToLike (مستند)
MAX_BATCH = 100
#: سقفِ طولِ مقدارِ پارامترِ قالبِ verify (کدِ خطای ۱۱۴)
MAX_PARAM = 25
#: بازهٔ مجازِ زمان‌بندی در API (ثانیه): از ۱ ساعت تا ۳۶۵ روز بعد
SCHEDULE_MIN, SCHEDULE_MAX = 3600, 365 * 86400

#: معنیِ فارسیِ هر کدِ وضعیتِ بدنهٔ پاسخ
STATUS_FA = {
    0: 'خطای سامانهٔ sms.ir؛ با پشتیبانیِ sms.ir تماس بگیرید.',
    1: 'موفق',
    10: 'کلیدِ API نامعتبر است.',
    11: 'کلیدِ API در پنلِ sms.ir غیرفعال است.',
    12: 'کلیدِ API فقط برای آی‌پی‌های مشخص باز است و آی‌پیِ سرورِ چغر در آن فهرست نیست.',
    13: 'حسابِ sms.ir غیرفعال است.',
    14: 'حسابِ sms.ir تعلیق شده است.',
    20: 'تعدادِ درخواست‌ها از حدِ مجازِ sms.ir بیشتر شد؛ کمی بعد دوباره.',
    101: 'شمارهٔ خط نامعتبر است.',
    102: 'اعتبارِ حسابِ sms.ir کافی نیست.',
    103: 'متنِ پیامک خالی است.',
    104: 'شمارهٔ موبایلِ گیرنده نادرست است.',
    105: 'بیش از ۱۰۰ شماره در یک درخواست.',
    106: 'بیش از ۱۰۰ متن در یک درخواست.',
    107: 'فهرستِ شماره‌ها خالی است.',
    108: 'فهرستِ متن‌ها خالی است.',
    109: 'زمانِ ارسال نامعتبر است (باید بینِ ۱ ساعت تا ۳۶۵ روزِ بعد باشد).',
    110: 'تعدادِ شماره‌ها و متن‌ها برابر نیست.',
    111: 'شناسهٔ ارسال پیدا نشد.',
    112: 'رکوردی برای حذف نیست.',
    113: 'قالبِ پیامک پیدا نشد؛ شناسهٔ قالب را بررسی کنید.',
    114: 'مقدارِ پارامترِ قالب بیش از ۲۵ نویسه است.',
    115: 'شماره در فهرستِ سیاه است.',
    116: 'نامِ پارامترِ قالب خالی است.',
    117: 'متنِ پیامک تأیید نشده است.',
    118: 'تعدادِ پیام‌ها زیاد است.',
    119: 'قالبِ اختصاصی به ارتقای طرحِ sms.ir نیاز دارد.',
    123: 'خطِ ارسال‌کننده باید در پنلِ sms.ir فعال شود.',
}
#: خطاهایی که مشکلِ حساب/تنظیمات‌اند، نه یک گیرنده: ارسالِ انبوه باید بایستد تا مالک درستش کند
ACCOUNT_CODES = frozenset({10, 11, 12, 13, 14, 101, 102, 103, 109, 113, 116, 117, 118, 119, 123})
#: وضعیتِ تحویلِ هر پیام (deliveryState)
DELIVERY_FA = {1: 'به گوشی رسید', 2: 'به گوشی نرسید', 3: 'در حالِ پردازش در مخابرات', 4: 'به مخابرات نرسید', 5: 'به مخابرات رسید',
               6: 'خطا', 7: 'فهرستِ سیاه'}


#: وضعیتِ بررسیِ قالب (فیلدِ status در GET /templates/{id})؛ فقط ۲ برای verify قابلِ استفاده است
TEMPLATE_APPROVED = 2
TEMPLATE_FA = {1: 'در حالِ بررسیِ کارشناسانِ sms.ir', 2: 'تأییدشده', 3: 'ردشده'}
#: «پیدا نشد» برای قالب: ۱۱۳ در مستند است؛ ۱۲۰ در مستند نیست ولی API ِ واقعی همین را می‌دهد (دیده‌شده در ۲۰۲۶-۱۲-۲۲)
TEMPLATE_MISSING = (113, 120)


class SmsIrError(Exception):
    """خطای sms.ir با پیامِ فارسیِ بی‌راز.

    status: کدِ وضعیتِ بدنه (یا None)؛ http: کدِ HTTP (یا None)؛ uncertain: ممکن است پیامک رفته باشد؛ retryable: حتماً نرفته و تکرار بی‌خطر است؛
    account: مشکل از حساب/تنظیمات است."""

    def __init__(self, message, *, status=None, http=None, uncertain=False, retryable=False, account=False):
        """پیام و ویژگی‌های خطا را نگه می‌دارد."""
        super().__init__(message)
        self.message = message
        self.status, self.http = status, http
        self.uncertain, self.retryable, self.account = uncertain, retryable, account


def status_message(status):
    """متنِ فارسیِ یک کدِ وضعیت؛ کدِ ناشناخته ⇒ متنِ عمومی با همان عدد."""
    return STATUS_FA.get(status, 'خطای ناشناختهٔ sms.ir (کدِ %s).' % status)


def to_decimal(value):
    """عددِ پاسخ ⇒ Decimal یا None."""
    try:
        d = Decimal(str(value))
        return d if d.is_finite() else None
    except (InvalidOperation, ValueError, TypeError):
        return None


def to_int(value):
    """عددِ صحیح یا None (bool و متنِ نامعتبر ⇒ None)."""
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


class SmsIrClient:
    """یک اتصالِ کوتاه‌عمر به API ِ sms.ir با کلیدِ داده‌شده."""

    def __init__(self, api_key, base_url=None, timeout=None):
        """کلید، نشانیِ پایه (پیش‌فرض settings.SMSIR_BASE_URL) و مهلتِ (اتصال، خواندن) را می‌گیرد؛ کلیدِ خالی یا غیرِ ASCII ⇒ SmsIrError."""
        key = str(api_key or '').strip()
        if not key:
            raise SmsIrError('کلیدِ API ِ sms.ir هنوز وارد نشده است.', account=True)
        if not key.isascii() or not key.isprintable():
            raise SmsIrError(STATUS_FA[10], status=10, account=True)
        self._key = key
        self.base_url = (base_url or getattr(settings, 'SMSIR_BASE_URL', '') or 'https://api.sms.ir/v1/').rstrip('/') + '/'
        self.timeout = timeout or (getattr(settings, 'SMSIR_CONNECT_TIMEOUT', 4), getattr(settings, 'SMSIR_READ_TIMEOUT', 8))

    def __repr__(self):
        """نمایشِ بی‌کلید (تا در لاگ/خطا لو نرود)."""
        return '<SmsIrClient %s>' % self.base_url

    def _call(self, method, path, body=None):
        """یک درخواست می‌فرستد و فیلدِ data ِ پاسخِ موفق را برمی‌گرداند؛ هر شکست ⇒ SmsIrError (با دسته‌بندیِ رفته/نرفته). لاگ: فقط مسیر و کدها."""
        name = path.split('/')[0] + '/' + (path.split('/')[1] if '/' in path else '')
        try:
            r = requests.request(method, self.base_url + path, json=body, timeout=self.timeout, allow_redirects=False,
                                 headers={'X-API-KEY': self._key, 'Accept': 'application/json'})
        except requests.exceptions.ConnectTimeout:
            raise self._fail(name, SmsIrError('اتصال به sms.ir برقرار نشد (مهلت تمام شد).', retryable=True)) from None
        except requests.exceptions.ReadTimeout:
            raise self._fail(name, SmsIrError('sms.ir در مهلتِ مجاز پاسخ نداد؛ معلوم نیست پیامک رفته یا نه.', uncertain=True)) from None
        except requests.exceptions.ConnectionError as exc:
            if _never_connected(exc):
                raise self._fail(name, SmsIrError('اتصال به sms.ir برقرار نشد.', retryable=True)) from None
            raise self._fail(name, SmsIrError('ارتباط با sms.ir وسطِ کار قطع شد؛ معلوم نیست پیامک رفته یا نه.', uncertain=True)) from None
        except requests.exceptions.RequestException:
            raise self._fail(name, SmsIrError('خطای ارتباط با sms.ir؛ معلوم نیست پیامک رفته یا نه.', uncertain=True)) from None
        return self._parse(name, r)

    def _parse(self, name, r):
        """پاسخِ HTTP را می‌سنجد: ۲۰۰ با status=1 ⇒ data؛ بقیه ⇒ SmsIrError."""
        http = r.status_code
        try:
            payload = r.json()
        except ValueError:
            payload = None
        status = to_int(payload.get('status')) if isinstance(payload, dict) else None
        if http == 200 and status == 1:
            return payload.get('data')
        if http == 429 or status == 20:
            err = SmsIrError(STATUS_FA[20], status=status, http=http, retryable=True)
        elif http == 401:
            known = status if status in (10, 11, 12, 13, 14) else None
            err = SmsIrError(STATUS_FA[known] if known else 'sms.ir کلید را نپذیرفت (خطای احراز هویت).', status=status, http=http, account=True)
        elif http >= 500 or status == 0 or (http == 200 and status is None):
            # خطای داخلی، پاسخِ نامفهوم یا وضعیتِ «سامانه»: مستند نمی‌گوید پیامک رفته یا نه ⇒ معلوم نیست
            err = SmsIrError(STATUS_FA[0] if status == 0 else 'پاسخِ غیرمنتظره از sms.ir (HTTP %s).' % http, status=status, http=http,
                             uncertain=True)
        elif status in (None, 1):
            # ۴xx/۳xx ِ بی‌کدِ وضعیت: درخواست پذیرفته نشده؛ مشکل از نشانی/حساب است نه گیرنده
            err = SmsIrError('sms.ir درخواست را نپذیرفت (HTTP %s).' % http, status=status, http=http, account=True)
        else:
            err = SmsIrError(status_message(status), status=status, http=http, account=status in ACCOUNT_CODES)
        raise self._fail(name, err)

    @staticmethod
    def _fail(name, err):
        """خطا را بی‌جزئیاتِ حساس لاگ می‌کند و همان را برمی‌گرداند."""
        logger.warning('sms.ir %s: ناموفق (http=%s status=%s uncertain=%s)', name, err.http, err.status, err.uncertain)
        return err

    # ---------------------------------------------------------------- حساب (بی‌ارسال)
    def credit(self):
        """اعتبارِ حساب (Decimal) از GET /credit."""
        return to_decimal(self._call('GET', 'credit'))

    def lines(self):
        """فهرستِ خط‌ها (عددِ صحیح) از GET /line."""
        data = self._call('GET', 'line')
        return [n for n in (to_int(v) for v in (data if isinstance(data, list) else [])) if n]

    def template(self, template_id):
        """یک قالبِ verify از GET /templates/{id} (بی‌ارسال). خروجی: {'status', 'title', 'params', 'reason'}؛ نبودِ قالب ⇒ SmsIrError با کدِ ۱۱۳."""
        try:
            data = self._call('GET', 'templates/%d' % int(template_id))
        except SmsIrError as exc:
            if exc.status in TEMPLATE_MISSING:
                raise SmsIrError('قالبی با این شناسه در این حسابِ sms.ir نیست.', status=113, http=exc.http, account=True) from None
            raise
        data = data if isinstance(data, dict) else {}
        params = data.get('parameters')
        return {'status': to_int(data.get('status')), 'title': str(data.get('title') or '')[:60], 'reason': str(data.get('rejectionReason') or '')[:200],
                'params': [str(p.get('name') or '') for p in (params if isinstance(params, list) else []) if isinstance(p, dict)]}

    # ---------------------------------------------------------------- ارسال
    def verify(self, mobile, template_id, params):
        """پیامکِ قالبی (کدِ ورود) با POST /send/verify. params: دیکشنریِ نام⇒مقدار. خروجی: {'message_id', 'cost'}."""
        items = [{'name': str(k), 'value': str(v)} for k, v in params.items()]
        if any(len(i['value']) > MAX_PARAM for i in items):
            raise SmsIrError(STATUS_FA[114], status=114)
        data = self._call('POST', 'send/verify', {'mobile': mobile, 'templateId': int(template_id), 'parameters': items})
        data = data if isinstance(data, dict) else {}
        return {'message_id': to_int(data.get('messageId')), 'cost': to_decimal(data.get('cost'))}

    def bulk(self, line, text, mobiles, send_at=None):
        """یک متن به حداکثر ۱۰۰ شماره با POST /send/bulk؛ send_at (datetime) اختیاری. خروجی: {'pack_id', 'message_ids', 'cost'}."""
        body = {'lineNumber': int(line), 'messageText': text, 'mobiles': list(mobiles)}
        return self._pack('send/bulk', body, len(body['mobiles']), send_at)

    def like_to_like(self, line, texts, mobiles, send_at=None):
        """متنِ جدا برای هر شماره (حداکثر ۱۰۰) با POST /send/likeToLike؛ خروجی مثلِ bulk."""
        texts, mobiles = list(texts), list(mobiles)
        if len(texts) != len(mobiles):
            raise SmsIrError(STATUS_FA[110], status=110)
        return self._pack('send/likeToLike', {'lineNumber': int(line), 'messageTexts': texts, 'mobiles': mobiles}, len(mobiles), send_at)

    def _pack(self, path, body, count, send_at):
        """بخشِ مشترکِ دو ارسالِ دسته‌ای: سقفِ ۱۰۰، زمان‌بندیِ UnixTime و خواندنِ packId/messageIds/cost."""
        if not count or count > MAX_BATCH:
            raise SmsIrError(STATUS_FA[105 if count else 107], status=105 if count else 107)
        if send_at is not None:
            body['sendDateTime'] = int(send_at.astimezone(_tz.utc).timestamp())
        data = self._call('POST', path, body)
        data = data if isinstance(data, dict) else {}
        ids = data.get('messageIds')
        return {'pack_id': str(data.get('packId') or '')[:64], 'message_ids': ids if isinstance(ids, list) else [],
                'cost': to_decimal(data.get('cost'))}

    def cancel_scheduled(self, pack_id):
        """لغوِ ارسالِ زمان‌بندی‌شده (تا ۳ دقیقه پیش از موعد) با DELETE /send/scheduled/{packId}."""
        return self._call('DELETE', 'send/scheduled/%s' % requests.utils.quote(str(pack_id), safe=''))

    def pack(self, pack_id):
        """وضعیتِ پیام‌های یک بسته با GET /send/pack/{packId}؛ خروجی: فهرستِ دیکشنریِ بی‌متن (_report)."""
        data = self._call('GET', 'send/pack/%s' % requests.utils.quote(str(pack_id), safe=''))
        return [_report(m) for m in data if isinstance(m, dict)] if isinstance(data, list) else []

    def message(self, message_id):
        """وضعیتِ یک پیام (کدِ ورود) با GET /send/{messageId}؛ خروجی: دیکشنریِ بی‌متن (_report) یا None. متنِ پیامک که کد در آن است همین‌جا دور ریخته می‌شود."""
        data = self._call('GET', 'send/%d' % int(message_id))
        return _report(data) if isinstance(data, dict) else None


#: تنها فیلدهایی که از گزارشِ sms.ir نگه داشته می‌شوند؛ messageText عمداً نیست (کدِ ورود در آن است)
_REPORT_FIELDS = ('messageId', 'mobile', 'deliveryState', 'deliveryDateTime')


def _report(m):
    """یک ردیفِ گزارشِ sms.ir را به فیلدهای مجاز می‌کاهد (بی‌متنِ پیامک)."""
    return {k: m.get(k) for k in _REPORT_FIELDS}


def _never_connected(exc):
    """آیا خطای اتصال پیش از برقراریِ ارتباط بوده (DNS، ردِ اتصال، گواهیِ نامعتبر)؟ فقط آن‌وقت می‌شود مطمئن بود درخواست به sms.ir نرسیده."""
    from urllib3.exceptions import MaxRetryError, NewConnectionError
    if isinstance(exc, requests.exceptions.SSLError):
        return 'CERTIFICATE_VERIFY_FAILED' in str(exc)
    reason = exc.args[0] if exc.args else None
    if isinstance(reason, MaxRetryError):
        reason = reason.reason
    return isinstance(reason, NewConnectionError)
