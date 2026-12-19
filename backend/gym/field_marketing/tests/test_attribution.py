"""آزمونِ انتساب: لینک و QR (کوکی، ثبت‌نامِ واقعیِ API)، تطبیقِ شماره، ورود، دادهٔ nm_insight (sweep)، و صفِ تعارض با تصمیمِ مالک."""
from datetime import timedelta

from django.utils import timezone

from field_marketing import attribution
from field_marketing.models import AttributionConflict, EarningEntry, FieldCustomer, FieldChangeLog

from .base import FMTestCase


class ReferralLinkTests(FMTestCase):
    """لینکِ /m/<کد>/ و انتسابِ خودکار هنگامِ ثبت‌نام."""

    def test_ref_redirect_sets_cookie_and_keeps_utm(self):
        """کوکیِ ۶۰روزه با منبعِ qr، رفتن به صفحهٔ مقصد با UTM؛ کدِ ناشناخته ⇒ صفحهٔ اول بی‌کوکی."""
        m = self.make_marketer(landing_path='/panel/signup/')
        r = self.client.get('/m/%s/?via=qr&utm_source=field&utm_medium=qr' % m.code)
        self.assertEqual(r.status_code, 302)
        self.assertTrue(r['Location'].startswith('/panel/signup/?'))
        self.assertIn('utm_medium=qr', r['Location'])
        ck = r.cookies[attribution.REF_COOKIE]
        self.assertEqual(attribution.parse_ref(ck.value)[:2], (m.code, 'qr'))
        self.assertTrue(ck['httponly'])
        r2 = self.client.get('/m/nosuchcode/')
        self.assertEqual(r2['Location'], '/')

    def test_first_touch_cookie_not_overwritten(self):
        """کوکیِ معتبرِ بازاریابِ اول با لینکِ بازاریابِ دوم عوض نمی‌شود (اولین لمس)."""
        a, b = self.make_marketer('fm_a'), self.make_marketer('fm_b')
        self.client.get('/m/%s/' % a.code)
        r = self.client.get('/m/%s/' % b.code)
        self.assertNotIn(attribution.REF_COOKIE, r.cookies)

    def test_signup_through_real_register_api_is_attributed(self):
        """ثبت‌نامِ واقعیِ API (با کدِ پیامکیِ کش، بی‌ارسالِ پیامک) از مرورگری که لینک را زده ⇒ پروندهٔ پذیرفته + دستمزدِ جذب."""
        from app.sms_hook import issue_registration_code
        m = self.make_marketer()
        self.client.get('/m/%s/' % m.code)
        phone = '09900000101'
        code = issue_registration_code(phone)
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post('/api/auth/register/', {'phone_number': phone, 'password': 'Strong-pass-1', 'password_confirm': 'Strong-pass-1',
                                                         'verification_code': code, 'gym_name': 'باشگاه آزمون'}, content_type='application/json')
        self.assertIn(r.status_code, (200, 201), r.content[:300])
        row = FieldCustomer.objects.get(marketer=m, phone=phone)
        self.assertEqual((row.claim_state, row.source, row.status, row.created_by), ('accepted', 'link', 'signed_up', 'system'))
        self.assertIsNotNone(row.user_id)
        self.assertEqual(row.gym_name, 'باشگاه آزمون')
        fee = EarningEntry.objects.get(customer=row, kind='fee')
        self.assertEqual((fee.amount, fee.status), (50000, 'pending'))

    def test_request_context_ref_and_nmi_campaign_cookie(self):
        """گیرندهٔ request_started کوکیِ chg_fm و (جایگزین) کوکیِ کمپینِ nm_insight «fm-<کد>» را می‌خواند."""
        m = self.make_marketer()
        attribution.on_request_started(None, environ={'HTTP_COOKIE': 'nmi_cl=fm-%s; x=1' % m.code})
        self.assertEqual(attribution.current_ref()[:2], (m.code, 'link'))
        with self.captureOnCommitCallbacks(execute=True):
            u = self.make_user('09900000102')
        attribution.on_request_finished(None)
        self.assertIsNone(attribution.current_ref())
        self.assertTrue(FieldCustomer.objects.filter(marketer=m, user=u, claim_state='accepted').exists())

    def test_phone_lead_links_on_signup_without_link(self):
        """سرنخِ ثبت‌شده با شماره ⇒ ثبت‌نامِ همان شماره (بی‌لینک) خودکار وصل می‌شود و وضعیت «ثبت‌نام کرد»."""
        m = self.make_marketer()
        row, res = attribution.claim(m, '0990 000 0103', data={'full_name': 'سرنخ آزمون'})
        self.assertEqual(res, 'accepted')
        with self.captureOnCommitCallbacks(execute=True):
            u = self.make_user('09900000103')
        row.refresh_from_db()
        self.assertEqual((row.user_id, row.status), (u.pk, 'signed_up'))
        self.assertTrue(FieldChangeLog.objects.filter(customer=row, action='link').exists())

    def test_login_with_cookie_after_click(self):
        """کاربری که بعد از کلیک ثبت‌نام کرده و بعداً با کوکیِ ارجاع وارد می‌شود ⇒ انتساب؛ کاربرِ قدیمی‌تر از کلیک ⇒ نه."""
        m = self.make_marketer()
        self.client.get('/m/%s/' % m.code)
        new = self.make_user('09900000104')
        old = self.make_user('09900000105')
        old.date_joined = timezone.now() - timedelta(days=30)
        old.save(update_fields=['date_joined'])
        from django.test import RequestFactory
        req = RequestFactory().get('/')
        req.COOKIES = {k: v.value for k, v in self.client.cookies.items()}
        self.assertIsNone(attribution.on_login(req, old))
        row = attribution.on_login(req, new)
        self.assertEqual((row.marketer_id, row.claim_state), (m.pk, 'accepted'))

    def test_sweep_from_insight_first_campaign(self):
        """انتسابِ دیرهنگام: بازدیدکننده‌ای با اولین کمپینِ بازاریاب که بعد از کلیک ثبت‌نام کرده ⇒ مشتری؛ ثبت‌نامِ پیش از کلیک ⇒ نه."""
        from nm_insight.models import CampaignLink, Session, Visitor
        m = self.make_marketer()
        slug = attribution.ensure_campaign(m)
        self.assertEqual(slug, 'fm-%s' % m.code)
        link = CampaignLink.objects.get(slug=slug)
        self.assertEqual(link.target_url, '/m/%s/' % m.code)
        touch = timezone.now() - timedelta(hours=2)
        u_new, u_old = self.make_user('09900000106'), self.make_user('09900000107')
        u_old.date_joined = touch - timedelta(days=3)
        u_old.save(update_fields=['date_joined'])
        for i, u in enumerate((u_new, u_old)):
            v = Visitor.objects.create(vid='fmtestvisitor%d' % i, user=u, first_campaign=link, first_seen=touch)
            Session.objects.create(sid='fmtestsession%d' % i, visitor=v, campaign=link, started_at=touch)
        self.assertEqual(attribution.sweep(), 1)
        self.assertTrue(FieldCustomer.objects.filter(marketer=m, user=u_new, claim_state='accepted', source='link').exists())
        self.assertFalse(FieldCustomer.objects.filter(user=u_old).exists())
        self.assertEqual(attribution.sweep(), 0)


class ConflictTests(FMTestCase):
    """صفِ تعارض و تصمیمِ مالک."""

    def test_two_marketers_same_lead_award_and_reject(self):
        """بازاریابِ دوم شمارهٔ سرنخِ اولی را ثبت کند ⇒ «در انتظار» + تعارض؛ «به مدعی بده» ⇒ اولی رد؛ تعارضِ دیگر بسته."""
        a, b = self.make_marketer('fm_a'), self.make_marketer('fm_b')
        ra, _ = attribution.claim(a, '09900000201')
        rb, res = attribution.claim(b, '09900000201')
        self.assertEqual((res, rb.claim_state), ('conflict', 'pending'))
        c = AttributionConflict.objects.get(claimant=rb)
        self.assertEqual((c.kind, c.holder_id), ('two_marketers', ra.pk))
        attribution.award(c, by_label='مالک')
        ra.refresh_from_db()
        rb.refresh_from_db()
        c.refresh_from_db()
        self.assertEqual((ra.claim_state, rb.claim_state, c.status), ('rejected', 'accepted', 'awarded'))
        self.assertTrue(FieldChangeLog.objects.filter(customer=ra, action='decide', actor_kind='owner').exists())

    def test_reject_claim_keeps_holder_and_links_signup(self):
        """کاربرِ تازه از لینکِ B ولی سرنخِ A ⇒ تعارض؛ «رد» ⇒ B رد و سرنخِ A به حسابِ چغر وصل می‌شود."""
        a, b = self.make_marketer('fm_a'), self.make_marketer('fm_b')
        ra, _ = attribution.claim(a, '09900000202')
        with self.captureOnCommitCallbacks(execute=True):
            u = self.make_user('09900000202')
        ra.refresh_from_db()
        self.assertEqual(ra.user_id, u.pk)
        # B ادعای همین کاربر را با لینک دارد (مثلاً sweep) ⇒ تعارضِ «از قبل مشتریِ دیگری است»
        rb, res = attribution.claim(b, u.phone_number, user=u, source='link', created_by='system', new_signup=True)
        self.assertEqual(res, 'conflict')
        c = AttributionConflict.objects.get(claimant=rb)
        self.assertEqual(c.kind, 'already_attributed')
        attribution.reject(c, by_label='مالک')
        rb.refresh_from_db()
        self.assertEqual(rb.claim_state, 'rejected')
        self.assertFalse(EarningEntry.objects.filter(customer=rb).exclude(status='void').exists())

    def test_existing_user_claim_needs_owner_and_no_fee_by_default(self):
        """ثبتِ دستیِ کاربرِ قدیمیِ چغر ⇒ «در انتظار» (کاربرِ قدیمی)؛ تأیید ⇒ وصل، کمیسیون از اکنون، بی‌دستمزدِ جذب."""
        m = self.make_marketer()
        u = self.make_user('09900000203')
        row, res = attribution.claim(m, '09900000203', data={'full_name': 'قدیمی'})
        self.assertEqual(res, 'conflict')
        c = AttributionConflict.objects.get(claimant=row)
        self.assertEqual((c.kind, c.grant_fee), ('existing_user', False))
        before = timezone.now()
        attribution.award(c, by_label='مالک')
        row.refresh_from_db()
        self.assertEqual((row.claim_state, row.user_id, row.fee_eligible), ('accepted', u.pk, False))
        self.assertGreaterEqual(row.commission_from, before)
        self.assertFalse(EarningEntry.objects.filter(customer=row, kind='fee').exists())
