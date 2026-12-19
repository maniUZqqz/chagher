"""دستورِ fm_sync: انتسابِ دیرهنگام از دادهٔ «کنترل بازدید» + دستمزد/کمیسیون‌های جاافتاده + ساختِ لینکِ کمپینِ بازاریاب‌هایی که ندارند.

اجرا: python manage.py fm_sync [--dry-run]
بی‌خطر برای اجرای مکرر (قیدهای یکتایی جلوی ردیفِ تکراری را می‌گیرند). هیچ پیام/پیامکی نمی‌فرستد.
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from field_marketing import attribution, earnings
from field_marketing.models import FieldMarketer


class Command(BaseCommand):
    """هم‌گام‌سازیِ بازاریابانِ میدانی (برای تایمر یا اجرای دستی)."""
    help = 'انتسابِ دیرهنگام از nm_insight، درآمدهای جاافتاده و لینکِ کمپینِ بازاریابان را هم‌گام می‌کند.'

    def add_arguments(self, parser):
        """--dry-run: فقط بشمار و همه‌چیز را برگردان."""
        parser.add_argument('--dry-run', action='store_true', help='بی‌ذخیره: کار انجام و در پایان برگردانده می‌شود.')

    def handle(self, *args, **opts):
        """sweep + backfill + ensure_campaign؛ خروجی یک خطِ خلاصه."""
        dry = opts['dry_run']
        with transaction.atomic():
            links = 0
            for m in FieldMarketer.objects.filter(campaign_slug=''):
                if attribution.ensure_campaign(m):
                    links += 1
            a = attribution.sweep()
            b = earnings.backfill_all()
            self.stdout.write('fm_sync: links=%d attributed=%d earnings=%d%s' % (links, a, b, ' (dry-run, rolled back)' if dry else ''))
            if dry:
                transaction.set_rollback(True)
