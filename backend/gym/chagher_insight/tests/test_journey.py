"""آزمونِ مسیرِ کاملِ یک مشتری از لینکِ کمپین تا خرید، با فلاشرِ واقعی: بازدیدکننده، نشست، کمپین، رویدادها، قیف، اتریبیوشن، امتیازِ سرنخ و تحلیل."""
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.utils import timezone

from app.models import CardPaymentAccount, ExerciseLibrary, PlatformSettings, TokenPackage, TokenPurchase
from app.sms_hook import issue_registration_code
from app.views_extended import _complete_purchase

from .base import CHROME_UA, InsightCase


class CustomerJourneyTests(InsightCase):
    """مشتریِ اینستاگرام: QR/لینک ← سایت ← ثبت‌نام ← ساختِ برنامه ← دیدنِ بسته‌ها ← سفارش ← پرداخت."""

    def setUp(self):
        """تنظیمِ اولیه، بستهٔ توکن و حرکتِ کتابخانه برای برنامهٔ دستی."""
        super().setUp()
        call_command('chagher_insight_setup', '--examples', stdout=StringIO())
        PlatformSettings.objects.all().delete()
        PlatformSettings.objects.create(manual_program_free_quota=2, manual_program_token_cost=10, manual_trial_days=10, ai_free_programs=0)
        ExerciseLibrary.objects.create(external_id='9001', name='Barbell Bench Press', name_fa='پرس سینه با هالتر', is_active=True)
        from app.exercise_match import reset_cache
        reset_cache()
        self.package = TokenPackage.objects.create(name='پایه', token_amount=50, price_per_50_tokens=Decimal('100000'))
        CardPaymentAccount.objects.create(title='کارت', card_number='6037991122334455', card_holder='الف', bank_name='ملی', is_active=True)
        self.client.defaults['HTTP_USER_AGENT'] = CHROME_UA

    def test_full_journey(self):
        """از کلیکِ لینکِ کمپین تا خرید؛ همه‌چیز در دیتابیس و گزارش‌ها دیده می‌شود و به همان کمپین نسبت داده می‌شود."""
        from nm_insight.analysis import attribution, funnels
        from nm_insight.analysis.run import run_all
        from nm_insight.models import CampaignLink, Event, Funnel, Session, Visitor

        # ۱) لینک/QR کمپین و صفحهٔ اول (مرورگر؛ کوکی‌ها در همین کلاینت می‌مانند)
        r = self.client.get('/go/camp-qr/?via=qr', HTTP_ACCEPT='text/html')      # مرورگر: Accept شاملِ text/html است
        self.assertEqual(r.status_code, 302)
        self.client.get(r['Location'], HTTP_ACCEPT='text/html')

        # ۲) ثبت‌نام و ورود با API (همان مرورگر/کوکی)
        phone = '09123334444'
        reg = self.client.post('/api/auth/register/', {'phone_number': phone, 'password': 'StrongPass123',
                                                       'password_confirm': 'StrongPass123',
                                                       'verification_code': issue_registration_code(phone), 'gym_name': 'باشگاه نمونه'})
        self.assertEqual(reg.status_code, 201, reg.data)
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + reg.data['token'])
        user_id = reg.data['user']['id']

        # ۳) ساختِ برنامه، دیدنِ بسته‌ها، ثبتِ سفارش
        from app.models import CustomUser
        CustomUser.objects.filter(pk=user_id).update(token_balance=100)
        prog = self.client.post('/api/programs/manual/', {'name': 'رضا', 'days': [{'title': 'سینه', 'exercises': [
            {'exercise_id': '9001', 'sets': 4, 'reps': 10, 'rest': 90}]}]}, format='json')
        self.assertEqual(prog.status_code, 201, prog.data)
        self.assertEqual(self.client.get('/api/token-packages/').status_code, 200)
        order = self.client.post('/api/purchase-token/', {'token_amount': 100, 'package_id': self.package.id, 'payment_method': 'card'})
        self.assertEqual(order.status_code, 201)

        # ۴) فلاشر (زمان می‌گذرد)، سپس پرداخت از راهِ مسیرِ واقعیِ تأیید
        first = self.flush()
        self.assertGreater(first['events'], 5)
        purchase = TokenPurchase.objects.get(pk=order.data['purchase_id'])
        with self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(_complete_purchase(purchase, ref_id='ADMIN-1'))
        self.flush()

        # ۵) یک بازدیدکنندهٔ واحد، وصل به کاربر، با کمپینِ QR
        v = Visitor.objects.get()
        self.assertEqual(v.user_id, user_id)
        self.assertFalse(v.is_bot)
        link = CampaignLink.objects.get(slug='camp-qr')
        self.assertTrue(Session.objects.filter(visitor=v, campaign=link).exists())
        types = list(Event.objects.filter(visitor=v).order_by('ts', 'id').values_list('type', flat=True))
        for needed in ('link_click', 'pageview', 'signup', 'add_to_cart', 'purchase', 'custom', 'api_call'):
            self.assertIn(needed, types)
        purchase_ev = Event.objects.get(visitor=v, type='purchase')
        self.assertEqual(float(purchase_ev.value), 200000.0)
        self.assertEqual(purchase_ev.user_id, user_id)

        # ۶) قیف‌ها
        now = timezone.now()
        start, end = now - timedelta(hours=1), now + timedelta(hours=1)
        rows = {f.name: funnels.run_funnel(f, start, end) for f in Funnel.objects.all()}
        cycle = rows[[n for n in rows if n.startswith('چرخهٔ مشتری')][0]]
        self.assertEqual([r['count'] for r in cycle], [1, 1, 1])
        shop = rows[[n for n in rows if n.startswith('فروشِ توکن')][0]]
        self.assertEqual([r['count'] for r in shop], [1, 1, 1])
        web = rows[[n for n in rows if n.startswith('سایتِ وب')][0]]
        self.assertEqual([r['count'] for r in web], [1, 1, 1, 1])

        # ۷) اتریبیوشن: خرید به کمپینِ QR می‌رسد
        res = attribution.attribute(attribution.load_purchases(start, end, 'campaign'), 'last')
        self.assertEqual(list(res), [link.name])
        self.assertEqual(res[link.name]['revenue'], 200000.0)
        by_channel = attribution.attribute(attribution.load_purchases(start, end, 'channel'), 'first')
        self.assertEqual(sum(x['conversions'] for x in by_channel.values()), 1.0)

        # ۸) تحلیلِ شبانه (ربات‌ها، امتیازِ سرنخ) با numpy روی دیتابیسِ چغر خطا نمی‌دهد و کاربر امتیاز می‌گیرد
        run_all(only=['bots', 'leads'])
        v.refresh_from_db()
        self.assertGreater(v.lead_score, 20)

    def test_app_only_user_without_cookies(self):
        """کاربرِ اپ (بدونِ کوکی و X-Device-Id): از ثبت‌نام تا خرید یک بازدیدکننده است و خرید به همان وصل می‌شود."""
        from nm_insight.models import Event, Visitor
        self.client.defaults['HTTP_USER_AGENT'] = 'Dart/3.4 (dart:io)'
        phone = '09125556666'
        reg = self.client.post('/api/auth/register/', {'phone_number': phone, 'password': 'StrongPass123', 'password_confirm': 'StrongPass123',
                                                       'verification_code': issue_registration_code(phone)})
        self.assertEqual(reg.status_code, 201)
        self.client.credentials(HTTP_AUTHORIZATION='Token ' + reg.data['token'])
        order = self.client.post('/api/purchase-token/', {'token_amount': 50, 'package_id': self.package.id, 'payment_method': 'card'})
        self.assertEqual(order.status_code, 201)
        self.client.get('/api/token-packages/')
        self.flush()
        purchase = TokenPurchase.objects.get(pk=order.data['purchase_id'])
        with self.captureOnCommitCallbacks(execute=True):
            _complete_purchase(purchase, ref_id='X')
        self.flush()
        visitors = Visitor.objects.all()
        self.assertEqual(visitors.count(), 1)
        v = visitors.get()
        self.assertEqual(v.user_id, reg.data['user']['id'])
        self.assertEqual(v.platform, 'app')
        self.assertEqual(Event.objects.filter(visitor=v, type='purchase').count(), 1)
        self.assertEqual(Event.objects.filter(visitor=v, type='signup').count(), 1)
