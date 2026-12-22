# -*- coding: utf-8 -*-
"""فرم‌های پیامک: تنظیماتِ روش و حسابِ sms.ir (کلید فقط‌نوشتنی)، پیامکِ آزمایشی، و نوشتنِ پیامکِ انبوه (متن، گیرنده‌ها، زمان)."""
import datetime as _dt
import re

from django import forms
from django.contrib.auth import get_user_model
from django.db.models import Exists, OuterRef
from django.utils import timezone

from accounting.forms import JalaliDateField

from . import sms_bulk, sms_crypto, sms_provider
from .models_sms import METHOD_SMSIR, SMSSettings
from .sms_text import normalize, parse_list

_DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')


#: فیلدهایی که sms_provider.read_template پر می‌کند
TEMPLATE_FIELDS = ('template_checked_id', 'template_status', 'template_title', 'template_problem', 'template_checked_at')


class SMSSettingsForm(forms.ModelForm):
    """تنظیماتِ پیامک؛ روشن‌کردنِ sms.ir فقط وقتی حسابش کامل است پذیرفته می‌شود تا ورودِ کاربران نخوابد."""
    new_api_key = forms.CharField(label='کلیدِ API (از sms.ir)', required=False, strip=True, max_length=200,
                                  widget=forms.PasswordInput(render_value=False, attrs={'autocomplete': 'new-password', 'dir': 'ltr', 'size': 50}),
                                  help_text='کلید را این‌جا بچسبانید و ذخیره کنید؛ رمزشده نگه داشته می‌شود و دیگر نمایش داده نمی‌شود. '
                                            'خالی = کلیدِ فعلی بماند.')
    clear_api_key = forms.BooleanField(label='کلیدِ فعلی را پاک کن', required=False)
    line_number = forms.TypedChoiceField(label='شمارهٔ خط برای پیامکِ انبوه', required=False, coerce=int, empty_value=None)

    class Meta:
        """فیلدهای قابلِ ویرایش."""
        model = SMSSettings
        fields = ['otp_method', 'fallback_to_phone', 'bulk_method', 'verify_template_id', 'verify_param', 'line_number', 'batch_pause',
                  'part_cost', 'low_credit']
        widgets = {'verify_template_id': forms.NumberInput(attrs={'dir': 'ltr', 'style': 'width:12em'}),
                   'verify_param': forms.TextInput(attrs={'dir': 'ltr', 'style': 'width:12em'})}

    def __init__(self, *args, **kwargs):
        """خط‌ها از آخرین «آزمایشِ اتصال» پر می‌شوند (خطِ انتخاب‌شدهٔ قبلی همیشه می‌ماند)."""
        super().__init__(*args, **kwargs)
        if 'line_number' in self.fields:
            lines = list(self.instance.known_lines or [])
            if self.instance.line_number and self.instance.line_number not in lines:
                lines.append(self.instance.line_number)
            self.fields['line_number'].choices = [('', '— انتخاب کنید —')] + [(n, str(n)) for n in lines]
            self.fields['line_number'].help_text = ('فهرست از «آزمایشِ اتصال» (پایینِ همین صفحه) می‌آید. کدِ ورود به خط نیاز ندارد.' if lines else
                                                    'اول کلید را ذخیره کنید و پایینِ همین صفحه «آزمایشِ اتصال» را بزنید تا خط‌ها این‌جا بیایند.')

    def clean_new_api_key(self):
        """کلید باید متنِ لاتینِ بی‌فاصله باشد و بستهٔ رمزنگاری نصب؛ متنِ خطا خودِ کلید را تکرار نمی‌کند."""
        key = self.cleaned_data.get('new_api_key') or ''
        if key and (not key.isascii() or not key.isprintable() or ' ' in key or len(key) < 8):
            raise forms.ValidationError('این کلید درست به نظر نمی‌رسد؛ آن را کامل از پنلِ sms.ir کپی کنید.')
        if key and not sms_crypto.available():
            raise forms.ValidationError('بستهٔ cryptography روی سرور نصب نیست؛ کلید بی‌رمز ذخیره نمی‌شود.')
        return key

    def clean_verify_param(self):
        """نامِ پارامتر بی # و فاصله."""
        v = (self.cleaned_data.get('verify_param') or '').strip().strip('#').strip()
        if not v:
            raise forms.ValidationError('نامِ پارامتر لازم است؛ مثلاً CODE')
        return v

    def clean(self):
        """انتخابِ sms.ir بدونِ کلید، شناسهٔ قالب (کدِ ورود) یا خط (انبوه) ⇒ خطا با راهنما.

        وقتی کدِ ورود تازه به sms.ir می‌رود یا کلید/قالب/پارامتر عوض شده، قالب از sms.ir خوانده می‌شود (بی‌ارسال)؛ تا تأییدشده نباشد
        کدِ ورود روی sms.ir نمی‌رود. نتیجه با روشِ قبلی هم ذخیره می‌شود تا مالک وضعیت را ببیند."""
        d = super().clean()
        has_key = bool(d.get('new_api_key') or (self.instance.smsir_key_enc and not d.get('clear_api_key')))
        if d.get('otp_method') == METHOD_SMSIR and not (has_key and d.get('verify_template_id')):
            self.add_error('otp_method', 'پیش از انتخابِ sms.ir برای کدِ ورود، کلیدِ API و شناسهٔ قالب را وارد کنید.')
        if d.get('bulk_method') == METHOD_SMSIR and not (has_key and d.get('line_number')):
            self.add_error('bulk_method', 'پیش از انتخابِ sms.ir برای پیامکِ انبوه، کلیدِ API و شمارهٔ خط را وارد کنید.')
        self._template = None
        fresh = d.get('new_api_key') or any(d.get(k) != getattr(self.instance, k) for k in ('verify_template_id', 'verify_param'))
        switching = d.get('otp_method') == METHOD_SMSIR and self.initial.get('otp_method') != METHOD_SMSIR
        if has_key and d.get('verify_template_id') and d.get('verify_param') and (fresh or switching):
            self._template = sms_provider.read_template(d.get('new_api_key') or self.instance.api_key(), d['verify_template_id'], d['verify_param'])
            if self._template['template_problem'] and d.get('otp_method') == METHOD_SMSIR:
                self.add_error('otp_method', 'کدِ ورود روی sms.ir نرفت: %s' % self._template['template_problem'])
        return d

    def save(self, commit=True):
        """کلیدِ تازه رمز می‌شود یا کلید پاک می‌شود؛ وضعیتِ قالب اگر همین حالا خوانده شده ثبت می‌شود؛ بقیه مثلِ همیشه."""
        for name, value in (self._template or {}).items():
            setattr(self.instance, name, value)
        if self.cleaned_data.get('new_api_key'):
            self.instance.set_api_key(self.cleaned_data['new_api_key'])
        elif self.cleaned_data.get('clear_api_key'):
            self.instance.smsir_key_enc = ''
        return super().save(commit)


class TestSMSForm(forms.Form):
    """پیامکِ آزمایشی: شماره‌ای که مالک می‌نویسد + تیکِ تأیید."""
    phone = forms.CharField(label='شمارهٔ گیرنده', max_length=20)
    kind = forms.ChoiceField(label='نوع', choices=[('verify', 'قالبِ کدِ ورود'), ('bulk', 'متنِ کوتاه از خطِ انبوه')])
    sure = forms.BooleanField(label='مطمئنم؛ یک پیامکِ واقعی به این شماره برود')

    def clean_phone(self):
        """شماره را یکدست می‌کند."""
        p = normalize(self.cleaned_data['phone'])
        if not p:
            raise forms.ValidationError('شمارهٔ موبایل درست نیست؛ مثلِ 09123456789')
        return p


class ScheduleMixin(forms.Form):
    """دو خانهٔ «تاریخِ جلالی» و «ساعت» که به scheduled_at (یا None = همین حالا) تبدیل می‌شوند."""
    send_date = JalaliDateField(label='تاریخِ ارسال', required=False, help_text='خالی = بعد از تأیید، همان لحظه.')
    send_time = forms.CharField(label='ساعت', required=False, max_length=5, widget=forms.TextInput(attrs={'placeholder': '۱۸:۳۰', 'dir': 'ltr', 'size': 6}),
                                help_text='به وقتِ تهران؛ دستِ‌کم یک ساعت بعد از الان.')

    def clean(self):
        """ترکیبِ تاریخ و ساعت و سنجشِ بازهٔ مجاز؛ نتیجه در cleaned_data['scheduled_at']."""
        d = super().clean()
        date, clock = d.get('send_date'), (d.get('send_time') or '').strip().translate(_DIGITS)
        d['scheduled_at'] = None
        if not date and not clock:
            return d
        m = re.fullmatch(r'([01]?\d|2[0-3]):([0-5]\d)', clock)
        if not date or not m:
            if 'send_date' not in self.errors:
                self.add_error('send_time' if date else 'send_date', 'برای زمان‌بندی هم تاریخ لازم است هم ساعت (مثلِ ۱۸:۳۰).')
            return d
        when = timezone.make_aware(_dt.datetime.combine(date, _dt.time(int(m[1]), int(m[2]))), timezone.get_current_timezone())
        try:
            sms_bulk.check_schedule(when)
        except sms_bulk.BulkError as e:
            self.add_error('send_date', str(e))
        d['scheduled_at'] = when
        return d

    def clean_text(self):
        """متن: نه خالی، نه بلندتر از سقفِ بخش‌ها."""
        text = (self.cleaned_data.get('text') or '').replace('\r\n', '\n').strip()
        try:
            sms_bulk.check_text(text)
        except sms_bulk.BulkError as e:
            raise forms.ValidationError(str(e))
        return text


class ComposeForm(ScheduleMixin):
    """پیامکِ انبوهِ مالک: گیرنده‌ها از فیلترِ کاربران، انتخابِ صفحهٔ کاربران، یا فهرستِ چسبانده‌شده."""
    title = forms.CharField(label='عنوان (فقط برای خودتان)', max_length=120)
    text = forms.CharField(label='متنِ پیامک', widget=forms.Textarea(attrs={'rows': 5, 'cols': 60}),
                           help_text='برای نوشتنِ نامِ هر نفر {نام} بگذارید؛ اگر نامی نباشد «کاربر گرامی» می‌آید.')
    account_types = forms.MultipleChoiceField(label='کاربرانِ چغر', required=False, widget=forms.CheckboxSelectMultiple,
                                              choices=[('coach', 'مربی / باشگاه‌دار'), ('personal', 'کاربر شخصی')],
                                              help_text='ورزشکارِ باشگاه شمارهٔ واقعی در چغر ندارد، پس در فهرست نیست.')
    bought = forms.ChoiceField(label='خرید', required=False, choices=[('', 'همه'), ('yes', 'خرید کرده‌اند'), ('no', 'هنوز نخریده‌اند')])
    joined_days = forms.IntegerField(label='فقط ثبت‌نام‌های چند روزِ اخیر', required=False, min_value=1, max_value=3650)
    pasted = forms.CharField(label='یا فهرستِ شماره‌ها', required=False, max_length=400000,
                             widget=forms.Textarea(attrs={'rows': 5, 'cols': 60, 'dir': 'ltr'}),
                             help_text='هر سطر یک شماره؛ می‌توانید بعد از ویرگول نام بنویسید: 09123456789، علی')

    field_order = ['title', 'text', 'account_types', 'bought', 'joined_days', 'pasted', 'send_date', 'send_time']

    def __init__(self, *args, picked=(), **kwargs):
        """picked: شناسهٔ کاربرانی که از فهرستِ کاربرانِ ادمین انتخاب شده‌اند."""
        super().__init__(*args, **kwargs)
        self.picked = list(picked)

    def clean(self):
        """گیرنده‌ها را جمع می‌کند: cleaned_data['entries'], ['audience'], ['excluded']؛ هیچ منبعی انتخاب نشده ⇒ خطا."""
        d = super().clean()
        entries, labels, excluded = [], [], {}
        if self.picked:
            rows = user_entries(get_user_model().objects.filter(pk__in=self.picked))
            entries += rows
            labels.append('%d کاربرِ انتخاب‌شده' % len(rows))
        if d.get('account_types'):
            qs = get_user_model().objects.filter(account_type__in=d['account_types'])
            label = 'کاربران: ' + '، '.join(dict(self.fields['account_types'].choices)[k] for k in d['account_types'])
            if d.get('bought'):
                from .models import TokenPurchase
                paid = Exists(TokenPurchase.objects.filter(user=OuterRef('pk'), status='paid'))
                qs = qs.filter(paid) if d['bought'] == 'yes' else qs.filter(~paid)
                label += ' · ' + dict(self.fields['bought'].choices)[d['bought']]
            if d.get('joined_days'):
                qs = qs.filter(date_joined__gte=timezone.now() - _dt.timedelta(days=d['joined_days']))
                label += ' · ثبت‌نام در %d روزِ اخیر' % d['joined_days']
            entries += user_entries(qs)
            labels.append(label)
        if d.get('pasted'):
            rows, dup, bad = parse_list(d['pasted'])
            entries += rows
            labels.append('فهرستِ واردشده (%d شماره)' % len(rows))
            excluded = {k: v for k, v in (('duplicate', dup), ('invalid', len(bad))) if v}
        if not labels and not self.errors:
            raise forms.ValidationError('گیرنده‌ای انتخاب نشده: نوعِ کاربر را تیک بزنید یا فهرستِ شماره بنویسید.')
        d.update(entries=entries, audience=' + '.join(labels), excluded=excluded)
        return d


def user_entries(qs):
    """(شماره، نام) ِ کاربرانِ فعالِ یک کوئری: نامِ پروفایلِ ورزشکار، وگرنه نام/نامِ باشگاه. ورزشکارِ باشگاه (شمارهٔ ساختگی) و کارمند کنار می‌روند."""
    qs = qs.filter(is_active=True, is_staff=False).exclude(account_type='gym_client')
    return [(phone, profile or ('%s %s' % (first or '', last or '')).strip() or gym or '') for phone, profile, first, last, gym in
            qs.order_by('pk').values_list('phone_number', 'athlete_profile__full_name', 'first_name', 'last_name', 'gym_name')]
