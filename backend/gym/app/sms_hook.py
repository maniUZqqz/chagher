"""کد تایید ثبت‌نام: ساخت، صفِ ارسال به گیت‌وی پیامک، و تاییدِ امن (با سقفِ حدسِ غلط و کدِ اضطراریِ تاییدشده توسطِ کارمند).

کد در کش (DatabaseCache، مشترک بین workerها) نگه داشته می‌شود و یک ردیف در SMSOutbox می‌گیرد؛ گوشیِ گیت‌وی با GET /api/next-otp آن را برمی‌دارد،
پیامک می‌کند و با POST /api/mark-sent «ارسال شد» می‌زند (sms_gateway.py).

امنیت (۱۴۰۵/۰۹/۲۱، docs/SECURITY-fa.md):
- هر کد فقط SMS_VERIFY_MAX_ATTEMPTS حدسِ غلط می‌پذیرد؛ بعد باطل می‌شود و باید کدِ تازه خواست (کدِ ۴ رقمی با حدسِ نامحدود در چند دقیقه شکسته می‌شد).
- «کدِ اضطراری» دیگر پیش‌فرضِ داخلِ کد ندارد؛ فقط اگر SMS_EMERGENCY_CODE در env باشد **و** کارمند برای همان شماره در ادمین تأیید داده باشد (approve_emergency)
  و فقط یک بار تا SMS_EMERGENCY_APPROVAL_TTL ثانیه؛ هر استفاده با شمارهٔ ماسک‌شده و نامِ تأییدکننده در لاگ می‌آید. خودِ کد هیچ‌جا لاگ نمی‌شود.
- peek (دیدنِ کد) روی سرور (CHAGHER_PRODUCTION) همیشه None است.
"""
import secrets
import logging
from django.conf import settings
from django.core.cache import cache

from .otp_guard import OTPRateLimited, mask_phone, note_verify_failure, verify_ip_blocked

logger = logging.getLogger(__name__)

SMS_CODE_TTL = getattr(settings, 'SMS_CODE_TTL', 300)

_CACHE_KEY = 'reg_otp:{phone}'
_TRIES_KEY = 'reg_otp_tries:{phone}'
_EMERGENCY_KEY = 'reg_otp_emerg:{phone}'


def _same(a, b) -> bool:
    """مقایسهٔ زمان‌ثابتِ دو رشته؛ با بایت‌ها کار می‌کند تا ورودیِ غیرِ ASCII (مثلاً رقمِ فارسی) خطای ۵۰۰ نسازد."""
    return secrets.compare_digest(str(a).encode('utf-8'), str(b).encode('utf-8'))


def _generate_code() -> str:
    """کدِ ۴ رقمیِ تصادفیِ امن (secrets) می‌سازد."""
    return str(secrets.randbelow(9000) + 1000)


def issue_registration_code(phone_number: str) -> str:
    """برای شمارهٔ phone_number کدِ ثبت‌نام می‌سازد و در کش می‌گذارد (اگر کدِ معتبر هست همان را می‌دهد)؛ همان کد را برمی‌گرداند. کدِ تازه شمارندهٔ حدسِ غلط را صفر می‌کند."""
    key = _CACHE_KEY.format(phone=phone_number)

    existing = cache.get(key)
    if existing:
        return existing

    for _ in range(5):
        code = _generate_code()
        if cache.add(key, code, timeout=SMS_CODE_TTL):
            cache.delete(_TRIES_KEY.format(phone=phone_number))
            return code
        existing = cache.get(key)
        if existing:
            return existing

    raise RuntimeError('عدم توانایی در تولید کد یکتا')


# کوتاه‌ترین کدِ اضطراریِ پذیرفتنی (۱۴۰۵/۰۹/۲۲): کدِ کوتاه‌تر (مثلاً ۴ رقمیِ قدیمی) «تنظیم‌نشده» حساب می‌شود و هیچ‌جا پذیرفته نمی‌شود.
EMERGENCY_MIN_LENGTH = 8


def emergency_configured() -> bool:
    """آیا کدِ اضطراری در env (SMS_EMERGENCY_CODE) تنظیم شده و به‌اندازهٔ کافی بلند است؟ (حداقل EMERGENCY_MIN_LENGTH نویسه؛ پیش‌فرضِ داخلِ کد وجود ندارد)"""
    return len(str(getattr(settings, 'SMS_EMERGENCY_CODE', '') or '').strip()) >= EMERGENCY_MIN_LENGTH


def approve_emergency(phone_number: str, staff_name: str) -> bool:
    """کارمند (staff_name) برای شمارهٔ phone_number یک بار استفاده از کدِ اضطراری را تأیید می‌کند؛ False اگر کدِ اضطراری در env نیست. ثبت در لاگ با شمارهٔ ماسک‌شده."""
    if not emergency_configured():
        return False
    ttl = int(getattr(settings, 'SMS_EMERGENCY_APPROVAL_TTL', 1800))
    cache.set(_EMERGENCY_KEY.format(phone=phone_number), str(staff_name or '?')[:60], ttl)
    logger.warning('کدِ اضطراریِ ثبت‌نام برای %s توسطِ %s تأیید شد (اعتبار %d ثانیه، یک‌بارمصرف)', mask_phone(phone_number), staff_name, ttl)
    return True


def emergency_approved_by(phone_number: str):
    """نامِ کارمندی که برای این شماره کدِ اضطراری را تأیید کرده (اگر هنوز معتبر است)، وگرنه None."""
    return cache.get(_EMERGENCY_KEY.format(phone=phone_number))


def is_emergency_code(code: str, phone_number: str = '') -> bool:
    """آیا code همان کدِ اضطراریِ env است **و** کارمند برای phone_number تأیید داده؟ (بدونِ تأییدِ شماره همیشه False)"""
    if not emergency_configured() or not phone_number or not emergency_approved_by(phone_number):
        return False
    return _same(str(getattr(settings, 'SMS_EMERGENCY_CODE', '')).strip(), str(code).strip())


def verify_registration_code(phone_number: str, code: str, ip: str = '') -> bool:
    """کدِ واردشده را با کدِ کش‌شده مقایسه می‌کند (زمان‌ثابت) و در صورتِ درست‌بودن آن را مصرف می‌کند.

    حدسِ غلط شمرده می‌شود: بعد از SMS_VERIFY_MAX_ATTEMPTS حدسِ غلط برای یک شماره، کد باطل می‌شود. اگر ip داده شود، حدسِ غلطِ هر آی‌پی هم سقف دارد
    (سقف پر ⇒ OTPRateLimited؛ view آن را ۴۲۹ می‌کند). کدِ اضطراری فقط با تأییدِ کارمند برای همین شماره پذیرفته می‌شود (is_emergency_code).
    """
    code = str(code or '').strip()
    if not code:
        return False
    wait = verify_ip_blocked(ip)
    if wait:
        raise OTPRateLimited('تلاشِ ناموفقِ زیادی از این شبکه شده؛ کمی بعد دوباره امتحان کنید.', wait, 'ip')

    key = _CACHE_KEY.format(phone=phone_number)
    tries_key = _TRIES_KEY.format(phone=phone_number)

    if is_emergency_code(code, phone_number):
        approver = emergency_approved_by(phone_number)
        cache.delete(_EMERGENCY_KEY.format(phone=phone_number))
        cache.delete(key)
        cache.delete(tries_key)
        logger.warning('ثبت‌نام %s با کدِ اضطراریِ تأییدشده توسطِ %s انجام شد', mask_phone(phone_number), approver)
        return True

    stored = cache.get(key)
    if stored and _same(stored, code):
        cache.delete(key)
        cache.delete(tries_key)
        return True

    # حدسِ غلط (یا کدی که اصلاً نیست): به حسابِ شماره و آی‌پی
    note_verify_failure(ip)
    if stored or emergency_approved_by(phone_number):
        tries = int(cache.get(tries_key) or 0) + 1
        cache.set(tries_key, tries, SMS_CODE_TTL)
        if tries >= int(getattr(settings, 'SMS_VERIFY_MAX_ATTEMPTS', 5)):
            cache.delete(key)
            cache.delete(tries_key)
            cache.delete(_EMERGENCY_KEY.format(phone=phone_number))
            logger.warning('کدِ ثبت‌نامِ %s پس از %d حدسِ غلط باطل شد', mask_phone(phone_number), tries)
    return False


def peek_registration_code(phone_number: str):
    """فقط برای توسعهٔ محلی — کد فعلی را بدونِ حذف برمی‌گرداند؛ روی سرور (CHAGHER_PRODUCTION) همیشه None."""
    if getattr(settings, 'CHAGHER_PRODUCTION', False):
        return None
    return cache.get(_CACHE_KEY.format(phone=phone_number))


def queue_registration_code(phone_number: str, code: str):
    """کد را با روشِ انتخاب‌شده در ادمین می‌فرستد: صفِ گیت‌وی پیامک (تکراریِ ارسال‌نشده ساخته نمی‌شود؛ خروجی: ردیفِ صف) یا sms.ir (خروجی: None).

    شکستِ sms.ir ⇒ sms_provider.SMSSendError با پیامِ فارسی. در لاگ فقط شمارهٔ ماسک‌شده می‌آید، نه کد."""
    from .sms_provider import send_registration_code
    item = send_registration_code(phone_number, code, SMS_CODE_TTL)
    if item is not None:
        logger.info('کد ثبت‌نام %s در صف گیت‌وی پیامک: %s', mask_phone(phone_number), item.id)
    return item
