"""آزمون‌های chgsms در پنلِ بازاریاب: کلیدِ پیش‌فرض خاموش، فقط مشتری‌های پذیرفتهٔ خودش، سقف‌ها، تأییدِ مالک، ایزوله‌سازی و دفترِ تغییرات. سرورِ sms.ir ساختگی است."""
from django.test import override_settings
from django.utils import timezone

from app import sms_bulk
from app.models_sms import SMSCampaign, SMSOptOut, SMSRecipient, SMSSettings
from app.tests.fake_smsir import FAKE_KEY, FakeSmsIr
from field_marketing.models import FieldChangeLog, FieldCustomer, MarketerSMS

from .base import FMTestCase


class MarketerSmsTests(FMTestCase):
    """گردشِ کاملِ پیامکِ بازاریاب."""

    def setUp(self):
        """سرورِ ساختگی، sms.ir آماده برای انبوه، دو بازاریاب و مشتری‌هایشان."""
        super().setUp()
        self.api = FakeSmsIr()
        self.addCleanup(self.api.stop)
        o = override_settings(SMSIR_BASE_URL=self.api.url)
        o.enable()
        self.addCleanup(o.disable)
        st = SMSSettings.get_solo()
        st.set_api_key(FAKE_KEY)
        st.bulk_method, st.line_number, st.batch_pause, st.credit_at = 'smsir', 3000, 0, timezone.now()
        st.save()
        self.a, self.b = self.make_marketer('fm_a', can_send_bulk_sms=True), self.make_marketer('fm_b', can_send_bulk_sms=True)
        self.mine = [FieldCustomer.objects.create(marketer=self.a, full_name='م%d' % i, phone='0990000100%d' % i) for i in range(3)]
        self.pending = FieldCustomer.objects.create(marketer=self.a, phone='09900001010', claim_state='pending')
        self.other = FieldCustomer.objects.create(marketer=self.b, phone='09900001020')
        self.login_marketer(self.a)

    def make(self, **kw):
        """یک پیش‌نویس از راهِ فرم؛ خروجی: پیوندِ ساخته‌شده یا None."""
        before = set(MarketerSMS.objects.values_list('pk', flat=True))
        self.last = self.client.post('/marketer/sms/new/', dict({'title': 't', 'text': 'سلام {نام}', 'status': 'all'}, **kw))
        return MarketerSMS.objects.exclude(pk__in=before).first()

    def submit(self, link):
        """تأییدِ نهایی."""
        self.client.post('/marketer/sms/%d/submit/' % link.pk, {'sure': 'on'})
        link.campaign.refresh_from_db()
        return link.campaign.status

    def test_off_by_default(self):
        """بازاریابِ تازه کلید ندارد: داشبورد دیده می‌شود (خواستِ مالک ۱۲/۲۲) ولی ارسال بسته است، حتی با درخواستِ مستقیم."""
        m = self.make_marketer('fm_new')
        self.assertEqual((m.can_send_bulk_sms, m.sms_needs_approval, m.sms_daily_cap, m.sms_monthly_cap), (False, True, 50, 500))
        self.a.can_send_bulk_sms = False
        self.a.save()
        self.assertContains(self.client.get('/marketer/'), '/marketer/sms/')
        self.assertContains(self.client.get('/marketer/sms/'), 'روشن نیست')
        self.assertIsNone(self.make())

    def test_only_own_accepted(self):
        """منتظر و مشتریِ دیگران هیچ‌وقت در گیرنده‌ها نیستند."""
        link = self.make()
        self.assertEqual(sorted(link.campaign.recipients.values_list('phone', flat=True)), [c.phone for c in self.mine])
        self.assertIsNone(self.make(status='', chosen=[self.other.pk]))
        self.assertIsNone(self.make(status='', chosen=[self.pending.pk]))
        self.assertEqual(self.make(status='', chosen=[self.mine[0].pk]).campaign.recipients.count(), 1)

    def test_isolation_404(self):
        """پیامکِ بازاریابِ دیگر ۴۰۴ است."""
        link = self.make()
        c = self.login_marketer(self.b, self.client_class())
        self.assertEqual(c.get('/marketer/sms/%d/' % link.pk).status_code, 404)
        for act in ('submit', 'cancel'):
            self.assertEqual(c.post('/marketer/sms/%d/%s/' % (link.pk, act), {'sure': 'on'}).status_code, 404)
        self.assertNotContains(c.get('/marketer/sms/'), '/marketer/sms/%d/' % link.pk)

    def test_approval_flow(self):
        """پیش‌فرض: منتظرِ مالک ⇒ نشانِ منو ⇒ تأیید ⇒ ارسال؛ همه در دفترِ تغییرات."""
        link = self.make()
        self.client.post('/marketer/sms/%d/submit/' % link.pk)          # بی‌تیک
        link.campaign.refresh_from_db()
        self.assertEqual(link.campaign.status, 'draft')
        self.assertEqual(self.submit(link), 'approval')
        sms_bulk.run()
        self.assertEqual(self.api.sent(), [])
        from app.models import CustomUser
        admin = self.client_class()
        admin.force_login(CustomUser.objects.create_superuser(phone_number='09900009999', password='x'))
        self.assertContains(admin.get('/admin/'), '1 پیامکِ منتظرِ تأیید')
        self.assertContains(admin.get('/admin/field_marketing/marketersms/'), '/admin/app/smscampaign/%d/change/' % link.campaign_id)
        do = '/admin/app/smscampaign/%d/do/' % link.campaign_id
        self.assertContains(admin.get('/admin/app/smscampaign/%d/change/' % link.campaign_id), 'تأیید و ارسال')
        admin.post(do, {'act': 'confirm', 'sure': 'on'})                  # راهِ میان‌بر بسته است
        admin.post(do, {'act': 'approve'})                                # بی‌تیک
        self.assertEqual(SMSCampaign.objects.get().status, 'approval')
        admin.post(do, {'act': 'approve', 'sure': 'on'})                  # هزینهٔ هر بخش نامعلوم است و تیکش نخورده
        self.assertEqual(SMSCampaign.objects.get().status, 'approval')
        admin.post(do, {'act': 'approve', 'sure': 'on', 'cost_ok': 'on', 'note': 'خوب است'})
        self.assertEqual(SMSCampaign.objects.get().status, 'queued')
        sms_bulk.run()
        self.assertEqual(sorted(self.api.sent()[0][2]['messageTexts']), ['سلام م0', 'سلام م1', 'سلام م2'])
        self.assertContains(self.client.get('/marketer/sms/%d/' % link.pk), 'خوب است')
        self.assertEqual(set(FieldChangeLog.objects.filter(object_type='sms').values_list('action', 'actor_kind')),
                         {('create', 'marketer'), ('request', 'marketer'), ('approve', 'owner')})

    def test_late_approval(self):
        """تأییدِ پیامکی که زمانش گذشته: بی‌تصمیم رد، با «همین حالا» می‌رود و در دفترِ تغییرات می‌آید."""
        from datetime import timedelta
        from app.models import CustomUser
        SMSSettings.objects.update(part_cost=1)
        link = self.make()
        self.assertEqual(self.submit(link), 'approval')
        SMSCampaign.objects.update(scheduled_at=timezone.now() - timedelta(hours=6))
        admin = self.client_class()
        admin.force_login(CustomUser.objects.create_superuser(phone_number='09900009999', password='x'))
        do = '/admin/app/smscampaign/%d/do/' % link.campaign_id
        self.assertContains(admin.get('/admin/app/smscampaign/%d/change/' % link.campaign_id), 'name="send_now"')
        self.assertContains(admin.post(do, {'act': 'approve', 'sure': 'on'}, follow=True), 'گذشته است')
        sms_bulk.run()
        self.assertEqual((SMSCampaign.objects.get().status, self.api.sent()), ('approval', []))
        admin.post(do, {'act': 'approve', 'sure': 'on', 'send_now': 'on'})
        self.assertEqual((SMSCampaign.objects.get().status, SMSCampaign.objects.get().scheduled_at), ('queued', None))
        self.assertIn('همین حالا', FieldChangeLog.objects.get(object_type='sms', action='approve').new_value)
        sms_bulk.run()
        self.assertEqual(len(self.api.sent()), 1)

    def test_reject(self):
        """رد: چیزی نمی‌رود و سقف آزاد می‌شود."""
        link = self.make()
        self.submit(link)
        link.refresh_from_db()
        link.decide(False, by_label='مالک', note='متن مناسب نیست')
        sms_bulk.run()
        self.assertEqual(self.api.sent(), [])
        from field_marketing import sms
        self.assertEqual(sms.usage(self.a)['day'], 0)
        self.assertContains(self.client.get('/marketer/sms/%d/' % link.pk), 'متن مناسب نیست')

    def test_caps(self):
        """سقفِ روز و ماه روی مجموعِ ارسال‌ها؛ پیش‌نویس حساب نمی‌شود."""
        self.a.sms_daily_cap, self.a.sms_needs_approval = 4, False
        self.a.save()
        one, two = self.make(), self.make()
        self.assertEqual(self.submit(one), 'queued')
        self.assertEqual(self.submit(two), 'draft')
        self.a.sms_daily_cap, self.a.sms_monthly_cap = 100, 5
        self.a.save()
        self.assertEqual(self.submit(two), 'draft')
        self.a.sms_monthly_cap = 6
        self.a.save()
        self.assertEqual(self.submit(two), 'queued')

    def test_recheck_before_send(self):
        """بعد از تأیید: مشتریِ جابه‌جاشده و لغوکرده کنار می‌روند؛ خاموش‌شدنِ کلید ارسال را متوقف می‌کند."""
        self.a.sms_needs_approval = False
        self.a.save()
        link = self.make()
        self.submit(link)
        FieldCustomer.objects.filter(pk=self.mine[0].pk).update(claim_state='rejected')
        SMSOptOut.objects.create(phone=self.mine[1].phone)
        sms_bulk.run()
        self.assertEqual(self.api.sent()[0][2]['mobiles'], [self.mine[2].phone])
        link = self.make()
        self.submit(link)
        self.a.can_send_bulk_sms = False
        self.a.save()
        sms_bulk.run()
        link.campaign.refresh_from_db()
        self.assertEqual((link.campaign.status, len(self.api.sent())), ('paused', 1))

    def test_masked_phone_and_cancel(self):
        """بی‌اجازهٔ دیدنِ شماره، شماره ماسک است؛ لغو جلوی ارسال را می‌گیرد."""
        self.a.see_phone, self.a.sms_needs_approval = False, False
        self.a.save()
        self.assertNotContains(self.client.get('/marketer/sms/new/'), self.mine[0].phone)
        link = self.make()
        self.submit(link)
        self.assertNotContains(self.client.get('/marketer/sms/%d/' % link.pk), self.mine[0].phone)
        self.client.post('/marketer/sms/%d/cancel/' % link.pk)
        sms_bulk.run()
        self.assertEqual(self.api.sent(), [])
        self.assertEqual(set(link.campaign.recipients.values_list('state', flat=True)), {SMSRecipient.CANCELLED})

    def test_owner_switches_logged(self):
        """تغییرِ کلید و سقف در ادمین در دفترِ تغییرات می‌آید."""
        from field_marketing.admin import MARKETER_LOGGED
        for f in ('can_send_bulk_sms', 'sms_daily_cap', 'sms_monthly_cap', 'sms_needs_approval'):
            self.assertIn(f, MARKETER_LOGGED)
