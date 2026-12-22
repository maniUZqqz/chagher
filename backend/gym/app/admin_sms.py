# -*- coding: utf-8 -*-
"""ادمینِ پیامک (chgsms): «تنظیماتِ پیامک»، «پیامک‌های انبوه»، «فهرستِ لغو» و «گزارشِ کدها». app/admin.py آن را بار می‌کند.

هیچ ارسالِ انبوهی در درخواستِ وب انجام نمی‌شود؛ دکمه‌ها فقط وضعیت را عوض می‌کنند و کارگر (sms_worker) می‌فرستد.
تنها درخواست‌های شبکهٔ این فایل: «آزمایشِ اتصال» (بی‌ارسال) و «پیامکِ آزمایشی» (یک پیامک، با تأیید).
"""
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import HttpResponseRedirect
from django.shortcuts import get_object_or_404
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.utils.html import format_html
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_POST

from field_marketing import fmt

from . import admin_sms_dash, sms_bulk, sms_provider
from .models_sms import SMSCampaign, SMSOptOut, SMSProviderLog, SMSRecipient, SMSSettings
from .sms_forms import TEMPLATE_FIELDS, ComposeForm, ScheduleMixin, SMSSettingsForm, TestSMSForm
from .smsir import SmsIrError

# chgsmsdash: /admin/sms/ (داشبورد، ردیف‌ها، اکسل)
admin_sms_dash.install()

#: کلیدِ نشست برای کاربرانی که از فهرستِ کاربران انتخاب شده‌اند
PICK_KEY = 'sms_bulk_picked'
EXCLUDED_FA = {'invalid': 'شمارهٔ نادرست', 'duplicate': 'تکراری', 'optout': 'لغوِ تبلیغات', 'other': 'غیرمجاز'}


#: عددِ اعتبار/هزینه با رقمِ فارسی (None ⇒ «نامعلوم»)
number = fmt.number


@admin.register(SMSSettings)
class SMSSettingsAdmin(admin.ModelAdmin):
    """تنها صفحهٔ تنظیماتِ پیامک: انتخابِ روش، حسابِ sms.ir، وضعیت و دو دکمهٔ آزمایش."""
    form = SMSSettingsForm
    change_form_template = 'admin/app/smssettings/change_form.html'
    readonly_fields = ('status_panel', 'key_mask')
    fieldsets = (
        (None, {'fields': ('status_panel',)}),
        ('۱. پیامک از کدام راه برود؟', {'fields': ('otp_method', 'fallback_to_phone', 'bulk_method'),
                                        'description': 'این دو انتخاب جدا از هم‌اند. کدِ روشِ قبلی سرِ جایش است و هر وقت بخواهید برمی‌گردید.'}),
        ('۲. حسابِ sms.ir', {'fields': ('key_mask', 'new_api_key', 'clear_api_key', 'verify_template_id', 'verify_param', 'line_number')}),
        ('۳. هزینه و سرعت', {'fields': ('low_credit', 'part_cost', 'batch_pause')}),
    )

    def has_add_permission(self, request):
        """یک ردیف بیشتر نیست."""
        return False

    def has_delete_permission(self, request, obj=None):
        """تنظیمات حذف نمی‌شود."""
        return False

    def changelist_view(self, request, extra_context=None):
        """فهرست معنی ندارد؛ مستقیم صفحهٔ تنظیمات."""
        return HttpResponseRedirect(reverse('admin:app_smssettings_change', args=[SMSSettings.get_solo().pk]))

    def get_urls(self):
        """نشانیِ دو دکمهٔ آزمایش (فقط POST)."""
        wrap = self.admin_site.admin_view
        return [path('test-connection/', wrap(self.test_connection), name='app_smssettings_test'),
                path('test-sms/', wrap(self.test_sms), name='app_smssettings_testsms')] + super().get_urls()

    @method_decorator(sensitive_post_parameters('new_api_key'))
    def change_view(self, request, object_id, form_url='', extra_context=None):
        """صفحهٔ تنظیمات با فرمِ پیامکِ آزمایشی؛ مقدارِ کلید در گزارشِ خطای جنگو هم پوشیده است."""
        SMSSettings.get_solo()
        return super().change_view(request, object_id, form_url, dict(extra_context or {}, test_form=TestSMSForm()))

    def save_model(self, request, obj, form, change):
        """فقط فیلدهای همین فرم ذخیره می‌شوند تا اعتبار/خطایی که کارگر هم‌زمان نوشته بازنویسی نشود."""
        obj.save(update_fields=[*SMSSettingsForm.Meta.fields, 'smsir_key_enc', 'updated_at', *TEMPLATE_FIELDS])
        ok, state = obj.template_state()
        if form._template and not ok:
            messages.warning(request, 'قالبِ کدِ ورود: %s' % state)
        if form.cleaned_data.get('new_api_key'):
            messages.info(request, 'کلید رمزشده ذخیره شد. حالا پایینِ صفحه «آزمایشِ اتصال» را بزنید.')

    def response_change(self, request, obj):
        """پس از ذخیره در همین صفحه بمان (فهرستی نیست)."""
        messages.success(request, 'تنظیماتِ پیامک ذخیره شد.')
        return HttpResponseRedirect(reverse('admin:app_smssettings_change', args=[obj.pk]))

    @admin.display(description='کلیدِ فعلی')
    def key_mask(self, obj):
        """کلیدِ ماسک‌شده (فقط ۴ نویسهٔ آخر)."""
        if not obj.smsir_key_enc:
            return 'هنوز وارد نشده'
        mask = obj.masked_key()
        return format_html('<span dir="ltr">{}</span>', mask) if mask else 'کلیدِ ذخیره‌شده باز نشد؛ دوباره وارد کنید'

    @admin.display(description='وضعیت')
    def status_panel(self, obj):
        """روش‌های فعال، هشدارِ خوابیدنِ برنامهٔ گوشی، وضعیتِ قالب، اعتبار (با هشدارِ کمبود)، آخرین ارتباط و آخرین خطا."""
        rows = [format_html('<b>کدِ ورود:</b> {} · <b>انبوه:</b> {}', obj.get_otp_method_display(), obj.get_bulk_method_display())]
        if obj.phone_stalled:
            rows.append(format_html('<span style="color:#c62828">⚠ برنامهٔ پیامکِ گوشی کد نمی‌فرستد: {} کدِ اخیر هرگز نرفت. گوشی را بررسی کنید یا کدِ ورود را '
                                    'روی sms.ir بگذارید.</span>', fmt.fa(obj.phone_stalled)))
        ok, state = obj.template_state()
        if state:
            rows.append(format_html('<b>قالبِ کدِ ورود:</b> <span style="color:{}">{}{}</span>{}', '#1b7f3b' if ok else '#9a6200', '✔ ' if ok else '⚠ ', state,
                                    format_html(' <small>({}، بررسی: {})</small>', obj.template_title or obj.verify_template_id, fmt.jdate(obj.template_checked_at, True))
                                    if obj.template_checked_id == obj.verify_template_id else ''))
        if obj.credit is not None:
            rows.append(format_html('<b>اعتبارِ sms.ir:</b> <span style="color:{}">{}{}</span> <small>(خوانده‌شده: {})</small>',
                                    '#c62828' if obj.is_low else 'inherit', number(obj.credit),
                                    ' — ⚠ کم است؛ حساب را شارژ کنید' if obj.is_low else '', fmt.jdate(obj.credit_at, True)))
        if obj.last_ok_at:
            rows.append(format_html('آخرین ارتباطِ موفق: {}', fmt.jdate(obj.last_ok_at, True)))
        if obj.last_error:
            rows.append(format_html('<span style="color:{}">آخرین خطا ({}): {}</span>', '#c62828' if obj.has_open_error else '#777',
                                    fmt.jdate(obj.last_error_at, True), obj.last_error))
        return format_html('<div dir="rtl" style="line-height:2">{}</div>', format_html('<br>'.join('{}' for _ in rows), *rows))

    def _back(self, request=None):
        """برگشت به صفحهٔ تنظیمات؛ اگر دکمه از داشبورد زده شده (back=dashboard) به همان داشبورد."""
        if request is not None and request.POST.get('back') == 'dashboard' and admin_sms_dash.allowed(request.user):
            return HttpResponseRedirect(reverse('admin:sms_dashboard'))
        return HttpResponseRedirect(reverse('admin:app_smssettings_change', args=[1]))

    @method_decorator(require_POST)
    def test_connection(self, request):
        """«آزمایشِ اتصال»: اعتبار، خط‌ها و وضعیتِ قالب را می‌خواند؛ هیچ پیامکی نمی‌رود."""
        if not self.has_change_permission(request):
            raise PermissionDenied
        try:
            credit, lines = sms_provider.test_connection()
        except SmsIrError as exc:
            messages.error(request, 'اتصال نشد: %s' % exc.message)
        else:
            state = SMSSettings.get_solo().template_state()[1]
            messages.success(request, 'اتصال درست است. اعتبار: %s · خط‌ها: %s%s' % (
                number(credit), '، '.join(map(str, lines)) or 'هیچ خطی در حساب نیست', ' · قالبِ کدِ ورود: %s' % state if state else ''))
        return self._back(request)

    @method_decorator(require_POST)
    def test_sms(self, request):
        """«پیامکِ آزمایشی»: یک پیامک به شمارهٔ نوشته‌شده، فقط با تیکِ تأیید."""
        if not self.has_change_permission(request):
            raise PermissionDenied
        form = TestSMSForm(request.POST)
        if not form.is_valid():
            for errors in form.errors.values():
                messages.error(request, 'پیامکِ آزمایشی نرفت: %s' % ' '.join(errors))
            return self._back()
        try:
            res = sms_provider.send_test(form.cleaned_data['phone'], form.cleaned_data['kind'])
        except SmsIrError as exc:
            messages.error(request, 'پیامکِ آزمایشی نرفت: %s' % exc.message)
        else:
            messages.success(request, 'sms.ir پیامک را پذیرفت (هزینه: %s). رسیدنش را روی گوشی ببینید.' % number(res['cost']))
        return self._back()


@admin.register(SMSCampaign)
class SMSCampaignAdmin(admin.ModelAdmin):
    """پیامک‌های انبوه: نوشتن ⇐ پیش‌نمایش و تأییدِ نهایی ⇐ پیشرفت، توقف، ادامه، لغو. پیامکِ بازاریابان هم همین‌جا تأیید یا رد می‌شود."""
    list_display = ('title', 'status_col', 'who_col', 'progress_col', 'when_col', 'error_col')
    list_filter = ('status', 'method')
    search_fields = ('title', 'text', 'created_by')
    actions = None

    def get_queryset(self, request):
        """با پیوندِ بازاریاب."""
        return super().get_queryset(request).select_related('marketer_link__marketer')

    def has_delete_permission(self, request, obj=None):
        """فقط پیش‌نویس پاک می‌شود؛ بقیه تاریخچه‌اند."""
        return (obj is None or obj.status == SMSCampaign.DRAFT) and super().has_delete_permission(request, obj)

    def get_urls(self):
        """نشانیِ دکمه‌های تصمیم."""
        return [path('<int:pk>/do/', self.admin_site.admin_view(self.do), name='app_smscampaign_do')] + super().get_urls()

    # ---- ستون‌ها
    @admin.display(description='وضعیت', ordering='status')
    def status_col(self, obj):
        """وضعیت با رنگ."""
        color = {'paused': '#c62828', 'approval': '#9a6200', 'done': '#1b7f3b'}.get(obj.status, 'inherit')
        return format_html('<b style="color:{}">{}</b>', color, obj.get_status_display())

    @admin.display(description='سازنده')
    def who_col(self, obj):
        """بازاریاب یا مالک."""
        link = getattr(obj, 'marketer_link', None)
        return 'بازاریاب: %s' % link.marketer.full_name if link else obj.created_by

    @admin.display(description='رفته / کل')
    def progress_col(self, obj):
        """شمارِ رفته از کل."""
        R = SMSRecipient
        gone = obj.recipients.filter(state__in=(R.SENT, R.DELIVERED, R.UNDELIVERED)).count()
        return '%s / %s' % (fmt.fa(gone), fmt.fa(obj.recipients.count()))

    @admin.display(description='زمان', ordering='created_at')
    def when_col(self, obj):
        """زمانِ ارسال یا ساخت."""
        return fmt.jdate(obj.scheduled_at or obj.created_at, True)

    @admin.display(description='خطا')
    def error_col(self, obj):
        """آخرین خطا."""
        return obj.last_error or '—'

    # ---- نوشتن
    def add_view(self, request, form_url='', extra_context=None):
        """صفحهٔ نوشتن: متن و گیرنده‌ها ⇒ پیش‌نویس ⇒ صفحهٔ پیش‌نمایش (چیزی فرستاده نمی‌شود)."""
        if not self.has_add_permission(request):
            raise PermissionDenied
        picked = request.session.get(PICK_KEY) or []
        if request.GET.get('clear'):
            request.session.pop(PICK_KEY, None)
            return HttpResponseRedirect(reverse('admin:app_smscampaign_add'))
        form = ComposeForm(request.POST or None, picked=picked)
        if request.method == 'POST' and form.is_valid():
            d = form.cleaned_data
            try:
                c = sms_bulk.create_draft(title=d['title'], text=d['text'], entries=d['entries'], audience=d['audience'],
                                          created_by=request.user.get_username(), scheduled_at=d['scheduled_at'], excluded=d['excluded'])
            except sms_bulk.BulkError as e:
                form.add_error(None, str(e))
            else:
                request.session.pop(PICK_KEY, None)
                self.log_addition(request, c, 'پیش‌نویس با %d گیرنده' % c.recipients.count())
                return HttpResponseRedirect(reverse('admin:app_smscampaign_change', args=[c.pk]))
        ctx = dict(self.admin_site.each_context(request), title='پیامکِ انبوهِ تازه', form=form, picked=len(picked), opts=self.opts,
                   problem=SMSSettings.get_solo().bulk_problem())
        return TemplateResponse(request, 'admin/app/smscampaign/compose.html', ctx)

    # ---- پیش‌نمایش و پیشرفت
    def change_view(self, request, object_id, form_url='', extra_context=None):
        """صفحهٔ یک پیامکِ انبوه: متن، شمارِ گیرنده و بخش، برآوردِ هزینه، دکمه‌ها و فهرستِ گیرنده‌ها."""
        c = get_object_or_404(self.get_queryset(request), pk=object_id if str(object_id).isdigit() else 0)
        if not self.has_view_permission(request, c):
            raise PermissionDenied
        rows, state = c.recipients.all(), request.GET.get('state', '')
        if state in dict(SMSRecipient.STATE_CHOICES):
            rows = rows.filter(state=state)
        s = sms_bulk.summary(c)
        ctx = dict(self.admin_site.each_context(request), title=c.title, c=c, s=s, opts=self.opts, link=getattr(c, 'marketer_link', None),
                   page=Paginator(rows, 50).get_page(request.GET.get('p')), state=state, states=SMSRecipient.STATE_CHOICES,
                   excluded=[(EXCLUDED_FA.get(k, k), v) for k, v in (c.excluded or {}).items()], batches=c.batches.all()[:200],
                   late=c.status in ('approval', 'paused') and sms_bulk.is_late(c), now_fa=fmt.jdate(timezone.now(), True), when_form=ScheduleMixin(),
                   ask_cost=self._cost_unknown(c), estimate=number(s['estimate']), cost=number(s['cost']), credit=number(s['credit']),
                   problem=SMSSettings.get_solo().bulk_problem() if c.status in ('draft', 'approval', 'paused') else '',
                   can_change=self.has_change_permission(request, c), can_delete=self.has_delete_permission(request, c))
        return TemplateResponse(request, 'admin/app/smscampaign/detail.html', ctx)

    @staticmethod
    def _cost_unknown(c):
        """آیا این پیش‌نویس/پیامکِ منتظر با sms.ir می‌رود و برآوردِ هزینه‌اش هنوز نامعلوم است؟ (آن‌وقت تأیید یک تیکِ جدا می‌خواهد)"""
        st = SMSSettings.get_solo()
        return c.status in ('draft', 'approval') and st.bulk_method == 'smsir' and st.cost_per_part() is None

    @staticmethod
    def _when(request):
        """تصمیمِ زمان از فرمِ «زمانش گذشته»: {'send_now', 'new_time'}؛ تاریخ/ساعتِ نادرست یا هر دو با هم ⇒ BulkError."""
        form = ScheduleMixin(request.POST)
        if not form.is_valid():
            raise sms_bulk.BulkError(' '.join(e for errors in form.errors.values() for e in errors))
        now, new = bool(request.POST.get('send_now')), form.cleaned_data['scheduled_at']
        if now and new:
            raise sms_bulk.BulkError('یا «همین حالا بفرست» یا زمانِ تازه؛ هر دو با هم نمی‌شود.')
        return {'send_now': now, 'new_time': new}

    @method_decorator(require_POST)
    def do(self, request, pk):
        """یک تصمیم روی پیامکِ انبوه (act)؛ تأییدِ نهایی تیک می‌خواهد. هر کار در تاریخچهٔ ادمین و (برای بازاریاب) در دفترِ تغییرات ثبت می‌شود."""
        c = get_object_or_404(self.get_queryset(request), pk=pk)
        if not self.has_change_permission(request, c):
            raise PermissionDenied
        act, link = request.POST.get('act'), getattr(c, 'marketer_link', None)
        table = {'confirm': (sms_bulk.submit, 'به صفِ ارسال رفت.'), 'pause': (sms_bulk.pause, 'متوقف شد.'),
                 'resume': (sms_bulk.resume, 'ادامه پیدا می‌کند.'), 'cancel': (sms_bulk.cancel, 'لغو شد.'),
                 'cancel_handed': (sms_bulk.cancel_handed, 'لغوِ بسته‌های زمان‌بندی‌شده تا یک دقیقهٔ دیگر به sms.ir فرستاده می‌شود.'),
                 'retry': (sms_bulk.retry_failed, 'ناموفق‌ها دوباره به صف رفتند.')}
        try:
            if act in ('confirm', 'approve') and not request.POST.get('sure'):
                raise sms_bulk.BulkError('برای ارسال، تیکِ «متن و گیرنده‌ها را دیدم» لازم است.')
            if act in ('confirm', 'approve') and self._cost_unknown(c) and not request.POST.get('cost_ok'):
                raise sms_bulk.BulkError('هزینهٔ این ارسال هنوز معلوم نیست؛ یا تیکِ آن را بزنید یا اول هزینهٔ هر بخش را در «تنظیماتِ پیامک» مشخص کنید.')
            when = self._when(request) if act in ('approve', 'resume', 'retry') else {}
            if act in ('approve', 'reject'):
                if link is None:
                    raise sms_bulk.BulkError('این پیامک منتظرِ تأیید نیست.')
                link.decide(act == 'approve', by_label=request.user.get_username(), note=request.POST.get('note', ''), request=request, **when)
                done = 'تأیید شد و به صفِ ارسال رفت.' if act == 'approve' else 'رد شد؛ بازاریاب یادداشتِ شما را می‌بیند.'
            elif act in table and not (act == 'confirm' and link):
                fn, done = table[act]
                fn(c, **when)
                if link is not None:
                    link.log(done, by_label=request.user.get_username(), request=request)
            else:
                raise sms_bulk.BulkError('کارِ ناشناخته.')
        except sms_bulk.BulkError as e:
            messages.error(request, str(e))
        else:
            self.log_change(request, c, done)
            messages.success(request, done)
        return HttpResponseRedirect(reverse('admin:app_smscampaign_change', args=[c.pk]))


@admin.register(SMSOptOut)
class SMSOptOutAdmin(admin.ModelAdmin):
    """فهرستِ شماره‌هایی که پیامکِ تبلیغاتی نمی‌خواهند."""
    list_display = ('phone', 'reason', 'created_by', 'when_col')
    search_fields = ('phone', 'reason')
    fields = ('phone', 'reason')

    def save_model(self, request, obj, form, change):
        """ثبت‌کننده را می‌نویسد."""
        obj.created_by = obj.created_by or request.user.get_username()
        super().save_model(request, obj, form, change)

    @admin.display(description='زمان', ordering='created_at')
    def when_col(self, obj):
        """زمانِ جلالی."""
        return fmt.jdate(obj.created_at, True)


@admin.register(SMSProviderLog)
class SMSProviderLogAdmin(admin.ModelAdmin):
    """گزارشِ کدهایی که با sms.ir رفته‌اند یا نرفته‌اند (فقط دیدن؛ خودِ کد ثبت نمی‌شود)."""
    list_display = ('when_col', 'kind', 'phone', 'ok', 'state', 'fallback', 'cost', 'error')
    list_filter = ('ok', 'kind', 'state', 'fallback')

    def has_add_permission(self, request):
        """فقط سامانه می‌نویسد."""
        return False

    def has_change_permission(self, request, obj=None):
        """عوض نمی‌شود."""
        return False

    def has_delete_permission(self, request, obj=None):
        """پاک نمی‌شود (پس از ۱۸۰ روز خودکار)."""
        return False

    @admin.display(description='زمان', ordering='created_at')
    def when_col(self, obj):
        """زمانِ جلالی."""
        return fmt.jdate(obj.created_at, True)


# ---------------------------------------------------------------- اکشن‌های فهرستِ کاربران
@admin.action(description='✉️ پیامکِ انبوه به انتخاب‌شده‌ها', permissions=['view'])
def bulk_sms_action(modeladmin, request, queryset):
    """کاربرانِ انتخاب‌شده (با همان فیلترهای صفحهٔ کاربران) را به صفحهٔ «پیامکِ انبوهِ تازه» می‌برد؛ چیزی فرستاده نمی‌شود."""
    if not request.user.has_perm('app.add_smscampaign'):
        raise PermissionDenied
    request.session[PICK_KEY] = list(queryset.values_list('pk', flat=True)[:20000])
    return HttpResponseRedirect(reverse('admin:app_smscampaign_add'))


@admin.action(description='پیامکِ تبلیغاتی به این‌ها نفرست', permissions=['change'])
def no_marketing_action(modeladmin, request, queryset):
    """پرچمِ «پیامکِ تبلیغاتی نفرست» را روی کاربرانِ انتخاب‌شده روشن می‌کند."""
    n = 0
    for user in queryset.filter(no_marketing_sms=False):
        type(user).objects.filter(pk=user.pk).update(no_marketing_sms=True)
        modeladmin.log_change(request, user, 'پیامکِ تبلیغاتی نفرست: روشن شد')
        n += 1
    messages.success(request, '%s کاربر از پیامک‌های تبلیغاتی کنار رفت.' % fmt.fa(n))
