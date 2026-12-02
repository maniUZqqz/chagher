"""خواندنِ تنظیماتِ اتصالِ چغر به nm_insight از متغیرِ CHAGHER_INSIGHT در settings با پیش‌فرض‌های امن.

مثال در gym/settings_server.py:
    CHAGHER_INSIGHT = {'USER_LABEL': 'masked', 'SMS_OUTBOX': False}
هر کلیدی که نیاید همان مقدارِ DEFAULTS را می‌گیرد. همهٔ کلیدها اختیاری‌اند.
"""
from django.conf import settings

DEFAULTS = {
    # وقتی اپِ فلاتر هنوز هدرِ X-Device-Id نمی‌فرستد، از روی توکنِ ورود یک شناسهٔ پایدار (HMAC، برگشت‌ناپذیر) می‌سازیم
    # تا هر کاربرِ اپ یک «بازدیدکننده» باشد، نه یک بازدیدکنندهٔ تازه به‌ازای هر آی‌پیِ موبایل.
    'DERIVE_DEVICE_ID': True,
    # درخواستِ محلی (از خودِ سرور، بدونِ هدرِ X-Real-IP ِ nginx): نگهبان، curl، آزمون — ثبت نشود.
    'SKIP_LOCAL_PROBES': True,
    # ثبتِ رویدادهای کسب‌وکار (ثبت‌نام، ورود، سفارش، ساختِ برنامه…) از روی مسیرهای API.
    'BUSINESS_EVENTS': True,
    # برچسبِ کاربر در گزارش‌ها: phone = شمارهٔ موبایل (قابلِ جست‌وجو)، masked = 0912•••4567، id = «کاربر ۱۲۳».
    'USER_LABEL': 'phone',
    # پیامکِ یادآوریِ سبدِ رهاشده از راهِ صفِ SMSOutbox (گیت‌وی). ⚠ گیت‌وی فقط «کد» می‌فرستد؛ توضیح در docs/INSIGHT-fa.md.
    'SMS_OUTBOX': False,
    # «کد»ِ کوتاه (حداکثر ۱۰ نویسه) که در صفِ پیامک می‌نشیند؛ خالی = ارسال نمی‌شود.
    'SMS_CODE': '',
    # عمرِ یک پیامکِ یادآوری در صف (ثانیه)؛ بعد از آن به گیت‌وی داده نمی‌شود.
    'SMS_TTL_SECONDS': 3600,
    # مسیرهایی که توکنِ DRF برایشان معنی دارد (هویتِ دستگاه فقط روی این‌ها ساخته می‌شود).
    'API_PREFIXES': ('/api/',),
}


def get(name):
    """مقدارِ کلیدِ name از settings.CHAGHER_INSIGHT یا (اگر نبود) از DEFAULTS."""
    user = getattr(settings, 'CHAGHER_INSIGHT', None) or {}
    return user.get(name, DEFAULTS[name])
