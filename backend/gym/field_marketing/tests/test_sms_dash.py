"""آزمون‌های داشبوردِ پیامکِ بازاریاب (chgsmsdash): فقط دادهٔ خودش، ۴۰۴ برای دیگران، کلیدِ دیدنِ اعتبار، ماسکِ شمارهٔ غیرمشتری، عدد == ردیف‌ها."""
import re
from datetime import timedelta
from decimal import Decimal
from html import unescape

from django.utils import timezone

from app.models_sms import SMSCampaign, SMSOptOut, SMSRecipient, SMSSettings
from app.tests.fake_smsir import FAKE_KEY
from app.tests.test_sms_dash import FA, row_count
from field_marketing.models import FieldCustomer, MarketerSMS

from .base import FMTestCase


class MarketerDashboardTests(FMTestCase):
    """دو بازاریاب با ارسال‌های خودشان."""

    def setUp(self):
        """برای هر بازاریاب یک ارسال با همهٔ نتیجه‌ها، و یک ارسالِ ردشده برای اولی."""
        super().setUp()
        st = SMSSettings.get_solo()
        st.set_api_key(FAKE_KEY)
        st.credit, st.credit_at, st.line_number, st.bulk_method = Decimal('4321'), timezone.now(), 3000777, 'smsir'
        st.save()
        self.a, self.b = self.make_marketer('fm_a', can_send_bulk_sms=True), self.make_marketer('fm_b', can_send_bulk_sms=True)
        self.links = {}
        for base, m in ((1000, self.a), (2000, self.b)):
            c = SMSCampaign.objects.create(title='ارسالِ %s' % m.username, text='x', status='done', submitted_at=timezone.now())
            self.links[m.pk] = MarketerSMS.objects.create(marketer=m, campaign=c)
            for i, s in enumerate(('delivered', 'delivered', 'failed', 'blacklist', 'sent', 'uncertain')):
                phone = '0990%07d' % (base + i)
                if i:                                       # اولی دیگر مشتریِ او نیست
                    FieldCustomer.objects.create(marketer=m, full_name='مشتری %d' % (base + i), phone=phone)
                SMSRecipient.objects.create(campaign=c, phone=phone, name='مشتری %d' % (base + i), state=s, cost=1, sent_at=timezone.now() - timedelta(minutes=5 + i))
        c = SMSCampaign.objects.create(title='ردشده', text='x', status='rejected')
        MarketerSMS.objects.create(marketer=self.a, campaign=c, owner_note='متن مناسب نیست')
        SMSOptOut.objects.create(phone='09900001005')
        self.login_marketer(self.a)

    def test_only_own_data(self):
        """هیچ نشانی از بازاریابِ دیگر، کلید یا خطِ حساب نیست؛ دلیلِ رد دیده می‌شود."""
        pages = ['/marketer/sms/', '/marketer/sms/rows/?period=all', '/marketer/sms/rows/?period=all&marketer=%d' % self.b.pk, '/marketer/sms/people/']
        for u in pages:
            html = self.client.get(u).content.decode()
            self.assertNotIn('fm_b', html)
            self.assertNotIn('09900002', html)
            self.assertNotIn(FAKE_KEY[-4:], html)
            self.assertNotIn('3000777', html)
        html = self.client.get('/marketer/sms/').content.decode()
        self.assertIn('متن مناسب نیست', html)
        self.assertEqual(row_count(self.client.get(pages[2]).content.decode()), 6)

    def test_other_is_404(self):
        """ارسالِ بازاریابِ دیگر یا ناموجود در ردیف‌ها ۴۰۴؛ صفحهٔ خودش باز است؛ بی‌ورود به صفحهٔ ورود."""
        mine, other = self.links[self.a.pk], self.links[self.b.pk]
        self.assertEqual(self.client.get('/marketer/sms/rows/?period=all&campaign=%d' % mine.campaign_id).status_code, 200)
        for x in (other.campaign_id, 999999, 'x', '0'):
            self.assertEqual(self.client.get('/marketer/sms/rows/?campaign=%s' % x).status_code, 404, x)
        self.assertEqual(self.client.get('/marketer/sms/%d/' % other.pk).status_code, 404)
        self.assertEqual(self.client_class().get('/marketer/sms/rows/').status_code, 302)

    def test_credit_switch(self):
        """پیش‌فرض روشن؛ خاموش ⇒ عددِ اعتبار در صفحه نیست."""
        self.assertTrue(self.a.see_sms_credit)
        self.assertContains(self.client.get('/marketer/sms/'), '۴٬۳۲۱')
        self.a.see_sms_credit = False
        self.a.save()
        r = self.client.get('/marketer/sms/')
        self.assertNotContains(r, '۴٬۳۲۱')
        self.assertNotContains(r, 'اعتبارِ حسابِ پیامک')

    def test_phone_masking(self):
        """شمارهٔ کامل فقط برای مشتریِ فعلیِ خودش و با اجازهٔ see_phone؛ در ردیف‌ها و صفحهٔ پیامک."""
        urls = ('/marketer/sms/rows/?period=all', '/marketer/sms/%d/' % self.links[self.a.pk].pk)
        for u in urls:
            r = self.client.get(u)
            self.assertNotContains(r, '09900001000')
            self.assertContains(r, '09900001001')
        self.a.see_phone = False
        self.a.save()
        for u in urls + ('/marketer/sms/people/?show=in', '/marketer/sms/people/?show=out'):
            self.assertNotContains(self.client.get(u), '0990000100')

    def test_people(self):
        """مشتری‌هایی که می‌گیرند و نمی‌خواهند با عددِ کارت یکی‌اند."""
        self.assertContains(self.client.get('/marketer/sms/people/?show=in'), '<p class="q">۴ نفر</p>', html=True)
        self.assertContains(self.client.get('/marketer/sms/people/?show=out'), '09900001005')
        self.assertContains(self.client.get('/marketer/sms/'), '<b>۴</b> نفر', html=False)

    def test_numbers_equal_rows(self):
        """هر عددِ پیونددارِ داشبوردش همان تعداد ردیف دارد."""
        for period in ('today', '7', '30', '90', 'all', 'zz'):
            html = self.client.get('/marketer/sms/?period=' + period).content.decode()
            links = re.findall(r'<div class="sd-tile"><b><a href="(/marketer/sms/rows/[^"]+)">([۰-۹٬]+)</a></b><span>(?!هزینه)', html)
            links += re.findall(r'<a href="(/marketer/sms/rows/[^"]+)"><i class="k b-\w+"></i>[^<]*? ([۰-۹٬]+)</a>', html)
            self.assertGreater(len(links), 9)
            for href, n in links:
                self.assertEqual(row_count(self.client.get(unescape(href)).content.decode()), int(n.replace('٬', '').translate(FA)), href)

    def test_owner_field(self):
        """کلیدِ تازه در صفحهٔ ادمینِ بازاریاب هست."""
        from app.models import CustomUser
        c = self.client_class()
        c.force_login(CustomUser.objects.create_superuser(phone_number='09900009999', password='x'))
        self.assertContains(c.get('/admin/field_marketing/fieldmarketer/%d/change/' % self.a.pk), 'اعتبارِ حسابِ پیامک را ببیند')
