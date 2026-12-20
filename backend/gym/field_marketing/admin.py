"""بخشِ مالک در ادمینِ چغر («🧭 بازاریابانِ میدانی»): بازاریابان، مشتری‌ها، صفِ تعارض، برنامه‌ها، دفترِ تغییرات، درآمد و پرداخت، ورودها و گزارش‌ها.

ساخت و تنظیمِ بازاریاب: رمز، کمیسیون، دستمزد، سقف، ماتریسِ دسترسی، لینک و QR؛ برنامه‌ها با تأیید/رد/اصلاح‌خواهی.
همهٔ ویرایش‌های مالک هم با مقدارِ قبلی/تازه در دفترِ تغییرات ثبت می‌شوند. هیچ اکشنی پول جابه‌جا نمی‌کند یا پیامی می‌فرستد.
"""
import datetime as _dt
from datetime import timedelta

from django import forms
from django.contrib import admin, messages
from django.db.models import Count, OuterRef, Q, Subquery, Sum
from django.http import HttpResponseRedirect
from django.template.response import TemplateResponse
from django.urls import reverse
from django.utils import timezone
from django.utils.html import format_html, format_html_join

from accounting.forms import JalaliDateField

from . import attribution, changelog, charts, earnings, exports, fmt, reports, services
from .models import (AttributionConflict, EarningEntry, FieldChangeLog, FieldCustomer, FieldCustomerNote, FieldMarketer,
                     MarketerLoginAudit, MarketerReport, MarketingPlan, Payout)
from .permissions import CUSTOMER_FIELDS, FIELD_KEYS, VISIBILITY_FLAGS

MARKETER_LOGGED = ['full_name', 'phone', 'username', 'is_active', 'must_change_password', 'code', 'landing_path', 'commission_percent',
                   'customer_fee', 'fee_trigger', 'commission_months', 'monthly_fee_cap', 'monthly_commission_cap', 'editable_fields',
                   'can_add_customers', 'can_add_notes'] + [f for f, _, _ in VISIBILITY_FLAGS]
CUSTOMER_LOGGED = ['marketer', 'user', 'full_name', 'phone', 'role', 'gym_name', 'city', 'status', 'tags', 'next_follow_up', 'source',
                   'claim_state', 'fee_eligible', 'commission_from']
PLAN_LOGGED = ['title', 'status', 'period_start', 'period_end', 'goals', 'target_areas', 'segments', 'channels', 'materials', 'kpi_notes',
               'target_customers', 'target_signups', 'target_paying', 'target_revenue', 'owner_comment']


def _who(request):
    """برچسبِ مالک/کارمندِ ادمین برای دفترِ تغییرات (شماره و نام)."""
    u = getattr(request, 'user', None)
    if u is None or not u.is_authenticated:
        return 'ادمین'
    name = ('%s %s' % (u.first_name or '', u.last_name or '')).strip()
    return ('%s (%s)' % (name, u.get_username()) if name else u.get_username())[:120]


def _jd(value, with_time=True):
    """تاریخِ جلالی برای ستون‌ها."""
    return fmt.jdate(value, with_time)


def _list_url(model, **params):
    """نشانیِ فهرستِ ادمینِ یک مدلِ همین اپ با فیلتر."""
    from urllib.parse import urlencode
    return reverse('admin:field_marketing_%s_changelist' % model) + ('?' + urlencode(params) if params else '')


class JalaliDateTimeField(JalaliDateField):
    """تاریخِ جلالی برای ستونِ «تاریخ‌وساعت» (DateTimeField): ورودیِ ۱۴۰۵/۰۹/۲۲ ⇒ نیمه‌شبِ همان روز به وقتِ تهران؛ مقدارِ فعلی به روزِ جلالی نشان داده می‌شود."""

    def to_python(self, value):
        """متنِ جلالی ⇒ datetime ِ آگاه به منطقه (نیمه‌شب)؛ datetime ِ آماده دست‌نخورده."""
        if isinstance(value, _dt.datetime):
            return value
        d = super().to_python(value)
        if d is None:
            return None
        return timezone.make_aware(_dt.datetime.combine(d, _dt.time.min), timezone.get_current_timezone())

    def prepare_value(self, value):
        """datetime ⇒ روزِ محلی برای نمایشِ جلالی."""
        if isinstance(value, _dt.datetime):
            value = timezone.localtime(value).date() if timezone.is_aware(value) else value.date()
        return super().prepare_value(value)


def keep_same_day(cleaned, original):
    """اگر مالک روزِ جلالی را عوض نکرده، همان زمانِ دقیقِ قبلی (با ساعت) بماند تا ذخیرهٔ بی‌تغییر آن را به نیمه‌شب نبرد."""
    if cleaned is None or original is None:
        return cleaned
    if timezone.localtime(cleaned).date() == timezone.localtime(original).date():
        return original
    return cleaned


def jalali_display(field, label):
    """متدِ نمایشیِ فقط‌خواندنیِ جلالی برای یک ستونِ تاریخ/زمان (به‌جای نمایشِ میلادیِ پیش‌فرضِ ادمین)."""
    @admin.display(description=label)
    def _show(self, obj):
        """مقدارِ ستون به جلالی (با ساعت)."""
        return _jd(getattr(obj, field, None)) if obj else '—'
    _show.__name__ = '%s_j' % field
    return _show


# ====================================================================== بازاریاب
class FieldMarketerForm(forms.ModelForm):
    """فرمِ بازاریاب: رمزِ تازه (در ساخت اجباری)، ماتریسِ فیلدهای قابلِ ویرایش با تیک، و اعتبارسنجیِ صفحهٔ مقصد."""
    new_password = forms.CharField(label='رمزِ تازه', required=False, min_length=8, strip=False,
                                   widget=forms.PasswordInput(render_value=False, attrs={'autocomplete': 'new-password', 'dir': 'ltr'}),
                                   help_text='در ساخت اجباری؛ بعداً فقط برای عوض‌کردن پر کنید. رمز هش‌شده ذخیره می‌شود و دیده نمی‌شود.')
    editable_fields = forms.MultipleChoiceField(
        label='فیلدهایی که بعد از ثبت می‌تواند عوض کند', required=False, widget=forms.CheckboxSelectMultiple,
        choices=[(k, '%s%s' % (label, ' (هویتی)' if ident else '')) for k, label, ident in CUSTOMER_FIELDS],
        help_text='هر فیلدِ تیک‌نخورده برای او قفل است. هر ویرایش با مقدارِ قبلی و تازه در «دفترِ تغییرات» می‌آید.')

    class Meta:
        """همهٔ فیلدهای قابلِ ویرایشِ مدل."""
        model = FieldMarketer
        fields = '__all__'

    def clean_new_password(self):
        """رمز در ساختِ بازاریاب اجباری است."""
        pw = self.cleaned_data.get('new_password') or ''
        if not self.instance.pk and not pw:
            raise forms.ValidationError('برای بازاریابِ تازه رمز بگذارید (حداقل ۸ نویسه).')
        return pw

    def clean_editable_fields(self):
        """فقط کلیدهای شناخته‌شده."""
        return [k for k in FIELD_KEYS if k in (self.cleaned_data.get('editable_fields') or [])]

    def clean_landing_path(self):
        """صفحهٔ مقصد فقط مسیرِ داخلیِ سایت (/…)."""
        p = (self.cleaned_data.get('landing_path') or '/').strip()
        if not p.startswith('/') or p.startswith('//') or '\\' in p:
            raise forms.ValidationError('فقط مسیرِ داخلیِ سایت؛ مثلاً / یا /panel/signup/')
        return p


@admin.register(FieldMarketer)
class FieldMarketerAdmin(admin.ModelAdmin):
    """بازاریابان: ساخت، رمز، کمیسیون/دستمزد/سقف، دسترسی‌ها، لینک و QR، خلاصهٔ کار و لینک به همهٔ بخش‌های مرتبط."""
    form = FieldMarketerForm
    list_display = ('full_name', 'username', 'is_active', 'commission_col', 'fee_col', 'customers_col', 'unpaid_col', 'login_col', 'links_col')
    list_filter = ('is_active', 'fee_trigger')
    search_fields = ('full_name', 'username', 'phone', 'code')
    readonly_fields = ('link_panel', 'stats_panel', 'campaign_slug', 'last_login_at_j', 'password_changed_at_j', 'created_at_j')
    actions = ['activate', 'deactivate', 'sync_now']
    last_login_at_j = jalali_display('last_login_at', 'آخرین ورود')
    password_changed_at_j = jalali_display('password_changed_at', 'آخرین تغییرِ رمز')
    created_at_j = jalali_display('created_at', 'ساخته‌شده')
    fieldsets = (
        ('هویت و ورود', {'fields': ('full_name', 'phone', 'username', 'new_password', 'must_change_password', 'is_active',
                                    'last_login_at_j', 'password_changed_at_j')}),
        ('سود و دستمزد', {'fields': ('commission_percent', 'customer_fee', 'fee_trigger', 'commission_months', 'monthly_fee_cap',
                                     'monthly_commission_cap')}),
        ('لینک، QR و پیامِ معرفی', {'fields': ('link_panel', 'code', 'landing_path', 'message_template', 'campaign_slug')}),
        ('دسترسی‌ها: چه چیزی را عوض کند', {'fields': ('can_add_customers', 'can_add_notes', 'editable_fields')}),
        ('دسترسی‌ها: چه چیزی را ببیند', {'fields': tuple(f for f, _, _ in VISIBILITY_FLAGS)}),
        ('کارنامه', {'fields': ('stats_panel', 'owner_notes', 'created_at_j')}),
    )

    def get_queryset(self, request):
        """شمارِ پرونده‌ها و جمعِ درآمدِ پرداخت‌نشده برای ستون‌ها."""
        unpaid = (EarningEntry.objects.filter(marketer=OuterRef('pk'), status__in=('pending', 'approved')).values('marketer')
                  .annotate(s=Sum('amount')).values('s'))
        return super().get_queryset(request).annotate(
            n_cust=Count('customers', filter=~Q(customers__claim_state='rejected'), distinct=True),
            unpaid=Subquery(unpaid[:1]))

    @admin.display(description='درصدِ سود')
    def commission_col(self, obj):
        """درصدِ کمیسیون با رقمِ فارسی و بی‌نمادِ علمی (۱۰٫۰۰ ⇒ «۱۰٪»، نه «۱E+۱٪»؛ chgfield2-fix)."""
        return '%s٪' % fmt.percent(obj.commission_percent)

    @admin.display(description='دستمزدِ هر مشتری')
    def fee_col(self, obj):
        """دستمزدِ جذب و زمانِ حسابش."""
        return '%s تومان (%s)' % (fmt.money(obj.customer_fee), 'ثبت‌نام' if obj.fee_trigger == 'signup' else 'اولین پرداخت')

    @admin.display(description='مشتری‌ها', ordering='n_cust')
    def customers_col(self, obj):
        """تعدادِ پرونده‌ها با لینک به فهرستِ مشتری‌هایش."""
        return format_html('<a href="{}">{}</a>', _list_url('fieldcustomer', marketer__id__exact=obj.pk), fmt.fa(obj.n_cust))

    @admin.display(description='درآمدِ پرداخت‌نشده', ordering='unpaid')
    def unpaid_col(self, obj):
        """جمعِ درآمدِ در انتظار + تأییدشده با لینک به دفترِ درآمد."""
        return format_html('<a href="{}">{}</a>', _list_url('earningentry', marketer__id__exact=obj.pk), fmt.money(obj.unpaid or 0))

    @admin.display(description='آخرین ورود', ordering='last_login_at')
    def login_col(self, obj):
        """آخرین ورود (جلالی)."""
        return _jd(obj.last_login_at)

    @admin.display(description='بخش‌های مرتبط')
    def links_col(self, obj):
        """میان‌بر به گزارش، برنامه‌ها و دفترِ تغییراتِ همین بازاریاب."""
        return format_html('<a href="{}">گزارش</a> · <a href="{}">برنامه‌ها</a> · <a href="{}">تغییرات</a>',
                           reverse('admin:field_marketing_marketerreport_changelist') + '?marketer=%d' % obj.pk,
                           _list_url('marketingplan', marketer__id__exact=obj.pk), _list_url('fieldchangelog', marketer__id__exact=obj.pk))

    @admin.display(description='لینک و QR')
    def link_panel(self, obj):
        """لینکِ رسمیِ بازاریاب، QR (قابلِ ذخیره) و لینکِ مستقیم؛ پیش از ذخیرهٔ اول خالی است."""
        if not obj or not obj.pk:
            return 'پس از ذخیره ساخته می‌شود.'
        share = attribution.share_url(obj)
        qr = attribution.share_url(obj, qr=True)
        png = exports.data_uri(exports.qr_bytes(qr, 'png', 8), 'image/png')
        return format_html(
            '<div dir="rtl"><p>لینکِ رسمی (با آمارِ «کنترل بازدید»): <a href="{0}" target="_blank" dir="ltr">{0}</a></p>'
            '<p>نسخهٔ QR: <span dir="ltr">{1}</span> · لینکِ مستقیم: <span dir="ltr">{2}{3}</span></p>'
            '<p><img src="{4}" alt="QR" style="width:160px;height:160px;border:1px solid #dfe6f3;border-radius:8px"> '
            '<a download="chagher-qr-{5}.png" href="{4}">ذخیرهٔ QR</a></p>'
            '<p class="help">بازاریاب در chagher.ir/marketer/ همین لینک، QR ِ SVG/PNG و کارتِ PDF را دارد. با عوض‌کردنِ «کدِ ارجاع» لینکِ قبلی از کار می‌افتد.</p></div>',
            share, qr, attribution.public_base(), obj.referral_path(), png, obj.code)

    @admin.display(description='خلاصهٔ کار')
    def stats_panel(self, obj):
        """خلاصهٔ کارِ بازاریاب (پرونده‌ها، ثبت‌نام، خریدار، فروش، درآمد) با لینک‌ها."""
        if not obj or not obj.pk:
            return '-'
        s = reports.summary(obj)
        rows = [('پرونده‌ها (پذیرفته / در انتظار)', '%s / %s' % (fmt.fa(s['accepted']), fmt.fa(s['pending'])),
                 _list_url('fieldcustomer', marketer__id__exact=obj.pk)),
                ('ثبت‌نام در چغر', fmt.fa(s['signups']), _list_url('fieldcustomer', marketer__id__exact=obj.pk, user__isnull='False')),
                ('خریدار', fmt.fa(s['paying']), None), ('فروش از مشتری‌ها (تومان)', fmt.money(s['revenue']), None),
                ('درآمد: در انتظار / تأییدشده / پرداخت‌شده', '%s / %s / %s' % (fmt.money(s['pending_amount']), fmt.money(s['approved_amount']),
                                                                              fmt.money(s['paid_amount'])),
                 _list_url('earningentry', marketer__id__exact=obj.pk))]
        body = format_html_join('', '<tr><th style="text-align:right">{}</th><td>{}</td><td>{}</td></tr>',
                                ((a, b, format_html('<a href="{}">باز کن</a>', u) if u else '') for a, b, u in rows))
        return format_html('<table>{}</table>', body)

    def save_model(self, request, obj, form, change):
        """رمزِ تازه را هش می‌کند، تغییرِ تنظیمات را در دفتر ثبت می‌کند و لینکِ کمپینِ nm_insight را می‌سازد/به‌روز می‌کند."""
        before = changelog.snapshot(FieldMarketer.objects.get(pk=obj.pk), MARKETER_LOGGED) if change else None
        pw = form.cleaned_data.get('new_password')
        if pw:
            obj.set_password(pw)
        super().save_model(request, obj, form, change)
        if change:
            changelog.record_diff(obj, before, MARKETER_LOGGED, actor_kind='owner', actor_label=_who(request), request=request,
                                  object_type='marketer', marketer=obj)
        else:
            changelog.record(actor_kind='owner', actor_label=_who(request), marketer=obj, object_type='marketer', object_id=obj.pk,
                             action='create', field_label='ساختِ بازاریاب', new=str(obj), request=request)
        if pw and change:
            changelog.record(actor_kind='owner', actor_label=_who(request), marketer=obj, object_type='marketer', object_id=obj.pk,
                             action='update', field='password', field_label='رمزِ ورود', old='***', new='*** (مالک عوض کرد)', request=request)
        attribution.ensure_campaign(obj)

    @admin.action(description='فعال کن (ورود و لینکِ ارجاع باز)')
    def activate(self, request, qs):
        """بازاریاب‌های انتخاب‌شده را فعال می‌کند (و لینکِ کمپینشان را)."""
        for m in qs:
            if not m.is_active:
                m.is_active = True
                m.save(update_fields=['is_active', 'updated_at'])
                changelog.record(actor_kind='owner', actor_label=_who(request), marketer=m, object_type='marketer', object_id=m.pk,
                                 action='update', field='is_active', field_label='فعال', old='خیر', new='بله', request=request)
            attribution.ensure_campaign(m)
        messages.success(request, 'فعال شد.')

    @admin.action(description='غیرفعال کن (ورود بسته، لینک بی‌اثر، نشست‌ها باطل)')
    def deactivate(self, request, qs):
        """بازاریاب‌های انتخاب‌شده را غیرفعال می‌کند؛ نشستِ بازاریاب با درخواستِ بعدی باطل می‌شود."""
        for m in qs:
            if m.is_active:
                m.is_active = False
                m.save(update_fields=['is_active', 'updated_at'])
                changelog.record(actor_kind='owner', actor_label=_who(request), marketer=m, object_type='marketer', object_id=m.pk,
                                 action='update', field='is_active', field_label='فعال', old='بله', new='خیر', request=request)
            attribution.ensure_campaign(m)
        messages.success(request, 'غیرفعال شد.')

    @admin.action(description='همین حالا هم‌گام کن (انتسابِ دیرهنگام از «کنترل بازدید» + کمیسیون‌های جاافتاده)')
    def sync_now(self, request, qs):
        """sweep و backfill را بی‌درنگ اجرا می‌کند (همان کارِ دستورِ fm_sync)."""
        a = attribution.sweep()
        b = earnings.backfill_all()
        messages.success(request, 'انتسابِ تازه: %s · ردیفِ درآمدِ تازه: %s' % (fmt.fa(a), fmt.fa(b)))


# ====================================================================== مشتری
class NoteInline(admin.TabularInline):
    """یادداشت‌های پرونده؛ قدیمی‌ها فقط خواندنی‌اند و یادداشتِ تازهٔ مالک با نامِ او ثبت می‌شود."""
    model = FieldCustomerNote
    extra = 1
    fields = ('created_at_j', 'author_kind', 'author_label', 'text')
    readonly_fields = ('created_at_j', 'author_kind', 'author_label')
    can_delete = False
    created_at_j = jalali_display('created_at', 'زمان')

    def has_change_permission(self, request, obj=None):
        """یادداشتِ ثبت‌شده عوض نمی‌شود (تاریخچه)."""
        return False


class FieldCustomerForm(forms.ModelForm):
    """فرمِ پروندهٔ مشتری در ادمین: تاریخِ پیگیری جلالی و شماره یکسان."""
    next_follow_up = JalaliDateField(label='پیگیریِ بعدی', required=False)
    commission_from = JalaliDateTimeField(label='کمیسیونِ پرداخت‌ها از', required=False,
                                          help_text='پرداخت‌های پیش از این روز کمیسیون ندارند (معمولاً روزِ ثبت‌نام یا تصمیمِ مالک).')

    class Meta:
        """همهٔ فیلدها."""
        model = FieldCustomer
        fields = '__all__'

    def clean_commission_from(self):
        """روزِ بی‌تغییر ⇒ همان زمانِ دقیقِ قبلی."""
        return keep_same_day(self.cleaned_data.get('commission_from'), self.instance.commission_from if self.instance.pk else None)

    def clean_phone(self):
        """شماره به 09xxxxxxxxx (خالی مجاز)."""
        raw = self.cleaned_data.get('phone') or ''
        if not raw:
            return ''
        p = attribution.normalize_phone(raw)
        if not p:
            raise forms.ValidationError('شمارهٔ موبایل را مثلِ 09123456789 بنویسید.')
        return p


@admin.register(FieldCustomer)
class FieldCustomerAdmin(admin.ModelAdmin):
    """مشتری‌های بازاریابان: مالک همه‌چیز را می‌بیند و عوض می‌کند (همه ثبت می‌شود)؛ لینک به «کنترل بازدید» ِ همان کاربر."""
    form = FieldCustomerForm
    list_display = ('full_name', 'phone', 'marketer', 'role', 'status', 'claim_state', 'source', 'user_col', 'created_col', 'follow_col')
    list_filter = ('claim_state', 'status', 'source', 'role', 'marketer')
    search_fields = ('full_name', 'phone', 'gym_name', 'city', 'tags', 'marketer__full_name', 'marketer__username')
    raw_id_fields = ('user',)
    inlines = [NoteInline]
    readonly_fields = ('insight_panel', 'earnings_panel', 'attributed_at_j', 'created_at_j', 'updated_at_j')
    attributed_at_j = jalali_display('attributed_at', 'زمانِ وصل‌شدن به حسابِ چغر')
    created_at_j = jalali_display('created_at', 'ثبت')
    updated_at_j = jalali_display('updated_at', 'آخرین تغییر')
    fieldsets = (
        ('پرونده', {'fields': ('marketer', 'full_name', 'phone', 'role', 'gym_name', 'city', 'status', 'tags', 'next_follow_up')}),
        ('انتساب', {'fields': ('claim_state', 'source', 'created_by', 'user', 'fee_eligible', 'commission_from', 'attributed_at_j')}),
        ('رفتار و درآمد', {'fields': ('insight_panel', 'earnings_panel', 'created_at_j', 'updated_at_j')}),
    )

    @admin.display(description='حسابِ چغر')
    def user_col(self, obj):
        """لینک به کاربرِ چغر (اگر وصل است)."""
        if not obj.user_id:
            return '—'
        return format_html('<a href="{}">#{}</a>', reverse('admin:app_customuser_change', args=[obj.user_id]), obj.user_id)

    @admin.display(description='ثبت', ordering='created_at')
    def created_col(self, obj):
        """زمانِ ثبت (جلالی)."""
        return _jd(obj.created_at, False)

    @admin.display(description='پیگیری', ordering='next_follow_up')
    def follow_col(self, obj):
        """پیگیریِ بعدی (جلالی)."""
        return _jd(obj.next_follow_up, False) if obj.next_follow_up else ''

    @admin.display(description='کنترل بازدید')
    def insight_panel(self, obj):
        """لینک به خطِ زمانی، نشست‌ها، نقشهٔ حرارتی و ضبطِ همین کاربر در «کنترل بازدید» + خلاصه."""
        if not obj or not obj.user_id:
            return 'به حسابِ چغر وصل نیست.'
        if not attribution.insight_installed():
            return 'بخشِ «کنترل بازدید» روشن نیست.'
        from nm_insight import links
        from nm_insight.related import user_activity
        a = user_activity(obj.user_id, recent=0)
        chips = [('خطِ زمانی', links.timeline_url(user=obj.user_id)), ('نشست‌ها', links.list_url('session', user__id__exact=obj.user_id)),
                 ('رویدادها', links.list_url('event', user__id__exact=obj.user_id)), ('نقشهٔ حرارتی', links.heatmap_url(user=obj.user_id, days=365)),
                 ('ضبطِ نشست', links.replay_url(user=obj.user_id))]
        return format_html('<p>نشست: {} · صفحه: {} · کلیک: {} · اولین کمپین: {}</p><p>{}</p>', fmt.fa(a['sessions']), fmt.fa(a['pageviews']),
                           fmt.fa(a['clicks']), a['campaign'].name if a.get('campaign') else '—',
                           format_html_join(' · ', '<a href="{}">{}</a>', ((u, t) for t, u in chips if u)))

    @admin.display(description='درآمدِ بازاریاب از این مشتری')
    def earnings_panel(self, obj):
        """ردیف‌های درآمد و تاریخچهٔ تغییراتِ همین پرونده (لینک)."""
        if not obj or not obj.pk:
            return '-'
        t = earnings.totals(obj.earnings.all())
        return format_html('کل: {} تومان (در انتظار {}، تأییدشده {}، پرداخت‌شده {}) · <a href="{}">ردیف‌ها</a> · <a href="{}">دفترِ تغییرات</a>',
                           fmt.money(t['earned']), fmt.money(t['pending']), fmt.money(t['approved']), fmt.money(t['paid']),
                           _list_url('earningentry', customer__id__exact=obj.pk), _list_url('fieldchangelog', customer__id__exact=obj.pk))

    def save_model(self, request, obj, form, change):
        """ذخیره با ثبتِ هر فیلدِ عوض‌شده (انجام‌دهنده = مالک)؛ اگر مالک حسابِ چغر را وصل کرد، زمان و درآمد هم ساخته می‌شود."""
        before = changelog.snapshot(FieldCustomer.objects.get(pk=obj.pk), CUSTOMER_LOGGED) if change else None
        if not change:
            obj.created_by = 'owner'
            obj.source = obj.source or 'owner'
        super().save_model(request, obj, form, change)
        if change:
            changelog.record_diff(obj, before, CUSTOMER_LOGGED, actor_kind='owner', actor_label=_who(request), request=request, customer=obj)
        else:
            changelog.record(actor_kind='owner', actor_label=_who(request), customer=obj, action='create', field_label='ساختِ پرونده (مالک)',
                             new=str(obj), request=request)
        if obj.is_accepted and obj.user_id and obj.attributed_at is None:
            attribution.link(obj, obj.user, new_signup=False, actor_kind='owner', actor_label=_who(request), request=request)

    def save_formset(self, request, form, formset, change):
        """یادداشتِ تازه با نوشتهٔ «مالک» و نامِ کاربرِ ادمین ذخیره و ثبت می‌شود."""
        for inst in formset.save(commit=False):
            if isinstance(inst, FieldCustomerNote) and not inst.pk:
                services.owner_note(form.instance, inst.text, _who(request), request=request)
        formset.save_m2m()


# ====================================================================== تعارض
@admin.register(AttributionConflict)
class AttributionConflictAdmin(admin.ModelAdmin):
    """صفِ تعارضِ انتساب: مالک مشتری را به مدعی می‌دهد یا ادعا را رد می‌کند (با دکمه یا اکشن)؛ همه ثبت می‌شود."""
    change_form_template = 'admin/field_marketing/attributionconflict/change_form.html'
    list_display = ('created_col', 'kind', 'phone', 'claimant_col', 'holder_col', 'user_col', 'status')
    list_filter = ('status', 'kind')
    search_fields = ('phone', 'claimant__full_name', 'claimant__marketer__full_name', 'holder__marketer__full_name')
    readonly_fields = ('claimant', 'holder', 'user', 'phone', 'kind', 'status', 'created_at_j', 'decided_at_j', 'decided_by', 'compare_panel')
    fields = ('compare_panel', 'kind', 'phone', 'claimant', 'holder', 'user', 'grant_fee', 'owner_note', 'status', 'created_at_j',
              'decided_at_j', 'decided_by')
    created_at_j = jalali_display('created_at', 'زمان')
    decided_at_j = jalali_display('decided_at', 'زمانِ تصمیم')
    actions = ['award_action', 'reject_action']

    def has_add_permission(self, request):
        """تعارض را فقط سامانه می‌سازد."""
        return False

    def has_delete_permission(self, request, obj=None):
        """تعارض پاک نمی‌شود (تاریخچه)."""
        return False

    @admin.display(description='زمان', ordering='created_at')
    def created_col(self, obj):
        """زمان (جلالی)."""
        return _jd(obj.created_at)

    @admin.display(description='مدعی')
    def claimant_col(self, obj):
        """بازاریابِ مدعی و پرونده‌اش."""
        c = obj.claimant
        return format_html('<a href="{}">{}</a> ({})', reverse('admin:field_marketing_fieldcustomer_change', args=[c.pk]), c.marketer.full_name,
                           c.get_source_display())

    @admin.display(description='پروندهٔ موجود')
    def holder_col(self, obj):
        """بازاریابِ فعلی (اگر هست)."""
        h = obj.holder
        if h is None:
            return '—'
        return format_html('<a href="{}">{}</a> ({})', reverse('admin:field_marketing_fieldcustomer_change', args=[h.pk]), h.marketer.full_name,
                           h.get_claim_state_display())

    @admin.display(description='حسابِ چغر')
    def user_col(self, obj):
        """کاربرِ چغر (اگر هست) با تاریخِ عضویت."""
        if not obj.user_id:
            return 'هنوز ثبت‌نام نکرده'
        return format_html('<a href="{}">#{}</a> · عضو از {}', reverse('admin:app_customuser_change', args=[obj.user_id]), obj.user_id,
                           _jd(obj.user.date_joined, False))

    @admin.display(description='مقایسه')
    def compare_panel(self, obj):
        """کنارِ هم: پروندهٔ مدعی و پروندهٔ موجود (بازاریاب، راهِ جذب، زمانِ ثبت، وضعیت) و همهٔ ادعاهای همین شماره."""
        if obj is None:
            return '-'
        q = Q(phone=obj.phone) if obj.phone else Q(pk__in=[])
        if obj.user_id:
            q |= Q(user_id=obj.user_id)
        rows = FieldCustomer.objects.filter(q).select_related('marketer').order_by('created_at')
        body = format_html_join('', '<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>',
                                ((r.marketer.full_name, r.get_source_display(), _jd(r.created_at), r.get_claim_state_display(),
                                  r.get_status_display()) for r in rows))
        return format_html('<table><tr><th>بازاریاب</th><th>راهِ جذب</th><th>ثبت</th><th>انتساب</th><th>پیگیری</th></tr>{}</table>'
                           '<p class="help">«به مدعی بده»: پرونده‌های دیگر رد و درآمدِ پرداخت‌نشده‌شان باطل می‌شود. «رد کن»: مدعی رد می‌شود؛ اگر پروندهٔ موجود سرنخِ بی‌حساب است به حسابِ چغر وصل می‌شود.</p>',
                           body)

    def response_change(self, request, obj):
        """دکمه‌های «به مدعی بده» و «رد کن» در صفحهٔ تعارض (پس از ذخیرهٔ توضیح و تیکِ دستمزد)."""
        if '_fm_award' in request.POST or '_fm_reject' in request.POST:
            obj.refresh_from_db()
            if '_fm_award' in request.POST:
                attribution.award(obj, by_label=_who(request), request=request)
                messages.success(request, 'مشتری به بازاریابِ مدعی داده شد.')
            else:
                attribution.reject(obj, by_label=_who(request), request=request)
                messages.success(request, 'ادعا رد شد.')
            return HttpResponseRedirect(reverse('admin:field_marketing_attributionconflict_changelist'))
        return super().response_change(request, obj)

    @admin.action(description='به مدعی بده')
    def award_action(self, request, qs):
        """تعارض‌های باز ⇒ به مدعی."""
        n = 0
        for c in qs.filter(status='open'):
            attribution.award(c, by_label=_who(request), request=request)
            n += 1
        messages.success(request, '%s مورد تصمیم گرفته شد.' % fmt.fa(n))

    @admin.action(description='ادعا را رد کن (نزدِ پروندهٔ موجود بماند)')
    def reject_action(self, request, qs):
        """تعارض‌های باز ⇒ ردِ مدعی."""
        n = 0
        for c in qs.filter(status='open'):
            attribution.reject(c, by_label=_who(request), request=request)
            n += 1
        messages.success(request, '%s مورد تصمیم گرفته شد.' % fmt.fa(n))


# ====================================================================== برنامه
class MarketingPlanForm(forms.ModelForm):
    """فرمِ برنامه در ادمین با تاریخِ جلالی و کنترلِ بازه."""
    period_start = JalaliDateField(label='از تاریخ')
    period_end = JalaliDateField(label='تا تاریخ')

    class Meta:
        """همهٔ فیلدها."""
        model = MarketingPlan
        fields = '__all__'

    def clean(self):
        """پایانِ بازه پیش از آغاز نباشد."""
        d = super().clean()
        if d.get('period_start') and d.get('period_end') and d['period_end'] < d['period_start']:
            self.add_error('period_end', 'پایانِ بازه پیش از آغازش است.')
        return d


@admin.register(MarketingPlan)
class MarketingPlanAdmin(admin.ModelAdmin):
    """برنامه‌های مارکتینگ: مالک برنامه می‌دهد (فعال یا پیش‌نویس) و پیشنهادِ بازاریاب را تأیید/رد/اصلاح‌خواهی می‌کند؛ پیشرفت از دادهٔ واقعی."""
    form = MarketingPlanForm
    change_form_template = 'admin/field_marketing/marketingplan/change_form.html'
    list_display = ('title', 'marketer', 'origin', 'status', 'period_col', 'progress_col')
    list_filter = ('status', 'origin', 'marketer')
    search_fields = ('title', 'goals', 'marketer__full_name')
    readonly_fields = ('progress_panel', 'created_at_j', 'decided_at_j', 'marketer_note_view')
    actions = ['approve_action', 'reject_action', 'changes_action', 'done_action']
    created_at_j = jalali_display('created_at', 'ساخته‌شده')
    decided_at_j = jalali_display('decided_at', 'زمانِ تصمیمِ مالک')
    fieldsets = (
        (None, {'fields': ('marketer', 'title', 'origin', 'status', 'based_on', 'period_start', 'period_end')}),
        ('محتوا', {'fields': ('goals', 'target_areas', 'segments', 'channels', 'materials', 'kpi_notes')}),
        ('هدف‌های عددی', {'fields': ('target_customers', 'target_signups', 'target_paying', 'target_revenue')}),
        ('تصمیم و گفتگو', {'fields': ('marketer_note_view', 'owner_comment', 'decided_at_j', 'created_at_j')}),
        ('پیشرفت', {'fields': ('progress_panel',)}),
    )

    def get_changeform_initial_data(self, request):
        """برنامهٔ تازهٔ مالک پیش‌فرض «فعال» و «مالک داده»."""
        d = super().get_changeform_initial_data(request)
        d.setdefault('origin', 'owner')
        d.setdefault('status', 'active')
        return d

    @admin.display(description='توضیحِ بازاریاب')
    def marketer_note_view(self, obj):
        """توضیحی که بازاریاب کنارِ پیشنهادش نوشته (فقط خواندنی برای مالک)."""
        return (obj.marketer_note or '—') if obj else '—'

    @admin.display(description='بازه')
    def period_col(self, obj):
        """بازهٔ برنامه (جلالی)."""
        return '%s تا %s' % (_jd(obj.period_start, False), _jd(obj.period_end, False))

    @admin.display(description='پیشرفت')
    def progress_col(self, obj):
        """خلاصهٔ پیشرفت برای برنامهٔ فعال/پایان‌یافته."""
        if obj.status not in ('active', 'done', 'replaced'):
            return '—'
        return ' · '.join('%s: %s/%s' % (r['label'].split(' (')[0], r['value'], r['target']) for r in reports.plan_progress(obj))

    @admin.display(description='پیشرفت در برابرِ هدف')
    def progress_panel(self, obj):
        """جدولِ پیشرفتِ برنامه با درصد."""
        if not obj or not obj.pk:
            return '-'
        body = format_html_join('', '<tr><th style="text-align:right">{}</th><td>{}</td><td>{}</td><td>{}</td></tr>',
                                ((r['label'], r['value'], r['target'], ('%s٪' % fmt.fa(r['raw_pct'])) if r['raw_pct'] is not None else '—')
                                 for r in reports.plan_progress(obj)))
        return format_html('<table><tr><th>شاخص</th><th>واقعی</th><th>هدف</th><th>درصد</th></tr>{}</table>', body)

    def save_model(self, request, obj, form, change):
        """ذخیره با ثبتِ تغییراتِ مالک در دفتر (روی برنامه)."""
        before = changelog.snapshot(MarketingPlan.objects.get(pk=obj.pk), PLAN_LOGGED) if change else None
        super().save_model(request, obj, form, change)
        if change:
            changelog.record_diff(obj, before, PLAN_LOGGED, actor_kind='owner', actor_label=_who(request), request=request, object_type='plan',
                                  marketer=obj.marketer)
        else:
            changelog.record(actor_kind='owner', actor_label=_who(request), marketer=obj.marketer, object_type='plan', object_id=obj.pk,
                             action='create', field_label='برنامهٔ تازهٔ مالک', new='%s (%s)' % (obj.title, obj.get_status_display()),
                             request=request)

    def response_change(self, request, obj):
        """دکمه‌های تأیید/رد/اصلاح‌خواهی در صفحهٔ پیشنهاد (نظرِ مالک همان فیلدِ «نظرِ مالک» است)."""
        for key, decision, msg in (('_fm_approve', 'approve', 'تأیید شد و فعال است.'), ('_fm_reject', 'reject', 'رد شد.'),
                                   ('_fm_changes', 'changes', 'برای اصلاح به بازاریاب برگشت.')):
            if key in request.POST:
                obj.refresh_from_db()
                services.decide_plan(obj, decision, _who(request), request=request)
                messages.success(request, msg)
                return HttpResponseRedirect(reverse('admin:field_marketing_marketingplan_change', args=[obj.pk]))
        return super().response_change(request, obj)

    def _decide(self, request, qs, decision):
        """اکشنِ دسته‌ایِ تصمیم روی برنامه‌ها."""
        for p in qs:
            services.decide_plan(p, decision, _who(request), request=request)
        messages.success(request, 'انجام شد.')

    @admin.action(description='تأیید (فعال)')
    def approve_action(self, request, qs):
        """پیشنهادها ⇒ فعال."""
        self._decide(request, qs, 'approve')

    @admin.action(description='رد')
    def reject_action(self, request, qs):
        """پیشنهادها ⇒ رد."""
        self._decide(request, qs, 'reject')

    @admin.action(description='اصلاح بخواه')
    def changes_action(self, request, qs):
        """پیشنهادها ⇒ «مالک اصلاح خواسته»."""
        self._decide(request, qs, 'changes')

    @admin.action(description='پایان‌یافته')
    def done_action(self, request, qs):
        """برنامه‌ها ⇒ پایان‌یافته."""
        self._decide(request, qs, 'done')


# ====================================================================== دفترِ تغییرات
class ChangedFieldFilter(admin.SimpleListFilter):
    """فیلترِ «کدام فیلد» با نامِ فارسیِ فیلد (نه کلیدِ لاتینِ آن)."""
    title = 'کدام فیلد'
    parameter_name = 'field'

    def lookups(self, request, model_admin):
        """فیلدهایی که در دفتر آمده‌اند با برچسبِ فارسی‌شان."""
        rows = FieldChangeLog.objects.exclude(field='').values_list('field', 'field_label').distinct()
        seen = {}
        for key, label in rows:
            seen.setdefault(key, label or key)
        return sorted(seen.items(), key=lambda kv: kv[1])

    def queryset(self, request, queryset):
        """محدود به فیلدِ انتخاب‌شده."""
        return queryset.filter(field=self.value()) if self.value() else queryset


@admin.register(FieldChangeLog)
class FieldChangeLogAdmin(admin.ModelAdmin):
    """دفترِ تغییرات (فقط خواندنی): چه کسی، کِی، کدام مشتری/برنامه، کدام فیلد، مقدارِ قبلی و تازه، آی‌پی و دستگاه؛ با فیلتر و جست‌وجو."""
    list_display = ('when_col', 'customer_col', 'actor_col', 'action', 'field_label', 'old_col', 'new_col', 'where_col')
    list_filter = ('actor_kind', 'action', 'object_type', ChangedFieldFilter, ('created_at', admin.DateFieldListFilter), 'marketer')
    readonly_fields = ('created_at_j', 'marketer', 'customer', 'actor_kind', 'actor_label', 'object_type', 'object_id', 'action', 'field',
                       'field_label', 'old_value', 'new_value', 'ip', 'device', 'user_agent')
    fields = readonly_fields
    created_at_j = jalali_display('created_at', 'زمان')
    search_fields = ('old_value', 'new_value', 'customer__full_name', 'customer__phone', 'actor_label', 'field_label', 'ip')
    list_select_related = ('marketer', 'customer')
    date_hierarchy = None

    def has_add_permission(self, request):
        """دفتر را فقط سامانه می‌نویسد."""
        return False

    def has_change_permission(self, request, obj=None):
        """دفتر عوض نمی‌شود."""
        return False

    def has_delete_permission(self, request, obj=None):
        """دفتر پاک نمی‌شود."""
        return False

    @admin.display(description='زمان', ordering='created_at')
    def when_col(self, obj):
        """زمان (جلالی با ساعت)."""
        return _jd(obj.created_at)

    @admin.display(description='روی چه (مشتری / برنامه / بازاریاب)')
    def customer_col(self, obj):
        """لینک به پروندهٔ مشتری، برنامه یا بازاریاب، با نامِ بازاریابِ صاحبِ رکورد زیرش."""
        who = format_html('<br><small class="nmi-dim">{}</small>', obj.marketer.full_name) if obj.marketer_id else ''
        if obj.customer_id:
            return format_html('<a href="{}">{}</a>{}', reverse('admin:field_marketing_fieldcustomer_change', args=[obj.customer_id]),
                               obj.customer, who)
        if obj.object_type == 'plan' and obj.object_id:
            return format_html('<a href="{}">برنامه #{}</a>{}', reverse('admin:field_marketing_marketingplan_change', args=[obj.object_id]),
                               obj.object_id, who)
        if obj.marketer_id:
            return format_html('{}: <a href="{}">{}</a>', obj.get_object_type_display(),
                               reverse('admin:field_marketing_fieldmarketer_change', args=[obj.marketer_id]), obj.marketer.full_name)
        return obj.get_object_type_display()

    @admin.display(description='چه کسی')
    def actor_col(self, obj):
        """نوعِ انجام‌دهنده و (کوچک) نامش."""
        return format_html('{}<br><small>{}</small>', obj.get_actor_kind_display(), obj.actor_label or '')

    @admin.display(description='از کجا')
    def where_col(self, obj):
        """آی‌پی و دستگاهِ انجام‌دهنده (کوچک)."""
        return format_html('<small dir="ltr">{}</small><br><small>{}</small>', obj.ip or '—', obj.device or '')

    @admin.display(description='مقدارِ قبلی')
    def old_col(self, obj):
        """مقدارِ قبلی (کوتاه‌شده؛ متنِ کامل در صفحهٔ جزئیات)."""
        return obj.old_value[:80]

    @admin.display(description='مقدارِ تازه')
    def new_col(self, obj):
        """مقدارِ تازه (کوتاه‌شده)."""
        return obj.new_value[:80]


# ====================================================================== درآمد و پرداخت
class EarningEntryForm(forms.ModelForm):
    """فرمِ ردیفِ درآمد: مالک فقط «اصلاحِ دستی» می‌سازد (مثبت یا منفی)؛ تاریخ جلالی."""
    earned_at = JalaliDateTimeField(label='زمانِ کسب', initial=timezone.now)

    class Meta:
        """فیلدهای قابلِ ورودِ مالک."""
        model = EarningEntry
        fields = ('marketer', 'customer', 'amount', 'note', 'earned_at')

    def clean_earned_at(self):
        """روزِ بی‌تغییر ⇒ همان زمانِ دقیقِ قبلی؛ ردیفِ تازه با روزِ امروز ⇒ همین لحظه (تا در گزارشِ امروز بیاید)."""
        v = self.cleaned_data.get('earned_at')
        if self.instance.pk:
            return keep_same_day(v, self.instance.earned_at)
        return keep_same_day(v, timezone.now())


@admin.register(EarningEntry)
class EarningEntryAdmin(admin.ModelAdmin):
    """دفترِ درآمد: دستمزدِ جذب و کمیسیونِ هر پرداخت (خودکار) + اصلاحِ دستی؛ تأیید، باطل و ثبتِ پرداخت با اکشن (بی‌انتقالِ خودکارِ پول)."""
    form = EarningEntryForm
    list_display = ('when_col', 'marketer', 'customer', 'kind', 'base_col', 'rate_col', 'amount_col', 'status', 'payout', 'note')
    list_filter = ('status', 'kind', 'marketer', ('earned_at', admin.DateFieldListFilter))
    search_fields = ('customer__full_name', 'customer__phone', 'marketer__full_name', 'note')
    list_select_related = ('marketer', 'customer', 'payout')
    actions = ['approve_action', 'void_action', 'pay_action']

    def get_readonly_fields(self, request, obj=None):
        """ردیفِ خودکار (دستمزد/کمیسیون) فقط خواندنی است؛ وضعیت فقط با اکشن عوض می‌شود."""
        if obj is not None and obj.kind != EarningEntry.KIND_ADJUST:
            return ('marketer', 'customer', 'purchase', 'kind', 'base_amount', 'rate', 'amount', 'status', 'payout', 'note', 'earned_at_j',
                    'approved_at_j', 'approved_by')
        return ('kind', 'status', 'payout', 'approved_at_j', 'approved_by')

    earned_at_j = jalali_display('earned_at', 'زمانِ کسب')
    approved_at_j = jalali_display('approved_at', 'زمانِ تأیید')

    def get_fields(self, request, obj=None):
        """فیلدهای فرم (ساخت: فقط اصلاحِ دستی)."""
        if obj is None:
            return ('marketer', 'customer', 'amount', 'note', 'earned_at')
        if obj.kind != EarningEntry.KIND_ADJUST:
            return ('marketer', 'customer', 'purchase', 'kind', 'base_amount', 'rate', 'amount', 'status', 'payout', 'note', 'earned_at_j',
                    'approved_at_j', 'approved_by')
        return ('marketer', 'customer', 'kind', 'amount', 'status', 'payout', 'note', 'earned_at', 'approved_at_j', 'approved_by')

    def has_delete_permission(self, request, obj=None):
        """ردیفِ درآمد پاک نمی‌شود؛ «باطل» کنید."""
        return False

    def save_model(self, request, obj, form, change):
        """اصلاحِ دستیِ تازه با نوعِ «اصلاح» و ثبت در دفترِ تغییرات."""
        if not change:
            obj.kind = EarningEntry.KIND_ADJUST
        super().save_model(request, obj, form, change)
        changelog.record(actor_kind='owner', actor_label=_who(request), marketer=obj.marketer, customer=obj.customer, object_type='earning',
                         object_id=obj.pk, action='create' if not change else 'update', field='amount', field_label='اصلاحِ دستیِ درآمد',
                         new='%s تومان · %s' % (fmt.money(obj.amount), obj.note), request=request)

    @admin.display(description='زمان', ordering='earned_at')
    def when_col(self, obj):
        """زمانِ کسب (جلالی)."""
        return _jd(obj.earned_at)

    @admin.display(description='مبلغِ پایه')
    def base_col(self, obj):
        """مبلغِ پرداختِ مشتری یا دستمزدِ پایه."""
        return fmt.money(obj.base_amount)

    @admin.display(description='درصد', ordering='rate')
    def rate_col(self, obj):
        """درصدِ ردیف با رقمِ فارسی و بی‌صفرِ اضافه (۱۰٫۰۰ ⇒ «۱۰٪»؛ chgfield2-fix)."""
        return '%s٪' % fmt.percent(obj.rate)

    @admin.display(description='درآمد (تومان)', ordering='amount')
    def amount_col(self, obj):
        """مبلغِ درآمد."""
        return fmt.money(obj.amount)

    @admin.action(description='تأیید کن')
    def approve_action(self, request, qs):
        """در انتظار ⇒ تأییدشده."""
        n = earnings.approve(qs, _who(request))
        messages.success(request, '%s ردیف تأیید شد.' % fmt.fa(n))

    @admin.action(description='باطل کن')
    def void_action(self, request, qs):
        """پرداخت‌نشده‌ها ⇒ باطل."""
        n = earnings.void(qs, _who(request))
        messages.success(request, '%s ردیف باطل شد.' % fmt.fa(n))

    @admin.action(description='پرداخت را ثبت کن (برای ردیف‌های تأییدشده؛ پول را خودتان جابه‌جا می‌کنید)')
    def pay_action(self, request, qs):
        """برای ردیف‌های تأییدشده یک «پرداخت» به ازای هر بازاریاب می‌سازد و به صفحهٔ آن می‌برد تا روش و شمارهٔ پیگیری را بنویسید."""
        payouts = earnings.make_payouts(qs, _who(request))
        if not payouts:
            messages.warning(request, 'هیچ ردیفِ «تأییدشده‌ای» انتخاب نشده بود؛ اول تأیید کنید.')
            return None
        messages.success(request, '%s پرداخت ثبت شد؛ روش و شمارهٔ پیگیری را در صفحهٔ پرداخت بنویسید.' % fmt.fa(len(payouts)))
        if len(payouts) == 1:
            return HttpResponseRedirect(reverse('admin:field_marketing_payout_change', args=[payouts[0].pk]))
        return HttpResponseRedirect(reverse('admin:field_marketing_payout_changelist'))


class PayoutEntryInline(admin.TabularInline):
    """ردیف‌های درآمدِ پوشش‌داده‌شده با این پرداخت (فقط خواندنی)."""
    model = EarningEntry
    fk_name = 'payout'
    extra = 0
    can_delete = False
    fields = ('earned_at', 'customer', 'kind', 'amount', 'status')
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        """ردیف از این‌جا اضافه نمی‌شود."""
        return False


class PayoutForm(forms.ModelForm):
    """فرمِ پرداخت با تاریخِ جلالی."""
    paid_on = JalaliDateField(label='تاریخِ پرداخت')

    class Meta:
        """فیلدهای قابلِ ورودِ مالک."""
        model = Payout
        fields = ('marketer', 'amount', 'paid_on', 'method', 'reference', 'note')


@admin.register(Payout)
class PayoutAdmin(admin.ModelAdmin):
    """پرداخت‌های واقعیِ مالک به بازاریابان (ثبتِ دستی: روش و شمارهٔ پیگیری)."""
    form = PayoutForm
    list_display = ('paid_col', 'marketer', 'amount_col', 'method', 'reference', 'entries_col')
    list_filter = ('marketer',)
    search_fields = ('reference', 'note', 'marketer__full_name')
    inlines = [PayoutEntryInline]

    def has_delete_permission(self, request, obj=None):
        """پرداخت پاک نمی‌شود (سند)."""
        return False

    @admin.display(description='تاریخ', ordering='paid_on')
    def paid_col(self, obj):
        """تاریخِ پرداخت (جلالی)."""
        return _jd(obj.paid_on, False)

    @admin.display(description='مبلغ (تومان)', ordering='amount')
    def amount_col(self, obj):
        """مبلغ."""
        return fmt.money(obj.amount)

    @admin.display(description='ردیف‌ها')
    def entries_col(self, obj):
        """تعدادِ ردیف‌های درآمدِ این پرداخت با لینک."""
        return format_html('<a href="{}">{}</a>', _list_url('earningentry', payout__id__exact=obj.pk), fmt.fa(obj.entries.count()))

    def save_model(self, request, obj, form, change):
        """ثبت‌کننده و دفترِ تغییرات."""
        if not change:
            obj.created_by = _who(request)
        super().save_model(request, obj, form, change)
        changelog.record(actor_kind='owner', actor_label=_who(request), marketer=obj.marketer, object_type='earning', object_id=obj.pk,
                         action='update' if change else 'create', field='payout', field_label='پرداخت به بازاریاب',
                         new='%s تومان · %s · %s' % (fmt.money(obj.amount), obj.method, obj.reference), request=request)


@admin.register(MarketerLoginAudit)
class MarketerLoginAuditAdmin(admin.ModelAdmin):
    """ورودهای پنلِ بازاریاب (موفق، ناموفق، قفل) با آی‌پی و دستگاه؛ فقط خواندنی."""
    list_display = ('when_col', 'username', 'marketer', 'success', 'reason', 'ip', 'device')
    list_filter = ('success', 'reason', 'marketer')
    search_fields = ('username', 'ip')

    def has_add_permission(self, request):
        """فقط سامانه می‌نویسد."""
        return False

    def has_change_permission(self, request, obj=None):
        """عوض نمی‌شود."""
        return False

    @admin.display(description='زمان', ordering='created_at')
    def when_col(self, obj):
        """زمان (جلالی)."""
        return _jd(obj.created_at)


# ====================================================================== گزارش‌ها
@admin.register(MarketerReport)
class MarketerReportAdmin(admin.ModelAdmin):
    """صفحهٔ گزارش‌های مالک: کلی (هر بازاریاب)، هفتگی، ماهانه با نمودار، مشتری‌های یک بازاریاب، و خروجیِ اکسل/PDF."""

    def has_add_permission(self, request):
        """گزارش ساختنی نیست."""
        return False

    def has_change_permission(self, request, obj=None):
        """فقط دیدن."""
        return False

    def has_delete_permission(self, request, obj=None):
        """فقط دیدن."""
        return False

    def has_view_permission(self, request, obj=None):
        """هر کسی که بازاریاب‌ها را می‌بیند گزارش را هم می‌بیند."""
        return request.user.has_perm('field_marketing.view_fieldmarketer') or request.user.has_perm('field_marketing.view_marketerreport')

    def changelist_view(self, request, extra_context=None):
        """گزارش با فیلترهای «بازاریاب» و «هفتگی/ماهانه» و «بازه»؛ ?export=xlsx|pdf خروجی."""
        attribution.maybe_sweep()
        G = request.GET
        marketers = FieldMarketer.objects.all().order_by('full_name')
        one = None
        if (G.get('marketer') or '').isdigit():
            one = marketers.filter(pk=int(G['marketer'])).first()
        chosen = [one] if one else list(marketers)
        kind = 'month' if G.get('by') == 'month' else 'week'
        count = 6 if kind == 'month' else 12
        try:
            days = int(G.get('days') or 0)
        except ValueError:
            days = 0
        start = timezone.now() - timedelta(days=days) if days else None
        ser = reports.series(chosen, kind, count) if chosen else []
        table, total = reports.overall(chosen, start, None)
        rows = reports.customer_rows(one) if one else []
        if G.get('export') == 'xlsx':
            from .views import _report_sheets
            sheets = [('بازاریابان', ['بازاریاب', 'پرونده', 'پذیرفته', 'در انتظار', 'ثبت‌نام', 'خریدار', 'فروش', 'دستمزد', 'کمیسیون', 'کلِ درآمد',
                                      'در انتظارِ تأیید', 'تأییدشده', 'پرداخت‌شده'],
                       [[r['marketer'].full_name, r['customers'], r['accepted'], r['pending'], r['signups'], r['paying'], r['revenue'], r['fees'],
                         r['commission'], r['earned'], r['pending_amount'], r['approved_amount'], r['paid_amount']] for r in table])]
            sheets += _report_sheets(reports.summary(one) if one else total, ser if kind == 'week' else reports.series(chosen, 'week', 12),
                                     ser if kind == 'month' else reports.series(chosen, 'month', 6), rows, True)[1:]
            return exports.download(exports.xlsx(sheets), 'field-marketers-report.xlsx', exports.XLSX_TYPE)
        ctx = dict(self.admin_site.each_context(request), title='گزارشِ بازاریابانِ میدانی', marketers=marketers, one=one, by=kind, days=days,
                   series=ser, table=table, total=total, rows=rows,
                   chart_new=charts.bar_chart(ser, 'new', 'مشتریِ تازه'), chart_signups=charts.bar_chart(ser, 'signups', 'ثبت‌نام در چغر'),
                   chart_revenue=charts.bar_chart(ser, 'revenue', 'فروش از مشتری‌های بازاریابان (تومان)', money=True),
                   chart_earned=charts.bar_chart(ser, 'earned', 'درآمدِ بازاریابان (تومان)', money=True),
                   open_conflicts=AttributionConflict.objects.filter(status='open').count(),
                   proposed=MarketingPlan.objects.filter(status='proposed').count(),
                   pending_entries=EarningEntry.objects.filter(status='pending').count(), opts=self.model._meta, fmt=fmt)
        if G.get('export') == 'pdf':
            pdf = exports.pdf_from_template('field_marketing/pdf_report.html', {
                'title': 'گزارشِ بازاریابانِ میدانی%s' % (': %s' % one.full_name if one else ''), 'total': reports.summary(one) if one else None,
                'owner_table': table, 'owner_total': total, 'weekly': ser if kind == 'week' else [], 'monthly': ser if kind == 'month' else [],
                'rows': rows, 'see_payments': True, 'chart_w': ctx['chart_new'], 'chart_e': ctx['chart_earned'], 'logo': exports.logo_data_uri()})
            if pdf is None:
                messages.error(request, 'ساختِ PDF ممکن نشد؛ خروجیِ اکسل را بگیرید.')
            else:
                return exports.download(pdf, 'field-marketers-report.pdf', 'application/pdf')
        return TemplateResponse(request, 'admin/field_marketing/report.html', ctx)
