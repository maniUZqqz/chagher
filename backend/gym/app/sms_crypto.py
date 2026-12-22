# -*- coding: utf-8 -*-
"""رمزنگاریِ کلیدِ sms.ir پیش از ذخیره در دیتابیس (Fernet از بستهٔ cryptography).

کلیدِ رمز از env ِ SMS_SECRET_KEY یا (اگر نبود) DJANGO_SECRET_KEY مشتق می‌شود؛ پس کسی که فقط نسخهٔ دیتابیس/پشتیبان را دارد کلیدِ API را نمی‌خواند.
اگر آن کلید عوض شود، مقدارِ ذخیره‌شده دیگر باز نمی‌شود و ادمین از مالک می‌خواهد کلیدِ API را دوباره وارد کند (خطا بالا نمی‌رود).
"""
import base64
import hashlib
import logging

from django.conf import settings

logger = logging.getLogger(__name__)


def _fernet():
    """شیءِ Fernet با کلیدِ مشتق‌شده؛ import همین‌جاست تا نبودنِ بسته سایت را نخواباند."""
    from cryptography.fernet import Fernet
    secret = str(getattr(settings, 'SMS_SECRET_KEY', '') or settings.SECRET_KEY)
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(b'chagher.sms.v1|' + secret.encode('utf-8')).digest()))


def available():
    """آیا بستهٔ cryptography نصب است؟"""
    try:
        import cryptography.fernet  # noqa: F401
        return True
    except ImportError:
        return False


def encrypt(plain):
    """متن ⇒ توکنِ رمزشده (str)؛ خالی ⇒ ''."""
    return _fernet().encrypt(plain.encode('utf-8')).decode('ascii') if plain else ''


def decrypt(token):
    """توکنِ رمزشده ⇒ متن؛ خالی، خراب یا کلیدِ عوض‌شده ⇒ '' (فقط نوعِ خطا لاگ می‌شود)."""
    if not token:
        return ''
    try:
        return _fernet().decrypt(token.encode('ascii')).decode('utf-8')
    except Exception as exc:  # noqa: BLE001 — InvalidToken، ImportError، UnicodeError
        logger.error('کلیدِ sms.ir از دیتابیس باز نشد (%s)', type(exc).__name__)
        return ''
