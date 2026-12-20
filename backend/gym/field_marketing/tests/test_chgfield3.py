"""آزمون‌های chgfield3: قیمتِ توکن، شارژِ حساب با تأییدِ مالک، کدهای تخفیفِ خودِ بازاریاب، سقف‌ها، ایزوله‌سازی، دفترِ تغییرات و ادمین.

شارژ از مسیرِ خریدِ معمولیِ چغر می‌گذرد؛ کدها ساخت/ویرایش/حذف (یا غیرفعال‌سازی) دارند؛ رکوردِ بازاریابِ دیگر ۴۰۴ می‌دهد.
همهٔ داده‌ها ساختگی‌اند (شماره‌های 0990…)؛ هیچ پیامکی فرستاده نمی‌شود."""
import io
import zipfile
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError

from field_marketing import codes, wallet
from field_marketing.models import FieldChangeLog, FieldCustomer, MarketerDiscountCode, MarketerTopUp

from .base import FMTestCase


class _Base(FMTestCase):
    """تعرفهٔ فعالِ آزمونی (۵۰ توکن = ۵۰۰٬۰۰۰ تومان)، دو بازاریاب با حسابِ چغرِ وصل‌شده."""

    def setUp(self):
        """تعرفه، تنظیمات و دو بازاریابِ آزمونی."""
        super().setUp()
        from app.models import PlatformSettings, TokenPackage
        st = PlatformSettings.get_solo()
        st.ai_tokens_both, st.ai_tokens_workout = 50, 25
        st.save()
        TokenPackage.objects.all().delete()          # تعرفه‌های احتمالیِ مهاجرت‌ها کنار؛ فقط تعرفهٔ آزمون
        TokenPackage.objects.create(name='تعرفهٔ آزمون', token_amount=50, price_per_50_tokens=Decimal('500000'), is_active=True)
        self.u1 = self.make_user('09900003001')
        self.u2 = self.make_user('09900003002')
        self.m1 = self.make_marketer('fm3_a', phone='09900003001', chagher_user=self.u1)
        self.m2 = self.make_marketer('fm3_b', phone='09900003002', chagher_user=self.u2)

    def balance(self, u):
        """موجودیِ تازهٔ توکنِ کاربر."""
        u.refresh_from_db()
        return u.get_effective_token_balance()


class PriceSheetTests(_Base):
    """قیمتِ توکن از تعرفه و تنظیماتِ زندهٔ مالک (نه عددِ ثابت)."""

    def test_sheet_reads_live_rates(self):
        """هر توکن ۱۰٬۰۰۰ تومان؛ برنامهٔ کامل ۵۰ توکن = ۵۰۰٬۰۰۰ تومان؛ تغییرِ تعرفه بی‌درنگ دیده می‌شود."""
        s = wallet.price_sheet()
        self.assertEqual(int(s['per_token']), 10000)
        self.assertEqual(s['per_50'], 500000)
        both = next(c for c in s['costs'] if c['label'].startswith('برنامهٔ کامل'))
        self.assertEqual((both['tokens'], both['toman']), (50, 500000))
        from app.models import TokenPackage
        TokenPackage.objects.update(price_per_50_tokens=Decimal('600000'))
        self.assertEqual(wallet.price_sheet()['per_50'], 600000)

    def test_no_package_means_no_price_and_no_request(self):
        """بی‌تعرفهٔ فعال: قیمتی ساخته نمی‌شود و درخواستِ شارژ بسته است."""
        from app.models import TokenPackage
        TokenPackage.objects.update(is_active=False)
        self.assertIsNone(wallet.price_sheet()['per_token'])
        self.assertIn('تعرفه', wallet.blocker(self.m1))

    def test_wallet_page_shows_prices_in_persian(self):
        """صفحهٔ «توکن و شارژ» با رقمِ فارسی، منوی تازه و پیش‌نمایشِ مبلغ."""
        c = self.login_marketer(self.m1)
        r = c.get('/marketer/wallet/?tokens=۱۰۰')
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, '۵۰۰٬۰۰۰')
        self.assertContains(r, '۱٬۰۰۰٬۰۰۰')                 # پیش‌نمایشِ ۱۰۰ توکن
        self.assertContains(r, 'کدهای تخفیف')
        self.assertContains(r, 'dir="rtl"')


class TopUpFlowTests(_Base):
    """درخواست ⇒ تأییدِ مالک ⇒ شارژ از مسیرِ خریدِ چغر؛ رد؛ لغو؛ ایزوله‌سازی."""

    def test_request_does_not_credit_until_approved(self):
        """درخواست (با رقمِ فارسی) فقط منتظر می‌ماند؛ تأیید ⇒ خریدِ کارت‌به‌کارتِ پرداخت‌شده، توکن، دفتر حساب و دفترِ تغییرات."""
        from app.models import LedgerEntry, TokenPurchase
        c = self.login_marketer(self.m1)
        r = c.post('/marketer/wallet/', {'token_amount': '۱۰۰', 'paid_reference': 'REF-123', 'note': 'برای دمو'})
        self.assertEqual(r.status_code, 302)
        t = MarketerTopUp.objects.get(marketer=self.m1)
        self.assertEqual((t.status, t.token_amount, t.amount), ('pending', 100, 1000000))
        self.assertEqual(self.balance(self.u1), 0)
        self.assertFalse(TokenPurchase.objects.filter(user=self.u1).exists())
        self.assertTrue(FieldChangeLog.objects.filter(marketer=self.m1, object_type='topup', action='request').exists())

        wallet.approve(t, by_label='مالکِ آزمون', note='واریز دیده شد')
        t.refresh_from_db()
        self.assertEqual(t.status, 'approved')
        self.assertEqual(self.balance(self.u1), 100)
        p = t.purchase
        self.assertEqual((p.status, p.payment_method, int(p.final_price), p.user_id), ('paid', 'card', 1000000, self.u1.pk))
        refs = set(LedgerEntry.objects.filter(reference='purchase#%d' % p.pk).values_list('entry_type', flat=True))
        self.assertEqual(refs, {'purchase', 'token_grant'})
        log = FieldChangeLog.objects.filter(marketer=self.m1, object_type='topup', action='approve')
        self.assertEqual(log.count(), 2)
        self.assertTrue(log.filter(old_value='در انتظارِ تأییدِ مالک', new_value='تأیید و شارژ شد').exists())
        with self.assertRaises(ValueError):
            wallet.approve(t)                          # دوباره شارژ نمی‌شود
        self.assertEqual(self.balance(self.u1), 100)

    def test_owner_can_adjust_tokens_and_amount(self):
        """مالک پیش از تأیید توکن/مبلغِ واقعی را عوض می‌کند؛ همان شارژ می‌شود."""
        t = wallet.request_topup(self.m1, 100)
        wallet.approve(t, tokens=150, amount=1200000)
        t.refresh_from_db()
        self.assertEqual((t.approved_tokens, t.received_amount, int(t.purchase.final_price)), (150, 1200000, 1200000))
        self.assertEqual(self.balance(self.u1), 150)
        with self.assertRaises(ValueError):
            wallet.approve(wallet.request_topup(self.m1, 50), tokens=70)       # مضربِ ۵۰ نیست

    def test_reject_and_cancel(self):
        """رد ⇒ بی‌توکن با یادداشت؛ لغوِ بازاریاب فقط برای منتظر؛ هر دو در دفتر."""
        t = wallet.request_topup(self.m1, 50)
        wallet.reject(t, by_label='مالک', note='واریزی پیدا نشد')
        t.refresh_from_db()
        self.assertEqual((t.status, t.owner_note), ('rejected', 'واریزی پیدا نشد'))
        self.assertEqual(self.balance(self.u1), 0)
        self.assertTrue(FieldChangeLog.objects.filter(object_type='topup', action='reject', object_id=t.pk).exists())
        c = self.login_marketer(self.m1)
        t2 = wallet.request_topup(self.m1, 50)
        self.assertEqual(c.post('/marketer/wallet/%d/cancel/' % t2.pk).status_code, 302)
        t2.refresh_from_db()
        self.assertEqual(t2.status, 'cancelled')
        with self.assertRaises(PermissionDenied):
            wallet.cancel(self.m1, t)                  # ردشده دیگر لغو نمی‌شود
        with self.assertRaises(ValueError):
            wallet.approve(t2)

    def test_other_marketers_request_is_404(self):
        """لغوِ درخواستِ بازاریابِ دیگر ⇒ ۴۰۴ و دست‌نخورده؛ فهرستِ هر کس فقط مالِ خودش."""
        t = wallet.request_topup(self.m2, 50, 'OTHER-REF')
        c = self.login_marketer(self.m1)
        self.assertEqual(c.post('/marketer/wallet/%d/cancel/' % t.pk).status_code, 404)
        t.refresh_from_db()
        self.assertEqual(t.status, 'pending')
        self.assertNotContains(c.get('/marketer/wallet/'), 'OTHER-REF')
        self.assertEqual(c.get('/marketer/wallet/%d/cancel/' % t.pk).status_code, 405)

    def test_permissions_and_limits(self):
        """بی‌اجازه، بی‌حساب، عددِ نادرست و صفِ پر ⇒ درخواستی ساخته نمی‌شود."""
        self.m1.can_request_topup = False
        self.m1.save()
        with self.assertRaises(PermissionDenied):
            wallet.request_topup(self.m1, 50)
        c = self.login_marketer(self.m1)
        c.post('/marketer/wallet/', {'token_amount': '50'})
        self.assertFalse(MarketerTopUp.objects.filter(marketer=self.m1).exists())
        self.m1.can_request_topup = True
        self.m1.chagher_user = None
        self.m1.save()
        self.assertIn('وصل نشده', wallet.blocker(self.m1))
        self.m1.chagher_user = self.u1
        self.m1.save()
        for bad in (0, 49, 75, 100050):
            with self.assertRaises(ValidationError):
                wallet.request_topup(self.m1, bad)
        for _ in range(wallet.MAX_OPEN_REQUESTS):
            wallet.request_topup(self.m1, 50)
        with self.assertRaises(PermissionDenied):
            wallet.request_topup(self.m1, 50)

    def test_own_topup_never_pays_self_commission(self):
        """بازاریابی که حسابِ خودش را مشتریِ خودش ثبت کرده، از شارژِ خودش کمیسیون نمی‌گیرد."""
        from field_marketing.models import EarningEntry
        FieldCustomer.objects.create(marketer=self.m1, user=self.u1, phone='09900003001', claim_state='accepted', fee_eligible=False)
        t = wallet.request_topup(self.m1, 100)
        with self.captureOnCommitCallbacks(execute=True):
            wallet.approve(t)
        self.assertFalse(EarningEntry.objects.filter(marketer=self.m1, kind='commission').exists())

    def test_link_by_phone(self):
        """وصلِ حسابِ هم‌شماره (بی‌ساختِ کاربر)؛ حسابِ وصل به دیگری وصل نمی‌شود."""
        m3 = self.make_marketer('fm3_c', phone='09900003003')
        u, msg = wallet.link_by_phone(m3)
        self.assertIsNone(u)
        u3 = self.make_user('09900003003')
        u, msg = wallet.link_by_phone(m3)
        self.assertEqual(u, u3)
        m3.refresh_from_db()
        self.assertEqual(m3.chagher_user, u3)
        m4 = self.make_marketer('fm3_d', phone='09900003001')
        self.assertIsNone(wallet.link_by_phone(m4)[0])


class DiscountCodeTests(_Base):
    """کدهای تخفیفِ خودِ بازاریاب."""

    def _use(self, d, phone='09900003099'):
        """یک استفادهٔ واقعیِ کد با خریدِ پرداخت‌شده (همان مسیرِ _complete_purchase ِ چغر)."""
        from app.models import TokenPurchase
        from app.views_extended import _complete_purchase
        buyer = get_user_model().objects.filter(phone_number=phone).first() or self.make_user(phone)
        p = TokenPurchase.objects.create(user=buyer, token_amount=50, original_price=500000, discount_code=d, discount_amount=50000,
                                         final_price=450000, status='pending')
        _complete_purchase(p, ref_id='T-%s' % p.pk)
        d.refresh_from_db()
        return p

    def test_create_edit_via_panel_and_changelog(self):
        """ساخت از پنل (بزرگ‌حرف، کمیسیونِ سازنده صفر، به نامِ حسابِ بازاریاب) و ویرایش با قبلی/تازه در دفتر."""
        c = self.login_marketer(self.m1)
        r = c.post('/marketer/codes/new/', {'code': 'gym-north1', 'discount_percent': '۵', 'max_uses': '20', 'is_active': 'on'})
        self.assertEqual(r.status_code, 302, r.content[:500])
        mc = MarketerDiscountCode.objects.get(marketer=self.m1)
        d = mc.discount
        self.assertEqual((d.code, d.discount_percent, d.max_uses, d.creator_id, d.commission_percent, d.is_active),
                         ('GYM-NORTH1', 5, 20, self.u1.pk, 0, True))
        r = c.post('/marketer/codes/%d/edit/' % mc.pk, {'code': 'GYM-NORTH1', 'discount_percent': '8', 'max_uses': '30', 'is_active': 'on'})
        self.assertEqual(r.status_code, 302)
        d.refresh_from_db()
        self.assertEqual((d.discount_percent, d.max_uses), (8, 30))
        log = FieldChangeLog.objects.filter(marketer=self.m1, object_type='discount')
        self.assertTrue(log.filter(action='create').exists())
        self.assertTrue(log.filter(action='update', field='discount_percent', old_value='5', new_value='8').exists())
        page = c.get('/marketer/codes/')
        self.assertContains(page, 'GYM-NORTH1')
        self.assertContains(page, '۸٪')

    def test_limits(self):
        """درصد بالای سقف، سقفِ استفادهٔ بیشتر از اجازه، کدِ تکراری و سقفِ کدهای فعال ⇒ خطا."""
        self.m1.max_discount_percent, self.m1.max_code_uses, self.m1.max_active_codes = 10, 50, 2
        self.m1.save()
        with self.assertRaises(ValidationError) as e:
            codes.create(self.m1, 'BIGSALE', 30, 10)
        self.assertIn('discount_percent', e.exception.message_dict)
        with self.assertRaises(ValidationError) as e:
            codes.create(self.m1, 'MANYUSE', 5, 500)
        self.assertIn('max_uses', e.exception.message_dict)
        codes.create(self.m1, 'FIRST1', 5, 10)
        with self.assertRaises(ValidationError):
            codes.create(self.m2, 'first1', 5, 10)               # تکراری (بی‌توجه به بزرگی/کوچکی)
        second = codes.create(self.m1, 'SECOND2', 5, 10)
        with self.assertRaises(ValidationError) as e:
            codes.create(self.m1, 'THIRD3', 5, 10)
        self.assertIn('is_active', e.exception.message_dict)
        codes.update(self.m1, second, {'is_active': False})
        codes.create(self.m1, 'THIRD3', 5, 10)
        with self.assertRaises(ValidationError):
            codes.update(self.m1, second, {'is_active': True})   # دوباره فعال ⇒ از سقف بیرون
        c = self.login_marketer(self.m1)
        r = c.post('/marketer/codes/new/', {'code': 'PANEL99', 'discount_percent': '50', 'max_uses': '5'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'سقفی که مالک گذاشته')

    def test_permission_switch_and_no_account(self):
        """بی‌اجازه یا بی‌حسابِ چغر ⇒ ساخت بسته (پنل به فهرست برمی‌گرداند)."""
        self.m1.can_create_discount_codes = False
        self.m1.save()
        with self.assertRaises(PermissionDenied):
            codes.create(self.m1, 'NOPE11', 5, 5)
        c = self.login_marketer(self.m1)
        self.assertRedirects(c.get('/marketer/codes/new/'), '/marketer/codes/', fetch_redirect_response=False)
        self.m2.chagher_user = None
        self.m2.save()
        self.assertIn('وصل نشده', codes.blocker(self.m2))

    def test_other_marketers_code_is_404(self):
        """ویرایش/حذفِ کدِ بازاریابِ دیگر ⇒ ۴۰۴ و کد دست‌نخورده؛ فهرست فقط کدهای خود."""
        other = codes.create(self.m2, 'OTHERS1', 5, 5)
        c = self.login_marketer(self.m1)
        self.assertEqual(c.get('/marketer/codes/%d/edit/' % other.pk).status_code, 404)
        self.assertEqual(c.post('/marketer/codes/%d/edit/' % other.pk, {'code': 'X', 'discount_percent': '9'}).status_code, 404)
        self.assertEqual(c.post('/marketer/codes/%d/delete/' % other.pk).status_code, 404)
        self.assertTrue(MarketerDiscountCode.objects.filter(pk=other.pk).exists())
        self.assertNotContains(c.get('/marketer/codes/'), 'OTHERS1')
        with self.assertRaises(PermissionDenied):
            codes.delete(self.m1, other)

    def test_delete_unused_but_deactivate_used(self):
        """کدِ استفاده‌نشده پاک می‌شود؛ کدِ استفاده‌شده فقط غیرفعال می‌شود (با پیامِ فارسی) و متنش قفل است."""
        from app.models import DiscountCode
        c = self.login_marketer(self.m1)
        unused = codes.create(self.m1, 'UNUSED1', 5, 5)
        r = c.post('/marketer/codes/%d/delete/' % unused.pk, follow=True)
        self.assertContains(r, 'کد پاک شد')
        self.assertFalse(DiscountCode.objects.filter(code='UNUSED1').exists())
        self.assertTrue(FieldChangeLog.objects.filter(object_type='discount', action='delete').exists())

        used = codes.create(self.m1, 'USED11', 10, 5)
        self._use(used.discount)
        self.assertEqual(used.discount.used_count, 1)
        r = c.post('/marketer/codes/%d/delete/' % used.pk, follow=True)
        self.assertContains(r, 'پاک نمی‌شود')
        d = DiscountCode.objects.get(code='USED11')
        self.assertFalse(d.is_active)
        used.refresh_from_db()
        self.assertIsNotNone(used.deactivated_at)
        self.assertTrue(FieldChangeLog.objects.filter(object_type='discount', action='disable').exists())
        with self.assertRaises(ValidationError):
            codes.update(self.m1, used, {'code': 'RENAMED1'})
        page = c.get('/marketer/codes/')
        self.assertContains(page, 'به‌جای حذف')
        self.assertContains(page, '۴۵۰٬۰۰۰')                 # خرید با کد

    def test_max_uses_enforced_in_purchase_path(self):
        """سقفِ دفعاتِ استفاده در DiscountCode.can_use ِ مسیرِ خرید: پس از رسیدن به سقف کد پذیرفته نمی‌شود."""
        mc = codes.create(self.m1, 'ONCEONLY', 10, 1)
        d = mc.discount
        ok, _msg = d.can_use(self.make_user('09900003050'))
        self.assertTrue(ok)
        self._use(d, '09900003051')
        ok, msg = d.can_use(self.make_user('09900003052'))
        self.assertFalse(ok)
        self.assertIn('ظرفیت', msg)

    def test_reports_and_earnings_show_topups_and_code_usage(self):
        """درآمد و گزارش‌ها کارتِ شارژها و استفاده از کدها را دارند؛ اکسل دو برگهٔ تازه دارد."""
        wallet.approve(wallet.request_topup(self.m1, 100))
        mc = codes.create(self.m1, 'REPORT1', 10, 5)
        self._use(mc.discount)
        c = self.login_marketer(self.m1)
        r = c.get('/marketer/earnings/')
        self.assertContains(r, 'شارژهای حسابِ من')
        self.assertContains(r, 'استفاده از کدهای تخفیفِ من')
        r = c.get('/marketer/reports/')
        self.assertContains(r, 'شارژهای حسابِ من')
        x = c.get('/marketer/reports/?export=xlsx')
        self.assertEqual(x.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(x.content)) as z:
            wb = z.read('xl/workbook.xml').decode('utf-8')
        self.assertIn('شارژهای حساب', wb)
        self.assertIn('کدهای تخفیف', wb)


class OwnerAdminTests(_Base):
    """ادمینِ مالک: صفِ درخواست‌ها با تأیید/رد، نشانِ «منتظر»، صفحهٔ بازاریاب و کدها."""

    def setUp(self):
        """مدیرِ کل و ورود به ادمین."""
        super().setUp()
        self.admin = get_user_model().objects.create_superuser(phone_number='09900003900', password='Admin-pass-2026')
        self.client.force_login(self.admin)

    def test_queue_approve_button_and_badge(self):
        """فهرست و صفحهٔ درخواست باز می‌شوند؛ نشانِ «درخواستِ شارژِ منتظر» در منو؛ دکمهٔ تأیید شارژ می‌کند و یادداشت می‌ماند."""
        t = wallet.request_topup(self.m1, 100, 'ADM-REF')
        home = self.client.get('/admin/')
        self.assertContains(home, 'درخواستِ شارژِ منتظر')
        self.assertEqual(self.client.get('/admin/field_marketing/marketertopup/').status_code, 200)
        url = '/admin/field_marketing/marketertopup/%d/change/' % t.pk
        page = self.client.get(url)
        self.assertContains(page, '_fm_topup_approve')
        r = self.client.post(url, {'owner_note': 'واریز تأیید شد', 'approved_tokens': '', 'received_amount': '', '_fm_topup_approve': '1'})
        self.assertEqual(r.status_code, 302)
        t.refresh_from_db()
        self.assertEqual((t.status, t.owner_note), ('approved', 'واریز تأیید شد'))
        self.assertEqual(t.purchase.reviewed_by_id, self.admin.pk)
        self.assertEqual(self.balance(self.u1), 100)
        self.assertNotContains(self.client.get('/admin/'), 'درخواستِ شارژِ منتظر')
        self.assertTrue(FieldChangeLog.objects.filter(object_type='topup', field='owner_note').exists())

    def test_bulk_reject_and_unlinked_account(self):
        """ردِ دسته‌ای؛ تأییدِ درخواستِ بازاریابِ بی‌حساب خطای فارسی می‌دهد و چیزی شارژ نمی‌شود."""
        t1 = wallet.request_topup(self.m1, 50)
        t2 = wallet.request_topup(self.m2, 50)
        self.m2.chagher_user = None
        self.m2.save()
        r = self.client.post('/admin/field_marketing/marketertopup/', {'action': 'approve_action', '_selected_action': [t2.pk]}, follow=True)
        self.assertContains(r, 'وصل نیست')
        t2.refresh_from_db()
        self.assertEqual(t2.status, 'pending')
        self.client.post('/admin/field_marketing/marketertopup/', {'action': 'reject_action', '_selected_action': [t1.pk]})
        t1.refresh_from_db()
        self.assertEqual(t1.status, 'rejected')

    def test_marketer_page_and_codes_admin(self):
        """صفحهٔ بازاریاب بخشِ «حسابِ چغر، شارژ و کدِ تخفیف» را دارد؛ فهرستِ کدها و اکشنِ حذف/غیرفعال کار می‌کند."""
        page = self.client.get('/admin/field_marketing/fieldmarketer/%d/change/' % self.m1.pk)
        self.assertContains(page, 'حسابِ چغر، شارژ و کدِ تخفیف')
        self.assertContains(page, 'max_discount_percent')
        mc = codes.create(self.m1, 'ADMCODE1', 5, 5)
        self.assertContains(self.client.get('/admin/field_marketing/marketerdiscountcode/'), 'ADMCODE1')
        self.assertEqual(self.client.get('/admin/field_marketing/marketerdiscountcode/%d/change/' % mc.pk).status_code, 200)
        self.client.post('/admin/field_marketing/marketerdiscountcode/', {'action': 'disable_action', '_selected_action': [mc.pk]})
        self.assertFalse(MarketerDiscountCode.objects.filter(pk=mc.pk).exists())
        self.assertTrue(FieldChangeLog.objects.filter(object_type='discount', action='delete', actor_kind='owner').exists())

    def test_admin_link_action(self):
        """اکشنِ «حسابِ چغرِ هم‌شماره را وصل کن»."""
        m3 = self.make_marketer('fm3_e', phone='09900003005')
        u = self.make_user('09900003005')
        self.client.post('/admin/field_marketing/fieldmarketer/', {'action': 'link_chagher_user', '_selected_action': [m3.pk]})
        m3.refresh_from_db()
        self.assertEqual(m3.chagher_user, u)
