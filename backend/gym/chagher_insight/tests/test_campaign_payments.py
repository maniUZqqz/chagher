"""صفحهٔ کمپین ⇄ پرداخت‌ها (nm_insight ۱٫۱٫۶): هر لینکِ سفارش/رسید/پرداختِ صفحهٔ کمپین فقط خریدارانِ «همین» کمپین را می‌آورد و عدد == ردیف‌ها.

ایرادِ بازبینیِ مستقل (۱۴۰۵/۰۹/۱۵): «پرداختِ موفق ۱» به `?status__exact=paid` لینک می‌داد که پرداختِ همهٔ خریداران (۲ ردیف) را نشان می‌داد و لینکِ «سفارش (هر وضعیت)»
هیچ فیلتری نداشت. اکنون هر لینک `?buyer_campaign=<کمپین>` (+ وضعیت) است و عدد با همان تعریفِ فیلتر شمرده می‌شود (`conversions.campaign_buyer_ids`).
همهٔ داده‌ها ساختگی‌اند (شمارهٔ تلفن‌های 0912000xxxx).
"""
import html as htmllib
import re
from decimal import Decimal
from unittest import mock

from django.urls import reverse
from django.utils import timezone

from app.models import TokenPurchase
from app.tests.utils import create_user

from .. import conversions
from .test_marketing_links import MarketingAdminBase

LIST = 'admin:app_tokenpurchase_changelist'


def _buy(user, status, price=100000):
    """یک خریدِ توکنِ ساختگی با وضعیتِ داده‌شده برای user."""
    return TokenPurchase.objects.create(user=user, token_amount=10, original_price=Decimal(price), final_price=Decimal(price), status=status, payment_method='card')


class CampaignPaymentLinksTests(MarketingAdminBase):
    """دنیای MarketingAdminBase (کمپین الف، یک خریدارِ پرداخت‌شده و یک رسیدِ منتظر) + کمپین ب و خریدارانِ دیگر که نباید در شمارِ کمپین الف بیایند."""

    def setUp(self):
        """کمپین ب، کاربری که فقط «آخرین» کمپینش الف است، کاربری با دو دستگاهِ هر دو از الف (join تکراری)، و خریدارِ بدونِ بازدید را می‌سازد."""
        super().setUp()
        from nm_insight.models import CampaignLink, Visitor
        self.camp_b = CampaignLink.objects.get(slug='camp-b')                  # از مثال‌های chagher_insight_setup
        self.u_last = create_user('09120000911')             # اولین کمپینش ب، آخرینش الف ⇒ خریدارِ ب است نه الف
        Visitor.objects.create(vid='l' * 32, user=self.u_last, user_label='x', first_campaign=self.camp_b, last_campaign=self.camp, platform='web', sessions_count=1)
        _buy(self.u_last, 'paid', 50000)
        self.u_two = create_user('09120000912')              # دو دستگاه هر دو با اولین کمپینِ الف ⇒ هر خرید فقط یک بار شمرده شود
        for i in (1, 2):
            Visitor.objects.create(vid='t%d' % i + '0' * 30, user=self.u_two, user_label='x', first_campaign=self.camp, last_campaign=self.camp, platform='web', sessions_count=1)
        _buy(self.u_two, 'paid', 70000)
        _buy(self.u_two, 'pending', 70000)
        self.u_free = create_user('09120000913')             # بدونِ هیچ بازدیدی
        _buy(self.u_free, 'paid', 90000)

    def rows(self, camp=None):
        """ردیف‌های قلابِ تبدیل‌های کمپین به‌صورتِ {برچسب: ردیف}."""
        camp = camp or self.camp
        from nm_insight import related
        p = related.campaign_performance(camp, days=30)
        return {r['label']: r for r in p['extra']['rows']}

    def test_each_payment_row_counts_only_this_campaigns_buyers(self):
        """کمپین الف: خریدارانش self.user (۲ خرید: پرداخت‌شده و رسید) و u_two (۲ خرید) ⇒ ۴ سفارش، ۱ رسید، ۲ پرداخت؛ کمپین ب فقط خریدِ u_last را دارد."""
        r = self.rows()
        self.assertEqual(r['سفارشِ توکنِ خریدارانِ این کمپین (هر وضعیت)']['n'], 4)
        self.assertEqual(r['رسیدِ کارت‌به‌کارتِ منتظرِ تأییدِ خریدارانِ این کمپین']['n'], 1)
        self.assertEqual(r['پرداختِ موفقِ خریدارانِ این کمپین (تعداد)']['n'], 2)
        self.assertIn('۲۷۰٬۰۰۰', r['مبلغِ پرداخت‌های موفقِ خریدارانِ این کمپین']['value'].replace(',', '٬'))          # ۲۰۰۰۰۰ + ۷۰۰۰۰
        b = self.rows(self.camp_b)
        self.assertEqual(b['سفارشِ توکنِ خریدارانِ این کمپین (هر وضعیت)']['n'], 1)
        self.assertEqual(b['پرداختِ موفقِ خریدارانِ این کمپین (تعداد)']['n'], 1)

    def test_every_payment_link_opens_exactly_n_rows(self):
        """هر ردیفِ دارای لینک و `n`: لینک باز می‌شود و تعدادِ ردیف‌های فهرستِ خرید برابرِ عددِ ردیف است (دقیقاً ایرادِ «برچسب ۱، فهرست ۲»)."""
        checked = 0
        for camp in (self.camp, self.camp_b):
            for label, row in self.rows(camp).items():
                if not row.get('url') or row.get('n') is None or '/tokenpurchase/' not in row['url']:
                    continue
                self.assertIn('buyer_campaign=%d' % camp.pk, row['url'], label)
                r = self.client.get(row['url'])
                self.assertEqual(r.status_code, 200, row['url'])
                self.assertEqual(r.context['cl'].result_count, row['n'], '%s: عدد %s ≠ ردیف‌ها %s (%s)' % (label, row['n'], r.context['cl'].result_count, row['url']))
                checked += 1
        self.assertGreaterEqual(checked, 5)

    def test_campaign_page_html_has_no_unscoped_payment_link(self):
        """در صفحهٔ کمپین هیچ لینکی به فهرستِ خریدِ بی‌فیلترِ کمپین (`/tokenpurchase/` یا `?status__exact=paid` تنها) نیست و هر لینکِ خرید `data-n` دارد."""
        full = self.client.get(reverse('admin:nm_insight_campaignlink_change', args=[self.camp.pk])).content.decode()
        html = full.split('تبدیل‌های واقعیِ پروژه')[1].split('<h4>')[0]              # فقط جدولِ «تبدیل‌های واقعیِ پروژه» (نه منوی کناریِ ادمین که به همهٔ فهرست‌ها لینک دارد)
        purchase_links = [htmllib.unescape(h) for h in re.findall(r'href="(/admin/app/tokenpurchase/[^"]*)"', html)]
        self.assertGreaterEqual(len(purchase_links), 3)
        for h in purchase_links:
            self.assertIn('buyer_campaign=%d' % self.camp.pk, h)
        for m in re.finditer(r'<a href="(/admin/app/tokenpurchase/[^"]*)"([^>]*)>', html):
            self.assertIn('data-n="', m.group(2), m.group(1))

    def test_purchase_filter_and_campaign_rows_share_one_definition(self):
        """فیلترِ `buyer_campaign` همان مجموعهٔ `campaign_buyer_ids` است: برای هر دو کمپین، خریدهای فیلتر == خریدهای کاربرانِ آن زیرپرسش (بدونِ تکرار با دو دستگاه)."""
        for camp in (self.camp, self.camp_b):
            via_filter = set(self.client.get(reverse(LIST) + '?buyer_campaign=%d' % camp.pk).context['cl'].queryset.values_list('pk', flat=True))
            direct = set(TokenPurchase.objects.filter(user_id__in=conversions.campaign_buyer_ids(camp.pk)).values_list('pk', flat=True))
            self.assertEqual(via_filter, direct)
        self.assertEqual(self.client.get(reverse(LIST) + '?buyer_campaign=%d' % self.camp.pk).context['cl'].result_count, 4)
        self.assertEqual(self.client.get(reverse(LIST) + '?buyer_campaign=%d&status__exact=paid' % self.camp.pk).context['cl'].result_count, 2)

    def test_old_unscoped_paid_link_would_have_been_wrong(self):
        """خودِ ایرادِ بازبین: فهرستِ `?status__exact=paid` بی‌فیلتر ۴ پرداخت دارد (همهٔ خریداران)، ولی «پرداختِ موفقِ این کمپین» ۲ است؛ لینکِ تازه ۲ ردیف می‌آورد."""
        self.assertEqual(self.client.get(reverse(LIST) + '?status__exact=paid').context['cl'].result_count, 4)
        row = self.rows()['پرداختِ موفقِ خریدارانِ این کمپین (تعداد)']
        self.assertEqual((row['n'], self.client.get(row['url']).context['cl'].result_count), (2, 2))

    def test_user_rows_have_n_and_open_the_same_users(self):
        """ردیف‌های «کاربرِ آمده از کمپین» و «ثبت‌نامِ جدید» هم `n` دارند و لینکشان همان تعداد کاربر می‌آورد."""
        for label in ('کاربرِ چغر که از این کمپین آمده (ثبت‌نام‌شده یا واردشده)', 'ثبت‌نامِ جدید پس از اولین کلیکِ کمپین'):
            row = self.rows()[label]
            self.assertTrue(row['url'] and row['n'] >= 1, label)
            self.assertEqual(self.client.get(row['url']).context['cl'].result_count, row['n'], label)

    def test_huge_user_lists_fall_back_to_the_campaign_filter_without_n(self):
        """اگر شناسه‌ها از MAX_ID_LINK بیشتر شوند (نشانیِ بلند را nginx رد می‌کند) لینک به فیلترِ «از کدام کمپین آمده» می‌رود و `n` ندارد (تعریفش با شمارِ ردیف فرق دارد)."""
        with mock.patch.object(conversions, 'MAX_ID_LINK', 0):
            rows = self.rows()
        key = [k for k in rows if k.startswith('کاربرِ چغر که از این کمپین آمده')][0]
        self.assertIn('mkt_campaign=%d' % self.camp.pk, rows[key]['url'])
        self.assertIsNone(rows[key]['n'])
        self.assertEqual(self.client.get(rows[key]['url']).status_code, 200)

    def test_zero_buyers_gives_text_without_links(self):
        """کمپینِ بی‌خریدار: ردیف‌ها «۰» و بدونِ لینک‌اند (نه لینکِ بی‌فیلتر)."""
        from nm_insight.models import CampaignLink
        empty = CampaignLink.objects.get(slug='camp-qr')                      # مثالِ بی‌خریدار و بی‌بازدید
        rows = self.rows(empty)
        for label in ('سفارشِ توکنِ خریدارانِ این کمپین (هر وضعیت)', 'پرداختِ موفقِ خریدارانِ این کمپین (تعداد)'):
            self.assertEqual((rows[label]['value'], rows[label]['url'], rows[label]['n']), ('۰', None, 0))

    def test_check_counts_command_walks_the_real_admin_with_campaign_buyers(self):
        """فرمانِ `nm_insight_check_counts` (nm_insight ۱٫۱٫۷) روی ادمینِ واقعیِ چغر با خریدارانِ دو کمپین هیچ ناهمخوانی نمی‌بیند و لینک‌های پرداختِ کمپین را هم می‌سنجد.

        این همان بازبینی است که بعد از اولین خریدِ واقعیِ کمپین‌دار روی سایتِ زنده زده می‌شود: صفحهٔ هر دو کمپین باز می‌شود و هر لینکِ `?buyer_campaign=` با `data-n` سنجیده می‌شود."""
        from io import StringIO
        from django.core.management import call_command
        from nm_insight import countcheck
        seen = []
        real = countcheck.rows_of

        def spy(url, user, cache=None):
            """هر نشانی را که بازبین باز می‌کند ثبت می‌کند و نتیجه را از `rows_of` ِ واقعی می‌گیرد."""
            seen.append(url)
            return real(url, user, cache)
        out = StringIO()
        with mock.patch.object(countcheck, 'rows_of', spy):
            call_command('nm_insight_check_counts', '--days', '30', stdout=out)
        text = out.getvalue()
        self.assertIn('ناهمخوانی: 0', text, text[-600:])
        self.assertIn('همه‌چیز یکی است', text)
        pay = [u for u in seen if '/tokenpurchase/' in u and 'buyer_campaign=%d' % self.camp.pk in u]
        self.assertGreaterEqual(len(pay), 3, 'لینک‌های پرداختِ کمپین الف باید سنجیده شده باشند: %s' % seen[-8:])

