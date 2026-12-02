"""سیگنال‌های چغر برای nm_insight: «خرید» وقتی TokenPurchase واقعاً پرداخت‌شده شد، و پاک‌کردنِ دادهٔ تحلیلیِ کاربرِ حذف‌شده.

در apps.py (ready) وصل می‌شوند. هر دو فقط به صفِ nm_insight می‌نویسند یا یک حذفِ کوچک می‌کنند و هرگز خطا بالا نمی‌دهند.
"""
import logging
import time

from django.db import transaction

from . import adapters

log = logging.getLogger('chagher_insight')


def queue_purchase(user_id, label, value, props):
    """رکوردِ «purchase» را بدونِ درخواست در صفِ nm_insight می‌گذارد؛ True اگر صف شد.

    چرا نه track_user: آن تابع رکورد را با platform='web' و برچسبِ خالی می‌سازد و فلاشر هر دو را روی بازدیدکننده می‌نویسد
    (کاربرِ اپ بعد از اولین خرید «وب» می‌شد و نامش پاک می‌شد). این‌جا پلتفرم را نمی‌گذاریم و برچسبِ واقعی را می‌دهیم.
    فلاشر رکوردِ بی‌بازدیدکننده را به آخرین بازدیدکنندهٔ همان کاربر وصل می‌کند (یا «u<شناسه>» می‌سازد).
    """
    from nm_insight import collector, runtime
    cfg = runtime.runtime(allow_db=False)
    if not cfg.get('enabled'):
        return False
    rec = {'k': 'ev', 'ts': round(time.time(), 3), 'vid': '', 'sid': '', 'uid': user_id, 'ul': (label or '')[:120],
           't': 'purchase', 'n': '', 'p': '/api/purchase-token/', 'val': float(value), 'props': props, 'server': 1}
    return collector.enqueue(rec, None, cfg=cfg)


def purchase_paid(sender, instance, created, update_fields=None, **kwargs):
    """خریدِ توکن «پرداخت‌شده» شد ⇒ رویدادِ purchase (مبنای اتریبیوشن و درآمد) پس از commit صف می‌شود.

    همهٔ راه‌های پرداخت (درگاه، تخفیفِ ۱۰۰٪، تأییدِ رسید در ادمین) از _complete_purchase می‌گذرند که با
    save(update_fields=[… 'status' …]) وضعیت را paid می‌کند؛ ذخیره‌های بعدیِ یک خریدِ paid دوباره رویداد نمی‌سازند.
    """
    try:
        if instance.status != 'paid':
            return
        if not created and not (update_fields and 'status' in update_fields):
            return
        user = instance.user
        user_id, pid = user.pk, instance.pk
        label = adapters.label_for(user.pk, getattr(user, 'phone_number', ''), getattr(user, 'account_type', ''))
        value = float(instance.final_price or 0)
        props = {'purchase_id': pid, 'tokens': instance.token_amount, 'method': instance.payment_method,
                 'discount': bool(instance.discount_code_id)}

        def _send():
            """رویدادِ purchase را به صف می‌دهد (پس از موفقیتِ تراکنش)."""
            queue_purchase(user_id, label, value, props)

        transaction.on_commit(_send)
    except Exception:
        log.exception('chagher_insight: رویدادِ خرید صف نشد (نادیده گرفته شد)')


def user_deleted(sender, instance, **kwargs):
    """با حذفِ کاربر از ادمین، دادهٔ تحلیلیِ وصل‌شده به او (بازدیدکننده‌ها، رویدادها، ضبط‌ها) هم پاک می‌شود (حقِ فراموش‌شدن)."""
    try:
        from nm_insight.privacy import forget_visitor
        forget_visitor(user_id=instance.pk)
    except Exception:
        log.exception('chagher_insight: پاک‌کردنِ دادهٔ تحلیلیِ کاربرِ حذف‌شده خطا داد (نادیده گرفته شد)')


def logged_in(sender, request, user, **kwargs):
    """جایگزینِ سیگنالِ ورودِ nm_insight وقتی برچسبِ کاربر «phone» نیست؛ بدونِ ردِ شمارهٔ خام (track بدونِ user، برچسب از USER_RESOLVER می‌آید)."""
    try:
        if request is None or not request.META.get('REMOTE_ADDR'):
            return
        from nm_insight import collector, runtime
        if collector.path_excluded(request.path, runtime.runtime(allow_db=False)):
            return
        from nm_insight.tracking import track
        track(request, 'login')
    except Exception:
        pass
