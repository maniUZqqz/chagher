"""ChagherInsightMiddleware: همان InsightMiddleware ِ nm_insight با سه افزودهٔ مخصوصِ چغر (هویتِ دستگاهِ اپ، رویدادهای کسب‌وکار، حذفِ درخواستِ محلی).

در MIDDLEWARE به‌جای nm_insight.middleware.InsightMiddleware گذاشته می‌شود (settings_server.py)، بعد از AuthenticationMiddleware.
قاعدهٔ طلایی همان است که در nm_insight هست: هیچ دسترسی به دیتابیس در مسیرِ درخواست و هیچ خطایی که درخواست را خراب کند.
  1) پیش از ویو: درخواستِ API که توکن دارد ولی X-Device-Id ندارد، شناسهٔ مشتق از توکن می‌گیرد (identity.py).
  2) بعد از ویو و پیش از ثبتِ خودِ nm_insight: رویدادهای ثبت‌نام/ورود/سفارش/ساختِ برنامه… ثبت می‌شود (events.py).
  3) درخواستِ محلیِ بی‌هدرِ nginx (نگهبانِ سرور، curl، آزمون) اصلاً ثبت نمی‌شود.
"""
import logging

from nm_insight.middleware import InsightMiddleware

from . import events, identity

log = logging.getLogger('chagher_insight')


class ChagherInsightMiddleware(InsightMiddleware):
    """middleware ِ ثبتِ بازدید و رویداد برای چغر (زیرکلاسِ InsightMiddleware)."""

    def __call__(self, request):
        """هویتِ دستگاهِ اپ را از توکن می‌سازد و بقیهٔ کار را به InsightMiddleware می‌سپارد؛ هر خطا نادیده گرفته می‌شود."""
        try:
            identity.prepare(request)
        except Exception:
            self.errors += 1
        return super().__call__(request)

    def _record(self, request, response, t0):
        """پس از ویو: (۱) درخواستِ محلی را رد می‌کند، (۲) رویدادِ کسب‌وکار را صف می‌کند، (۳) ثبتِ عادیِ nm_insight."""
        if identity.is_local_probe(request):
            return
        try:
            events.emit(request, response)
        except Exception:
            self.errors += 1
            if self.errors <= 3:
                log.exception('chagher_insight: ثبتِ رویدادِ کسب‌وکار خطا داد (نادیده گرفته شد)')
        super()._record(request, response, t0)
