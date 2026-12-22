# -*- coding: utf-8 -*-
"""مدل‌های «تنظیماتِ پیامک» و ارسالِ انبوه (chgsms): تنظیمات (SMSSettings)، ارسالِ انبوه (SMSCampaign) با دسته‌ها و گیرنده‌هایش، فهرستِ لغو و گزارشِ ارسال.

app/models.py این‌ها را import می‌کند (برچسبِ اپ همان app است). SMSConfig و SMSOutbox ِ قدیمی در همان models.py و دست‌نخورده‌اند.
قاعدهٔ «هرگز دوباره نفرست»: گیرنده پیش از درخواستِ شبکه در دیتابیس به یک دسته (SMSBatch ِ sending) گره می‌خورد؛ دسته‌ای که پاسخش معلوم نشد
«نامعلوم» می‌ماند و هیچ‌وقت خودکار تکرار نمی‌شود. منطق در app/sms_bulk.py است.
"""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

METHOD_PHONE, METHOD_SMSIR = 'phone', 'smsir'


class SMSSettings(models.Model):
    """تنها ردیفِ تنظیماتِ پیامک: روشِ کدِ ورود، روشِ انبوه، حسابِ sms.ir (کلیدِ رمزشده، قالب، خط) و آخرین وضعیتِ حساب."""
    OTP_CHOICES = [(METHOD_PHONE, 'روشِ قبلی: برنامهٔ پیامکِ گوشی'), (METHOD_SMSIR, 'sms.ir')]
    BULK_CHOICES = [(METHOD_PHONE, 'روشِ قبلی: سرویسِ فعالِ «تنظیمات SMS»'), (METHOD_SMSIR, 'sms.ir')]

    otp_method = models.CharField('روشِ کدِ ورود، ثبت‌نام و فراموشیِ رمز', max_length=8, choices=OTP_CHOICES, default=METHOD_PHONE)
    bulk_method = models.CharField('روشِ پیامکِ انبوه', max_length=8, choices=BULK_CHOICES, default=METHOD_PHONE,
                                   help_text='برنامهٔ گوشی فقط «کد» می‌فرستد و متنِ آزاد را نمی‌تواند؛ پس روشِ قبلی برای انبوه فقط وقتی کار می‌کند که در '
                                             '«تنظیمات SMS» یک سرویسِ فعال (کاوه‌نگار، فراز، …) داشته باشید.')
    fallback_to_phone = models.BooleanField('اگر sms.ir نشد، کدِ ورود با برنامهٔ گوشی برود', default=False,
                                            help_text='فقط برای کدِ ورود و فراموشیِ رمز. پیش‌فرض خاموش است.')
    smsir_key_enc = models.TextField('کلیدِ API (رمزشده)', blank=True, editable=False)
    verify_template_id = models.PositiveIntegerField('شناسهٔ قالبِ کدِ ورود (templateId)', null=True, blank=True,
                                                     help_text='از sms.ir ⇐ برنامه‌نویسان ⇐ ارسالِ سریع ⇐ لیستِ قالب‌ها؛ فقط قالبِ تأییدشده کار می‌کند.')
    verify_param = models.CharField('نامِ پارامترِ قالب', max_length=40, default='CODE',
                                    help_text='همان نامی که در متنِ قالب بینِ دو # نوشته‌اید (بی #)؛ مثلاً برای #CODE# بنویسید CODE.')
    template_checked_id = models.PositiveIntegerField('شناسهٔ قالبِ بررسی‌شده', null=True, blank=True, editable=False)
    template_status = models.PositiveSmallIntegerField('وضعیتِ قالب در sms.ir', null=True, blank=True, editable=False)
    template_title = models.CharField('عنوانِ قالب', max_length=60, blank=True, default='', db_default='', editable=False)
    template_problem = models.CharField('مشکلِ قالب', max_length=300, blank=True, default='', db_default='', editable=False)
    template_checked_at = models.DateTimeField('زمانِ بررسیِ قالب', null=True, blank=True, editable=False)
    line_number = models.BigIntegerField('شمارهٔ خط برای پیامکِ انبوه', null=True, blank=True,
                                         help_text='با «آزمایشِ اتصال» فهرستِ خط‌های حساب خوانده می‌شود و این‌جا انتخاب می‌کنید. کدِ ورود به خط نیاز ندارد.')
    known_lines = models.JSONField('خط‌های حساب', default=list, blank=True, editable=False)
    batch_pause = models.PositiveSmallIntegerField('مکث بینِ دسته‌های ۱۰۰تایی (ثانیه)', default=3)
    part_cost = models.DecimalField('هزینهٔ هر بخشِ پیامک (واحدِ اعتبارِ sms.ir)', max_digits=10, decimal_places=3, null=True, blank=True,
                                    help_text='برای برآوردِ هزینه. خالی = از آخرین ارسالِ واقعی یا «پیامکِ آزمایشی» با نوعِ «متنِ کوتاه از خطِ انبوه».')
    learned_part_cost = models.DecimalField('هزینهٔ هر بخش در آخرین ارسال', max_digits=10, decimal_places=3, null=True, blank=True, editable=False)
    low_credit = models.DecimalField('هشدارِ کمبودِ اعتبار زیرِ', max_digits=12, decimal_places=1, default=Decimal('100'))
    credit = models.DecimalField('اعتبارِ حساب', max_digits=16, decimal_places=3, null=True, blank=True, editable=False)
    credit_at = models.DateTimeField('زمانِ خواندنِ اعتبار', null=True, blank=True, editable=False)
    last_ok_at = models.DateTimeField('آخرین ارتباطِ موفق', null=True, blank=True, editable=False)
    last_error = models.CharField('آخرین خطا', max_length=300, blank=True, editable=False)
    last_error_at = models.DateTimeField('زمانِ آخرین خطا', null=True, blank=True, editable=False)
    worker_at = models.DateTimeField('آخرین اجرای کارگر', null=True, blank=True, editable=False)
    updated_at = models.DateTimeField('آخرین تغییر', auto_now=True)

    class Meta:
        """نام‌های نمایشی."""
        verbose_name = 'تنظیماتِ پیامک'
        verbose_name_plural = 'تنظیماتِ پیامک'

    def __str__(self):
        """عنوانِ ثابت (یک ردیف بیشتر نیست)."""
        return 'تنظیماتِ پیامک'

    @classmethod
    def get_solo(cls):
        """تنها ردیفِ تنظیمات (شمارهٔ ۱)؛ اگر نبود با پیش‌فرض‌ها (روشِ قبلی برای هر دو) ساخته می‌شود."""
        return cls.objects.get_or_create(pk=1)[0]

    # ---- کلید
    def set_api_key(self, plain):
        """کلیدِ API را رمز می‌کند و در نمونه می‌گذارد (ذخیره با فراخوان)."""
        from .sms_crypto import encrypt
        self.smsir_key_enc = encrypt((plain or '').strip())

    def api_key(self):
        """کلیدِ بازشده؛ فقط برای ساختنِ کلاینت. نبود/باز نشد ⇒ ''."""
        from .sms_crypto import decrypt
        return decrypt(self.smsir_key_enc)

    def masked_key(self):
        """نمایشِ امنِ کلید: فقط ۴ نویسهٔ آخر (کلیدِ کوتاه‌تر از ۱۲ نویسه ⇒ هیچ نویسه‌ای)."""
        if not self.smsir_key_enc:
            return ''
        key = self.api_key()
        return ('••••••••' + (key[-4:] if len(key) >= 12 else '')) if key else ''

    def client(self):
        """کلاینتِ sms.ir با کلیدِ ذخیره‌شده؛ بی‌کلید ⇒ SmsIrError."""
        from .smsir import SmsIrClient, SmsIrError
        key = self.api_key()
        if self.smsir_key_enc and not key:
            raise SmsIrError('کلیدِ ذخیره‌شدهٔ sms.ir باز نشد؛ آن را دوباره وارد کنید.', account=True)
        return SmsIrClient(key)

    # ---- وضعیت
    def note_ok(self, cost=None):
        """ارتباطِ موفق را ثبت و هزینهٔ آن را از اعتبارِ دانسته کم می‌کند (تا خواندنِ بعدیِ اعتبار)."""
        values = {'last_ok_at': timezone.now()}
        if cost and self.credit is not None:
            values['credit'] = models.F('credit') - cost
        SMSSettings.objects.filter(pk=self.pk).update(**values)

    def note_error(self, message):
        """آخرین خطای sms.ir را برای مالک ثبت می‌کند (پیامِ فارسیِ بی‌راز)."""
        SMSSettings.objects.filter(pk=self.pk).update(last_error=str(message)[:300], last_error_at=timezone.now())

    def note_credit(self, value):
        """اعتبارِ تازه‌خوانده را ثبت می‌کند و یک نقطه در تاریخچهٔ اعتبار (SMSCreditSnapshot) می‌گذارد (None ⇒ هیچ)."""
        if value is not None:
            now = timezone.now()
            SMSSettings.objects.filter(pk=self.pk).update(credit=value, credit_at=now)
            SMSCreditSnapshot.objects.create(at=now, credit=value)

    @property
    def uses_smsir(self):
        """آیا دستِ‌کم یکی از دو کار با sms.ir است؟"""
        return METHOD_SMSIR in (self.otp_method, self.bulk_method)

    @property
    def is_low(self):
        """آیا اعتبارِ دانسته زیرِ آستانهٔ هشدار است؟"""
        return self.credit is not None and self.credit < self.low_credit

    @property
    def has_open_error(self):
        """آیا آخرین خطا تازه‌تر از آخرین ارتباطِ موفق است؟"""
        return bool(self.last_error_at and (self.last_ok_at is None or self.last_error_at > self.last_ok_at))

    def template_state(self):
        """وضعیتِ قالبِ فعلی برای نمایش: (تأییدشده؟، متنِ فارسی)؛ بی‌شناسه ⇒ (False, '')."""
        from .smsir import TEMPLATE_APPROVED, TEMPLATE_FA
        if not self.verify_template_id:
            return False, ''
        if self.template_checked_id != self.verify_template_id:
            return False, 'هنوز بررسی نشده؛ «آزمایشِ اتصال» را بزنید.'
        if self.template_problem:
            return False, self.template_problem
        return self.template_status == TEMPLATE_APPROVED, TEMPLATE_FA.get(self.template_status, 'نامعلوم')

    def stalled_rows(self):
        """فقط وقتی کدِ ورود با برنامهٔ گوشی است: کوئریِ کدهایی که پس از آخرین «ارسال شد» منقضی شده و گوشی هرگز نفرستاده (بی شماره‌های آزمون)؛ وگرنه هیچ."""
        from .models import SMSOutbox
        if self.otp_method != METHOD_PHONE:
            return SMSOutbox.objects.none()
        from .sms_gateway import test_phone_prefix
        rows, prefix = SMSOutbox.objects.all(), test_phone_prefix()
        if prefix:
            rows = rows.exclude(phone__startswith=prefix)
        last = rows.filter(sent=True).aggregate(m=models.Max('sent_at'))['m']
        lost = rows.filter(sent=False, expires_at__lte=timezone.now())
        return lost.filter(created_at__gt=last) if last else lost

    @property
    def phone_stalled(self):
        """شمارِ stalled_rows (برای هشدارها)."""
        return self.stalled_rows().count()

    def cost_per_part(self):
        """هزینهٔ هر بخش برای برآورد: عددِ مالک، وگرنه آموخته از آخرین ارسال، وگرنه None."""
        return self.part_cost if self.part_cost is not None else self.learned_part_cost

    def otp_problem(self):
        """چرا کدِ ورود با sms.ir ممکن نیست؟ متنِ فارسی یا '' (آماده)."""
        if not self.smsir_key_enc:
            return 'کلیدِ API ِ sms.ir وارد نشده است.'
        if not self.verify_template_id:
            return 'شناسهٔ قالبِ کدِ ورود وارد نشده است.'
        return '' if self.verify_param.strip() else 'نامِ پارامترِ قالب خالی است.'

    def bulk_problem(self):
        """چرا پیامکِ انبوه با روشِ انتخاب‌شده ممکن نیست؟ متنِ فارسی یا '' (آماده)."""
        if self.bulk_method == METHOD_PHONE:
            from .models import SMSConfig
            if SMSConfig.get_active_service() is None:
                return ('روشِ پیامکِ انبوه روی «روشِ قبلی» است و برنامهٔ گوشی فقط کد می‌فرستد، نه متنِ آزاد. '
                        'در «تنظیماتِ پیامک» روشِ انبوه را sms.ir کنید.')
            return ''
        if not self.smsir_key_enc:
            return 'کلیدِ API ِ sms.ir وارد نشده است.'
        return '' if self.line_number else 'شمارهٔ خط برای پیامکِ انبوه انتخاب نشده است.'


class SMSCreditSnapshot(models.Model):
    """chgsmsdash — یک بار خواندنِ واقعیِ اعتبار از sms.ir (برای نمودارِ «اعتبار در زمان»)؛ عددِ برآوردی هیچ‌وقت این‌جا نمی‌آید."""
    at = models.DateTimeField('زمان', default=timezone.now, db_index=True)
    credit = models.DecimalField('اعتبار', max_digits=16, decimal_places=3)

    class Meta:
        """به ترتیبِ زمان."""
        verbose_name = 'نقطهٔ اعتبار'
        verbose_name_plural = 'تاریخچهٔ اعتبار'
        ordering = ['at', 'id']

    def __str__(self):
        """مقدارِ اعتبار."""
        return str(self.credit)


class SMSOptOut(models.Model):
    """فهرستِ «پیامکِ تبلیغاتی نفرست»: هر شمارهٔ این‌جا از همهٔ ارسال‌های انبوه کنار می‌رود؛ کدِ ورود اثری نمی‌گیرد."""
    phone = models.CharField('شمارهٔ موبایل', max_length=20, unique=True)
    reason = models.CharField('دلیل', max_length=200, blank=True)
    created_by = models.CharField('ثبت‌کننده', max_length=120, blank=True, editable=False)
    created_at = models.DateTimeField('زمان', default=timezone.now, editable=False)

    class Meta:
        """تازه‌ترین بالا."""
        verbose_name = 'لغوِ پیامکِ تبلیغاتی'
        verbose_name_plural = 'فهرستِ لغوِ پیامکِ تبلیغاتی'
        ordering = ['-created_at']

    def __str__(self):
        """شماره."""
        return self.phone

    def clean(self):
        """شماره را یکدست می‌کند؛ نامعتبر ⇒ خطای فرم."""
        from django.core.exceptions import ValidationError
        from .sms_text import normalize
        phone = normalize(self.phone)
        if not phone:
            raise ValidationError({'phone': 'شمارهٔ موبایل را مثلِ 09123456789 بنویسید.'})
        self.phone = phone


class SMSCampaign(models.Model):
    """یک پیامکِ انبوه: متن، گیرنده‌ها، زمان‌بندی و وضعیت. سازنده مالک است یا (با field_marketing.MarketerSMS) یک بازاریاب."""
    DRAFT, APPROVAL, QUEUED, SENDING, PAUSED = 'draft', 'approval', 'queued', 'sending', 'paused'
    DONE, CANCELLED, REJECTED = 'done', 'cancelled', 'rejected'
    STATUS_CHOICES = [(DRAFT, 'پیش‌نویس (تأییدنشده)'), (APPROVAL, 'منتظرِ تأییدِ مالک'), (QUEUED, 'در صفِ ارسال'), (SENDING, 'در حالِ ارسال'),
                      (PAUSED, 'متوقف'), (DONE, 'پایان‌یافته'), (CANCELLED, 'لغوشده'), (REJECTED, 'ردشده')]
    #: وضعیت‌هایی که کارگر باید سراغشان برود
    ACTIVE = (QUEUED, SENDING)

    title = models.CharField('عنوان (فقط برای خودتان)', max_length=120)
    text = models.TextField('متنِ پیامک')
    status = models.CharField('وضعیت', max_length=9, choices=STATUS_CHOICES, default=DRAFT, db_index=True)
    method = models.CharField('روش', max_length=8, choices=SMSSettings.BULK_CHOICES, blank=True, editable=False)
    line_number = models.BigIntegerField('خط', null=True, blank=True, editable=False)
    audience = models.CharField('گیرنده‌ها از', max_length=300, blank=True, editable=False)
    excluded = models.JSONField('کنارگذاشته‌ها', default=dict, blank=True, editable=False)
    scheduled_at = models.DateTimeField('زمانِ ارسال', null=True, blank=True, help_text='خالی = همین حالا؛ وگرنه دستِ‌کم یک ساعت بعد.')
    created_by = models.CharField('سازنده', max_length=120, blank=True, editable=False)
    created_at = models.DateTimeField('ساخته‌شده', default=timezone.now, editable=False)
    submitted_at = models.DateTimeField('زمانِ تأییدِ نهایی', null=True, blank=True, editable=False, db_index=True)
    started_at = models.DateTimeField('شروعِ ارسال', null=True, blank=True, editable=False)
    finished_at = models.DateTimeField('پایان', null=True, blank=True, editable=False)
    attempts = models.PositiveSmallIntegerField('تلاشِ ناموفقِ پیاپی', default=0, editable=False)
    next_try_at = models.DateTimeField('تلاشِ بعدی', null=True, blank=True, editable=False)
    last_error = models.CharField('آخرین خطا', max_length=300, blank=True, editable=False)

    class Meta:
        """تازه‌ترین بالا."""
        verbose_name = 'پیامکِ انبوه'
        verbose_name_plural = 'پیامک‌های انبوه'
        ordering = ['-created_at', '-id']

    def __str__(self):
        """عنوان و شماره."""
        return '%s (#%s)' % (self.title, self.pk)


class SMSBatch(models.Model):
    """یک درخواستِ ارسال به سرویس (حداکثر ۱۰۰ گیرنده)؛ پیش از درخواستِ شبکه ذخیره می‌شود تا قطعِ وسطِ کار هرگز ارسالِ دوباره نسازد."""
    SENDING, ACCEPTED, FAILED, RETRY, UNCERTAIN, CANCELLED = 'sending', 'accepted', 'failed', 'retry', 'uncertain', 'cancelled'
    STATUS_CHOICES = [(SENDING, 'در حالِ فرستادن'), (ACCEPTED, 'پذیرفته شد'), (FAILED, 'ناموفق'), (RETRY, 'نرفت؛ گیرنده‌ها به صف برگشتند'),
                      (UNCERTAIN, 'نامعلوم (پاسخ نرسید؛ تکرار نمی‌شود)'), (CANCELLED, 'لغو شد')]

    campaign = models.ForeignKey(SMSCampaign, on_delete=models.CASCADE, related_name='batches', verbose_name='پیامکِ انبوه')
    status = models.CharField('وضعیت', max_length=9, choices=STATUS_CHOICES, default=SENDING, db_index=True)
    size = models.PositiveSmallIntegerField('گیرنده')
    parts = models.PositiveIntegerField('بخش', default=0)
    pack_id = models.CharField('شناسهٔ بسته (packId)', max_length=64, blank=True)
    cost = models.DecimalField('هزینه', max_digits=14, decimal_places=3, null=True, blank=True)
    send_at = models.DateTimeField('زمانِ سپرده‌شده به sms.ir', null=True, blank=True)
    status_code = models.IntegerField('کدِ وضعیت', null=True, blank=True)
    error = models.CharField('خطا', max_length=300, blank=True)
    created_at = models.DateTimeField('زمان', default=timezone.now)
    polls = models.PositiveSmallIntegerField('دفعاتِ پرسیدنِ تحویل', default=0)
    next_poll_at = models.DateTimeField('پرسیدنِ بعدیِ تحویل', null=True, blank=True, db_index=True)

    class Meta:
        """به ترتیبِ ارسال."""
        verbose_name = 'دستهٔ ارسال'
        verbose_name_plural = 'دسته‌های ارسال'
        ordering = ['id']

    def __str__(self):
        """شمارهٔ دسته."""
        return 'دستهٔ %s' % self.pk


class SMSRecipient(models.Model):
    """یک گیرندهٔ پیامکِ انبوه با متنِ نهایی و وضعیتش؛ هر شماره در هر ارسالِ انبوه یک بار."""
    PENDING, SENDING, SENT, DELIVERED, UNDELIVERED = 'pending', 'sending', 'sent', 'delivered', 'undelivered'
    FAILED, BLACKLIST, OPTOUT, UNCERTAIN, CANCELLED = 'failed', 'blacklist', 'optout', 'uncertain', 'cancelled'
    STATE_CHOICES = [(PENDING, 'در صف'), (SENDING, 'در حالِ ارسال'), (SENT, 'فرستاده شد'), (DELIVERED, 'به گوشی رسید'),
                     (UNDELIVERED, 'به گوشی نرسید'), (FAILED, 'ناموفق'), (BLACKLIST, 'فهرستِ سیاهِ مخابرات'), (OPTOUT, 'لغوِ تبلیغات'),
                     (UNCERTAIN, 'نامعلوم'), (CANCELLED, 'لغو شد')]
    #: حالت‌هایی که در سقفِ بازاریاب حساب می‌شوند (در صف، رفته یا شاید رفته)
    COUNTED = (PENDING, SENDING, SENT, DELIVERED, UNDELIVERED, UNCERTAIN)

    campaign = models.ForeignKey(SMSCampaign, on_delete=models.CASCADE, related_name='recipients', verbose_name='پیامکِ انبوه')
    batch = models.ForeignKey(SMSBatch, on_delete=models.SET_NULL, null=True, blank=True, related_name='recipients', verbose_name='دسته')
    phone = models.CharField('شماره', max_length=11, db_index=True)
    name = models.CharField('نام', max_length=120, blank=True)
    parts = models.PositiveSmallIntegerField('بخش', default=1)
    state = models.CharField('وضعیت', max_length=11, choices=STATE_CHOICES, default=PENDING)
    message_id = models.BigIntegerField('شناسهٔ پیام', null=True, blank=True)
    delivery = models.PositiveSmallIntegerField('کدِ تحویل', null=True, blank=True)
    error = models.CharField('توضیح', max_length=200, blank=True)
    # chgsmsdash: زمانِ فرستادن (هم‌راه با دسته؛ برگشت به صف ⇒ خالی)، زمانِ رسیدن به گوشی و سهمِ هزینه؛ همهٔ شمارش‌های داشبورد روی همین‌هاست
    sent_at = models.DateTimeField('زمانِ فرستادن', null=True, blank=True, db_index=True)
    delivered_at = models.DateTimeField('زمانِ رسیدن', null=True, blank=True)
    cost = models.DecimalField('هزینه', max_digits=12, decimal_places=3, null=True, blank=True)

    class Meta:
        """قید: هر شماره یک بار؛ ایندکس برای برداشتنِ صف."""
        verbose_name = 'گیرنده'
        verbose_name_plural = 'گیرنده‌ها'
        ordering = ['id']
        constraints = [models.UniqueConstraint(fields=['campaign', 'phone'], name='sms_recipient_once')]
        indexes = [models.Index(fields=['campaign', 'state'], name='sms_recipient_state')]

    def __str__(self):
        """شماره."""
        return self.phone


class SMSProviderLog(models.Model):
    """گزارشِ هر ارسالِ تکی با sms.ir (کدِ ورود، فراموشیِ رمز، آزمایشی): موفق/ناموفق با شمارهٔ ماسک‌شده؛ خودِ کد هیچ‌وقت ثبت نمی‌شود."""
    KIND_CHOICES = [('register', 'کدِ ثبت‌نام'), ('password_reset', 'فراموشیِ رمز'), ('test', 'آزمایشی')]
    #: همان حالت‌های گیرندهٔ انبوه، تا هر دو در داشبورد یک‌جور شمرده شوند
    SENT, DELIVERED, UNDELIVERED, FAILED, BLACKLIST, UNCERTAIN = 'sent', 'delivered', 'undelivered', 'failed', 'blacklist', 'uncertain'

    # زمانِ درخواست (پیش از صدازدنِ sms.ir)، نه زمانِ پاسخ؛ «زمانِ رسیدنِ کد» از همین‌جا حساب می‌شود
    created_at = models.DateTimeField('زمان', default=timezone.now, db_index=True)
    kind = models.CharField('نوع', max_length=20, choices=KIND_CHOICES)
    phone = models.CharField('شماره (ماسک‌شده)', max_length=15)
    ok = models.BooleanField('موفق')
    fallback = models.BooleanField('با برنامهٔ گوشی فرستاده شد', default=False)
    status_code = models.IntegerField('کدِ وضعیت', null=True, blank=True)
    message_id = models.BigIntegerField('شناسهٔ پیام', null=True, blank=True)
    cost = models.DecimalField('هزینه', max_digits=12, decimal_places=3, null=True, blank=True)
    error = models.CharField('خطا', max_length=300, blank=True)
    # chgsmsdash: وضعیتِ تحویل از GET /send/{messageId}؛ کارگر تا وضعیتِ نهایی یا ۴۸ ساعت می‌پرسد
    state = models.CharField('وضعیت', max_length=11, choices=SMSRecipient.STATE_CHOICES, blank=True, default='', db_default='', db_index=True)
    delivery = models.PositiveSmallIntegerField('کدِ تحویل', null=True, blank=True)
    delivered_at = models.DateTimeField('زمانِ رسیدن', null=True, blank=True)
    next_poll_at = models.DateTimeField('پرسیدنِ بعدیِ تحویل', null=True, blank=True, db_index=True)

    class Meta:
        """تازه‌ترین بالا."""
        verbose_name = 'ارسالِ تکی با sms.ir'
        verbose_name_plural = 'گزارشِ کدهای فرستاده‌شده با sms.ir'
        ordering = ['-created_at', '-id']

    def __str__(self):
        """نوع و شمارهٔ ماسک‌شده."""
        return '%s %s' % (self.get_kind_display(), self.phone)


def opted_out(phones):
    """از میانِ phones، مجموعهٔ شماره‌هایی که پیامکِ تبلیغاتی نمی‌خواهند (فهرستِ لغو + پرچمِ «پیامکِ تبلیغاتی نفرست» روی کاربر)."""
    phones, out = list(phones), set()
    from django.contrib.auth import get_user_model
    for i in range(0, len(phones), 500):
        chunk = phones[i:i + 500]
        out |= set(SMSOptOut.objects.filter(phone__in=chunk).values_list('phone', flat=True))
        out |= set(get_user_model().objects.filter(Q(phone_number__in=chunk), no_marketing_sms=True).values_list('phone_number', flat=True))
    return out
