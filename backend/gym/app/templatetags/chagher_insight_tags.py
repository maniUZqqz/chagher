"""تگِ قالبِ {% chagher_insight_script %}: ردیاب (کلیک، اسکرول، سرعت، خطا، ضبطِ نشست) را در صفحه‌های عمومیِ سایت می‌گذارد؛ هیچ نوار یا پرسشی به بازدیدکننده نشان نمی‌دهد.

در app/templates/app/base.html (پیش از </body>) صدا زده می‌شود. اگر nm_insight نصب/فعال نباشد، یا صفحه داخلِ اپِ فلاتر
(app_mode) باز شده باشد، رشتهٔ خالی برمی‌گرداند؛ پس روی نسخهٔ توسعه (بدونِ بسته) هیچ چیزی نمی‌شکند.
⚠ عمداً در اپِ app است (همیشه نصب است)، نه در chagher_insight: وگرنه روی تنظیماتِ بدونِ آن اپ {% load %} خطا می‌داد.
فقط برای صفحه‌های سروِرِ جنگو است؛ اپِ فلاتر (API) را از راهِ middleware و /insight/e دنبال می‌کنیم.
"""
from django import template
from django.apps import apps
from django.utils.safestring import mark_safe

register = template.Library()


@register.simple_tag(takes_context=True)
def chagher_insight_script(context):
    """تگِ <script> ِ ردیابِ nm_insight (با گزینهٔ ضبطِ نشستِ اختیاری) یا '' اگر نباید گذاشته شود. ورودی: context ِ قالب؛ خروجی: رشتهٔ HTML (بی‌اثرِ ظاهری)."""
    try:
        if not apps.is_installed('nm_insight'):
            return ''
        if context.get('app_mode'):
            return ''                      # صفحه داخلِ اپِ فلاتر باز شده؛ ردیابِ وب آن‌جا بی‌معناست (اپ از راهِ API دنبال می‌شود)
        from nm_insight.templatetags.nm_insight_tags import nm_insight_script
        # replay=True فقط «امکانِ» ضبط را می‌گذارد؛ ضبط وقتی کار می‌کند که مالک در تنظیماتِ ادمین روشنش کند (پیش‌فرض خاموش)
        return mark_safe(nm_insight_script(replay=True))
    except Exception:
        return ''
