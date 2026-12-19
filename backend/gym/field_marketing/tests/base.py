"""ابزارِ مشترکِ آزمون‌های بازاریابانِ میدانی: ساختِ بازاریاب/کاربر/خرید با دادهٔ ساختگی (شماره‌های 0990…، هیچ دادهٔ واقعی) و ورودِ بازاریاب در کلاینت."""
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase

from field_marketing.models import FieldMarketer

PASSWORD = 'Test-pass-2026'


class FMTestCase(TestCase):
    """پایهٔ آزمون‌ها: کش پاک (قفلِ ورود و sweep)، و سازنده‌های کمکی."""

    def setUp(self):
        """کشِ پیش‌فرض را خالی می‌کند تا شمارندهٔ ورود و قفلِ sweep از آزمونِ قبلی نماند."""
        cache.clear()

    @staticmethod
    def make_marketer(username='fm_test_a', **kw):
        """بازاریابِ آزمونی با رمزِ PASSWORD (پیش‌فرض: بی‌اجبارِ تغییرِ رمز، ۱۰٪ کمیسیون، ۵۰٬۰۰۰ تومان دستمزد)."""
        data = dict(full_name='بازاریاب آزمون %s' % username, username=username, must_change_password=False,
                    commission_percent=Decimal('10'), customer_fee=50000)
        data.update(kw)
        m = FieldMarketer(**data)
        m.set_password(PASSWORD)
        m.save()
        return m

    @staticmethod
    def make_user(phone='09900000001', **kw):
        """کاربرِ آزمونیِ چغر (شمارهٔ ساختگی)."""
        return get_user_model().objects.create_user(phone_number=phone, password='User-pass-2026', **kw)

    @staticmethod
    def make_purchase(user, amount=1000000, status='paid'):
        """خریدِ توکنِ آزمونی با مبلغِ نهاییِ amount (تومان)."""
        from app.models import TokenPurchase
        return TokenPurchase.objects.create(user=user, token_amount=100, original_price=amount, final_price=amount, status=status)

    def login_marketer(self, m, client=None):
        """ورودِ بازاریاب از راهِ فرمِ واقعیِ /marketer/login/ (نشستِ جدا)."""
        c = client or self.client
        r = c.post('/marketer/login/', {'username': m.username, 'password': PASSWORD})
        self.assertEqual(r.status_code, 302, getattr(r, 'content', b'')[:300])
        return c
