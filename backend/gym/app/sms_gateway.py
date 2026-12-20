"""
API گیت‌وی پیامک: گوشیِ اندرویدیِ فرستنده کدهای منتظر را با GET /api/next-otp می‌گیرد و ارسال را با POST /api/mark-sent تأیید می‌کند (با کلیدِ مشترکِ اختیاری).

قراردادِ آن همان نمونهٔ فلسک است:

    GET  /api/next-otp    →  [{"id": "...", "phone": "0912...", "code": "1234"}, ...]
    POST /api/mark-sent   {"id": "..."}  →  {"status": "ok"}
                                          یا 404 {"error": "id not found"}

گوشی مرتب next-otp را می‌خواند، هر کد را پیامک می‌کند و بعد mark-sent می‌زند.
فقط کدهای ارسال‌نشده و منقضی‌نشده برگردانده می‌شوند.

امنیت (۱۴۰۵/۰۹/۲۱): next-otp همهٔ کدهای در صف (ثبت‌نام و **بازیابیِ رمزِ همهٔ کاربران**) را بدونِ هیچ احرازِ هویتی می‌داد؛ هر کس می‌توانست برای
شمارهٔ دلخواه «فراموشیِ رمز» بزند و کد را از همین آدرس بخواند. حالا اگر SMS_GATEWAY_KEY در env باشد گوشی باید کلید را بفرستد:
  - هدرِ `Authorization: Bearer <کلید>` یا `X-Gateway-Key: <کلید>` یا Basic (رمز = کلید؛ مثلاً baseUrl = http://gateway:<کلید>@87.107.160.17) یا `?key=<کلید>`
    (هدر/Basic ترجیح دارد چون در لاگِ nginx نمی‌آید؛ query در لاگِ دسترسی دیده می‌شود).
  - SMS_GATEWAY_ENFORCE=0 (نرم): درخواستِ بدونِ کلید هنوز کدهای **ثبت‌نام** را می‌گیرد (ثبت و در ادمین هشدار داده می‌شود؛ برای گذرِ بی‌دردسرِ گوشی)،
    ولی کدهای **فراموشیِ رمز** فقط به درخواستِ کلیددار داده می‌شوند (۱۴۰۵/۰۹/۲۲): خواندنِ آن‌ها یعنی تصاحبِ حسابِ هر کاربر (حتی مدیر)، ولی
    خواندنِ کدِ ثبت‌نام فقط ثبت‌نامِ یک شمارهٔ تازه است. تا گوشی کلید بگیرد، کارمند کدِ فراموشیِ رمز را از ادمین ← «صف پیامک» می‌بیند.
  - SMS_GATEWAY_ENFORCE=1: بدونِ کلیدِ درست ۴۰۳. کلیدِ اشتباه همیشه ۴۰۳ است. سقفِ ۳۰ خطا در دقیقه برای هر آی‌پی (۴۲۹).
  - شماره‌های آزمون (پیشوندِ SMS_TEST_PHONE_PREFIX، پیش‌فرض «0000» که هیچ موبایلی با آن شروع نمی‌شود) در هیچ حالتی به گوشی داده نمی‌شوند:
    بازبینِ زنده (deploy/chgsec-live-check.sh) چرخهٔ ثبت‌نام را با همین شماره‌ها می‌آزماید و هیچ پیامکِ واقعی‌ای فرستاده نمی‌شود.
بعد از «ارسال شد»، خودِ کد از ردیفِ SMSOutbox پاک می‌شود (کدِ مصرف‌شده نباید در دیتابیس بماند).
"""
import base64
import json
import logging
import secrets
import time

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from .models import SMSOutbox
from .otp_guard import add_hit, client_ip, recent_hits

logger = logging.getLogger(__name__)

# آخرین تماسِ گوشی — در «صف پیامک» ِ ادمین نشان داده می‌شود (sms_gateway_status). هر پروسه حداکثر هر ۱۵ ثانیه
# یک بار در کش (دیتابیس) می‌نویسد تا نظرسنجیِ دوثانیه‌ایِ گوشی بارِ نوشتن نسازد.
SEEN_KEY = 'sms_gateway_seen'
_last_write = {}

# سقفِ تلاشِ ناموفق (کلیدِ غلط/نبود در حالتِ اجباری) برای هر آی‌پی در دقیقه
_FAIL_LIMIT_PER_MIN = 30

# User-Agent ِ بازبینِ زنده (deploy/chgsec-live-check.sh). ۱۴۰۵/۰۹/۲۸ (chgpolish): بازبین پیش‌تر UA ِ «Dart» ِ گوشی را جعل می‌کرد و
# «آخرین تماسِ گوشی» در ادمین را با زمانِ نصب و IP 127.0.0.1 بازنویسی کرد (کارمند خیال می‌کرد گوشیِ خاموش کار می‌کند).
# حالا بازبین UA ِ خودش را دارد و تماسِ آن — فقط وقتی از خودِ سرور (loopback) می‌آید — هیچ‌جای این وضعیت ثبت نمی‌شود.
SELFTEST_UA = 'chgsec-live-check'
_LOOPBACK = ('127.0.0.1', '::1', 'localhost', '')


def is_selftest(request) -> bool:
    """True اگر درخواست از بازبینِ زندهٔ خودِ سرور است: UA با SELFTEST_UA شروع شود **و** آی‌پیِ واقعی loopback باشد.

    ورودی: درخواستِ جنگو. خروجی: bool. بی‌اثرِ جانبی. درخواستِ بیرونی با همین UA (از nginx، با X-Real-IP ِ واقعی) self-test حساب نمی‌شود
    و مثلِ هر تماسِ دیگری ثبت می‌شود."""
    ua = request.META.get('HTTP_USER_AGENT', '')
    return ua.startswith(SELFTEST_UA) and client_ip(request) in _LOOPBACK


def _remember(request, what, extra=None):
    """آخرین تماسِ دستگاهِ پیامک‌خوان (گوشی/غیر) را در کش ثبت می‌کند تا ادمین ببیند دستگاهِ ارسال زنده است؛ خطا نادیده گرفته می‌شود.

    تماسِ بازبینِ زندهٔ خودِ سرور (is_selftest) ثبت نمی‌شود تا وضعیتِ «آخرین تماسِ گوشی» همیشه مالِ دستگاهِ واقعی بماند."""
    if is_selftest(request):
        return
    ua = request.META.get('HTTP_USER_AGENT', '')
    who = 'phone' if 'dart' in ua.lower() else 'other'
    now = time.time()
    if what in ('poll', 'denied') and now - _last_write.get((what, who), 0) < 15:
        return
    _last_write[(what, who)] = now
    try:
        seen = cache.get(SEEN_KEY) or {}
        seen['%s_%s' % (what, who)] = {
            'at': timezone.now().isoformat(),
            'ip': request.META.get('HTTP_X_REAL_IP') or request.META.get('REMOTE_ADDR', ''),
            'ua': ua[:120],
            **(extra or {}),
        }
        cache.set(SEEN_KEY, seen, None)
    except Exception:  # noqa: BLE001 — وضعیت فقط برای نمایش است؛ نباید جوابِ گوشی را خراب کند
        logger.exception('ثبتِ آخرین تماسِ گیت‌وی پیامک نشد')


def gateway_status():
    """برای ادمین: آخرین تماسِ گوشی و دیگران با next-otp / mark-sent."""
    return cache.get(SEEN_KEY) or {}


def gateway_key_mode() -> str:
    """حالتِ کلیدِ گیت‌وی: 'open' (کلید نیست)، 'soft' (کلید هست ولی اجباری نیست)، 'enforced' (اجباری)."""
    if not str(getattr(settings, 'SMS_GATEWAY_KEY', '') or '').strip():
        return 'open'
    return 'enforced' if getattr(settings, 'SMS_GATEWAY_ENFORCE', False) else 'soft'


def _presented_keys(request):
    """کلیدهایی که درخواست آورده: Bearer، Basic (بخشِ رمز یا نامِ کاربری)، هدرِ X-Gateway-Key و پارامترِ key."""
    keys = []
    auth = request.META.get('HTTP_AUTHORIZATION', '').strip()
    if auth.lower().startswith('bearer '):
        keys.append(auth[7:].strip())
    elif auth.lower().startswith('basic '):
        try:
            user, _, password = base64.b64decode(auth[6:].strip()).decode('utf-8', 'ignore').partition(':')
            keys.extend([password, user])
        except Exception:  # noqa: BLE001 — Base64 خراب = کلیدِ ناموجود
            pass
    keys.append(request.META.get('HTTP_X_GATEWAY_KEY', '').strip())
    keys.append(request.GET.get('key', '').strip())
    return [k for k in keys if k]


def _authorize(request):
    """درخواستِ گوشی را می‌سنجد؛ ('open'|'key'|'soft', None) یعنی مجاز، یا ('denied', پاسخِ خطا).

    open = کلیدی تنظیم نشده (حالتِ قدیمی)؛ key = کلیدِ درست؛ soft = کلید هست ولی این درخواست نیاورده و اجباری هم نیست.
    """
    mode = gateway_key_mode()
    if mode == 'open':
        return 'open', None
    ip = client_ip(request)
    fail_key = 'smsgw:fail:%s' % ip
    if len(recent_hits(fail_key, 60)) >= _FAIL_LIMIT_PER_MIN:
        return 'denied', JsonResponse({'error': 'too many attempts'}, status=429)
    real = str(settings.SMS_GATEWAY_KEY).strip().encode('utf-8')
    presented = _presented_keys(request)
    if any(secrets.compare_digest(k.encode('utf-8'), real) for k in presented):
        return 'key', None
    if presented or mode == 'enforced':
        add_hit(fail_key, 60)
        _remember(request, 'denied', {'wrong_key': bool(presented)})
        logger.warning('گیت‌وی پیامک: درخواستِ %s از %s رد شد (%s)', request.path, ip,
                       'کلیدِ اشتباه' if presented else 'بدونِ کلید')
        return 'denied', JsonResponse({'error': 'forbidden'}, status=403)
    return 'soft', None


def test_phone_prefix() -> str:
    """پیشوندِ شماره‌های آزمون (SMS_TEST_PHONE_PREFIX، پیش‌فرض «0000»)؛ ردیف‌های این شماره‌ها هرگز به گوشیِ فرستنده داده نمی‌شوند. خالی = خاموش."""
    return str(getattr(settings, 'SMS_TEST_PHONE_PREFIX', '0000') or '').strip()


def rows_for_gateway(verdict: str):
    """ردیف‌هایی که گوشی با این حکمِ احراز (_authorize) می‌تواند بگیرد؛ خروجی: (کوئری‌ستِ قابلِ ارسال، تعدادِ «فراموشیِ رمز»ِ نگه‌داشته).

    همیشه: ردیف‌های شمارهٔ آزمون حذف می‌شوند. فقط در حالتِ نرم و درخواستِ بی‌کلید (verdict='soft'): کدهای «فراموشیِ رمز» هم نگه داشته می‌شوند
    (تا گوشی کلید بفرستد یا کارمند کد را از ادمین بخواند). حالتِ 'open' (کلیدی تنظیم نشده) و 'key' همهٔ ردیف‌ها را می‌گیرند. بی‌اثرِ جانبی.
    """
    rows = SMSOutbox.pending()
    prefix = test_phone_prefix()
    if prefix:
        rows = rows.exclude(phone__startswith=prefix)
    held = 0
    if verdict == 'soft':
        held = rows.filter(purpose=SMSOutbox.PURPOSE_PASSWORD_RESET).count()
        rows = rows.exclude(purpose=SMSOutbox.PURPOSE_PASSWORD_RESET)
    return rows, held


@require_GET
def next_otp(request):
    """(API ِ دستگاهِ ارسال) فهرستِ پیامک‌های در صفِ ارسال (شناسه، شماره، کد) را برمی‌گرداند؛ با کلیدِ گیت‌وی (اگر تنظیم شده).

    شماره‌های آزمون هرگز و کدهای «فراموشیِ رمز» در حالتِ نرمِ بی‌کلید داده نمی‌شوند (rows_for_gateway). آخرین تماس در کش ثبت می‌شود (برای بنرِ ادمین).
    """
    verdict, error = _authorize(request)
    if error is not None:
        return error
    rows, held = rows_for_gateway(verdict)
    result = [
        {'id': str(item.id), 'phone': item.phone, 'code': item.code}
        for item in rows
    ]
    _remember(request, 'poll', {'pending': len(result), 'auth': verdict, 'held_reset': held})
    return JsonResponse(result, safe=False)


@csrf_exempt
@require_POST
def mark_sent(request):
    """(API ِ دستگاهِ ارسال) پیامکِ ارسال‌شده را در SMSOutbox علامت می‌زند و کدِ آن را پاک می‌کند؛ با کلیدِ گیت‌وی (اگر تنظیم شده)."""
    verdict, error = _authorize(request)
    if error is not None:
        return error
    try:
        data = json.loads(request.body or b'{}')
    except (ValueError, UnicodeDecodeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    item_id = data.get('id') or request.POST.get('id')
    if not item_id:
        return JsonResponse({'error': 'id is required'}, status=400)

    try:
        # code='' : کدِ مصرف‌شده در دیتابیس نمی‌ماند (فقط «ارسال شد ✓» و زمانِ ارسال می‌ماند)
        updated = SMSOutbox.objects.filter(pk=item_id).update(sent=True, sent_at=timezone.now(), code='')
    except (ValidationError, ValueError):
        updated = 0
    _remember(request, 'mark', {'ok': bool(updated), 'auth': verdict})
    if not updated:
        return JsonResponse({'error': 'id not found'}, status=404)

    logger.info(f'گیت‌وی پیامک: {item_id} ارسال شد')
    return JsonResponse({'status': 'ok'})
