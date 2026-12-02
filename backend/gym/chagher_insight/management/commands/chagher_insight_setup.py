"""دستورِ chagher_insight_setup: ساختِ اولیهٔ قیف‌ها، امتیازِ سرنخ، قانون‌های هشدار و یادآوری برای چغر (چندبارِ پشتِ هم اجرا کردنش بی‌خطر است).

    python manage.py chagher_insight_setup              # قیف‌ها + امتیازِ سرنخ + قانون‌های هشدار/یادآوری (همه خاموش)
    python manage.py chagher_insight_setup --examples   # + سه لینکِ کمپینِ نمونه (الف، ب، QR)

هرچه از قبل هست دست نمی‌خورد (مالک ممکن است در ادمین عوضش کرده باشد). هیچ‌چیز ارسال نمی‌شود:
قانون‌های هشدار و یادآوری «غیرفعال» ساخته می‌شوند و کلیدهای تلگرام/یادآوری در «تنظیمات» ادمین هم خاموش می‌مانند.
"""
from django.core.management.base import BaseCommand

from chagher_insight import events as ev

FUNNELS = [
    ('چرخهٔ مشتری: ثبت‌نام ← ساخت برنامه ← خرید توکن', [
        ('ثبت‌نام', 'signup', ''),
        ('ساخت برنامه', 'custom', ev.EV_PROGRAM),
        ('خرید توکن', 'purchase', ''),
    ]),
    ('فروشِ توکن: دیدنِ بسته‌ها ← سفارش ← پرداخت', [
        ('دیدنِ بسته‌های توکن', 'custom', ev.EV_PACKAGES),
        ('ثبتِ سفارش (سبد)', 'add_to_cart', ''),
        ('پرداخت', 'purchase', ''),
    ]),
    ('سایتِ وب: بازدید ← ثبت‌نام ← ساخت برنامه ← خرید', [
        ('بازدید از سایت', 'pageview', ''),
        ('ثبت‌نام', 'signup', ''),
        ('ساخت برنامه', 'custom', ev.EV_PROGRAM),
        ('خرید توکن', 'purchase', ''),
    ]),
]

# (نامِ قانون، نامِ رویدادِ سفارشی، امتیاز، سقف) — علاوه بر قانون‌های پیش‌فرضِ خودِ بسته
LEAD_RULES = [
    ('ساخت برنامه', ev.EV_PROGRAM, 20.0, 40.0),
    ('دیدنِ بسته‌های توکن', ev.EV_PACKAGES, 8.0, 16.0),
    ('ارسال پیام تماس', ev.EV_CONTACT, 15.0, 0.0),
    ('درخواست توکن', ev.EV_TOKEN_REQUEST, 10.0, 20.0),
    ('دانلود PDF برنامه', ev.EV_PDF, 3.0, 12.0),
]

# (نام، نوع، بازه به دقیقه، چند برابر، حداقل تعداد، فاصلهٔ تکرار به دقیقه)
ALERTS = [
    ('جهش ناگهانیِ ترافیک', 'traffic_spike', 5, 3.0, 60, 60),
    ('جهشِ خطای سرور (۵xx)', 'error_spike', 5, 3.0, 5, 30),
    ('جهشِ ربات / کاربرِ مشکوک', 'bot_spike', 10, 3.0, 30, 120),
]

REMINDER_NAME = 'یادآوریِ سفارشِ پرداخت‌نشده'
REMINDER_TEXT = 'سلام! سفارشِ توکنِ شما هنوز پرداخت نشده است؛ برای تکمیلِ خرید: {url}'

EXAMPLE_LINKS = [
    ('camp-a', 'کمپین الف - استوری اینستاگرام', '/', 'instagram'),
    ('camp-b', 'کمپین ب - کیک', '/', 'keek'),
    ('camp-qr', 'کمپین QR - پوستر و کارتِ ویزیت', '/', 'qr'),
]


class Command(BaseCommand):
    """ساختِ اولیهٔ تنظیماتِ nm_insight برای چغر."""
    help = 'قیف‌ها، امتیازِ سرنخ و قانون‌های هشدار/یادآوریِ چغر را (بدونِ فعال‌کردنِ ارسال) می‌سازد.'

    def add_arguments(self, parser):
        """گزینهٔ --examples برای ساختِ لینک‌های نمونهٔ کمپین."""
        parser.add_argument('--examples', action='store_true', help='سه لینکِ نمونهٔ کمپین (الف، ب، QR) هم ساخته شود.')

    def handle(self, *args, **opts):
        """همهٔ بخش‌ها را به ترتیب می‌سازد و شمارِ ساخته‌شده‌ها را چاپ می‌کند."""
        from nm_insight.analysis.scoring import ensure_default_rules
        from nm_insight.models import AlertRule, CampaignLink, CartReminderRule, Funnel, FunnelStep, InsightSettings, LeadScoreRule

        InsightSettings.load()
        made = {'funnels': 0, 'lead': ensure_default_rules(), 'alerts': 0, 'reminders': 0, 'links': 0}
        for name, steps in FUNNELS:
            funnel, created = Funnel.objects.get_or_create(name=name, defaults={'scope': 'visitor', 'is_active': True})
            if created:
                made['funnels'] += 1
                for i, (sname, etype, ename) in enumerate(steps, 1):
                    FunnelStep.objects.create(funnel=funnel, order=i, name=sname, event_type=etype, event_name=ename)
        for name, ename, pts, cap in LEAD_RULES:
            _, created = LeadScoreRule.objects.get_or_create(
                name=name, defaults={'event_type': 'custom', 'event_name': ename, 'points': pts, 'max_points': cap})
            made['lead'] += int(created)
        for name, kind, window, ratio, min_count, cooldown in ALERTS:
            _, created = AlertRule.objects.get_or_create(
                name=name, defaults={'kind': kind, 'window_minutes': window, 'ratio': ratio, 'min_count': min_count,
                                     'cooldown_minutes': cooldown, 'is_active': False})
            made['alerts'] += int(created)
        _, created = CartReminderRule.objects.get_or_create(
            name=REMINDER_NAME, defaults={'delay_minutes': 60, 'max_age_hours': 48, 'channel': 'sms', 'message': REMINDER_TEXT,
                                          'cooldown_hours': 72, 'max_per_visitor': 2, 'is_active': False})
        made['reminders'] += int(created)
        if opts.get('examples'):
            for slug, name, target, channel in EXAMPLE_LINKS:
                _, created = CampaignLink.objects.get_or_create(
                    slug=slug, defaults={'name': name, 'target_url': target, 'channel': channel, 'is_active': True})
                made['links'] += int(created)
        self.stdout.write('ساخته شد: %(funnels)d قیف، %(lead)d قانونِ امتیازِ سرنخ، %(alerts)d قانونِ هشدار (غیرفعال)، '
                          '%(reminders)d قانونِ یادآوری (غیرفعال)، %(links)d لینکِ نمونه.' % made)
        self.stdout.write('هیچ پیامی ارسال نمی‌شود تا مالک در ادمین ← «تنظیمات» کلیدها را روشن کند.')
