"""پیکربندیِ اپِ chagher_insight: سیگنال‌ها را (فقط وقتی nm_insight نصب است) به مدل‌های چغر وصل می‌کند.

⚠ این اپ فقط از gym/settings_server.py و فقط اگر بستهٔ nm_insight قابلِ import باشد به INSTALLED_APPS اضافه می‌شود.
"""
import logging

from django.apps import AppConfig

log = logging.getLogger('chagher_insight')


class ChagherInsightConfig(AppConfig):
    """پیکربندیِ اپِ اتصالِ چغر به nm_insight."""
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'chagher_insight'
    verbose_name = 'اتصالِ کنترل بازدید به چغر'

    def ready(self):
        """سیگنالِ خرید و حذفِ کاربر را وصل می‌کند و اگر برچسبِ کاربر «phone» نیست سیگنالِ ورودِ خودِ nm_insight را با نسخهٔ این اپ عوض می‌کند."""
        from django.contrib.auth.signals import user_logged_in
        from django.db.models.signals import post_delete, post_save

        from . import conf, signals

        try:
            from app.models import CustomUser, TokenPurchase
        except Exception:                      # اپِ app هنوز آماده نیست (مثلاً در بعضی دستورها)
            log.warning('chagher_insight: مدل‌های app در دسترس نبود؛ سیگنال‌ها وصل نشد')
            return
        post_save.connect(signals.purchase_paid, sender=TokenPurchase, dispatch_uid='chagher_insight.purchase_paid')
        post_delete.connect(signals.user_deleted, sender=CustomUser, dispatch_uid='chagher_insight.user_deleted')
        if conf.get('USER_LABEL') != 'phone':
            # سیگنالِ ورودِ خودِ nm_insight شمارهٔ خام را به‌عنوان برچسب می‌نویسد؛ با نسخهٔ بی‌شماره عوضش می‌کنیم
            try:
                from nm_insight import signals as nmi_signals
                user_logged_in.disconnect(receiver=nmi_signals._logged_in)
            except Exception:
                log.warning('chagher_insight: سیگنالِ ورودِ nm_insight جدا نشد')
            user_logged_in.connect(signals.logged_in, dispatch_uid='chagher_insight.logged_in')
