"""پیکربندیِ اپِ field_marketing: نامِ فارسی در ادمین و وصل‌کردنِ سیگنال‌ها (ثبت‌نام، ورود، پرداخت، شروع/پایانِ درخواست) در ready."""
from django.apps import AppConfig


class FieldMarketingConfig(AppConfig):
    """اپِ «بازاریابانِ میدانی»؛ در ready گیرنده‌های signals.py وصل می‌شوند (هیچ‌کدام خطا بالا نمی‌دهد)."""
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'field_marketing'
    verbose_name = 'بازاریابانِ میدانی'

    def ready(self):
        """گیرنده‌های سیگنال را وصل می‌کند: ساختِ کاربر، ورود، ذخیرهٔ خرید و شروع/پایانِ هر درخواست (برای کوکیِ ارجاع)."""
        from . import signals
        signals.connect()
