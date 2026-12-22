# -*- coding: utf-8 -*-
"""دستورِ sms_worker: یک دورِ کارگرِ پیامکِ انبوه (ارسالِ دسته‌ها، لغوِ زمان‌بندی، وضعیتِ تحویل، اعتبار) زیرِ قفلِ تک‌کارگر.

اجرا: python manage.py sms_worker [--budget 50]   — تایمرِ cheghar-sms-worker.timer هر دقیقه صدایش می‌زند (فقط وقتی کاری هست).
"""
from django.core.management.base import BaseCommand

from app.sms_bulk import run, worker_lock


class Command(BaseCommand):
    """کارگرِ پیامکِ انبوه."""
    help = 'دسته‌های پیامکِ انبوه را می‌فرستد و وضعیتِ تحویل را می‌پرسد (یک دور).'

    def add_arguments(self, parser):
        """--budget: چند ثانیه دستهٔ تازه شروع کند."""
        parser.add_argument('--budget', type=int, default=50, help='مهلتِ شروعِ دستهٔ تازه (ثانیه)')

    def handle(self, *args, **opts):
        """قفل، یک دور، یک خطِ خلاصه (بی‌شماره و بی‌متن)."""
        with worker_lock() as mine:
            if not mine:
                self.stdout.write('sms_worker: busy')
                return
            self.stdout.write('sms_worker: ' + ' '.join('%s=%s' % kv for kv in run(opts['budget']).items()))
