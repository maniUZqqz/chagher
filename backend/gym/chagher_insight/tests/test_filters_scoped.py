"""آزمونِ «فیلترِ یکپارچه» روی ادمینِ واقعیِ چغر (nm_insight ۱٫۲٫۰) و API ِ «فقط مشتری‌های من» برای پنلِ بازاریابِ میدانی.

درخواستِ مالک (۱۴۰۵/۰۹/۲۲): «چرا کلِ بخشِ «📈 کنترل بازدید و بازخورد مارکتینگ» به هم متصل و اصلاح نشده؟ مثلاً نقشهٔ حرارتی را باید با کاربر، دستگاه و
بخش‌های مختلفِ صفحه فیلتر کرد» و «بازاریاب فقط مشتری‌هایی را که خودش گرفته ببیند».
این فایل روی دنیای ساختگیِ test_all_entries (کاربرِ واقعیِ چغر، کمپین، خرید) می‌سنجد:
  ۱) هر ۳۳ ورودی با پارامترهای فیلتر باز می‌شود، نوارِ فیلتر دارد و هر عددِ data-n == ردیف‌های لینکش؛
  ۲) نقشهٔ حرارتی با «بخشِ صفحه»، دستهٔ عرض و کاربرِ چغر؛
  ۳) chagher_insight.scoped: فقط مشتری‌های داده‌شده، برچسبِ چغر، مشتریِ بی‌بازدید با صفر، بی‌نشانیِ ادمین؛
  ۴) قالب‌های عمومیِ چغر بخش‌های بی‌نام را با data-nmi-section نام‌گذاری کرده‌اند.
همهٔ داده‌ها ساختگی‌اند؛ هیچ پیامکی فرستاده نمی‌شود.
"""
import json
import os
from datetime import timedelta
from urllib.parse import urlencode

from django.conf import settings
from django.urls import reverse
from django.utils import timezone

from .test_all_entries import MODELS, REPORTS, seed_all_entries_world
from .test_marketing_links import MarketingAdminBase
from .test_seeded_counts import counted_links


class FilterSystemTests(MarketingAdminBase):
    """فیلترِ یکپارچه و API ِ دیوارکشی‌شده روی ادمینِ چغر."""

    def setUp(self):
        """دنیای کاملِ ساختگی + دو کلیکِ «بخش‌دار» (pricing روی موبایل، header روی رایانه) و یک اسکرول با بخش‌های رسیده روی /features/."""
        super().setUp()
        seed_all_entries_world(self)
        from nm_insight.models import Event
        t = timezone.now() - timedelta(hours=1)
        Event.objects.create(visitor=self.web, session=self.s_web, user=self.user, type='click', path='/features/', page=self.page, ts=t, x=4000, y=900,
                             vw=390, vh=700, dh=2400, element='button#buy', props={'sec': 'pricing', 'rg': 1})
        Event.objects.create(visitor=self.anon, session=self.s_anon, type='click', path='/features/', page=self.page, ts=t, x=1000, y=30,
                             vw=1366, vh=800, dh=2000, element='a#home', props={'sec': 'header'})
        Event.objects.create(visitor=self.web, session=self.s_web, user=self.user, type='scroll', path='/features/', page=self.page, ts=t, scroll_pct=50,
                             vw=390, dh=2400, props={'sr': ['header', 'hero', 'pricing']})

    def _get(self, url):
        """پاسخِ ۲۰۰ ِ یک صفحهٔ ادمین (با دنبال‌کردنِ تغییرمسیرِ «تنظیمات») و بی ?e=1 (پارامترِ نامعتبرِ جنگو)."""
        r = self.client.get(url, follow=True)
        self.assertEqual(r.status_code, 200, url)
        self.assertNotIn('e=1', r.request.get('QUERY_STRING', ''), url)
        return r

    def _mismatches(self, html):
        """[(url، عدد، ردیف‌ها)] برای لینک‌های data-n که با ردیف‌های فهرستِ مقصد جور نیستند، و شمارِ لینک‌های سنجیده."""
        bad, checked = [], 0
        for url, n in counted_links(html):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            cl = (getattr(r, 'context_data', None) or {}).get('cl')
            if cl is None:
                continue
            checked += 1
            if cl.result_count != n:
                bad.append((url, n, cl.result_count))
        return bad, checked

    def test_every_entry_opens_with_filters_has_the_bar_and_counts_equal_rows(self):
        """هر ۳۳ ورودی با «موبایل + ۳۶۵ روز + فقط انسان‌ها» (و صفحهٔ جزئیات با فیلترِ فهرستِ قبلی): ۲۰۰، نوارِ فیلتر، و هر data-n == ردیف‌ها."""
        q = 'f_dev=mobile&f_hb=h&days=365'
        total = 0
        for name in REPORTS + MODELS:
            r = self._get(reverse('admin:nm_insight_%s_changelist' % name) + '?' + q)
            html = r.content.decode()
            if name != 'insightsettings':
                self.assertIn('id="nmi-fbar"', html, name)
            bad, n = self._mismatches(html)
            self.assertEqual(bad, [], name)
            total += n
        detail = self._get(reverse('admin:nm_insight_campaignlink_change', args=[self.camp.pk]) + '?' + urlencode({'_changelist_filters': q}))
        self.assertIn('با همین فیلترها', detail.content.decode())
        bad, n = self._mismatches(detail.content.decode())
        self.assertEqual(bad, [])
        self.assertGreaterEqual(total + n, 20)

    def test_heatmap_by_page_section_width_and_chagher_user(self):
        """نقشهٔ حرارتیِ /features/: جدولِ بخش‌ها (pricing و header)، فیلترِ بخش، موبایل (قابِ ۳۹۰) و فقط کاربرِ چغر."""
        base = reverse('admin:nm_insight_heatmappage_changelist') + '?days=30&path=/features/'
        hm = self._get(base).context['hm']
        keys = {s['key']: s for s in hm['sections']}
        self.assertEqual((keys['pricing']['clicks'], keys['header']['clicks']), (1, 1))
        self.assertEqual(keys['pricing']['reach'], 1)
        self.assertEqual(self._get(base + '&f_sec=pricing').context['hm']['total_clicks'], 1)
        mob = self._get(base + '&f_wb=xs,sm').context['hm']
        self.assertEqual((mob['total_clicks'], mob['frame_w'], mob['rage']), (1, 390, 1))
        mine = self._get(base + '&f_user=%d' % self.user.pk).context['hm']
        self.assertEqual(mine['total_clicks'], 2)          # کلیکِ قدیمیِ «دکمهٔ شروع» + کلیکِ pricing ِ همین کاربر
        bad, n = self._mismatches(self._get(base).content.decode())
        self.assertEqual(bad, [])
        self.assertGreaterEqual(n, 5)

    def test_scoped_report_shows_only_the_marketers_customers(self):
        """chagher_insight.scoped: فقط مشتری‌های داده‌شده، با برچسبِ چغر؛ مشتریِ بی‌بازدید هم با صفر می‌آید؛ هیچ نشانیِ ادمین نیست."""
        from app.tests.utils import create_user
        from chagher_insight import scoped
        self.assertTrue(scoped.available())
        idle = create_user('09120000902')
        data = scoped.report([self.user.pk, idle.pk], {'days': '30'}, parts=('summary', 'customers', 'weekly', 'sessions', 'options'))
        self.assertTrue(data['available'])
        rows = {r['user_id']: r for r in data['customers']}
        self.assertEqual(set(rows), {self.user.pk, idle.pk})
        self.assertGreaterEqual(rows[self.user.pk]['sessions'], 1)
        self.assertEqual(rows[idle.pk]['sessions'], 0)
        self.assertIn(rows[self.user.pk]['label'], (self.user.phone_number, '%s•••%s' % (self.user.phone_number[:4], self.user.phone_number[-4:]),
                                                     'کاربر %s' % self.user.pk))
        self.assertNotIn('/admin/', json.dumps(data, ensure_ascii=False))
        vids = {s['user_id'] for s in data['sessions']}
        self.assertEqual(vids, {self.user.pk})                       # بازدیدکنندهٔ ناشناس و کاربرانِ دیگر هرگز
        none = scoped.report([], {'days': '30'})
        self.assertEqual(none['summary']['kpis']['visits'], 0)
        other = scoped.report([self.user.pk], {'days': '30', 'f_user': str(idle.pk + 1000)})
        self.assertEqual(other['summary']['kpis']['visits'], 0)       # فیلترِ کاربرِ دیگر از دیوار بیرون نمی‌رود
        hm = scoped.heatmap([self.user.pk], '/features/', {'days': '30'})
        self.assertEqual(hm['total_clicks'], 2)
        self.assertFalse(any(k.endswith('url') for k in hm))
        self.assertIn('error', scoped.heatmap([self.user.pk], 'https://evil.example/', {}))

    def test_public_templates_name_their_unnamed_sections(self):
        """صفحه‌های عمومیِ چغر بخش‌های بی‌نام را با data-nmi-section نام‌گذاری کرده‌اند (کلیکِ این بخش‌ها در نقشهٔ حرارتی «بی‌بخش» نمی‌ماند)."""
        base = os.path.join(str(settings.BASE_DIR), 'app', 'templates', 'app')
        for name, want in (('b2c_home.html', 4), ('features.html', 1), ('about.html', 1)):
            with open(os.path.join(base, name), encoding='utf-8') as fh:
                self.assertEqual(fh.read().count('data-nmi-section="'), want, name)
