"""API ِ کدِ ثبت‌نام با پیامک: ارسالِ کد (SendRegisterCodeView، با سقفِ نرخِ هر شماره/آی‌پی) و ابزارِ peek که فقط روی رایانهٔ توسعه کار می‌کند (روی سرور ۴۰۴ است)."""

from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny
from django.conf import settings
from drf_spectacular.utils import extend_schema

from .models import CustomUser
from .otp_guard import OTPRateLimited, check_send, client_ip
from .serializers import SendRegisterCodeSerializer
from .sms_provider import SMSSendError
from .throttling import SensitiveScopedRateThrottle
from .sms_hook import (
    issue_registration_code,
    queue_registration_code,
    peek_registration_code,
    SMS_CODE_TTL,
)


def _return_code_enabled() -> bool:
    """
    آیا کد در پاسخ API برگردانده شود؟ (فقط توسعهٔ محلی)

    روی سرور (settings.CHAGHER_PRODUCTION=True، یعنی gym.settings_server) همیشه False است و هیچ پرچمِ env آن را روشن نمی‌کند؛
    در توسعه فقط وقتی SMS_RETURN_CODE_IN_RESPONSE=True باشد. (تا ۱۴۰۵/۰۹/۲۱ پرچمِ یونیتِ سرویس این را روی سرورِ زنده روشن می‌کرد.)
    """
    if getattr(settings, 'CHAGHER_PRODUCTION', False):
        return False
    return bool(getattr(settings, 'SMS_RETURN_CODE_IN_RESPONSE', False))


class SendRegisterCodeView(APIView):
    """
    ارسال کد تایید ۴ رقمی برای ثبت‌نام.

    کد فقط پیامک می‌شود و در پاسخ نمی‌آید (مگر در توسعهٔ محلی با SMS_RETURN_CODE_IN_RESPONSE). سقف: هر شماره ۵ بار در ساعت و هر آی‌پی ۳۰ بار؛
    درخواستِ تکراریِ همان شماره در ۴۵ ثانیه پیامکِ تازه نمی‌سازد (همان پاسخِ موفق). سقف پر ⇒ ۴۲۹ با Retry-After.
    """
    permission_classes = [AllowAny]
    serializer_class = SendRegisterCodeSerializer
    throttle_classes = [SensitiveScopedRateThrottle]
    throttle_scope = 'login'

    @extend_schema(
        request=SendRegisterCodeSerializer,
        responses={200: {'type': 'object', 'properties': {
            'message': {'type': 'string'},
            'expires_in': {'type': 'integer'},
        }}},
        description='ارسال کد تایید ۴ رقمی برای ثبت‌نام.'
    )
    def post(self, request):
        """شمارهٔ موبایل را می‌گیرد، اگر قبلاً ثبت‌نام نکرده و سقفِ نرخ پر نیست کد می‌سازد و در صفِ پیامک می‌گذارد؛ در توسعهٔ محلی کد را هم برمی‌گرداند."""
        serializer = SendRegisterCodeSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        phone = serializer.validated_data['phone_number'].strip()

        if CustomUser.objects.filter(phone_number=phone).exists():
            return Response(
                {'error': 'این شماره قبلاً ثبت شده است.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        # ۰. سقفِ نرخ (هر شماره / هر آی‌پی). False = درخواستِ تکراریِ بازهٔ کوتاه: پیامکِ تازه نساز ولی پاسخِ موفق بده
        try:
            send_now = check_send(phone, client_ip(request), 'register')
        except OTPRateLimited as exc:
            return Response({'error': exc.message, 'retry_after': exc.retry_after},
                            status=status.HTTP_429_TOO_MANY_REQUESTS,
                            headers={'Retry-After': str(exc.retry_after)})

        # ۱. تولید کد (اتمیک، در کش)
        code = issue_registration_code(phone)

        # ۲. فرستادن با روشِ انتخاب‌شده در ادمین: صف گیت‌وی پیامک (گوشی با /api/next-otp برمی‌دارد) یا sms.ir
        if send_now:
            try:
                queue_registration_code(phone, code)
            except SMSSendError as exc:
                # chgsms: sms.ir نفرستاد؛ پیامِ روشن به کاربر، جزئیات برای مالک در «روشِ ارسالِ پیامک» و گزارشِ ارسال
                return Response({'error': exc.message}, status=status.HTTP_503_SERVICE_UNAVAILABLE)

        response_data = {
            'message': 'کد تایید پیامک شد.',
            'expires_in': SMS_CODE_TTL,
        }

        # فقط توسعهٔ محلی: کد را هم برگردان (روی سرور _return_code_enabled همیشه False است)
        if _return_code_enabled():
            response_data['debug'] = {'code': code}

        return Response(response_data, status=status.HTTP_200_OK)


@extend_schema(exclude=True)
class PeekRegisterCodeView(APIView):
    """
    ⚠️ فقط برای توسعهٔ محلی — کد فعلی یک شماره را برمی‌گرداند بدون ارسال پیامک.

    روی سرور (CHAGHER_PRODUCTION) یا وقتی SMS_RETURN_CODE_IN_RESPONSE خاموش است، آدرس وجود ندارد (۴۰۴ یکسان با آدرس‌های ناموجود).
    """
    permission_classes = [AllowAny]

    def get(self, request):
        """(فقط توسعهٔ محلی) کدِ جاریِ شماره را بدونِ مصرف نشان می‌دهد؛ وقتی غیرفعال باشد ۴۰۴ می‌دهد (بی‌اشاره به اینکه چنین ابزاری هست)، و اگر برای شماره کدی نباشد هم ۴۰۴."""
        if not _return_code_enabled():
            return Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)

        phone = request.query_params.get('phone_number', '').strip()
        if not phone:
            return Response(
                {'error': 'پارامتر phone_number الزامی است.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        code = peek_registration_code(phone)
        if not code:
            return Response(
                {'error': 'کدی برای این شماره یافت نشد یا منقضی شده است.'},
                status=status.HTTP_404_NOT_FOUND,
            )

        return Response({
            'phone_number': phone,
            'code': code,
            'expires_in': SMS_CODE_TTL,
        })
