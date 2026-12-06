"""دنیای ساختگیِ کامل روی ادمینِ چغر: هر عددِ لینک‌دار == ردیف‌های لینکش، و زنجیره‌هایی که روی سایتِ زنده خالی‌اند واقعاً کلیک می‌شوند (nm_insight ۱٫۱٫۶).

چرا هست: بازبینیِ مستقلِ ۱۴۰۵/۰۹/۱۵ نوشت «روی دادهٔ زندهٔ چغر ۰ آزمایش، ۰ خطای جاوااسکریپت، ۰ هشدار و یادآوری، ۰ ضبط، ۰ آمار روزانه و ۰ پرداختِ کمپین‌دار است؛
این زنجیره‌ها فقط روی رونوشتِ ساختگی ثابت شده‌اند». اینجا همان دنیای ساختگی (`seed_all_entries_world`) + کاربرِ واقعیِ چغر و پرداخت‌ها روی ادمینِ واقعیِ چغر ساخته می‌شود و
برای هر ۳۳ ورودی هر لینکِ دارای `data-n` باز می‌شود و تعدادِ ردیف‌هایش با عدد مقایسه می‌شود؛ سپس هر زنجیره (A/B، خطا، هشدار، یادآوری، ضبط، آمار روزانه، اجرای تحلیل)
از دو سو پیموده می‌شود و «رکوردِ مورد انتظار» در فهرستِ مقصد هست. همهٔ داده‌ها ساختگی‌اند؛ هیچ پیامکی ارسال نمی‌شود.
"""
import html as htmllib
import re

from django.urls import reverse

from .test_all_entries import MODELS, REPORTS, seed_all_entries_world
from .test_marketing_links import MarketingAdminBase

_A = re.compile(r'<a\b([^>]*)>', re.S)


def counted_links(html):
    """پیوندهای <a> که هم href و هم data-n دارند: [(href، n)] بدونِ تکرار (href از escape درآمده)."""
    out = []
    for attrs in _A.findall(html):
        h, n = re.search(r'href="([^"]*)"', attrs), re.search(r'data-n="(\d+)"', attrs)
        if h and n:
            item = (htmllib.unescape(h.group(1)), int(n.group(1)))
            if item not in out:
                out.append(item)
    return out


class SeededCountsTests(MarketingAdminBase):
    """MarketingAdminBase + دنیای کاملِ ساختگی؛ ادمینِ واقعیِ چغر با کاربرِ واقعیِ چغر و خریدهایش."""

    def setUp(self):
        """دنیای ساختگی را می‌سازد (seed_all_entries_world)."""
        super().setUp()
        seed_all_entries_world(self)

    def _html(self, url):
        """HTMLِ یک صفحهٔ ادمین (۲۰۰ لازم است؛ فقط «تنظیمات» تغییرمسیر دارد)."""
        r = self.client.get(url, follow=True)
        self.assertEqual(r.status_code, 200, url)
        return r.content.decode()

    def _rows(self, url):
        """تعدادِ ردیف‌های یک فهرستِ ادمین یا None برای صفحه‌ای که فهرستِ جنگو نیست."""
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200, url)
        cl = (getattr(r, 'context_data', None) or {}).get('cl')
        return None if cl is None else cl.result_count

    def _mismatches(self, html):
        """(ناهمخوانی‌ها [(url، n، ردیف‌ها)]، تعدادِ لینک‌های سنجیده‌شده) برای همهٔ لینک‌های data-n دارِ یک صفحه."""
        bad, checked = [], 0
        for url, n in counted_links(html):
            rows = self._rows(url)
            if rows is None:
                continue
            checked += 1
            if rows != n:
                bad.append((url, n, rows))
        return bad, checked

    def test_every_counted_link_in_the_33_entries_and_the_chagher_pages_matches_its_rows(self):
        """فهرست و جزئیاتِ هر ۳۳ ورودی، صفحهٔ کمپین، صفحهٔ کاربرِ چغر و فهرستِ خریدها: هر `data-n` == ردیف‌های لینک؛ دست‌کم ۴۰ لینک سنجیده می‌شود."""
        from django.apps import apps
        urls = [reverse('admin:nm_insight_%s_changelist' % n) for n in REPORTS + MODELS]
        for name in MODELS:
            obj = apps.get_model('nm_insight', name).objects.order_by('pk').first()
            urls.append(reverse('admin:nm_insight_%s_change' % name, args=[obj.pk]))
        urls += [reverse('admin:app_customuser_change', args=[self.user.pk]), reverse('admin:app_tokenpurchase_changelist'),
                 reverse('admin:app_tokenpurchase_change', args=[self.purchase.pk]), reverse('admin:app_customuser_changelist')]
        total, bad = 0, []
        for u in urls:
            b, c = self._mismatches(self._html(u))
            total += c
            bad += [(u,) + x for x in b]
        self.assertEqual(bad, [], 'عدد ≠ ردیف‌ها')
        self.assertGreaterEqual(total, 40, 'کم‌تر از ۴۰ لینکِ شمارش‌دار سنجیده شد (%s)' % total)

    def test_dashboard_links_match_rows_with_the_chagher_data(self):
        """داشبوردِ چغر (با نشست‌های وب و اپ): هر کارت و ردیف == ردیف‌های لینکش، هم بدونِ ربات‌ها هم با ربات‌ها."""
        base = reverse('admin:nm_insight_dashboardpage_changelist')
        for q in ('?days=30', '?days=30&bots=1', '?days=365'):
            bad, checked = self._mismatches(self._html(base + q))
            self.assertEqual(bad, [], q)
            self.assertGreaterEqual(checked, 8, q)

    # ---- زنجیره‌هایی که روی سایتِ زنده خالی‌اند ------------------------------------------------
    def test_ab_chain_experiment_to_people_and_back(self):
        """A/B: آزمایش ← نسخهٔ B ← افرادِ همان نسخه (فقط کاربرِ واردشده) ← و از بازدیدکننده به نسخه‌اش برمی‌گردیم."""
        page = self._html(reverse('admin:nm_insight_experiment_change', args=[self.exp.pk]))
        b_url = '/admin/nm_insight/visitor/?ab=cta%3AB'
        self.assertIn(b_url.replace('&', '&amp;'), page)
        ids = set(self.client.get(b_url).context['cl'].queryset.values_list('pk', flat=True))
        self.assertEqual(ids, {self.web.pk})
        v = self._html(reverse('admin:nm_insight_visitor_change', args=[self.web.pk]))
        self.assertIn('آزمایش دکمهٔ شروع', v)
        self.assertIn('ab=cta%3AB', v)

    def test_js_error_chain_error_session_visitor_user(self):
        """خطای جاوااسکریپت: خطا ← نشست‌ها {نشستِ وب} ← بازدیدکننده‌ها {وب}؛ برعکس از نشست به «خطای این نشست»."""
        err_url = reverse('admin:nm_insight_clienterror_change', args=[self.err.pk])
        page = self._html(err_url)
        sess = '/admin/nm_insight/session/?js_errors__id__exact=%d' % self.err.pk
        self.assertIn(sess, page)
        self.assertEqual(set(self.client.get(sess).context['cl'].queryset.values_list('pk', flat=True)), {self.s_web.pk})
        vis = '/admin/nm_insight/visitor/?err=%d' % self.err.pk
        self.assertEqual(set(self.client.get(vis).context['cl'].queryset.values_list('pk', flat=True)), {self.web.pk})
        back = self._html(reverse('admin:nm_insight_session_change', args=[self.s_web.pk]))
        self.assertIn('/admin/nm_insight/clienterror/%d/change/' % self.err.pk, back)

    def test_alert_chain_rule_log_data(self):
        """هشدار: قانون ← سابقه {هشدار} ← «چه شد؟» (فهرستِ نشست‌های همان بازه، ۲۰۰) و از هشدار به قانون."""
        from nm_insight.models import AlertLog
        log = AlertLog.objects.order_by('pk').first()
        rule_page = self._html(reverse('admin:nm_insight_alertrule_change', args=[log.rule_id]))
        self.assertIn('/admin/nm_insight/alertlog/?rule__id__exact=%d' % log.rule_id, rule_page)
        self.assertEqual(self._rows('/admin/nm_insight/alertlog/?rule__id__exact=%d' % log.rule_id), 1)
        log_page = self._html(reverse('admin:nm_insight_alertlog_change', args=[log.pk]))
        self.assertIn('/admin/nm_insight/alertrule/%d/change/' % log.rule_id, log_page)
        target = [h for h in re.findall(r'href="(/admin/nm_insight/session/\?[^"]*started_at__gte[^"]*)"', log_page)]
        self.assertTrue(target, 'لینکِ «آنچه باعثِ هشدار شد» نیست')
        self.assertIsNotNone(self._rows(htmllib.unescape(target[0])))

    def test_reminder_chain_rule_log_cart_user(self):
        """یادآوری: قانون ← سابقه ← سبد (رویدادِ افزودن) و کاربر؛ شمارِ «آزمایشی» == ردیف‌ها."""
        from nm_insight.models import ReminderLog
        rl = ReminderLog.objects.order_by('pk').first()
        rule_page = self._html(reverse('admin:nm_insight_cartreminderrule_change', args=[rl.rule_id]))
        link = '/admin/nm_insight/reminderlog/?rule__id__exact=%d&status__exact=dry' % rl.rule_id
        self.assertIn(link.replace('&', '&amp;'), rule_page)
        self.assertEqual(self._rows(link), 1)
        log_page = self._html(reverse('admin:nm_insight_reminderlog_change', args=[rl.pk]))
        self.assertIn('/admin/nm_insight/event/%d/change/' % rl.cart_event_id, log_page)
        self.assertIn(reverse('admin:app_customuser_change', args=[self.user.pk]), log_page)

    def test_replay_chain_session_chunk_player(self):
        """ضبط: نشست ← پخش؛ بخشِ ضبط ← نشست و بازدیدکننده‌اش؛ پخش‌کننده با ?session= ۲۰۰ می‌دهد."""
        from nm_insight.models import ReplayChunk
        chunk = ReplayChunk.objects.order_by('pk').first()
        page = self._html(reverse('admin:nm_insight_replaychunk_change', args=[chunk.pk]))
        self.assertIn('/admin/nm_insight/replaypage/?session=%d' % chunk.session_id, page)
        self.assertEqual(self.client.get('/admin/nm_insight/replaypage/?session=%d' % chunk.session_id).status_code, 200)
        sess = self._html(reverse('admin:nm_insight_session_change', args=[chunk.session_id]))
        self.assertIn('/admin/nm_insight/replaypage/?session=%d' % chunk.session_id, sess)

    def test_daily_stat_and_analysis_run_chains(self):
        """آمار روزانه ← رویدادهای همان روز/نشست‌ها/داشبورد؛ اجرای تحلیل ← افرادش {بازدیدکنندهٔ وب}؛ عنوان‌ها فارسی و تاریخ شمسی."""
        from nm_insight.models import DailyStat
        ds = DailyStat.objects.order_by('pk').first()
        page = self._html(reverse('admin:nm_insight_dailystat_change', args=[ds.pk]))
        self.assertIn('ts__date=%s' % ds.date.isoformat(), page)
        self.assertNotIn('object (', page)
        lst = self._html(reverse('admin:nm_insight_dailystat_changelist'))
        self.assertRegex(lst, r'field-date_fa[^>]*>\s*(?:<a[^>]*>)?\s*۱۴\d\d/')
        run_page = self._html(reverse('admin:nm_insight_analysisrun_change', args=[self.run.pk]))
        self.assertNotIn('object (', run_page)
        people = '/admin/nm_insight/visitor/?analysis_run__id__exact=%d' % self.run.pk
        self.assertIn(people, run_page)
        self.assertEqual(set(self.client.get(people).context['cl'].queryset.values_list('pk', flat=True)), {self.web.pk})

    def test_no_english_default_titles_anywhere(self):
        """هیچ صفحهٔ ورودیِ منو یا کاربر/خرید عنوان یا breadcrumbِ «X object (1)» ندارد."""
        from django.apps import apps
        for name in MODELS:
            obj = apps.get_model('nm_insight', name).objects.order_by('pk').first()
            self.assertNotIn('object (', str(obj), name)
            html = self._html(reverse('admin:nm_insight_%s_change' % name, args=[obj.pk]))
            self.assertIsNone(re.search(r'\bobject \(\d+\)', html), name)
