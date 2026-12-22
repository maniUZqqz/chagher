# -*- coding: utf-8 -*-
"""chgsmsdash-fix: زمانِ رسیدنِ نادرستِ کدهای نسخهٔ ۲٫۸٫۰ را «نامعلوم» می‌کند (فقط داده؛ ساختارِ جدول عوض نمی‌شود)."""
from django.db import migrations
from django.db.models import F


def forget_zero_times(apps, schema_editor):
    """نسخهٔ ۲٫۸٫۰ زمانِ شروع را بعد از پاسخِ sms.ir می‌نوشت و زمانِ رسیدنِ زودتر را تا همان بالا می‌آورد ⇒ «۰ ثانیه» ِ نادرست.

    مقدارِ واقعی از دست رفته است، پس delivered_at ِ همان ردیف‌ها خالی می‌شود؛ خودِ «رسید» (state) دست نمی‌خورد."""
    apps.get_model('app', 'SMSProviderLog').objects.filter(delivered_at__lte=F('created_at')).update(delivered_at=None)


class Migration(migrations.Migration):
    """بعد از ۰۰۴۹؛ برگشتش کاری ندارد."""

    dependencies = [('app', '0049_chgsmsdash')]
    operations = [migrations.RunPython(forget_zero_times, migrations.RunPython.noop)]
