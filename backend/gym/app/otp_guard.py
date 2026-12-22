"""نگهبانِ کدِ پیامکی (OTP): آی‌پیِ واقعیِ مشتری و سقفِ ارسال/حدسِ غلط برای هر شماره و هر آی‌پی (ضدِ پیامک‌بارانِ شماره‌های مردم و ضدِ حدسِ کدِ ۴ رقمی).

شمارنده‌ها «پنجرهٔ لغزان» در کشِ پروژه‌اند (DatabaseCache، مشترکِ بینِ workerها): فهرستِ زمانِ رخدادها در آخرین ساعت. هیچ جدولِ تازه‌ای لازم نیست.
مقدارِ سقف‌ها از settings.py (SMS_SEND_*، SMS_VERIFY_*) می‌آید و با env عوض می‌شود. در آزمون‌ها `DISABLE_API_THROTTLING=True` سقف‌های نرخ را خاموش
می‌کند (مثلِ SensitiveScopedRateThrottle)؛ سقفِ «حدسِ غلطِ هر کد» در sms_hook.py است و هیچ‌وقت خاموش نمی‌شود.
"""
import logging
import time

from django.conf import settings
from django.core.cache import cache

logger = logging.getLogger(__name__)

HOUR = 3600

# نشانِ «پیامکِ قبلیِ این شماره نرفت» (chgsms)
_FAIL_KEY = 'otpg:sendfail:%s:%s'

# آدرس‌هایی که یعنی «درخواست از nginxِ همین سرور آمده»؛ فقط از این‌ها به هدرِ X-Real-IP اعتماد می‌شود (nginx آن را از آی‌پیِ واقعیِ اتصال می‌گذارد و هدرِ جعلیِ کلاینت را بازنویسی می‌کند)
_TRUSTED_PROXIES = ('127.0.0.1', '::1')


class OTPRateLimited(Exception):
    """سقفِ نرخِ کدِ پیامکی پر شده؛ message پیامِ فارسیِ قابلِ نمایش و retry_after ثانیه‌های تا آزاد‌شدن است."""

    def __init__(self, message, retry_after=60, scope=''):
        """پیام، زمانِ انتظار (ثانیه) و محدودهٔ سقف (phone/ip) را نگه می‌دارد."""
        super().__init__(message)
        self.message = message
        self.retry_after = max(1, int(retry_after))
        self.scope = scope


def client_ip(request) -> str:
    """آی‌پیِ واقعیِ مشتری: اگر اتصال از nginxِ همین سرور آمده X-Real-IP (یا آخرین آی‌پیِ X-Forwarded-For)، وگرنه REMOTE_ADDR؛ هدرِ جعلیِ مستقیم بی‌اثر است."""
    remote = (request.META.get('REMOTE_ADDR') or '').strip()
    if remote in _TRUSTED_PROXIES:
        real = (request.META.get('HTTP_X_REAL_IP') or '').strip()
        if real:
            return real[:64]
        xff = (request.META.get('HTTP_X_FORWARDED_FOR') or '').strip()
        if xff:
            return xff.split(',')[-1].strip()[:64]
    return remote[:64]


def mask_phone(phone) -> str:
    """شمارهٔ موبایل را برای لاگ ماسک می‌کند (۰۹۱۲***۶۷)؛ شمارهٔ کامل هیچ‌وقت در لاگِ امنیتی نمی‌آید."""
    p = str(phone or '')
    return p if len(p) < 7 else '%s***%s' % (p[:4], p[-2:])


def throttling_disabled() -> bool:
    """آیا سقف‌های نرخ خاموش‌اند؟ (فقط آزمون‌ها با DISABLE_API_THROTTLING=True)"""
    return bool(getattr(settings, 'DISABLE_API_THROTTLING', False))


def recent_hits(key: str, window: int) -> list:
    """زمانِ رخدادهای ثبت‌شده زیرِ key در `window` ثانیهٔ اخیر (قدیمی‌ها دور ریخته می‌شوند)؛ فهرستِ مرتب."""
    now = time.time()
    return [t for t in (cache.get(key) or []) if now - t < window]


def add_hit(key: str, window: int) -> int:
    """یک رخداد (اکنون) زیرِ key ثبت می‌کند و تعدادِ رخدادهای پنجره را برمی‌گرداند. ⚠ خواندن-نوشتنِ کش اتمیک نیست؛ زیرِ فشارِ هم‌زمان ممکن است یکی-دو رخداد کم شمرده شود (برای سقفِ نرخ قابلِ قبول است)."""
    hits = recent_hits(key, window)
    hits.append(time.time())
    cache.set(key, hits, window)
    return len(hits)


def _wait(hits: list, window: int) -> int:
    """چند ثانیه تا قدیمی‌ترین رخدادِ پنجره بیرون برود و جا باز شود."""
    return int(max(1, window - (time.time() - min(hits)))) if hits else 1


def check_send(phone: str, ip: str, kind: str = 'register') -> bool:
    """اجازهٔ ساختنِ پیامکِ کدِ تازه برای phone از ip.

    برمی‌گرداند: True = بفرست (ثبت شد)؛ False = هنوز در بازهٔ SMS_SEND_COOLDOWN از پیامکِ قبلیِ همین شماره‌ای (درخواستِ تکراری؛ پیامکِ تازه نساز ولی به
    کاربر همان پاسخِ موفق را بده). OTPRateLimited اگر سقفِ ساعتیِ شماره (SMS_SEND_PER_PHONE_HOUR) یا آی‌پی (SMS_SEND_PER_IP_HOUR) پر باشد.
    kind: 'register' یا 'reset' (بازیابیِ رمز)؛ شمارنده‌ها جدا و برای شمارهٔ ناشناخته هم یکسان‌اند (وجودِ حساب لو نمی‌رود).
    """
    if throttling_disabled():
        return True
    phone_key = 'otpg:send:%s:%s' % (kind, phone)
    ip_key = 'otpg:sendip:%s' % ip
    phone_hits = recent_hits(phone_key, HOUR)
    cooldown = int(getattr(settings, 'SMS_SEND_COOLDOWN', 45))
    if phone_hits and time.time() - phone_hits[-1] < cooldown and not cache.get(_FAIL_KEY % (kind, phone)):
        return False
    if len(phone_hits) >= int(getattr(settings, 'SMS_SEND_PER_PHONE_HOUR', 5)):
        logger.warning('سقفِ ارسالِ کد برای شماره %s پر شد (%s)', mask_phone(phone), kind)
        raise OTPRateLimited('برای این شماره بیش از حدِ مجاز کد فرستاده شده؛ کمی بعد دوباره امتحان کنید.',
                             _wait(phone_hits, HOUR), 'phone')
    if ip:
        ip_hits = recent_hits(ip_key, HOUR)
        if len(ip_hits) >= int(getattr(settings, 'SMS_SEND_PER_IP_HOUR', 30)):
            logger.warning('سقفِ ارسالِ کد برای آی‌پی %s پر شد (%s)', ip, kind)
            raise OTPRateLimited('درخواست‌های کد از این شبکه بیش از حدِ مجاز است؛ کمی بعد دوباره امتحان کنید.',
                                 _wait(ip_hits, HOUR), 'ip')
        add_hit(ip_key, HOUR)
    add_hit(phone_key, HOUR)
    cache.delete(_FAIL_KEY % (kind, phone))
    return True


def note_send_failed(phone: str, kind: str = 'register') -> None:
    """آخرین پیامکِ این شماره نرفته (خطای sms.ir): درخواستِ بعدی «تکراری» حساب نشود و واقعاً دوباره فرستاده شود. سقف‌های ساعتی دست نمی‌خورند."""
    cache.set(_FAIL_KEY % (kind, phone), 1, HOUR)


def verify_ip_blocked(ip: str) -> int:
    """اگر از این آی‌پی در ساعتِ اخیر حدسِ غلطِ زیادی (SMS_VERIFY_FAIL_PER_IP_HOUR) آمده، ثانیه‌های انتظار را برمی‌گرداند؛ وگرنه ۰."""
    if not ip or throttling_disabled():
        return 0
    hits = recent_hits('otpg:vfail:%s' % ip, HOUR)
    if len(hits) >= int(getattr(settings, 'SMS_VERIFY_FAIL_PER_IP_HOUR', 40)):
        return _wait(hits, HOUR)
    return 0


def note_verify_failure(ip: str) -> None:
    """یک حدسِ غلطِ کد را به حسابِ آی‌پی می‌گذارد (برای سقفِ verify_ip_blocked)."""
    if ip and not throttling_disabled():
        add_hit('otpg:vfail:%s' % ip, HOUR)
