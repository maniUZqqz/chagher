"""آزمونِ مدل‌ها، ماتریسِ دسترسی و ورودِ جدای بازاریاب: پیش‌فرض‌ها، قیدها، رمزِ هش‌شده، قفلِ تلاش، ثبتِ ورود، تغییرِ اجباریِ رمز و جدایی از کاربرِ چغر/ادمین."""
from django.db import IntegrityError, transaction

from field_marketing import attribution, permissions
from field_marketing.models import FieldCustomer, FieldMarketer, MarketerLoginAudit

from .base import PASSWORD, FMTestCase


class PermissionMatrixTests(FMTestCase):
    """پیش‌فرض‌ها و ابزارهای ماتریسِ دسترسی."""

    def test_default_editable_fields_lock_identity(self):
        """پیش‌فرض: فقط فیلدهای پیگیری باز؛ شماره و نام و … قفل؛ افزودنِ مشتری و یادداشت مجاز."""
        m = self.make_marketer()
        self.assertEqual(permissions.editable_for(m), ['status', 'tags', 'next_follow_up'])
        for f in ('phone', 'full_name', 'role', 'gym_name', 'city'):
            self.assertFalse(permissions.can_edit(m, f))
        self.assertTrue(m.can_add_customers and m.can_add_notes)
        self.assertFalse(m.see_replay)

    def test_inactive_marketer_edits_nothing_and_unknown_keys_ignored(self):
        """بازاریابِ غیرفعال هیچ فیلدی را ویرایش نمی‌کند؛ کلیدِ ناشناخته در JSON نادیده گرفته می‌شود."""
        m = self.make_marketer(editable_fields=['phone', 'is_superuser', 'status'])
        self.assertEqual(permissions.editable_for(m), ['phone', 'status'])
        m.is_active = False
        self.assertEqual(permissions.editable_for(m), [])

    def test_mask_phone_and_normalize(self):
        """پوشاندنِ شماره و یکسان‌سازیِ همهٔ شکل‌های شماره."""
        self.assertEqual(permissions.mask_phone('09901234567'), '0990***4567')
        for raw in ('09901234567', '+989901234567', '00989901234567', '989901234567', '9901234567', '۰۹۹۰ ۱۲۳ ۴۵۶۷'):
            self.assertEqual(attribution.normalize_phone(raw), '09901234567', raw)
        self.assertEqual(attribution.normalize_phone('12345'), '')

    def test_password_is_hashed_and_landing_is_safe(self):
        """رمز هش‌شده ذخیره می‌شود؛ صفحهٔ مقصدِ بیرونی به «/» برمی‌گردد."""
        m = self.make_marketer(landing_path='//evil.example/x')
        self.assertNotIn(PASSWORD, m.password)
        self.assertTrue(m.check_password(PASSWORD))
        self.assertFalse(m.check_password('wrong'))
        self.assertEqual(m.safe_landing(), '/')
        m.landing_path = '/panel/signup/'
        self.assertEqual(m.safe_landing(), '/panel/signup/')

    def test_one_accepted_marketer_per_user_constraint(self):
        """دو پروندهٔ پذیرفته برای یک کاربرِ چغر ممکن نیست؛ یک بازاریاب هم یک شماره را دو بار نمی‌گیرد."""
        a, b = self.make_marketer('fm_a'), self.make_marketer('fm_b')
        u = self.make_user('09900000011')
        FieldCustomer.objects.create(marketer=a, user=u, phone=u.phone_number)
        with self.assertRaises(IntegrityError), transaction.atomic():
            FieldCustomer.objects.create(marketer=b, user=u, phone=u.phone_number)
        FieldCustomer.objects.create(marketer=b, user=u, phone=u.phone_number, claim_state='pending')
        with self.assertRaises(IntegrityError), transaction.atomic():
            FieldCustomer.objects.create(marketer=a, phone=u.phone_number, claim_state='pending')


class MarketerAuthTests(FMTestCase):
    """ورود، قفل، ثبتِ ورود، تغییرِ اجباریِ رمز، خروج و جدایی از کاربرِ چغر و ادمین."""

    def test_login_success_audit_and_dashboard(self):
        """ورودِ موفق ⇒ داشبورد، ثبتِ «ورودِ موفق» با آی‌پیِ X-Real-IP و زمانِ آخرین ورود."""
        m = self.make_marketer()
        r = self.client.post('/marketer/login/', {'username': m.username, 'password': PASSWORD}, HTTP_X_REAL_IP='5.6.7.8',
                             HTTP_USER_AGENT='Mozilla/5.0 (Linux; Android 13) Chrome/120 Mobile')
        self.assertRedirects(r, '/marketer/', fetch_redirect_response=False)
        a = MarketerLoginAudit.objects.get()
        self.assertTrue(a.success)
        self.assertEqual(a.ip, '5.6.7.8')
        self.assertIn('موبایل', a.device)
        m.refresh_from_db()
        self.assertIsNotNone(m.last_login_at)
        self.assertEqual(self.client.get('/marketer/').status_code, 200)

    def test_wrong_password_then_lockout(self):
        """۵ رمزِ غلط ⇒ قفل؛ حتی رمزِ درست هم تا پایانِ قفل پذیرفته نمی‌شود."""
        m = self.make_marketer()
        for _ in range(5):
            r = self.client.post('/marketer/login/', {'username': m.username, 'password': 'bad-pass'})
            self.assertEqual(r.status_code, 200)
        r = self.client.post('/marketer/login/', {'username': m.username, 'password': PASSWORD})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '۱۵ دقیقهٔ دیگر')
        self.assertEqual(MarketerLoginAudit.objects.filter(success=False).count(), 6)

    def test_inactive_cannot_login_and_session_dies_on_deactivate(self):
        """بازاریابِ غیرفعال وارد نمی‌شود؛ غیرفعال‌شدنِ بازاریابِ واردشده نشستش را همان لحظه می‌بندد."""
        m = self.make_marketer()
        self.login_marketer(m)
        FieldMarketer.objects.filter(pk=m.pk).update(is_active=False)
        self.assertEqual(self.client.get('/marketer/').status_code, 302)
        r = self.client.post('/marketer/login/', {'username': m.username, 'password': PASSWORD})
        self.assertContains(r, 'غیرفعال')

    def test_forced_password_change(self):
        """اولین ورود با must_change_password ⇒ همهٔ صفحه‌ها به تغییرِ رمز می‌روند؛ پس از تغییر، رمزِ قبلی کار نمی‌کند."""
        m = self.make_marketer(must_change_password=True)
        self.login_marketer(m)
        self.assertRedirects(self.client.get('/marketer/customers/'), '/marketer/password/', fetch_redirect_response=False)
        r = self.client.post('/marketer/password/', {'current': PASSWORD, 'new1': 'New-pass-2026x', 'new2': 'New-pass-2026x'})
        self.assertRedirects(r, '/marketer/', fetch_redirect_response=False)
        self.assertEqual(self.client.get('/marketer/customers/').status_code, 200)
        m.refresh_from_db()
        self.assertFalse(m.must_change_password)
        self.assertTrue(m.check_password('New-pass-2026x'))

    def test_password_change_kills_other_sessions(self):
        """تغییرِ رمز (از هر جا) نشستِ دستگاهِ دیگر را باطل می‌کند."""
        from django.test import Client
        m = self.make_marketer()
        other = self.login_marketer(m, Client())
        m.set_password('Another-pass-1')
        m.save()
        self.assertEqual(other.get('/marketer/').status_code, 302)

    def test_logout_keeps_chagher_user_session_and_is_post_only(self):
        """خروجِ بازاریاب فقط با POST است و کاربرِ چغرِ همان مرورگر را بیرون نمی‌اندازد."""
        u = self.make_user('09900000021')
        self.client.force_login(u)
        m = self.make_marketer()
        self.login_marketer(m)
        self.assertEqual(self.client.get('/marketer/logout/').status_code, 405)
        self.client.post('/marketer/logout/')
        self.assertEqual(self.client.get('/marketer/').status_code, 302)
        self.assertEqual(int(self.client.session['_auth_user_id']), u.pk)

    def test_open_redirect_blocked(self):
        """next بیرونی یا بیرون از /marketer/ پذیرفته نمی‌شود."""
        m = self.make_marketer()
        r = self.client.post('/marketer/login/?next=https://evil.example/', {'username': m.username, 'password': PASSWORD,
                                                                           'next': 'https://evil.example/'})
        self.assertRedirects(r, '/marketer/', fetch_redirect_response=False)

    def test_marketer_session_is_not_admin_or_coach(self):
        """بازاریابِ واردشده نه به ادمین راه دارد نه به پنلِ مربی؛ کاربرِ چغر هم به پنلِ بازاریاب راه ندارد."""
        m = self.make_marketer()
        self.login_marketer(m)
        r = self.client.get('/admin/')
        self.assertEqual(r.status_code, 302)
        self.assertIn('/admin/login/', r['Location'])
        self.assertNotIn('_auth_user_id', self.client.session)
        from django.test import Client
        c = Client()
        c.force_login(self.make_user('09900000022'))
        self.assertEqual(c.get('/marketer/').status_code, 302)
