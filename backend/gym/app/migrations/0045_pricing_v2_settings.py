# -*- coding: utf-8 -*-
"""خواستِ مالک (۱۴۰۵/۰۸/۱۰): «برنامهٔ هوش مصنوعی را نتوانند رایگان بگیرند؛ برنامهٔ
دستی یک بار رایگان و از دفعهٔ دوم ۲۵ توکن، از توکن‌های حسابشان.»

فقط ردیفِ فعالِ «تنظیمات سامانه» را — اگر هست — به همین عددها می‌برد؛ همهٔ این
عددها بعداً از جنگو ادمین عوض‌شدنی‌اند. روی دیتابیسِ تازه (مثلاً آزمون‌ها) که
هنوز ردیفی ندارد، کاری نمی‌کند. برگشتش هم چیزی را عوض نمی‌کند.
"""
from django.db import migrations


def apply_owner_pricing(apps, schema_editor):
    PlatformSettings = apps.get_model('app', 'PlatformSettings')
    for row in PlatformSettings.objects.filter(is_active=True):
        before = (row.ai_free_programs, row.manual_billing_mode, row.manual_free_scope,
                  row.manual_program_free_quota, row.manual_program_token_cost)
        row.ai_free_programs = 0               # هوش مصنوعی هیچ‌وقت رایگان نیست
        row.manual_billing_mode = 'tokens'      # برنامهٔ دستی با توکن
        row.manual_free_scope = 'account'       # سهمِ رایگان برای هر حسابِ مربی
        row.manual_program_free_quota = 1       # یک بار رایگان
        row.manual_program_token_cost = 25      # از دفعهٔ دوم ۲۵ توکن
        row.save(update_fields=['ai_free_programs', 'manual_billing_mode', 'manual_free_scope',
                                'manual_program_free_quota', 'manual_program_token_cost'])
        print('  pricing v2: settings #%s %s -> (0, tokens, account, 1, 25)' % (row.pk, before))


class Migration(migrations.Migration):

    dependencies = [
        ('app', '0044_coach_v2'),
    ]

    operations = [
        migrations.RunPython(apply_owner_pricing, migrations.RunPython.noop),
    ]
