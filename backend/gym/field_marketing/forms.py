"""فرم‌های پنلِ بازاریاب: ورود، تغییرِ رمز، ثبتِ مشتری، ویرایشِ فقط فیلدهای مجاز، یادداشت و پیشنهادِ برنامهٔ مارکتینگ.

تاریخ‌ها جلالی وارد می‌شوند (فیلدِ JalaliDateField ِ اپِ حسابداری) و شماره به 09xxxxxxxxx یکسان می‌شود.
فرمِ ویرایش فقط فیلدهایی را می‌سازد که مالک اجازه داده؛ فیلدِ دیگر در POST اصلاً خوانده نمی‌شود.
"""
from django import forms

from accounting.forms import JalaliDateField

from .attribution import normalize_phone
from .models import FieldCustomer, MarketingPlan
from .permissions import FIELD_LABELS


class LoginForm(forms.Form):
    """نامِ کاربری و رمزِ بازاریاب."""
    username = forms.CharField(label='نامِ کاربری', max_length=60, widget=forms.TextInput(attrs={'autocomplete': 'username', 'dir': 'ltr'}))
    password = forms.CharField(label='رمز', max_length=128, widget=forms.PasswordInput(attrs={'autocomplete': 'current-password', 'dir': 'ltr'}))


class PasswordChangeForm(forms.Form):
    """تغییرِ رمزِ خودِ بازاریاب: رمزِ فعلی + رمزِ تازه (حداقل ۸ نویسه، دو بار، متفاوت از نامِ کاربری و رمزِ قبلی)."""
    current = forms.CharField(label='رمزِ فعلی', widget=forms.PasswordInput(attrs={'autocomplete': 'current-password', 'dir': 'ltr'}))
    new1 = forms.CharField(label='رمزِ تازه', min_length=8, max_length=128,
                           widget=forms.PasswordInput(attrs={'autocomplete': 'new-password', 'dir': 'ltr'}))
    new2 = forms.CharField(label='تکرارِ رمزِ تازه', max_length=128, widget=forms.PasswordInput(attrs={'autocomplete': 'new-password', 'dir': 'ltr'}))

    def __init__(self, marketer, *args, **kwargs):
        """بازاریاب برای سنجشِ رمزِ فعلی نگه داشته می‌شود."""
        self.marketer = marketer
        super().__init__(*args, **kwargs)

    def clean(self):
        """رمزِ فعلی درست باشد، دو رمزِ تازه یکی باشند، تازه با فعلی و نامِ کاربری فرق کند."""
        d = super().clean()
        if d.get('current') and not self.marketer.check_password(d['current']):
            self.add_error('current', 'رمزِ فعلی درست نیست.')
        if d.get('new1') and d.get('new2') and d['new1'] != d['new2']:
            self.add_error('new2', 'دو رمزِ تازه یکی نیستند.')
        if d.get('new1') and d.get('current') and d['new1'] == d['current']:
            self.add_error('new1', 'رمزِ تازه باید با رمزِ فعلی فرق کند.')
        if d.get('new1') and d['new1'].lower() == self.marketer.username.lower():
            self.add_error('new1', 'رمز نباید همان نامِ کاربری باشد.')
        return d


def _clean_phone(value, required=True):
    """شمارهٔ ورودی را یکسان و اعتبارسنجی می‌کند (خالی فقط اگر اجباری نیست)."""
    if not value and not required:
        return ''
    p = normalize_phone(value)
    if not p:
        raise forms.ValidationError('شمارهٔ موبایل را مثلِ 09123456789 بنویسید.')
    return p


class CustomerCreateForm(forms.Form):
    """ثبتِ مشتریِ تازه به دستِ بازاریاب (همهٔ اطلاعاتی که مالک خواسته) + یادداشتِ اول."""
    full_name = forms.CharField(label='نام و نام خانوادگی', max_length=120)
    phone = forms.CharField(label='شمارهٔ موبایل', max_length=20, widget=forms.TextInput(attrs={'dir': 'ltr', 'inputmode': 'tel'}))
    role = forms.ChoiceField(label='نقش', choices=FieldCustomer.ROLE_CHOICES)
    gym_name = forms.CharField(label='باشگاه / مجموعه', max_length=150, required=False)
    city = forms.CharField(label='شهر', max_length=80, required=False)
    status = forms.ChoiceField(label='وضعیتِ پیگیری', choices=[c for c in FieldCustomer.STATUS_CHOICES if c[0] in ('lead', 'contacted', 'interested')])
    tags = forms.CharField(label='برچسب‌ها', max_length=200, required=False, help_text='با ویرگول جدا کنید.')
    next_follow_up = JalaliDateField(label='پیگیریِ بعدی', required=False)
    note = forms.CharField(label='یادداشت', required=False, widget=forms.Textarea(attrs={'rows': 3}))

    def clean_phone(self):
        """شماره به 09xxxxxxxxx."""
        return _clean_phone(self.cleaned_data.get('phone'))


class CustomerEditForm(forms.Form):
    """ویرایشِ پرونده فقط با فیلدهای مجازِ همین بازاریاب (allowed)؛ بقیه اصلاً در فرم نیستند."""

    def __init__(self, allowed, customer, *args, **kwargs):
        """فیلدهای مجاز را با مقدارِ فعلیِ پرونده می‌سازد."""
        super().__init__(*args, **kwargs)
        self.customer = customer
        makers = {
            'full_name': lambda: forms.CharField(max_length=120),
            'phone': lambda: forms.CharField(max_length=20, widget=forms.TextInput(attrs={'dir': 'ltr', 'inputmode': 'tel'})),
            'role': lambda: forms.ChoiceField(choices=FieldCustomer.ROLE_CHOICES),
            'gym_name': lambda: forms.CharField(max_length=150, required=False),
            'city': lambda: forms.CharField(max_length=80, required=False),
            'status': lambda: forms.ChoiceField(choices=FieldCustomer.STATUS_CHOICES),
            'tags': lambda: forms.CharField(max_length=200, required=False),
            'next_follow_up': lambda: JalaliDateField(required=False),
        }
        for key in allowed:
            f = makers[key]()
            f.label = FIELD_LABELS[key]
            f.initial = getattr(customer, key)
            self.fields[key] = f

    def clean_phone(self):
        """شمارهٔ تازه یکسان شود و این بازاریاب آن را برای پروندهٔ دیگری نداشته باشد."""
        p = _clean_phone(self.cleaned_data.get('phone'))
        if FieldCustomer.objects.filter(marketer=self.customer.marketer, phone=p).exclude(pk=self.customer.pk).exists():
            raise forms.ValidationError('این شماره را برای مشتریِ دیگری ثبت کرده‌اید.')
        return p


class NoteForm(forms.Form):
    """یادداشتِ تازه روی پرونده."""
    text = forms.CharField(label='یادداشتِ تازه', max_length=4000, widget=forms.Textarea(attrs={'rows': 3}))


class PlanForm(forms.ModelForm):
    """پیشنهادِ برنامهٔ مارکتینگ (یا پیشنهادِ تغییرِ برنامهٔ فعلی) به دستِ بازاریاب؛ تاریخ‌ها جلالی."""
    period_start = JalaliDateField(label='از تاریخ')
    period_end = JalaliDateField(label='تا تاریخ')

    class Meta:
        """فیلدهایی که بازاریاب پر می‌کند (وضعیت، منشأ و نظرِ مالک دستِ او نیست)."""
        model = MarketingPlan
        fields = ['title', 'period_start', 'period_end', 'goals', 'target_areas', 'segments', 'channels', 'materials', 'kpi_notes',
                  'target_customers', 'target_signups', 'target_paying', 'target_revenue', 'marketer_note']
        widgets = {k: forms.Textarea(attrs={'rows': 2}) for k in ('goals', 'target_areas', 'segments', 'channels', 'materials', 'kpi_notes',
                                                                   'marketer_note')}

    def clean(self):
        """پایانِ بازه پیش از آغازش نباشد و بازه بیش از یک سال نشود."""
        d = super().clean()
        s, e = d.get('period_start'), d.get('period_end')
        if s and e:
            if e < s:
                self.add_error('period_end', 'پایانِ بازه پیش از آغازش است.')
            elif (e - s).days > 366:
                self.add_error('period_end', 'بازهٔ برنامه حداکثر یک سال است.')
        return d
