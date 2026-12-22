"""
Webhookِ آزمایشیِ دریافتِ JSON کد تایید (فقط توسعهٔ محلی؛ روی سرور ۴۰۴ است).

این endpoint همان چیزی بود که SMS_HOOK_URL به آن POST می‌کرد؛ ولی هیچ کدی از SMS_HOOK_URL استفاده نمی‌کند (ارسالِ کد از راهِ صفِ SMSOutbox و گوشیِ فرستنده است).
تا ۱۴۰۵/۰۹/۲۱ روی سرورِ زنده بدونِ احرازِ هویت هر JSONی را در لاگ و در /tmp/sms_webhook.log می‌نوشت (کدهای پیامکی به‌صورتِ متنِ ساده + راهِ پر‌کردنِ دیسک).
حالا روی سرور (CHAGHER_PRODUCTION) ۴۰۴ می‌دهد؛ در توسعه فقط تعدادِ کلیدها را لاگ می‌کند و هیچ محتوایی (کد) نه در لاگ می‌آید و نه در فایل.
"""
import logging
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST
import json

logger = logging.getLogger(__name__)

# بزرگ‌ترین بدنهٔ پذیرفته‌شده (بایت)
_MAX_BODY = 4096


@csrf_exempt
@require_POST
def sms_webhook(request):
    """
    (فقط توسعه) دریافت JSON به فرمت: {"09000000000": "1234"}؛ روی سرور ۴۰۴.
    فقط تعدادِ ورودی‌ها لاگ می‌شود؛ شماره‌ها و کدها هیچ‌جا ثبت نمی‌شوند.
    """
    if getattr(settings, 'CHAGHER_PRODUCTION', False):
        return JsonResponse({'detail': 'Not found.'}, status=404)

    body = request.body or b''
    if len(body) > _MAX_BODY:
        return JsonResponse({'error': 'Payload too large'}, status=413)
    try:
        payload = json.loads(body.decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.error("SMS webhook: invalid JSON - %s", type(exc).__name__)
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    logger.info("📱 SMS WEBHOOK دریافت کرد: %d ورودی (محتوا عمداً لاگ نمی‌شود)", len(payload) if hasattr(payload, '__len__') else 1)
    return JsonResponse({'success': True, 'received': len(payload) if hasattr(payload, '__len__') else 1}, status=200)
