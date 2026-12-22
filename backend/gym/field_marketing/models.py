"""مدل‌های بازاریابانِ میدانی: حسابِ بازاریاب، مشتری‌ها و یادداشت‌هایشان، دفترِ تغییرات، صفِ تعارضِ انتساب، برنامهٔ مارکتینگ، دفترِ درآمد، پرداخت‌ها و ثبتِ ورودها.

نکته‌های طراحی:
  * بازاریاب کاربرِ چغر (CustomUser) نیست: حسابِ جدا با نامِ کاربری و رمزِ هش‌شدهٔ خودش دارد، پس نه به ادمین راه دارد نه به پنلِ مربی‌ها.
  * «مشتریِ بازاریاب» (FieldCustomer) پروندهٔ پیگیریِ خودِ بازاریاب است؛ دادهٔ حسابِ چغرِ آن آدم (CustomUser) هرگز با ویرایشِ بازاریاب عوض نمی‌شود.
  * هر کاربرِ چغر حداکثر یک بازاریابِ «پذیرفته» دارد (قیدِ یکتاییِ شرطی)؛ ادعای دوم به صفِ تعارض می‌رود و مالک تصمیم می‌گیرد.
  * لینکِ کمپینِ nm_insight با «نامک» نگه داشته می‌شود نه ForeignKey، تا اپ بدونِ nm_insight (کلیدِ CHAGHER_INSIGHT=0) هم کار کند.
  * مبلغ‌ها به تومان و عددِ صحیح‌اند؛ نرخ و دستمزد هنگامِ ساختِ هر ردیفِ درآمد کپی می‌شود تا تغییرِ بعدیِ نرخ تاریخچه را عوض نکند.
  * chgfield3: «درخواستِ شارژ» (MarketerTopUp) و «کدِ تخفیفِ بازاریاب» (MarketerDiscountCode) پولِ موازی نمی‌سازند: شارژ با تأییدِ مالک
    یک TokenPurchase ِ معمولی برای حسابِ چغرِ بازاریاب (FieldMarketer.chagher_user) می‌شود و کد همان app.DiscountCode است.
"""
import secrets
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .permissions import default_editable_fields

#: متنِ پیش‌فرضِ پیامِ معرفی (بازاریاب کپی می‌کند و خودش می‌فرستد؛ سامانه هیچ پیامکی نمی‌فرستد)
DEFAULT_MESSAGE = ('سلام 👋 من {نام} هستم، از تیمِ چغر.\n'
                   'چغر با هوش مصنوعی برای هر ورزشکار برنامهٔ تمرین و تغذیهٔ اختصاصی می‌سازد.\n'
                   'از این لینک وارد شو و ثبت‌نام کن:\n{لینک}')

_USERNAME_RE = RegexValidator(r'^[A-Za-z0-9_.\-]{3,40}$', 'نامِ کاربری فقط حروفِ لاتین، عدد، نقطه، خط تیره و زیرخط (۳ تا ۴۰ نویسه).')
_PHONE_RE = RegexValidator(r'^09\d{9}$', 'شمارهٔ موبایل را مثلِ 09123456789 بنویسید.')


def new_code():
    """کدِ ارجاعِ تصادفیِ ۸ نویسه‌ای (حروفِ کوچک و عدد، بدونِ نویسه‌های گیج‌کننده)."""
    alphabet = 'abcdefghjkmnpqrstuvwxyz23456789'
    return ''.join(secrets.choice(alphabet) for _ in range(8))


class FieldMarketer(models.Model):
    """حسابِ یک بازاریابِ میدانی که مالک در ادمین می‌سازد: ورود، کمیسیون، دستمزدِ هر مشتری، لینکِ ارجاع و ماتریسِ دسترسی."""
    FEE_ON_SIGNUP = 'signup'
    FEE_ON_FIRST_PAYMENT = 'first_payment'
    FEE_TRIGGERS = [(FEE_ON_SIGNUP, 'با ثبت‌نامِ مشتری در چغر'), (FEE_ON_FIRST_PAYMENT, 'با اولین پرداختِ مشتری')]

    full_name = models.CharField('نام و نام خانوادگی', max_length=120)
    phone = models.CharField('موبایلِ بازاریاب', max_length=11, blank=True, validators=[_PHONE_RE])
    username = models.CharField('نامِ کاربری', max_length=40, unique=True, validators=[_USERNAME_RE],
                                help_text='با همین نام در chagher.ir/marketer/ وارد می‌شود.')
    password = models.CharField('رمز (هش‌شده)', max_length=128, editable=False)
    is_active = models.BooleanField('فعال', default=True, help_text='غیرفعال ⇒ ورود بسته، لینکِ ارجاع دیگر مشتری نمی‌آورد و ویرایشی ندارد.')
    must_change_password = models.BooleanField('رمز را در اولین ورود عوض کند', default=True)

    code = models.SlugField('کدِ ارجاع', max_length=24, unique=True, default=new_code,
                            help_text='بخشِ آخرِ لینکِ ارجاع (/m/<کد>/)؛ با عوض‌کردنش لینک و QR ِ قبلی دیگر کار نمی‌کند.')
    campaign_slug = models.CharField('نامکِ لینکِ کمپین (کنترل بازدید)', max_length=60, blank=True, editable=False)
    landing_path = models.CharField('صفحهٔ مقصدِ لینک', max_length=200, default='/',
                                    help_text='مسیرِ داخلیِ سایت که مشتری بعد از لینک می‌بیند؛ مثلاً / یا /panel/signup/')
    message_template = models.TextField('متنِ پیامِ معرفی', blank=True,
                                        help_text='خالی = متنِ پیش‌فرض. {نام} و {لینک} جایگزین می‌شوند. سامانه پیامی نمی‌فرستد؛ بازاریاب کپی می‌کند.')

    commission_percent = models.DecimalField('درصدِ سود از هر پرداخت', max_digits=5, decimal_places=2, default=Decimal('0'),
                                             validators=[MinValueValidator(Decimal('0')), MaxValueValidator(Decimal('100'))])
    customer_fee = models.PositiveIntegerField('دستمزدِ جذبِ هر مشتری (تومان)', default=0)
    fee_trigger = models.CharField('دستمزدِ جذب کِی حساب شود', max_length=16, choices=FEE_TRIGGERS, default=FEE_ON_SIGNUP)
    commission_months = models.PositiveSmallIntegerField('کمیسیون تا چند ماه بعد از جذب', null=True, blank=True,
                                                         help_text='خالی = همیشه.')
    monthly_fee_cap = models.PositiveIntegerField('سقفِ تعدادِ دستمزدِ جذب در هر ماهِ شمسی', null=True, blank=True,
                                                  help_text='خالی = بی‌سقف. بیشتر از سقف ثبت می‌شود ولی مبلغش صفر است.')
    monthly_commission_cap = models.PositiveIntegerField('سقفِ کمیسیون در هر ماهِ شمسی (تومان)', null=True, blank=True,
                                                         help_text='خالی = بی‌سقف.')

    editable_fields = models.JSONField('فیلدهایی که بعد از ثبت می‌تواند عوض کند', default=default_editable_fields, blank=True)
    can_add_customers = models.BooleanField('می‌تواند مشتریِ تازه ثبت کند', default=True)
    can_add_notes = models.BooleanField('می‌تواند یادداشت بگذارد', default=True)
    see_analytics = models.BooleanField('دادهٔ «کنترل بازدید» مشتری‌هایش را ببیند', default=True)
    see_heatmap = models.BooleanField('نقشهٔ حرارتیِ مشتری‌هایش را ببیند', default=True)
    see_replay = models.BooleanField('ضبطِ نشستِ مشتری‌هایش را ببیند', default=False)
    see_payments = models.BooleanField('مبلغِ خریدهای مشتری‌هایش را ببیند', default=True)
    see_phone = models.BooleanField('شمارهٔ کاملِ مشتری را ببیند', default=True)

    # chgfield3: حسابِ چغرِ خودِ بازاریاب (کیفِ توکن و سازندهٔ کدهای تخفیف) و کلیدهای «شارژ» و «کدِ تخفیف» در ماتریسِ دسترسی
    chagher_user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name='field_marketer_account', verbose_name='حسابِ چغرِ خودِ بازاریاب',
                                        help_text='شارژِ تأییدشده به کیفِ توکنِ همین حساب می‌رود و کدهای تخفیفِ بازاریاب به نامِ همین حساب '
                                                  'ساخته می‌شوند. بازاریاب با همین شماره در چغر ثبت‌نام می‌کند و شما این‌جا وصلش می‌کنید.')
    can_request_topup = models.BooleanField('می‌تواند درخواستِ شارژِ حساب بدهد', default=True,
                                            help_text='هیچ شارژی بی‌تأییدِ شما در «درخواست‌های شارژ» به حساب نمی‌رود.')
    can_create_discount_codes = models.BooleanField('می‌تواند کدِ تخفیف بسازد', default=True)
    max_discount_percent = models.PositiveSmallIntegerField('سقفِ درصدِ تخفیفِ هر کد', default=10,
                                                            validators=[MinValueValidator(1), MaxValueValidator(100)])
    max_code_uses = models.PositiveIntegerField('سقفِ دفعاتِ استفاده از هر کد', null=True, blank=True, default=50,
                                                help_text='خالی = بی‌سقف. بازاریاب نمی‌تواند برای کدش عددی بیشتر بگذارد.')
    max_active_codes = models.PositiveSmallIntegerField('سقفِ تعدادِ کدهای فعالِ هم‌زمان', null=True, blank=True, default=10,
                                                        help_text='خالی = بی‌سقف.')

    # chgsms: پیامکِ انبوه فقط به مشتری‌های پذیرفتهٔ خودش؛ پیش‌فرض خاموش و با تأییدِ مالک
    can_send_bulk_sms = models.BooleanField('می‌تواند پیامکِ انبوه بفرستد', default=False, db_default=False,
                                            help_text='فقط به مشتری‌های پذیرفتهٔ خودش. هزینه از اعتبارِ پیامکِ شما کم می‌شود.')
    sms_daily_cap = models.PositiveIntegerField('سقفِ گیرندهٔ پیامک در روز', default=50, db_default=50)
    sms_monthly_cap = models.PositiveIntegerField('سقفِ گیرندهٔ پیامک در ماهِ شمسی', default=500, db_default=500)
    sms_needs_approval = models.BooleanField('هر پیامکِ انبوه تأییدِ مالک می‌خواهد', default=True, db_default=True,
                                             help_text='روشن = پیش از ارسال در «پیامک‌های انبوهِ بازاریابان» منتظرِ شما می‌ماند.')
    # chgsmsdash
    see_sms_credit = models.BooleanField('اعتبارِ حسابِ پیامک را ببیند', default=True, db_default=True,
                                         help_text='روشن = در صفحهٔ «پیامک» ِ پنلش اعتبارِ حسابِ sms.ir ِ شما دیده می‌شود (کلید و بقیهٔ حساب هرگز).')

    owner_notes = models.TextField('یادداشتِ مالک (بازاریاب نمی‌بیند)', blank=True)
    created_at = models.DateTimeField('ساخته‌شده', default=timezone.now)
    updated_at = models.DateTimeField('آخرین تغییر', auto_now=True)
    last_login_at = models.DateTimeField('آخرین ورود', null=True, blank=True, editable=False)
    password_changed_at = models.DateTimeField('آخرین تغییرِ رمز', null=True, blank=True, editable=False)

    class Meta:
        """نام‌های نمایشی و ترتیبِ پیش‌فرض (تازه‌ترین بالا)."""
        verbose_name = 'بازاریابِ میدانی'
        verbose_name_plural = '۱. بازاریابانِ میدانی'
        ordering = ['-created_at']

    def __str__(self):
        """«نام (نامِ کاربری)» برای ادمین و دفترِ تغییرات."""
        return '%s (%s)' % (self.full_name, self.username)

    # ---- رمز ----
    def set_password(self, raw):
        """رمزِ تازه را با هش‌کنندهٔ جنگو می‌گذارد (ذخیره نمی‌کند)؛ زمانِ تغییر ثبت می‌شود."""
        self.password = make_password(raw)
        self.password_changed_at = timezone.now()

    def check_password(self, raw):
        """آیا رمزِ داده‌شده درست است؟ (هش‌های قدیمی را جنگو خودش تازه نمی‌کند؛ این‌جا فقط مقایسه است)."""
        return bool(self.password) and check_password(raw, self.password)

    # ---- لینک ----
    def referral_path(self):
        """مسیرِ لینکِ ارجاعِ مستقیم: /m/<کد>/ (کوکیِ ارجاع می‌گذارد و به صفحهٔ مقصد می‌رود)."""
        return '/m/%s/' % self.code

    def message_text(self, link):
        """متنِ پیامِ معرفی با نام و لینکِ جایگزین‌شده (برای دکمهٔ «کپی» در پنل)."""
        tpl = self.message_template.strip() or DEFAULT_MESSAGE
        return tpl.replace('{نام}', self.full_name).replace('{لینک}', link)

    def safe_landing(self):
        """صفحهٔ مقصدِ امن: فقط مسیرِ داخلیِ «/…» (نه //دامنهٔ دیگر)؛ وگرنه «/»."""
        p = (self.landing_path or '/').strip()
        if not p.startswith('/') or p.startswith('//') or '\\' in p:
            return '/'
        return p


class FieldCustomer(models.Model):
    """پروندهٔ یک مشتری نزدِ یک بازاریاب (سرنخ یا کاربرِ ثبت‌نام‌کرده)؛ فقط همان بازاریاب و مالک آن را می‌بینند."""
    ROLE_CHOICES = [('coach', 'مربی'), ('gym', 'باشگاه‌دار'), ('athlete', 'ورزشکار'), ('other', 'سایر')]
    STATUS_CHOICES = [('lead', 'سرنخ'), ('contacted', 'تماس گرفته شد'), ('interested', 'علاقه‌مند'), ('signed_up', 'ثبت‌نام کرد'),
                      ('paying', 'خرید کرد'), ('inactive', 'غیرفعال'), ('lost', 'از دست رفت')]
    SOURCE_CHOICES = [('link', 'لینکِ ارجاع'), ('qr', 'QR'), ('manual', 'ثبتِ دستیِ بازاریاب'), ('owner', 'انتسابِ مالک')]
    CLAIM_ACCEPTED, CLAIM_PENDING, CLAIM_REJECTED = 'accepted', 'pending', 'rejected'
    CLAIM_CHOICES = [(CLAIM_ACCEPTED, 'پذیرفته'), (CLAIM_PENDING, 'در انتظارِ تصمیمِ مالک'), (CLAIM_REJECTED, 'رد شد')]
    BY_CHOICES = [('marketer', 'بازاریاب'), ('owner', 'مالک'), ('system', 'سامانه (لینک/QR)')]

    marketer = models.ForeignKey(FieldMarketer, on_delete=models.PROTECT, related_name='customers', verbose_name='بازاریاب')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name='field_marketer_claims', verbose_name='حسابِ چغر')
    full_name = models.CharField('نام و نام خانوادگی', max_length=120, blank=True)
    phone = models.CharField('شمارهٔ موبایل', max_length=11, blank=True, db_index=True)
    role = models.CharField('نقش', max_length=10, choices=ROLE_CHOICES, default='coach')
    gym_name = models.CharField('باشگاه / مجموعه', max_length=150, blank=True)
    city = models.CharField('شهر', max_length=80, blank=True)
    status = models.CharField('وضعیتِ پیگیری', max_length=12, choices=STATUS_CHOICES, default='lead', db_index=True)
    tags = models.CharField('برچسب‌ها', max_length=200, blank=True, help_text='با ویرگول جدا کنید.')
    next_follow_up = models.DateField('پیگیریِ بعدی', null=True, blank=True)

    source = models.CharField('راهِ جذب', max_length=8, choices=SOURCE_CHOICES, default='manual')
    claim_state = models.CharField('وضعیتِ انتساب', max_length=9, choices=CLAIM_CHOICES, default=CLAIM_ACCEPTED, db_index=True)
    created_by = models.CharField('ثبت‌کننده', max_length=9, choices=BY_CHOICES, default='marketer')
    fee_eligible = models.BooleanField('دستمزدِ جذب دارد', default=True,
                                       help_text='برای کاربرِ قدیمیِ چغر که بعداً به بازاریاب داده شده معمولاً خاموش است.')
    commission_from = models.DateTimeField('کمیسیونِ پرداخت‌ها از', null=True, blank=True,
                                           help_text='پرداخت‌های پیش از این زمان کمیسیون ندارند (معمولاً زمانِ ثبت‌نام یا تصمیمِ مالک).')
    attributed_at = models.DateTimeField('زمانِ وصل‌شدن به حسابِ چغر', null=True, blank=True)
    created_at = models.DateTimeField('ثبت', default=timezone.now, db_index=True)
    updated_at = models.DateTimeField('آخرین تغییر', auto_now=True)

    class Meta:
        """قیدها: هر کاربرِ چغر حداکثر یک بازاریابِ پذیرفته؛ هر بازاریاب هر شماره را یک بار."""
        verbose_name = 'مشتریِ بازاریاب'
        verbose_name_plural = '۲. مشتری‌های بازاریابان'
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['user'], condition=Q(claim_state='accepted') & Q(user__isnull=False),
                                    name='fm_one_accepted_marketer_per_user',
                                    violation_error_message='این حسابِ چغر از قبل مشتریِ پذیرفتهٔ یک بازاریاب است؛ از صفِ تعارض تصمیم بگیرید.'),
            models.UniqueConstraint(fields=['marketer', 'phone'], condition=~Q(phone=''), name='fm_marketer_phone_once',
                                    violation_error_message='این بازاریاب این شماره را قبلاً ثبت کرده است.'),
        ]

    def __str__(self):
        """«نام · شماره» یا شمارهٔ پرونده."""
        return '%s · %s' % (self.full_name or 'بی‌نام', self.phone or '#%s' % self.pk)

    @property
    def is_accepted(self):
        """آیا انتساب پذیرفته است؟ (فقط آن‌وقت دادهٔ تحلیلی و درآمد دارد)"""
        return self.claim_state == self.CLAIM_ACCEPTED


class FieldCustomerNote(models.Model):
    """یادداشتِ افزودنی روی پروندهٔ مشتری (بازاریاب یا مالک)؛ پاک یا ویرایش نمی‌شود تا تاریخچه بماند."""
    customer = models.ForeignKey(FieldCustomer, on_delete=models.CASCADE, related_name='notes', verbose_name='مشتری')
    author_kind = models.CharField('نویسنده', max_length=9, choices=[('marketer', 'بازاریاب'), ('owner', 'مالک')], default='marketer')
    author_label = models.CharField('نامِ نویسنده', max_length=120, blank=True)
    text = models.TextField('متن')
    created_at = models.DateTimeField('زمان', default=timezone.now)

    class Meta:
        """تازه‌ترین بالا."""
        verbose_name = 'یادداشتِ مشتری'
        verbose_name_plural = 'یادداشت‌های مشتری'
        ordering = ['-created_at']

    def __str__(self):
        """ابتدای متنِ یادداشت."""
        return self.text[:60]


class FieldChangeLog(models.Model):
    """دفترِ تغییرات: چه کسی، کِی، روی کدام مشتری/برنامه، کدام فیلد را از چه مقداری به چه مقداری برد (با آی‌پی و دستگاه)."""
    ACTOR_CHOICES = [('marketer', 'بازاریاب'), ('owner', 'مالک'), ('system', 'سامانه')]
    ACTION_CHOICES = [('create', 'ساخت'), ('update', 'ویرایش'), ('denied', 'ویرایشِ ردشده (بی‌اجازه)'), ('note', 'یادداشت'),
                      ('claim', 'ادعای مشتری'), ('decide', 'تصمیمِ مالک'), ('status', 'تغییرِ وضعیت'), ('link', 'وصل به حسابِ چغر'),
                      # chgfield3: درخواستِ شارژ و کدهای تخفیف
                      ('request', 'درخواست'), ('approve', 'تأیید'), ('reject', 'رد'), ('cancel', 'لغو'), ('delete', 'حذف'),
                      ('disable', 'غیرفعال به‌جای حذف')]
    OBJECT_CHOICES = [('customer', 'مشتری'), ('plan', 'برنامهٔ مارکتینگ'), ('marketer', 'بازاریاب'), ('conflict', 'تعارض'),
                      ('earning', 'درآمد'), ('topup', 'درخواستِ شارژ'), ('discount', 'کدِ تخفیف'),
                      ('sms', 'پیامکِ انبوه')]

    created_at = models.DateTimeField('زمان', default=timezone.now, db_index=True)
    marketer = models.ForeignKey(FieldMarketer, on_delete=models.CASCADE, null=True, blank=True, related_name='change_logs',
                                 verbose_name='بازاریاب')
    customer = models.ForeignKey(FieldCustomer, on_delete=models.SET_NULL, null=True, blank=True, related_name='change_logs',
                                 verbose_name='مشتری')
    actor_kind = models.CharField('چه کسی', max_length=9, choices=ACTOR_CHOICES, db_index=True)
    actor_label = models.CharField('نامِ انجام‌دهنده', max_length=120, blank=True)
    object_type = models.CharField('روی چه', max_length=9, choices=OBJECT_CHOICES, default='customer', db_index=True)
    object_id = models.PositiveIntegerField('شمارهٔ رکورد', null=True, blank=True)
    action = models.CharField('کار', max_length=7, choices=ACTION_CHOICES, default='update', db_index=True)
    field = models.CharField('فیلد', max_length=40, blank=True, db_index=True)
    field_label = models.CharField('نامِ فیلد', max_length=80, blank=True)
    old_value = models.TextField('مقدارِ قبلی', blank=True)
    new_value = models.TextField('مقدارِ تازه', blank=True)
    ip = models.GenericIPAddressField('آی‌پی', null=True, blank=True)
    device = models.CharField('دستگاه', max_length=120, blank=True)
    user_agent = models.CharField('مرورگر (User-Agent)', max_length=300, blank=True)

    class Meta:
        """تازه‌ترین بالا."""
        verbose_name = 'تغییر'
        verbose_name_plural = '۶. دفترِ تغییرات'
        ordering = ['-created_at', '-id']

    def __str__(self):
        """«فیلد: قبلی ← تازه» کوتاه."""
        return '%s: %s ← %s' % (self.field_label or self.get_action_display(), self.old_value[:30], self.new_value[:30])


class AttributionConflict(models.Model):
    """صفِ تعارضِ انتساب: مشتری‌ای که دو بازاریاب ادعا کرده‌اند یا پیش‌تر کاربرِ چغر بوده؛ مالک برنده را تعیین می‌کند."""
    KIND_CHOICES = [('two_marketers', 'دو بازاریاب یک مشتری را می‌خواهند'), ('existing_user', 'از قبل کاربرِ چغر بوده'),
                    ('already_attributed', 'از قبل مشتریِ بازاریابِ دیگری است')]
    STATUS_CHOICES = [('open', 'باز'), ('awarded', 'به مدعی داده شد'), ('rejected', 'ادعا رد شد'), ('closed', 'بسته شد (تصمیمِ دیگری)')]

    claimant = models.ForeignKey(FieldCustomer, on_delete=models.CASCADE, related_name='conflicts_as_claimant', verbose_name='ادعای تازه')
    holder = models.ForeignKey(FieldCustomer, on_delete=models.SET_NULL, null=True, blank=True, related_name='conflicts_as_holder',
                               verbose_name='پروندهٔ موجود')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                             verbose_name='حسابِ چغر')
    phone = models.CharField('شماره', max_length=11, blank=True, db_index=True)
    kind = models.CharField('نوع', max_length=18, choices=KIND_CHOICES)
    status = models.CharField('وضعیت', max_length=8, choices=STATUS_CHOICES, default='open', db_index=True)
    grant_fee = models.BooleanField('اگر به مدعی داده شد، دستمزدِ جذب بگیرد', default=True)
    owner_note = models.TextField('توضیحِ مالک', blank=True)
    created_at = models.DateTimeField('زمان', default=timezone.now)
    decided_at = models.DateTimeField('زمانِ تصمیم', null=True, blank=True)
    decided_by = models.CharField('تصمیم‌گیرنده', max_length=120, blank=True)

    class Meta:
        """باز‌ها و تازه‌ترین‌ها بالا."""
        verbose_name = 'تعارضِ انتساب'
        verbose_name_plural = '۳. صفِ تعارضِ انتساب'
        ordering = ['-created_at']

    def __str__(self):
        """«نوع · شماره»."""
        return '%s · %s' % (self.get_kind_display(), self.phone or '-')


class MarketingPlan(models.Model):
    """برنامهٔ مارکتینگِ یک بازاریاب: مالک می‌دهد (فعال) یا بازاریاب پیشنهاد می‌کند (در انتظارِ تأیید)؛ پیشرفت از دادهٔ واقعی حساب می‌شود."""
    ORIGIN_CHOICES = [('owner', 'مالک داده'), ('marketer', 'پیشنهادِ بازاریاب')]
    STATUS_CHOICES = [('draft', 'پیش‌نویسِ مالک (بازاریاب نمی‌بیند)'), ('proposed', 'پیشنهاد؛ منتظرِ تأییدِ مالک'),
                      ('changes', 'مالک اصلاح خواسته'), ('active', 'فعال'), ('rejected', 'رد شد'), ('replaced', 'جایگزین شد'),
                      ('done', 'پایان‌یافته')]

    marketer = models.ForeignKey(FieldMarketer, on_delete=models.CASCADE, related_name='plans', verbose_name='بازاریاب')
    title = models.CharField('عنوان', max_length=150)
    origin = models.CharField('منشأ', max_length=8, choices=ORIGIN_CHOICES, default='owner')
    status = models.CharField('وضعیت', max_length=9, choices=STATUS_CHOICES, default='active', db_index=True)
    based_on = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='change_proposals',
                                 verbose_name='پیشنهادِ تغییرِ برنامهٔ')
    period_start = models.DateField('از تاریخ')
    period_end = models.DateField('تا تاریخ')
    goals = models.TextField('هدف‌ها', blank=True)
    target_areas = models.TextField('منطقه‌ها / محله‌ها / شهرها', blank=True)
    segments = models.TextField('گروهِ هدف (مربی، باشگاه، ورزشکار، …)', blank=True)
    channels = models.TextField('کانال‌ها (حضوری، تلفن، شبکهٔ اجتماعی، …)', blank=True)
    materials = models.TextField('ابزار و محتوا (بروشور، کارتِ QR، ویدیو، …)', blank=True)
    kpi_notes = models.TextField('شاخص‌ها و توضیحِ سنجش', blank=True)
    target_customers = models.PositiveIntegerField('هدف: مشتریِ تازه', default=0)
    target_signups = models.PositiveIntegerField('هدف: ثبت‌نام در چغر', default=0)
    target_paying = models.PositiveIntegerField('هدف: مشتریِ خریدار', default=0)
    target_revenue = models.PositiveIntegerField('هدف: فروش از مشتری‌ها (تومان)', default=0)
    owner_comment = models.TextField('نظرِ مالک', blank=True)
    marketer_note = models.TextField('توضیحِ بازاریاب', blank=True)
    created_at = models.DateTimeField('ساخته‌شده', default=timezone.now)
    updated_at = models.DateTimeField('آخرین تغییر', auto_now=True)
    decided_at = models.DateTimeField('زمانِ تصمیمِ مالک', null=True, blank=True)

    class Meta:
        """تازه‌ترین بالا."""
        verbose_name = 'برنامهٔ مارکتینگ'
        verbose_name_plural = '۴. برنامه‌های مارکتینگ'
        ordering = ['-period_start', '-created_at']

    def __str__(self):
        """«عنوان · بازاریاب»."""
        return '%s · %s' % (self.title, self.marketer.full_name if self.marketer_id else '-')

    @property
    def visible_to_marketer(self):
        """پیش‌نویسِ مالک را بازاریاب نمی‌بیند؛ بقیه را می‌بیند."""
        return self.status != 'draft'


class Payout(models.Model):
    """پرداختِ واقعیِ مالک به بازاریاب (دستی، بیرون از سامانه)؛ سامانه هیچ پولی جابه‌جا نمی‌کند، فقط ثبت می‌کند."""
    marketer = models.ForeignKey(FieldMarketer, on_delete=models.PROTECT, related_name='payouts', verbose_name='بازاریاب')
    amount = models.BigIntegerField('مبلغ (تومان)')
    paid_on = models.DateField('تاریخِ پرداخت', default=timezone.localdate)
    method = models.CharField('روش', max_length=60, blank=True, help_text='مثلاً کارت‌به‌کارت، نقدی، شبا.')
    reference = models.CharField('شمارهٔ پیگیری', max_length=120, blank=True)
    note = models.TextField('توضیح', blank=True)
    created_at = models.DateTimeField('ثبت', default=timezone.now)
    created_by = models.CharField('ثبت‌کننده', max_length=120, blank=True)

    class Meta:
        """تازه‌ترین بالا."""
        verbose_name = 'پرداخت به بازاریاب'
        verbose_name_plural = '۸. پرداخت‌ها به بازاریابان'
        ordering = ['-paid_on', '-id']

    def __str__(self):
        """«مبلغ · بازاریاب»."""
        return '%s تومان · %s' % ('{:,}'.format(self.amount), self.marketer.full_name if self.marketer_id else '-')


class EarningEntry(models.Model):
    """یک ردیفِ دفترِ درآمدِ بازاریاب: دستمزدِ جذبِ یک مشتری، کمیسیونِ یک پرداخت، یا اصلاحِ دستیِ مالک."""
    KIND_FEE, KIND_COMMISSION, KIND_ADJUST = 'fee', 'commission', 'adjust'
    KIND_CHOICES = [(KIND_FEE, 'دستمزدِ جذبِ مشتری'), (KIND_COMMISSION, 'کمیسیونِ پرداخت'), (KIND_ADJUST, 'اصلاحِ دستیِ مالک')]
    STATUS_CHOICES = [('pending', 'در انتظارِ تأیید'), ('approved', 'تأییدشده (پرداخت‌نشده)'), ('paid', 'پرداخت‌شده'), ('void', 'باطل')]

    marketer = models.ForeignKey(FieldMarketer, on_delete=models.PROTECT, related_name='earnings', verbose_name='بازاریاب')
    customer = models.ForeignKey(FieldCustomer, on_delete=models.SET_NULL, null=True, blank=True, related_name='earnings',
                                 verbose_name='مشتری')
    purchase = models.ForeignKey('app.TokenPurchase', on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
                                 verbose_name='خریدِ توکن')
    kind = models.CharField('نوع', max_length=10, choices=KIND_CHOICES, db_index=True)
    base_amount = models.BigIntegerField('مبلغِ پایه (تومان)', default=0, help_text='برای کمیسیون: مبلغِ پرداختِ مشتری.')
    rate = models.DecimalField('درصد', max_digits=5, decimal_places=2, default=Decimal('0'))
    amount = models.BigIntegerField('مبلغِ درآمد (تومان)')
    status = models.CharField('وضعیت', max_length=8, choices=STATUS_CHOICES, default='pending', db_index=True)
    payout = models.ForeignKey(Payout, on_delete=models.SET_NULL, null=True, blank=True, related_name='entries', verbose_name='پرداخت')
    note = models.CharField('توضیح', max_length=250, blank=True)
    earned_at = models.DateTimeField('زمانِ کسب', default=timezone.now, db_index=True)
    created_at = models.DateTimeField('ثبت', default=timezone.now)
    approved_at = models.DateTimeField('زمانِ تأیید', null=True, blank=True)
    approved_by = models.CharField('تأییدکننده', max_length=120, blank=True)

    class Meta:
        """یک کمیسیون برای هر خرید و یک دستمزدِ جذب برای هر پروندهٔ مشتری (حتی باطل‌شده، برای تاریخچه)."""
        verbose_name = 'ردیفِ درآمد'
        verbose_name_plural = '۷. دفترِ درآمدِ بازاریابان'
        ordering = ['-earned_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['purchase'], condition=Q(kind='commission') & Q(purchase__isnull=False),
                                    name='fm_one_commission_per_purchase'),
            models.UniqueConstraint(fields=['customer'], condition=Q(kind='fee') & Q(customer__isnull=False),
                                    name='fm_one_fee_per_customer'),
        ]

    def __str__(self):
        """«نوع · مبلغ»."""
        return '%s · %s تومان' % (self.get_kind_display(), '{:,}'.format(self.amount))


class MarketerLoginAudit(models.Model):
    """ثبتِ هر تلاشِ ورود به پنلِ بازاریاب (موفق/ناموفق/قفل) با آی‌پی و دستگاه."""
    marketer = models.ForeignKey(FieldMarketer, on_delete=models.CASCADE, null=True, blank=True, related_name='login_audits',
                                 verbose_name='بازاریاب')
    username = models.CharField('نامِ کاربریِ واردشده', max_length=60, blank=True)
    success = models.BooleanField('موفق', default=False)
    reason = models.CharField('نتیجه', max_length=60, blank=True)
    ip = models.GenericIPAddressField('آی‌پی', null=True, blank=True)
    device = models.CharField('دستگاه', max_length=120, blank=True)
    created_at = models.DateTimeField('زمان', default=timezone.now, db_index=True)

    class Meta:
        """تازه‌ترین بالا."""
        verbose_name = 'ورودِ بازاریاب'
        verbose_name_plural = '۹. ورودهای بازاریابان'
        ordering = ['-created_at']

    def __str__(self):
        """«نامِ کاربری · نتیجه»."""
        return '%s · %s' % (self.username, self.reason or ('موفق' if self.success else 'ناموفق'))


class MarketerTopUp(models.Model):
    """chgfield3 — درخواستِ شارژِ حسابِ بازاریاب (خریدِ توکن برای حسابِ چغرِ خودش) که فقط با تأییدِ مالک شارژ می‌شود.

    پولِ تازه‌ای ساخته نمی‌شود: با تأییدِ مالک یک «خریدِ توکن» ِ کارت‌به‌کارتِ معمولیِ چغر (app.TokenPurchase) برای حسابِ وصل‌شدهٔ بازاریاب
    ساخته و از همان مسیرِ _complete_purchase تکمیل می‌شود؛ پس کیفِ توکن، «دفتر حساب» (LedgerEntry)، حسابداری و گزارش‌ها یکی می‌مانند.
    قیمت هنگامِ درخواست از تعرفهٔ فعال (همان که مسیرِ خرید برمی‌دارد) کپی می‌شود تا تغییرِ بعدیِ تعرفه درخواستِ قبلی را عوض نکند.
    """
    ST_PENDING, ST_APPROVED, ST_REJECTED, ST_CANCELLED = 'pending', 'approved', 'rejected', 'cancelled'
    STATUS_CHOICES = [(ST_PENDING, 'در انتظارِ تأییدِ مالک'), (ST_APPROVED, 'تأیید و شارژ شد'), (ST_REJECTED, 'رد شد'),
                      (ST_CANCELLED, 'لغو به دستِ بازاریاب')]

    marketer = models.ForeignKey(FieldMarketer, on_delete=models.PROTECT, related_name='topups', verbose_name='بازاریاب')
    token_amount = models.PositiveIntegerField('توکنِ درخواستی', validators=[MinValueValidator(50)])
    package_name = models.CharField('تعرفهٔ زمانِ درخواست', max_length=100, blank=True)
    price_per_50 = models.BigIntegerField('قیمتِ هر ۵۰ توکن هنگامِ درخواست (تومان)', default=0)
    amount = models.BigIntegerField('مبلغِ قابلِ پرداخت (تومان)', default=0)
    paid_reference = models.CharField('شمارهٔ پیگیریِ واریز', max_length=100, blank=True)
    marketer_note = models.TextField('توضیحِ بازاریاب', blank=True)
    status = models.CharField('وضعیت', max_length=9, choices=STATUS_CHOICES, default=ST_PENDING, db_index=True)
    owner_note = models.TextField('یادداشتِ مالک (بازاریاب می‌بیند)', blank=True)
    approved_tokens = models.PositiveIntegerField('توکنِ شارژشده', null=True, blank=True)
    received_amount = models.BigIntegerField('مبلغِ دریافت‌شده (تومان)', null=True, blank=True)
    purchase = models.OneToOneField('app.TokenPurchase', on_delete=models.SET_NULL, null=True, blank=True, related_name='field_topup',
                                    verbose_name='خریدِ توکنِ ثبت‌شده در چغر')
    created_at = models.DateTimeField('زمانِ درخواست', default=timezone.now, db_index=True)
    updated_at = models.DateTimeField('آخرین تغییر', auto_now=True)
    decided_at = models.DateTimeField('زمانِ تصمیم', null=True, blank=True)
    decided_by = models.CharField('تصمیم‌گیرنده', max_length=120, blank=True)

    class Meta:
        """تازه‌ترین بالا."""
        verbose_name = 'درخواستِ شارژ'
        verbose_name_plural = '۱۰. درخواست‌های شارژِ حساب'
        ordering = ['-created_at', '-id']

    def __str__(self):
        """«درخواستِ شارژ #شماره · توکن · بازاریاب»."""
        return 'شارژ #%s · %s توکن · %s' % (self.pk or '-', self.token_amount, self.marketer.full_name if self.marketer_id else '-')

    @property
    def is_pending(self):
        """هنوز منتظرِ تصمیمِ مالک است؟"""
        return self.status == self.ST_PENDING


class MarketerDiscountCode(models.Model):
    """chgfield3 — کدِ تخفیفی که یک بازاریاب ساخته: نشانگرِ مالکیت روی همان کدِ تخفیفِ معمولیِ چغر (app.DiscountCode).

    خودِ کد، درصد، فعال‌بودن، سقفِ استفاده (max_uses) و شمارِ استفاده در app.DiscountCode است و مسیرِ خرید همان را می‌سنجد؛
    این جدول فقط می‌گوید کدام بازاریاب آن را ساخته تا او فقط کدهای خودش را ببیند/ویرایش/حذف کند.
    کدی که مشتری استفاده کرده هرگز پاک نمی‌شود؛ «حذف» آن را غیرفعال می‌کند (deactivated_at پر می‌شود).
    """
    marketer = models.ForeignKey(FieldMarketer, on_delete=models.PROTECT, related_name='discount_codes', verbose_name='بازاریاب')
    discount = models.OneToOneField('app.DiscountCode', on_delete=models.CASCADE, related_name='field_marketer_code',
                                    verbose_name='کدِ تخفیف')
    note = models.CharField('یادداشتِ بازاریاب', max_length=200, blank=True)
    created_at = models.DateTimeField('ساخته‌شده', default=timezone.now)
    deactivated_at = models.DateTimeField('غیرفعال‌شده به‌جای حذف', null=True, blank=True)

    class Meta:
        """تازه‌ترین بالا."""
        verbose_name = 'کدِ تخفیفِ بازاریاب'
        verbose_name_plural = '۱۱. کدهای تخفیفِ بازاریابان'
        ordering = ['-created_at', '-id']

    def __str__(self):
        """«کد · بازاریاب»."""
        return '%s · %s' % (self.discount.code if self.discount_id else '-', self.marketer.full_name if self.marketer_id else '-')


class MarketerSMS(models.Model):
    """chgsms — پیوندِ یک پیامکِ انبوه (app.SMSCampaign) به بازاریابِ سازنده‌اش، با تصمیم و یادداشتِ مالک؛ متن، گیرنده و ارسال در خودِ SMSCampaign است."""
    marketer = models.ForeignKey(FieldMarketer, on_delete=models.CASCADE, related_name='sms_links', verbose_name='بازاریاب')
    campaign = models.OneToOneField('app.SMSCampaign', on_delete=models.CASCADE, related_name='marketer_link', verbose_name='پیامکِ انبوه')
    owner_note = models.TextField('یادداشتِ مالک', blank=True, help_text='بازاریاب می‌بیند.')
    decided_at = models.DateTimeField('زمانِ تصمیم', null=True, blank=True)
    decided_by = models.CharField('تصمیم‌گیرنده', max_length=120, blank=True)

    class Meta:
        """تازه‌ترین بالا."""
        verbose_name = 'پیامکِ انبوهِ بازاریاب'
        verbose_name_plural = '۱۲. پیامک‌های انبوهِ بازاریابان'
        ordering = ['-pk']

    def __str__(self):
        """«عنوان · بازاریاب»."""
        return '%s · %s' % (self.campaign.title, self.marketer.full_name)

    def guard(self, phones):
        """پیش از هر دسته: (دلیلِ توقف یا ''، شماره‌هایی که دیگر مشتریِ پذیرفتهٔ این بازاریاب نیستند)."""
        m = FieldMarketer.objects.get(pk=self.marketer_id)
        if not (m.is_active and m.can_send_bulk_sms):
            return 'اجازهٔ پیامکِ انبوهِ این بازاریاب خاموش است.', set()
        mine = set(FieldCustomer.objects.filter(marketer=m, claim_state=FieldCustomer.CLAIM_ACCEPTED, phone__in=phones)
                   .values_list('phone', flat=True))
        return '', set(phones) - mine

    def log(self, text, *, by_label, action='status', request=None):
        """کارِ مالک روی این پیامک در دفترِ تغییرات."""
        from . import sms
        sms.log(self.marketer, self, action, text, actor_kind='owner', actor_label=by_label, request=request)

    def decide(self, ok, *, by_label, note='', send_now=False, new_time=None, request=None):
        """تأیید (⇒ صفِ ارسال) یا ردِ مالک، با یادداشت و ثبت در دفترِ تغییرات؛ ناممکن ⇒ BulkError و هیچ تغییری نمی‌ماند.

        اگر زمانِ ارسال گذشته باشد تأیید فقط با send_now (همین حالا) یا new_time (زمانِ تازه) ممکن است؛ همان هم در دفتر می‌آید."""
        from django.db import transaction
        from app import sms_bulk
        from . import fmt
        with transaction.atomic():
            when = ''
            if ok:
                sms_bulk.approve(self.campaign, send_now=send_now, new_time=new_time)
                when = ' · زمانِ تازه: %s' % fmt.jdate(new_time, True) if new_time else ' · همین حالا' if send_now else ''
            else:
                sms_bulk.reject(self.campaign)
            self.owner_note, self.decided_at, self.decided_by = (note or '').strip()[:1000], timezone.now(), by_label[:120]
            self.save(update_fields=['owner_note', 'decided_at', 'decided_by'])
            self.log('%s%s%s' % (self.campaign.get_status_display(), when, ' — ' + self.owner_note if self.owner_note else ''), by_label=by_label,
                     action='approve' if ok else 'reject', request=request)
        return self


class MarketerReport(FieldMarketer):
    """مدلِ پروکسی فقط برای صفحهٔ «گزارش‌ها» در ادمین (کلی، هفتگی، ماهانه، هر بازاریاب و هر مشتری با نمودار و خروجی)."""

    class Meta:
        """پروکسی؛ جدولی ندارد."""
        proxy = True
        verbose_name = 'گزارشِ بازاریابان'
        verbose_name_plural = '۵. گزارش‌ها (کلی، هفتگی، ماهانه)'
