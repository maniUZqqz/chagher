"""گیرنده‌های سیگنالِ بازاریابانِ میدانی (در apps.ready وصل می‌شوند)؛ هیچ‌کدام خطا بالا نمی‌دهد و ثبت‌نام/پرداخت/ورود را خراب نمی‌کند.

  request_started / request_finished ⇒ کوکیِ ارجاعِ همان درخواست در ContextVar (attribution.on_request_started)
  post_save(CustomUser, created)      ⇒ پس از commit: انتساب با ارجاعِ درخواست یا تطبیقِ شماره (attribution.on_user_created)
  user_logged_in                      ⇒ انتساب اگر مرورگر کوکیِ ارجاع دارد و ثبت‌نام پس از کلیک بوده (attribution.on_login)
  post_save(TokenPurchase)            ⇒ پس از commit: کمیسیون یا باطل‌کردنِ کمیسیون (earnings.on_purchase_saved)
"""
import logging

from django.contrib.auth import get_user_model
from django.contrib.auth.signals import user_logged_in
from django.core.signals import request_finished, request_started
from django.db import transaction
from django.db.models.signals import post_save

log = logging.getLogger('field_marketing')


def _user_saved(sender, instance, created, raw=False, **kwargs):
    """کاربرِ تازهٔ چغر ⇒ ارجاعِ همین لحظه گرفته و انتساب پس از commit انجام می‌شود (تا نامِ کاملِ ذخیره‌شده بعدی هم دیده شود)."""
    if not created or raw:
        return
    try:
        from .attribution import current_ref, on_user_created
        ref, uid = current_ref(), instance.pk

        def _run():
            """انتسابِ کاربرِ تازه (خطا فقط در لاگ)."""
            try:
                on_user_created(uid, ref)
            except Exception:
                log.exception('field_marketing: انتسابِ کاربرِ تازهٔ %s نشد', uid)
        transaction.on_commit(_run)
    except Exception:
        log.exception('field_marketing: گیرندهٔ ساختِ کاربر خطا داد')


def _logged_in(sender, request, user, **kwargs):
    """ورودِ کاربرِ چغر ⇒ انتساب با کوکیِ ارجاع (اگر شرایط دارد)."""
    try:
        if request is None:
            return
        from .attribution import on_login
        on_login(request, user)
    except Exception:
        log.exception('field_marketing: انتساب هنگامِ ورود نشد')


def _purchase_saved(sender, instance, created, update_fields=None, raw=False, **kwargs):
    """ذخیرهٔ خریدِ توکن ⇒ (فقط اگر وضعیت عوض شده یا تازه است) پس از commit کمیسیون حساب یا باطل می‌شود."""
    if raw:
        return
    if not created and update_fields is not None and 'status' not in update_fields:
        return
    try:
        pid = instance.pk

        def _run():
            """کمیسیونِ همین خرید (خطا فقط در لاگ)."""
            try:
                from .earnings import on_purchase_saved
                on_purchase_saved(pid)
            except Exception:
                log.exception('field_marketing: کمیسیونِ خریدِ %s حساب نشد', pid)
        transaction.on_commit(_run)
    except Exception:
        log.exception('field_marketing: گیرندهٔ خرید خطا داد')


def connect():
    """همهٔ گیرنده‌ها را با dispatch_uid وصل می‌کند (وصلِ دوباره بی‌اثر است)."""
    from app.models import TokenPurchase
    from .attribution import on_request_finished, on_request_started
    request_started.connect(on_request_started, dispatch_uid='field_marketing.request_started')
    request_finished.connect(on_request_finished, dispatch_uid='field_marketing.request_finished')
    post_save.connect(_user_saved, sender=get_user_model(), dispatch_uid='field_marketing.user_saved')
    user_logged_in.connect(_logged_in, dispatch_uid='field_marketing.logged_in')
    post_save.connect(_purchase_saved, sender=TokenPurchase, dispatch_uid='field_marketing.purchase_saved')
