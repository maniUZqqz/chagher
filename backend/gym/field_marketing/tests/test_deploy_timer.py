"""آزمونِ تایمرِ systemd ِ fm_sync (chgfield2) و اجرای خودِ دستورِ fm_sync.

واحدِ systemd همان دستورِ fm_sync را با کاربرِ www، env ِ سرویس و تنظیماتِ سرور اجرا می‌کند و تایمر دوره‌ای است؛ و خودِ دستور روی دادهٔ آزمونی بی‌خطا اجرا می‌شود (بی پیامک/ایمیل)."""
from io import StringIO
from pathlib import Path

from django.core.management import call_command

from .base import FMTestCase

DEPLOY = Path(__file__).resolve().parent.parent / 'deploy'


class FmSyncTimerTests(FMTestCase):
    """تایمرِ دوره‌ایِ fm_sync (یافتهٔ بازبین: «fm_sync روی تایمر نیست»)."""

    def test_unit_files_run_fm_sync_as_www_periodically(self):
        """service: کاربرِ www، EnvironmentFile ِ چغر، settings_server، `manage.py fm_sync`؛ timer: هر ۱۵ دقیقه، Persistent."""
        svc = (DEPLOY / 'cheghar-fm-sync.service').read_text(encoding='utf-8')
        tmr = (DEPLOY / 'cheghar-fm-sync.timer').read_text(encoding='utf-8')
        for needle in ('User=www', 'EnvironmentFile=/etc/cheghar/cheghar.env', 'DJANGO_SETTINGS_MODULE=gym.settings_server',
                       'manage.py fm_sync', 'Type=oneshot'):
            self.assertIn(needle, svc)
        self.assertIn('OnUnitActiveSec=15min', tmr)
        self.assertIn('Unit=cheghar-fm-sync.service', tmr)
        sh = (DEPLOY / 'install_timer.sh').read_text(encoding='utf-8')
        self.assertIn('--remove', sh)
        self.assertNotIn('rm -rf', sh)

    def test_fm_sync_command_runs(self):
        """خودِ دستور (همان که تایمر اجرا می‌کند) خطِ خلاصه چاپ می‌کند."""
        self.make_marketer('fm_sync_t')
        out = StringIO()
        call_command('fm_sync', stdout=out)
        self.assertIn('fm_sync: links=', out.getvalue())
