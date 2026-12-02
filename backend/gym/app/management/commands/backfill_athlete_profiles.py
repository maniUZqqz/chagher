# -*- coding: utf-8 -*-
"""برنامه‌های قدیمیِ مربی‌ها را به پروفایلِ ورزشکار وصل می‌کند (نسخهٔ ۲).

پیش از نسخهٔ ۲ برنامه فقط «نام» داشت. این دستور برای هر مربی، برنامه‌هایی را که
هنوز به پروفایلی وصل نیستند بر اساسِ نامِ یکسان‌شده (ی/ک/فاصله) گروه می‌کند،
پروفایلِ همان نام را پیدا یا (خودکار) می‌سازد و برنامه‌ها را به آن وصل می‌کند.
هیچ برنامه‌ای حذف یا عوض نمی‌شود؛ فقط ستونِ «ورزشکارِ باشگاه» پر می‌شود.

    python manage.py backfill_athlete_profiles --dry-run
    python manage.py backfill_athlete_profiles
"""
from django.core.management.base import BaseCommand
from django.db import transaction

from app import coach_profiles as cp
from app import manual_program as mp
from app.models import ClientProgram, CustomUser


class Command(BaseCommand):
    """دستورِ manage.py backfill_athlete_profiles: برای مشتریانِ قدیمیِ هر مربی پروفایلِ ورزشکار می‌سازد/وصل می‌کند."""
    help = 'وصل‌کردنِ برنامه‌های قدیمیِ مربی‌ها به پروفایلِ ورزشکار (از روی نام)'

    def add_arguments(self, parser):
        """گزینهٔ --dry-run (فقط گزارش)."""
        parser.add_argument('--dry-run', action='store_true', help='فقط گزارش؛ چیزی ذخیره نشود')

    def handle(self, *args, **opts):
        """مشتری‌ها را با نام تطبیق می‌دهد، پروفایل‌های نبود را می‌سازد و شمارِ ساخته/وصل‌شده را چاپ می‌کند (dry-run: بدونِ ذخیره)."""
        dry = opts['dry_run']
        made = linked = 0
        coaches = CustomUser.objects.filter(account_type=CustomUser.ACCOUNT_TYPE_COACH)
        for coach in coaches:
            programs = ClientProgram.objects.filter(user=coach, gym_client__isnull=True) \
                .exclude(name='').order_by('created_at', 'id')
            groups = {}
            for program in programs:
                key = mp.norm_name(program.name)
                if key:
                    groups.setdefault(key, []).append(program)
            for key, items in groups.items():
                # آخرین مقدارِ پُرِ هر مشخصه (برنامهٔ تازه‌تر بر قدیمی‌تر مقدم)
                info = {}
                for program in items:
                    for f in cp.PROFILE_FIELDS:
                        value = getattr(program, f, None)
                        if value not in (None, ''):
                            info[f] = value
                existing = cp.find_profile(coach, key)
                self.stdout.write('%s | %s: %d برنامه ⇒ %s' % (
                    coach.phone_number, key, len(items),
                    'پروفایلِ موجود #%s' % existing.id if existing else 'پروفایلِ تازه'))
                if dry:
                    made += 0 if existing else 1
                    linked += len(items)
                    continue
                with transaction.atomic():
                    profile, created = cp.get_or_create_profile(coach, key, info)
                    made += int(created)
                    linked += ClientProgram.objects.filter(
                        pk__in=[p.pk for p in items]).update(gym_client=profile)
        self.stdout.write(self.style.SUCCESS(
            '%sپروفایلِ تازه: %d · برنامهٔ وصل‌شده: %d' % ('(آزمایشی) ' if dry else '', made, linked)))
