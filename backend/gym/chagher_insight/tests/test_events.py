"""آزمونِ events.py با ویوهای واقعیِ چغر: ثبت‌نام، ورود، دیدنِ بسته‌ها، سفارش، رسید، ساختِ برنامه، پیام تماس، ورودِ مشتریِ باشگاه."""
import io
from decimal import Decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import get_resolver

from app.models import (CardPaymentAccount, ClientProgram, CustomUser, ExerciseLibrary, GymClient, PlatformSettings,
                        TokenPackage, TokenPurchase)
from app.sms_hook import issue_registration_code
from app.tests.utils import create_user
from chagher_insight import events, identity

from .base import InsightCase


def _png():
    """کوچک‌ترین PNGِ معتبر (برای رسیدِ کارت‌به‌کارت)."""
    from PIL import Image
    buf = io.BytesIO()
    Image.new('RGB', (4, 4), (219, 230, 255)).save(buf, format='PNG')
    return SimpleUploadedFile('r.png', buf.getvalue(), content_type='image/png')


class RouteTableTests(InsightCase):
    """جدولِ ROUTES با نقشهٔ واقعیِ آدرس‌ها هم‌خوان است (اگر کسی نامِ مسیری را عوض کند این آزمون می‌افتد)."""

    def test_every_route_name_exists(self):
        """هر url_name ِ جدول در URLconf ِ پروژه وجود دارد."""
        names = {k for k in get_resolver().reverse_dict.keys() if isinstance(k, str)}
        missing = [n for n in events.ROUTES if n not in names]
        self.assertEqual(missing, [])


class AuthEventTests(InsightCase):
    """ثبت‌نام و ورود."""

    def register(self, phone='09121110001', url='/api/auth/register/', **extra):
        """ثبت‌نامِ واقعی با کدِ پیامکی؛ پاسخ را برمی‌گرداند."""
        code = issue_registration_code(phone)
        data = {'phone_number': phone, 'password': 'StrongPass123', 'password_confirm': 'StrongPass123',
                'verification_code': code}
        data.update(extra)
        return self.client.post(url, data)

    def test_register_queues_signup_with_user_and_derived_visitor(self):
        """ثبت‌نامِ مربی: رویدادِ signup با شناسهٔ کاربر؛ بازدیدکننده همان است که تماس‌های بعدیِ همین توکن می‌گیرند."""
        r = self.register(gym_name='باشگاه تست')
        self.assertEqual(r.status_code, 201)
        evs = {e['t']: e for e in self.queued()}
        self.assertIn('signup', evs)
        signup = evs['signup']
        user = CustomUser.objects.get(phone_number='09121110001')
        self.assertEqual(signup['uid'], user.pk)
        self.assertEqual(signup['props']['account_type'], 'coach')
        self.assertEqual(signup['vid'], identity.device_id_for_token(r.data['token']))
        # تماسِ بعدیِ همین کاربر با توکن = همان بازدیدکننده
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + r.data['token'])
        self.client.get('/api/user/profile/')
        self.assertEqual(self.queued()[0]['vid'], signup['vid'])

    def test_personal_register_is_a_signup(self):
        """ثبت‌نامِ کاربرِ شخصی (B2C) هم signup است، با نوعِ حسابِ personal."""
        r = self.register(phone='09121110002', url='/api/auth/register-personal/')
        self.assertEqual(r.status_code, 201)
        signup = [e for e in self.queued() if e['t'] == 'signup'][0]
        self.assertEqual(signup['props']['account_type'], 'personal')

    def test_failed_register_is_not_a_signup(self):
        """ثبت‌نامِ ناموفق (کدِ غلط) رویدادِ signup نمی‌سازد."""
        r = self.client.post('/api/auth/register/', {'phone_number': '09121110003', 'password': 'StrongPass123',
                                                      'password_confirm': 'StrongPass123', 'verification_code': '0000'})
        self.assertEqual(r.status_code, 400)
        self.assertEqual([e for e in self.queued() if e['t'] == 'signup'], [])

    def test_login_queues_login_event(self):
        """ورود با رمز: رویدادِ login با شناسهٔ کاربر."""
        user = create_user(phone='09121110004', password='StrongPass123')
        r = self.client.post('/api/auth/login/', {'phone_number': '09121110004', 'password': 'StrongPass123'})
        self.assertEqual(r.status_code, 200)
        login = [e for e in self.queued() if e['t'] == 'login'][0]
        self.assertEqual(login['uid'], user.pk)
        self.assertEqual(login['vid'], identity.device_id_for_token(r.data['token']))

    def test_failed_login_is_not_a_login(self):
        """ورودِ ناموفق رویدادِ login نمی‌سازد."""
        create_user(phone='09121110004', password='StrongPass123')
        r = self.client.post('/api/auth/login/', {'phone_number': '09121110004', 'password': 'wrong-pass-1'})
        self.assertEqual(r.status_code, 400)
        self.assertEqual([e for e in self.queued() if e['t'] == 'login'], [])

    def test_gym_client_access_code_first_time_is_signup_then_login(self):
        """مشتریِ باشگاه: اولین فعال‌سازیِ کد = ثبت‌نام، ورودِ دوباره = login."""
        coach = create_user(phone='09121110005')
        gc = GymClient.objects.create(gym_owner=coach)
        self.client.post('/api/client-access/', {'access_code': gc.access_code})
        first = [e for e in self.queued() if e['t'] in ('signup', 'login')]
        self.assertEqual([e['t'] for e in first], ['signup'])
        self.assertEqual(first[0]['props']['via'], 'access_code')
        self.client.post('/api/client-access/', {'access_code': gc.access_code})
        again = [e for e in self.queued() if e['t'] in ('signup', 'login')]
        self.assertEqual([e['t'] for e in again], ['login'])


class ShopEventTests(InsightCase):
    """مسیرِ فروش: بسته‌ها ← سفارش ← رسید."""

    def setUp(self):
        """مربی، بستهٔ توکن و کارتِ فعالِ کارت‌به‌کارت."""
        super().setUp()
        PlatformSettings.objects.all().delete()
        PlatformSettings.objects.create(ai_free_programs=0)
        self.user = create_user(phone='09121110010')
        self.package = TokenPackage.objects.create(name='پایه', token_amount=50, price_per_50_tokens=Decimal('100000'))
        CardPaymentAccount.objects.create(title='کارت', card_number='6037991122334455', card_holder='الف', bank_name='ملی', is_active=True)
        self.auth(self.user)

    def named(self, name):
        """رویدادهای سفارشیِ صف‌شده با نامِ name."""
        return [e for e in self.queued() if e['t'] == 'custom' and e.get('n') == name]

    def test_viewing_token_packages_is_a_product_view(self):
        """دیدنِ فهرستِ بسته‌ها = رویدادِ «مشاهدهٔ بسته‌های توکن»."""
        r = self.client.get('/api/token-packages/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(self.named(events.EV_PACKAGES)), 1)

    def test_order_is_add_to_cart_with_value_and_props(self):
        """ثبتِ سفارش (پرداخت‌نشده) = add_to_cart؛ ارزش = مبلغِ نهایی و جزئیاتِ سفارش در props."""
        r = self.client.post('/api/purchase-token/', {'token_amount': 100, 'package_id': self.package.id, 'payment_method': 'card'})
        self.assertEqual(r.status_code, 201)
        cart = [e for e in self.queued() if e['t'] == 'add_to_cart']
        self.assertEqual(len(cart), 1)
        self.assertEqual(cart[0]['val'], 200000.0)
        self.assertEqual(cart[0]['props']['purchase_id'], r.data['purchase_id'])
        self.assertEqual(cart[0]['props']['method'], 'card')
        self.assertEqual(cart[0]['uid'], self.user.pk)

    def test_rejected_order_is_not_a_cart(self):
        """سفارشِ ردشده (۴۰۰) add_to_cart نمی‌سازد."""
        r = self.client.post('/api/purchase-token/', {'token_amount': 7})
        self.assertEqual(r.status_code, 400)
        self.assertEqual([e for e in self.queued() if e['t'] == 'add_to_cart'], [])

    def test_receipt_upload_is_checkout(self):
        """فرستادنِ رسیدِ کارت‌به‌کارت = checkout (سبد دیگر «رهاشده» نیست)."""
        o = self.client.post('/api/purchase-token/', {'token_amount': 50, 'package_id': self.package.id, 'payment_method': 'card'})
        self.queued()
        r = self.client.post('/api/purchase-token/%s/receipt/' % o.data['purchase_id'],
                             {'receipt_image': _png(), 'receipt_reference': '123456'}, format='multipart')
        self.assertEqual(r.status_code, 200, r.data)
        checkout = [e for e in self.queued() if e['t'] == 'checkout']
        self.assertEqual(len(checkout), 1)
        self.assertEqual(checkout[0]['props']['purchase_id'], o.data['purchase_id'])

    def test_contact_message_is_a_lead_event(self):
        """«تماس با ما» = رویدادِ «ارسال پیام تماس» (حتی برای کاربرِ ناشناس)."""
        self.unauth()
        r = self.client.post('/api/contact/', {'name': 'علی', 'email': 'a@b.ir', 'subject': 'سلام', 'message': 'پیام آزمایشی'})
        self.assertEqual(r.status_code, 201, r.data)
        self.assertEqual(len(self.named(events.EV_CONTACT)), 1)


class ProgramEventTests(InsightCase):
    """ساختِ برنامه."""

    def test_manual_program_is_program_created(self):
        """ساختِ برنامهٔ دستی (بدونِ هوش مصنوعی) = «ساخت برنامه» با source=manual."""
        coach = create_user(phone='09121110020')
        coach.token_balance = 100
        coach.save(update_fields=['token_balance'])
        PlatformSettings.objects.all().delete()
        PlatformSettings.objects.create(manual_program_free_quota=2, manual_program_token_cost=10, manual_trial_days=10, ai_free_programs=5)
        ExerciseLibrary.objects.create(external_id='9001', name='Barbell Bench Press', name_fa='پرس سینه با هالتر', is_active=True)
        from app.exercise_match import reset_cache
        reset_cache()
        self.auth(coach)
        r = self.client.post('/api/programs/manual/', {
            'name': 'رضا احمدی',
            'days': [{'title': 'سینه', 'exercises': [{'exercise_id': '9001', 'sets': 4, 'reps': 10, 'rest': 90}]}],
        }, format='json')
        self.assertEqual(r.status_code, 201, r.data)
        evs = [e for e in self.queued() if e['t'] == 'custom' and e.get('n') == events.EV_PROGRAM]
        self.assertEqual(len(evs), 1)
        self.assertEqual(evs[0]['props']['source'], 'manual')
        self.assertEqual(ClientProgram.objects.count(), 1)


class EmitUnitTests(InsightCase):
    """منطقِ emit روی درخواست‌های ساختگی."""

    def fake(self, url_name, method='POST', status=200, data=None, kwargs=None):
        """(درخواست، پاسخ) ساختگی با url_name ِ داده‌شده."""
        from types import SimpleNamespace
        from django.test import RequestFactory
        from rest_framework.response import Response
        req = RequestFactory().generic(method, '/api/x/', HTTP_X_REAL_IP='203.0.113.7', HTTP_USER_AGENT='Dart/3.4')
        req.resolver_match = SimpleNamespace(url_name=url_name, kwargs=kwargs or {})
        return req, Response(data or {}, status=status)

    def test_unknown_route_or_wrong_method_or_status_emits_nothing(self):
        """مسیرِ ناشناس، روشِ اشتباه یا پاسخِ خطا رویداد نمی‌سازد."""
        for args in (('nope',), ('contact', 'GET', 201), ('contact', 'POST', 400), ('login', 'POST', 500)):
            req, resp = self.fake(*args)
            self.assertFalse(events.emit(req, resp), args)
        self.assertEqual(self.queued(kind=None), [])

    def test_generic_custom_routes(self):
        """مسیرهای ساده (PDF، اسکن، فرم‌چک، درخواستِ توکن، دریافت با کد) رویدادِ سفارشیِ درست می‌سازند."""
        cases = [('generate-pdf', 'GET', 200, events.EV_PDF), ('program-pdf-workout', 'GET', 200, events.EV_PDF),
                 ('program-pdf-meal', 'GET', 200, events.EV_PDF), ('equipment-scan-start', 'POST', 201, events.EV_SCAN),
                 ('form-check-start', 'POST', 200, events.EV_FORMCHECK), ('token-request-list', 'POST', 201, events.EV_TOKEN_REQUEST),
                 ('program-redeem-code', 'POST', 200, events.EV_REDEEM), ('generate-program', 'POST', 201, events.EV_PROGRAM)]
        for name, method, status, ev in cases:
            req, resp = self.fake(name, method, status)
            self.assertTrue(events.emit(req, resp), name)
            rec = self.queued()[0]
            self.assertEqual((rec['t'], rec['n']), ('custom', ev), name)

    def test_switch_off(self):
        """با BUSINESS_EVENTS=False هیچ رویدادی ثبت نمی‌شود."""
        from django.test import override_settings
        with override_settings(CHAGHER_INSIGHT={'BUSINESS_EVENTS': False}):
            req, resp = self.fake('contact', 'POST', 201)
            self.assertFalse(events.emit(req, resp))

    def test_panel_signup_only_for_fresh_logged_in_user(self):
        """ثبت‌نامِ پنلِ وب: فقط وقتی ۳۰۲ است و کاربرِ همین‌الان ساخته و وارد شده؛ مرحله‌های میانیِ فرم یا کاربرِ قدیمی نه."""
        from datetime import timedelta
        from django.contrib.auth.models import AnonymousUser
        from django.utils import timezone
        user = create_user(phone='09121110030')
        req, resp = self.fake('panel-signup', 'POST', 302)
        req.user = AnonymousUser()
        self.assertFalse(events.emit(req, resp))
        req.user = user
        self.assertTrue(events.emit(req, resp))
        self.assertEqual(self.queued()[0]['t'], 'signup')
        user.date_joined = timezone.now() - timedelta(days=2)
        self.assertFalse(events.emit(req, resp))
