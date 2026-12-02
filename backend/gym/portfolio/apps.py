"""پیکربندیِ اپِ portfolio («رزومه و نمونه‌کار»)."""

from django.apps import AppConfig


class PortfolioConfig(AppConfig):
    """پیکربندیِ اپِ portfolio (نامِ فارسی در ادمین)."""
    name = 'portfolio'
    verbose_name = 'رزومه و نمونه‌کارِ تیم'
