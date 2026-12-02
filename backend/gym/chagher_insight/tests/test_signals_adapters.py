"""آزمونِ signals.py و adapters.py: رویدادِ «خرید»، حذفِ دادهٔ کاربرِ حذف‌شده، برچسبِ کاربر، پیام‌نده و پیامکِ یادآوریِ پیش‌فرض‌خاموش."""
import weakref
from decimal import Decimal

from django.contrib.auth.models import AnonymousUser
from django.contrib.auth.signals import user_logged_in
from django.test import RequestFactory, override_settings
from django.utils.functional import SimpleLazyObject

from app.models import CustomUser, SMSOutbox, TokenPurchase
from app.tests.utils import create_user
from app.views_extended import _complete_purchase
from chagher_insight import adapters

from .base import InsightCase


class PurchaseSignalTests(InsightCase):
    """رویدادِ purchase فقط وقتی خرید واقعاً پرداخت‌شده شد، و فقط یک بار."""

    def setUp(self):
        """کاربر و یک سفارشِ پرداخت‌نشده."""
        super().setUp()
        self.user = create_user(phone='09121110040')
        self.purchase = TokenPurchase.objects.create(user=self.user, token_amount=100, original_price=Decimal('200000'),
                                                     final_price=Decimal('180000'), status='pending')

    def purchases(self):
        """رویدادهای purchase صف‌شده."""
        return [e for e in self.queued() if e['t'] == 'purchase']

    def test_pending_and_creation_do_not_emit(self):
        """ساختِ سفارش و ذخیره‌های بعدیِ پرداخت‌نشده رویداد نمی‌سازند."""
        self.purchase.status = 'under_review'
        self.purchase.save()
        self.assertEqual(self.purchases(), [])

    def test_complete_purchase_emits_once_with_value(self):
        """_complete_purchase (مسیرِ درگاه/ادمین/تخفیفِ کامل) یک purchase با مبلغِ نهایی و شناسهٔ سفارش می‌سازد."""
        with self.captureOnCommitCallbacks(execute=True):
            self.assertTrue(_complete_purchase(self.purchase, ref_id='REF1'))
        recs = self.purchases()
        self.assertEqual(len(recs), 1)
        self.assertEqual(recs[0]['uid'], self.user.pk)
        self.assertEqual(recs[0]['val'], 180000.0)
        self.assertEqual(recs[0]['props']['purchase_id'], self.purchase.pk)
        self.assertEqual(recs[0]['props']['tokens'], 100)

    def test_second_completion_and_plain_resave_do_not_emit(self):
        """تکمیلِ دوباره (کال‌بکِ تکراری) و ذخیرهٔ ساده‌ٔ خریدِ پرداخت‌شده، purchase دوباره نمی‌سازند."""
        with self.captureOnCommitCallbacks(execute=True):
            _complete_purchase(self.purchase, ref_id='REF1')
        self.purchases()
        with self.captureOnCommitCallbacks(execute=True):
            self.assertFalse(_complete_purchase(self.purchase, ref_id='REF1'))
            self.purchase.refresh_from_db()
            self.purchase.receipt_note = 'x'
            self.purchase.save()
        self.assertEqual(self.purchases(), [])

    def test_rolled_back_payment_emits_nothing(self):
        """اگر تراکنش برگردد (rollback) رویدادِ خرید هرگز صف نمی‌شود."""
        from django.db import transaction
        try:
            with self.captureOnCommitCallbacks(execute=True):
                with transaction.atomic():
                    TokenPurchase.objects.filter(pk=self.purchase.pk).update(status='under_review')
                    p = TokenPurchase.objects.get(pk=self.purchase.pk)
                    p.status = 'paid'
                    p.save(update_fields=['status'])
                    raise RuntimeError('rollback')
        except RuntimeError:
            pass
        self.assertEqual(self.purchases(), [])


class UserDeleteTests(InsightCase):
    """حذفِ کاربر ⇒ حذفِ دادهٔ تحلیلیِ او."""

    def test_deleting_user_forgets_visitors(self):
        """بازدیدکننده و رویدادهای وصل‌به‌کاربر با حذفِ کاربر پاک می‌شوند، دیگران نه."""
        from nm_insight.models import Event, Visitor
        a, b = create_user(phone='09121110041'), create_user(phone='09121110042')
        for u in (a, b):
            self.auth(u)
            self.client.get('/api/user/profile/')
        self.flush()
        self.assertEqual(Visitor.objects.filter(user_id__in=[a.pk, b.pk]).count(), 2)
        a_pk = a.pk                                   # بعد از delete() مقدارِ pk ِ شیء None می‌شود
        a.delete()
        self.assertEqual(Visitor.objects.filter(user_id=a_pk).count(), 0)
        self.assertEqual(Event.objects.filter(user_id=a_pk).count(), 0)
        self.assertEqual(Visitor.objects.filter(anonymized=True).count(), 1)       # فقط ردیفِ بی‌نامِ «به‌خاطرسپردنِ حذف»
        self.assertEqual(Visitor.objects.filter(user_id=b.pk).count(), 1)


class LabelTests(InsightCase):
    """برچسبِ کاربر در حالت‌های phone / masked / id."""

    def test_label_modes(self):
        """هر سه حالتِ برچسب."""
        with override_settings(CHAGHER_INSIGHT={'USER_LABEL': 'phone'}):
            self.assertEqual(adapters.label_for(5, '09121234567'), '09121234567')
        with override_settings(CHAGHER_INSIGHT={'USER_LABEL': 'masked'}):
            self.assertEqual(adapters.label_for(5, '09121234567'), '0912•••4567')
        with override_settings(CHAGHER_INSIGHT={'USER_LABEL': 'id'}):
            self.assertEqual(adapters.label_for(5, '09121234567'), 'کاربر 5')
        self.assertEqual(adapters.label_for(5, ''), 'کاربر 5')

    def test_resolve_user_cases(self):
        """کاربرِ واردشده شناخته می‌شود؛ ناشناس، نشستِ ارزیابی‌نشده و بی‌کاربر None می‌دهند و هرگز به دیتابیس نمی‌روند."""
        user = create_user(phone='09121110043')
        f = RequestFactory()
        r = f.get('/')
        self.assertIsNone(adapters.resolve_user(r))
        r.user = AnonymousUser()
        self.assertIsNone(adapters.resolve_user(r))
        r.user = user
        self.assertEqual(adapters.resolve_user(r), (user.pk, '09121110043'))
        r.user = SimpleLazyObject(lambda: 1 / 0)          # ارزیابی‌نشده: نباید ارزیابی شود (ZeroDivisionError نمی‌دهد)
        self.assertIsNone(adapters.resolve_user(r))
        with override_settings(CHAGHER_INSIGHT={'USER_LABEL': 'masked'}):
            r.user = user
            self.assertEqual(adapters.resolve_user(r), (user.pk, '0912•••0043'))

    def test_masked_mode_swaps_the_login_receiver(self):
        """در حالتِ masked سیگنالِ ورودِ خودِ nm_insight (که شمارهٔ خام می‌نویسد) با نسخهٔ چغر عوض می‌شود و برچسبِ خام ثبت نمی‌شود."""
        from django.apps import apps
        from chagher_insight import signals as our
        from nm_insight import signals as theirs
        cfg = apps.get_app_config('chagher_insight')

        def has(fn):
            """آیا fn به سیگنالِ ورود وصل است؟"""
            for entry in user_logged_in.receivers:
                ref = entry[1]
                if (ref() if isinstance(ref, weakref.ref) else ref) is fn:
                    return True
            return False

        self.addCleanup(lambda: (user_logged_in.disconnect(dispatch_uid='chagher_insight.logged_in'),
                                 user_logged_in.connect(theirs._logged_in)))
        with override_settings(CHAGHER_INSIGHT={'USER_LABEL': 'masked'}):
            cfg.ready()
        self.assertFalse(has(theirs._logged_in))
        self.assertTrue(has(our.logged_in))
        user = create_user(phone='09121110044')
        req = RequestFactory().get('/panel/login/', HTTP_X_REAL_IP='203.0.113.7', HTTP_USER_AGENT='Mozilla/5.0 Chrome/124.0 Safari/537.36')
        req.user = user
        with override_settings(CHAGHER_INSIGHT={'USER_LABEL': 'masked'}):
            user_logged_in.send(sender=CustomUser, request=req, user=user)
        rec = [e for e in self.queued() if e['t'] == 'login'][0]
        self.assertEqual(rec['ul'], '0912•••0044')


class OptOutTests(InsightCase):
    """OPTOUT_CHECKER: «به چه کسی پیام ندهیم؟»"""

    def test_who_is_opted_out(self):
        """کاربرِ فعالِ واقعی پیام می‌گیرد؛ غیرفعال، کارمند، ورزشکارِ باشگاه (شمارهٔ ساختگی)، شمارهٔ نامعتبر و ناموجود نه."""
        ok = create_user(phone='09121110050')
        self.assertFalse(adapters.optout_checker(ok.pk))
        inactive = create_user(phone='09121110051', is_active=False)
        staff = create_user(phone='09121110052', is_staff=True)
        gym_client = create_user(phone='09900000007', account_type=CustomUser.ACCOUNT_TYPE_GYM_CLIENT)
        bad = create_user(phone='0912')
        for u in (inactive, staff, gym_client, bad):
            self.assertTrue(adapters.optout_checker(u.pk), u.phone_number)
        self.assertTrue(adapters.optout_checker(999999))


class SmsAdapterTests(InsightCase):
    """SMS_ADAPTER: پیش‌فرض خاموش؛ فقط «کد» را در صفِ گیت‌وی می‌گذارد."""

    def setUp(self):
        """یک کاربرِ واقعی."""
        super().setUp()
        self.user = create_user(phone='09121110060')

    def test_off_by_default_writes_nothing(self):
        """بدونِ SMS_OUTBOX هیچ ردیفی در SMSOutbox نمی‌نشیند."""
        self.assertFalse(adapters.sms_adapter(self.user.pk, 'متن'))
        self.assertEqual(SMSOutbox.objects.count(), 0)

    def test_on_without_code_writes_nothing(self):
        """SMS_OUTBOX روشن ولی SMS_CODE خالی = هیچ."""
        with override_settings(CHAGHER_INSIGHT={'SMS_OUTBOX': True, 'SMS_CODE': ''}):
            self.assertFalse(adapters.sms_adapter(self.user.pk, 'متن'))
        self.assertEqual(SMSOutbox.objects.count(), 0)

    def test_enqueues_short_code_once(self):
        """با هر دو کلید، یک ردیفِ reminder با کدِ حداکثر ۱۰ نویسه؛ تکرارِ هم‌زمان ردیفِ دوم نمی‌سازد."""
        with override_settings(CHAGHER_INSIGHT={'SMS_OUTBOX': True, 'SMS_CODE': 'CHAGHER10-LONG'}):
            self.assertTrue(adapters.sms_adapter(self.user.pk, 'متن'))
            self.assertTrue(adapters.sms_adapter(self.user.pk, 'متن'))
        rows = list(SMSOutbox.objects.all())
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0].phone, rows[0].code, rows[0].purpose), ('09121110060', 'CHAGHER10-', 'reminder'))

    def test_inactive_or_invalid_phone_is_refused(self):
        """کاربرِ غیرفعال یا ناموجود پیامک نمی‌گیرد."""
        inactive = create_user(phone='09121110061', is_active=False)
        with override_settings(CHAGHER_INSIGHT={'SMS_OUTBOX': True, 'SMS_CODE': 'X1'}):
            self.assertFalse(adapters.sms_adapter(inactive.pk, 'متن'))
            self.assertFalse(adapters.sms_adapter(424242, 'متن'))
        self.assertEqual(SMSOutbox.objects.count(), 0)
