"""آزمونِ حسابِ درآمد: دستمزدِ جذب (ثبت‌نام/اولین پرداخت)، کمیسیونِ هر پرداخت، «کمیسیون از»، سقف‌های ماهانه، محدودیتِ ماه، تکرارناپذیری، باطل‌شدن، تأیید و ثبتِ پرداخت."""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from field_marketing import attribution, earnings
from field_marketing.models import EarningEntry, FieldCustomer

from .base import FMTestCase


class EarningsTests(FMTestCase):
    """دفترِ درآمد."""

    def _signed(self, m, phone):
        """کاربرِ تازه از لینکِ بازاریاب ⇒ (پرونده، کاربر)."""
        u = self.make_user(phone)
        row, _ = attribution.claim(m, phone, user=u, source='link', created_by='system', new_signup=True)
        return row, u

    def test_fee_on_signup_and_commission_math(self):
        """دستمزدِ جذب با ثبت‌نام؛ کمیسیون = ۱۲٫۵٪ × ۱٬۲۳۴٬۵۶۷ گردِ تومان؛ مشتری «خرید کرد» می‌شود."""
        m = self.make_marketer(commission_percent=Decimal('12.5'), customer_fee=70000)
        row, u = self._signed(m, '09900000301')
        self.assertEqual(EarningEntry.objects.get(customer=row, kind='fee').amount, 70000)
        p = self.make_purchase(u, 1234567)
        with self.captureOnCommitCallbacks(execute=True):
            p.status = 'paid'
            p.save(update_fields=['status', 'updated_at'])
        e = EarningEntry.objects.get(purchase=p)
        self.assertEqual((e.kind, e.base_amount, e.amount, e.rate), ('commission', 1234567, 154321, Decimal('12.50')))
        row.refresh_from_db()
        self.assertEqual(row.status, 'paying')

    def test_commission_is_idempotent_and_backfill_safe(self):
        """دوباره‌اجرا (سیگنال + backfill) کمیسیونِ تکراری نمی‌سازد."""
        m = self.make_marketer()
        row, u = self._signed(m, '09900000302')
        p = self.make_purchase(u, 500000)
        earnings.record_commission(p)
        earnings.record_commission(p)
        earnings.backfill_all()
        self.assertEqual(EarningEntry.objects.filter(purchase=p).count(), 1)
        self.assertEqual(EarningEntry.objects.filter(customer=row, kind='fee').count(), 1)

    def test_no_commission_before_commission_from_or_after_months(self):
        """پرداختِ پیش از «کمیسیون از» و بعد از N ماه کمیسیون ندارد."""
        m = self.make_marketer(commission_months=1)
        row, u = self._signed(m, '09900000303')
        row.commission_from = timezone.now()
        row.save()
        p = self.make_purchase(u, 100000)
        self.assertIsNone(earnings.record_commission(p, when=row.commission_from - timedelta(days=1)))
        self.assertIsNone(earnings.record_commission(p, when=row.commission_from + timedelta(days=40)))
        self.assertIsNotNone(earnings.record_commission(p, when=row.commission_from + timedelta(days=5)))

    def test_fee_on_first_payment(self):
        """دستمزدِ «با اولین پرداخت»: با ثبت‌نام نه، با اولین خریدِ پرداخت‌شده بله (یک بار)."""
        m = self.make_marketer(fee_trigger='first_payment')
        row, u = self._signed(m, '09900000304')
        self.assertFalse(EarningEntry.objects.filter(customer=row, kind='fee').exists())
        earnings.record_commission(self.make_purchase(u, 200000))
        earnings.record_commission(self.make_purchase(u, 300000))
        self.assertEqual(EarningEntry.objects.filter(customer=row, kind='fee').count(), 1)
        self.assertEqual(EarningEntry.objects.filter(customer=row, kind='commission').count(), 2)

    def test_monthly_caps(self):
        """سقفِ تعدادِ دستمزد ⇒ ردیفِ صفر با توضیح؛ سقفِ کمیسیون ⇒ مبلغِ کم‌شده."""
        m = self.make_marketer(monthly_fee_cap=1, monthly_commission_cap=15000, commission_percent=Decimal('10'))
        r1, u1 = self._signed(m, '09900000305')
        r2, u2 = self._signed(m, '09900000306')
        f2 = EarningEntry.objects.get(customer=r2, kind='fee')
        self.assertEqual(f2.amount, 0)
        self.assertIn('سقف', f2.note)
        e1 = earnings.record_commission(self.make_purchase(u1, 100000))
        e2 = earnings.record_commission(self.make_purchase(u1, 100000))
        self.assertEqual((e1.amount, e2.amount), (10000, 5000))
        self.assertIn('سقف', e2.note)

    def test_unpaid_purchase_voids_commission_and_inactive_marketer_earns_nothing(self):
        """خریدی که از «پرداخت‌شده» بیرون برود ⇒ کمیسیونِ پرداخت‌نشده باطل؛ بازاریابِ غیرفعال درآمدِ تازه ندارد."""
        m = self.make_marketer()
        row, u = self._signed(m, '09900000307')
        p = self.make_purchase(u, 100000)
        earnings.record_commission(p)
        p.status = 'rejected'
        p.save()
        earnings.on_purchase_saved(p.pk)
        self.assertEqual(EarningEntry.objects.get(purchase=p).status, 'void')
        m.is_active = False
        m.save()
        self.assertIsNone(earnings.record_commission(self.make_purchase(u, 100000)))

    def test_approve_pay_and_totals(self):
        """تأیید ⇒ «تأییدشده»؛ ثبتِ پرداخت ⇒ یک Payout با جمعِ دقیق و ردیف‌های «پرداخت‌شده»؛ ردیفِ در انتظار پرداخت نمی‌شود."""
        m = self.make_marketer()
        row, u = self._signed(m, '09900000308')
        earnings.record_commission(self.make_purchase(u, 200000))
        qs = EarningEntry.objects.filter(marketer=m)
        self.assertEqual(earnings.make_payouts(qs, 'مالک'), [])
        self.assertEqual(earnings.approve(qs, 'مالک'), 2)
        payouts = earnings.make_payouts(EarningEntry.objects.filter(marketer=m), 'مالک', method='کارت', reference='123')
        self.assertEqual(len(payouts), 1)
        self.assertEqual(payouts[0].amount, 50000 + 20000)
        t = earnings.totals(EarningEntry.objects.filter(marketer=m))
        self.assertEqual((t['paid'], t['unpaid'], t['earned']), (70000, 0, 70000))

    def test_pending_claim_earns_nothing(self):
        """پروندهٔ «در انتظار» (تعارض) درآمد نمی‌سازد."""
        a, b = self.make_marketer('fm_a'), self.make_marketer('fm_b')
        attribution.claim(a, '09900000309')
        u = self.make_user('09900000309')
        rb, res = attribution.claim(b, '09900000309', user=u, source='link', new_signup=True)
        self.assertEqual(res, 'conflict')
        earnings.record_commission(self.make_purchase(u, 100000))
        self.assertFalse(EarningEntry.objects.filter(marketer=b).exists())
        self.assertFalse(FieldCustomer.objects.filter(marketer=b, claim_state='accepted').exists())
