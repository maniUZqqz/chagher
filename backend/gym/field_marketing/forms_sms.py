"""فرمِ پیامکِ انبوهِ بازاریاب (chgsms): متن، زمان و انتخابِ مشتری فقط از میانِ مشتری‌های پذیرفتهٔ خودش."""
from django import forms

from app.sms_forms import ScheduleMixin

from . import sms
from .models import FieldCustomer
from .permissions import mask_phone


class CustomerChoice(forms.ModelMultipleChoiceField):
    """فهرستِ تیک‌زدنیِ مشتری‌ها؛ شماره اگر بازاریاب اجازهٔ دیدنش را ندارد ماسک است."""
    show_phone = True

    def label_from_instance(self, obj):
        """«نام · شماره · وضعیت»."""
        return ' · '.join(p for p in (obj.full_name or 'بی‌نام', obj.phone if self.show_phone else mask_phone(obj.phone), obj.get_status_display()) if p)


class MarketerSMSForm(ScheduleMixin):
    """نوشتنِ پیامک برای مشتری‌های خودِ بازاریاب."""
    title = forms.CharField(label='عنوان (فقط برای خودتان)', max_length=120)
    text = forms.CharField(label='متنِ پیامک', widget=forms.Textarea(attrs={'rows': 4}),
                           help_text='برای نوشتنِ نامِ هر مشتری {نام} بگذارید.')
    status = forms.ChoiceField(label='همهٔ مشتری‌ها با وضعیتِ', required=False)
    chosen = CustomerChoice(label='یا مشتری‌های انتخابی', required=False, queryset=FieldCustomer.objects.none(),
                            widget=forms.CheckboxSelectMultiple)

    field_order = ['title', 'text', 'status', 'chosen', 'send_date', 'send_time']

    def __init__(self, marketer, *args, **kwargs):
        """فهرستِ مشتری فقط از sms.customers(marketer)."""
        super().__init__(*args, **kwargs)
        self.marketer = marketer
        self.fields['chosen'].show_phone = marketer.see_phone
        self.fields['chosen'].queryset = sms.customers(marketer).order_by('full_name', 'pk')
        self.fields['status'].choices = [('', '— فقط انتخابی‌ها —'), ('all', 'همهٔ مشتری‌های پذیرفته')] + FieldCustomer.STATUS_CHOICES

    def clean(self):
        """یا وضعیت یا انتخابِ دستی؛ نتیجه در cleaned_data['ids']."""
        d = super().clean()
        status, chosen = d.get('status'), d.get('chosen')
        if status:
            qs = sms.customers(self.marketer)
            d['ids'] = list((qs if status == 'all' else qs.filter(status=status)).values_list('pk', flat=True))
        else:
            d['ids'] = [c.pk for c in chosen] if chosen else []
        if not d['ids'] and not self.errors:
            raise forms.ValidationError('هیچ مشتری‌ای انتخاب نشده است.')
        return d
