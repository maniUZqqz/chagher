"""ادمینِ چغر ⇄ «کنترل بازدید»: پنلِ «مارکتینگ» در صفحهٔ هر کاربر، ستون و فیلترِ بازدید در فهرستِ کاربران، و منبعِ جذب در صفحهٔ خرید.

اپِ app ادمینِ کاربر (CustomUserAdmin) و خرید (TokenPurchaseAdmin) را ثبت کرده؛ این فایل بعد از آن‌ها (chagher_insight در INSTALLED_APPS بعد از app است)
همان کلاس‌ها را با ارثبری دوباره ثبت می‌کند و فقط چیزهای مارکتینگ را اضافه می‌کند؛ هیچ فیلد یا رفتارِ قبلی کم یا عوض نمی‌شود، و app/admin.py دست نخورده می‌ماند.
اگر بستهٔ nm_insight نصب نباشد این اپ اصلاً در INSTALLED_APPS نیست، پس چیزی تغییر نمی‌کند.
"""
from django.contrib import admin
from django.db.models import Count, Max
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from app import admin as _app_admin  # noqa: F401  (ترتیب: ادمینِ اپِ app باید پیش از این فایل ثبت شده باشد)
from app.models import CustomUser, TokenPurchase
from nm_insight import links, related
from nm_insight.models import CampaignLink, Visitor
from nm_insight.util import jdate

from . import conversions


class VisitedFilter(admin.SimpleListFilter):
    """فیلترِ «بازدید ثبت‌شده؟»: کاربرانی که دست‌کم یک بازدیدکننده (مرورگر/دستگاه) به آن‌ها وصل است یا هیچ."""
    title = 'بازدید ثبت‌شده'
    parameter_name = 'visited'

    def lookups(self, request, model_admin):
        """دو گزینه."""
        return [('1', 'بازدید دارد'), ('0', 'هیچ بازدیدی ثبت نشده')]

    def queryset(self, request, qs):
        """کاربرانی را برمی‌گرداند که بازدیدکنندهٔ وصل‌شده دارند (یا ندارند)."""
        v = self.value()
        if v == '1':
            return qs.filter(insight_visitors__isnull=False).distinct()
        if v == '0':
            return qs.filter(insight_visitors__isnull=True)
        return qs


class CameFromCampaignFilter(admin.SimpleListFilter):
    """فیلترِ «از کدام کمپین آمده؟»: کاربرانی که یکی از بازدیدکننده‌هایشان با لینک/QR آن کمپین شروع شده است."""
    title = 'از کدام کمپین آمده'
    parameter_name = 'mkt_campaign'

    def lookups(self, request, model_admin):
        """همهٔ لینک‌های کمپین."""
        return [(c.pk, c.name) for c in CampaignLink.objects.order_by('name')[:60]]

    def queryset(self, request, qs):
        """کاربرانِ بازدیدکننده‌هایی که «اولین کمپینشان» همین است (فقط first_campaign، نه آخرین کمپین؛ همان تعریفِ «خریدارانِ کمپین»)."""
        v = self.value()
        if v and v.isdigit():
            return qs.filter(insight_visitors__first_campaign_id=int(v)).distinct()
        return qs


# ---------------------------------------------------------------------------
def _registered(model, fallback):
    """کلاسِ ادمینِ ثبت‌شدهٔ model (برای ارثبری) و برداشتنِ آن از ثبت؛ اگر ثبت نبود fallback."""
    try:
        base = admin.site._registry[model].__class__
        admin.site.unregister(model)
        return base
    except KeyError:
        return fallback


_UserBase = _registered(CustomUser, admin.ModelAdmin)


@admin.register(CustomUser)
class MarketingUserAdmin(_UserBase):
    """ادمینِ کاربر + «مارکتینگ»: بازدیدها، کمپینِ جذب، امتیازِ سرنخ، خط زمانی و نقشهٔ حرارتیِ همین کاربر."""

    class Media:
        """استایلِ کارت‌ها و چیپ‌های پنلِ «ارتباط‌ها» (از بستهٔ nm_insight؛ به Mediaِ کلاسِ پایه اضافه می‌شود)."""
        css = {'all': ('nm_insight/admin.css',)}

    list_filter = tuple(_UserBase.list_filter) + (VisitedFilter, CameFromCampaignFilter)
    list_display = list(_UserBase.list_display) + ['last_visit_col', 'marketing_col']
    readonly_fields = list(_UserBase.readonly_fields) + ['marketing_panel']
    fieldsets = tuple(_UserBase.fieldsets) + (
        ('📈 مارکتینگ (بازدیدها، کمپین، نقشهٔ حرارتی، خط زمانی)', {'fields': ('marketing_panel',),
                                                                  'description': 'خلاصهٔ رفتارِ این کاربر از «کنترل بازدید»؛ لینک‌ها به خط زمانی، نقشهٔ حرارتی و بازدیدهای او می‌روند.'}),
    )

    def get_queryset(self, request):
        """به فهرستِ کاربران «آخرین بازدید» و «تعدادِ دستگاه» را با یک join اضافه می‌کند."""
        return super().get_queryset(request).annotate(_last_visit=Max('insight_visitors__last_seen'), _n_visitors=Count('insight_visitors', distinct=True))

    @admin.display(description='آخرین بازدید', ordering='_last_visit')
    def last_visit_col(self, obj):
        """زمانِ آخرین بازدیدِ ثبت‌شده (یا «—»)."""
        v = getattr(obj, '_last_visit', None)
        return jdate(v, with_time=True) if v else mark_safe('<span class="nmi-dim">—</span>')

    @admin.display(description='مارکتینگ', ordering='_n_visitors')
    def marketing_col(self, obj):
        """تعدادِ دستگاه/مرورگر با لینک به فهرستِ بازدیدکننده‌های همین کاربر + میان‌بُرِ خط زمانی."""
        n = getattr(obj, '_n_visitors', 0)
        if not n:
            return mark_safe('<span class="nmi-dim">—</span>')
        return format_html('{} <a class="nmi-chip" href="{}">خط زمانی</a>',
                           links.a(links.list_url('visitor', user__id__exact=obj.pk), '%s دستگاه' % n), links.timeline_url(user=obj.pk))

    @admin.display(description='مارکتینگ')
    def marketing_panel(self, obj):
        """پنلِ مارکتینگِ کاربر: خلاصهٔ بسته (related.render_user_panel) + جدولِ کسب‌وکارِ چغر (سفارش‌ها، برنامه‌ها، مسیرِ جذب)."""
        if obj is None or not obj.pk:
            return '-'
        return related.render_user_panel(obj.pk, extra_html=str(conversions.user_business_html(obj)))


_PurchaseBase = _registered(TokenPurchase, admin.ModelAdmin)


class PurchaseCampaignFilter(admin.SimpleListFilter):
    """فیلترِ «خریدار از کدام کمپین آمده؟» روی خریدهای توکن."""
    title = 'خریدار از کدام کمپین آمده'
    parameter_name = 'buyer_campaign'

    def lookups(self, request, model_admin):
        """همهٔ لینک‌های کمپین."""
        return [(c.pk, c.name) for c in CampaignLink.objects.order_by('name')[:60]]

    def queryset(self, request, qs):
        """خریدهایی که کاربرشان «خریدارِ این کمپین» است؛ تعریف از `conversions.campaign_buyer_ids` (همان که ردیف‌های پرداختِ صفحهٔ کمپین را می‌شمارد)."""
        v = self.value()
        if v and v.isdigit():
            return qs.filter(user_id__in=conversions.campaign_buyer_ids(v))
        return qs


@admin.register(TokenPurchase)
class MarketingTokenPurchaseAdmin(_PurchaseBase):
    """ادمینِ خرید + «منبعِ جذبِ خریدار» (کمپین/منبع/خط زمانی) و فیلترِ کمپین؛ بقیهٔ رفتار همان است."""

    class Media:
        """استایلِ چیپ‌های لینک (از بستهٔ nm_insight)."""
        css = {'all': ('nm_insight/admin.css',)}

    list_filter = tuple(_PurchaseBase.list_filter) + (PurchaseCampaignFilter,)
    list_display = list(_PurchaseBase.list_display) + ['buyer_campaign_col']
    readonly_fields = list(_PurchaseBase.readonly_fields) + ['buyer_marketing']
    fieldsets = tuple(_PurchaseBase.fieldsets) + (
        ('📈 مارکتینگِ خریدار', {'fields': ('buyer_marketing',), 'description': 'این خریدار از کجا آمده و بعد از آن چه کرده است.'}),
    )

    @admin.display(description='از کدام کمپین آمد')
    def buyer_campaign_col(self, obj):
        """کمپینِ اولین ورودِ خریدار با لینک به صفحهٔ کمپین (یا «—» اگر از کمپین نیامده یا بازدیدی ندارد) — از پرداخت به کمپین."""
        v = Visitor.objects.filter(user_id=obj.user_id, first_campaign__isnull=False).select_related('first_campaign').order_by('first_seen').first()
        if v is None:
            return mark_safe('<span class="nmi-dim">—</span>')
        return links.a(links.admin_url('campaignlink', v.first_campaign_id), v.first_campaign.name)

    @admin.display(description='منبعِ جذبِ خریدار')
    def buyer_marketing(self, obj):
        """کمپین/منبعِ اولین ورودِ خریدار، میان‌برِ خط زمانی و نقشهٔ حرارتی، و صفحهٔ کاربر."""
        if obj is None or not obj.pk:
            return '-'
        v = Visitor.objects.filter(user_id=obj.user_id).select_related('first_campaign', 'first_source').order_by('first_seen').first()
        if v is None:
            return mark_safe('<span class="nmi-dim">از این کاربر هنوز بازدیدی ثبت نشده است.</span>')
        how = v.first_campaign.name if v.first_campaign_id else (str(v.first_source) if v.first_source_id else 'مستقیم')
        return format_html('<div dir="rtl"><p>اولین ورود: <b>{}</b> · اولین بازدید {}</p><p>{} {} {}</p></div>', how, jdate(v.first_seen, with_time=True),
                           format_html('<a class="nmi-chip" href="{}">خط زمانیِ کاربر</a>', links.timeline_url(user=obj.user_id)),
                           format_html('<a class="nmi-chip" href="{}">نقشهٔ حرارتیِ کاربر</a>', links.heatmap_url(user=obj.user_id, days=365)),
                           format_html('<a class="nmi-chip" href="{}">بازدیدکننده‌ها</a>', links.list_url('visitor', user__id__exact=obj.user_id)))
