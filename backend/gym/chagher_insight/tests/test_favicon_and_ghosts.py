"""آزمونِ ۱٫۱٫۵: `/favicon.ico` ریدایرکتِ دائمی به لوگوی سایت است (ثبت نمی‌شود)، و بارِ اولِ ردیاب (نامزدِ `nv=1` یا ردیابِ قدیمیِ بی‌شناسه) با اثرانگشتِ کوکی‌نگه‌دار هم یک بازدیدکننده می‌سازد، نه شبح.

نخِ اول: `GET /favicon.ico` ریدایرکتِ دائمی به لوگوی موجودِ سایت است (در سمتِ کلاینت بدونِ خطای کنسول) و ثبتِ بازدید نمی‌شود (مسیر در EXCLUDE_PREFIXES است).
نخِ دوم (همان باگِ گزارش‌شده در سایتِ زنده): وقتی اثرانگشتِ مرورگر «کوکی‌نگه‌دار» ثبت شده، `/insight/x` و `/insight/b` یک بارِ اولِ بی‌شناسه باید یک بازدیدکننده باشند؛
و ردیابِ ۱٫۱٫۵ شناسه را خودش می‌سازد (`nv`).
"""
import json

from .base import CHROME_UA, InsightCase, REAL_IP


class FaviconTests(InsightCase):
    """/favicon.ico."""

    def test_favicon_redirects_to_the_site_logo_and_is_not_recorded(self):
        """ریدایرکتِ دائمی (۳۰۱) به `/static/img/logo.webp`؛ هیچ رکوردِ بازدیدی در صف نمی‌گذارد."""
        r = self.client.get('/favicon.ico', HTTP_X_REAL_IP=REAL_IP, HTTP_USER_AGENT=CHROME_UA)
        self.assertEqual(r.status_code, 301)
        self.assertEqual(r['Location'], '/static/img/logo.webp')
        from nm_insight.store import get_store
        st = get_store()
        st.drain()
        self.assertEqual(st.pop_batch(100), [])


class FirstVisitGhostTests(InsightCase):
    """بارِ اولِ ردیاب: یک بازدیدکننده."""

    def _post(self, path, body):
        """یک POSTِ ردیاب از «مرورگرِ تازه» (بی‌کوکی) پشتِ nginx."""
        return self.client.__class__().post('/insight/' + path, data=json.dumps(body), content_type='text/plain',
                                            HTTP_X_REAL_IP=REAL_IP, HTTP_USER_AGENT=CHROME_UA, HTTP_ACCEPT_LANGUAGE='fa')

    def test_candidate_id_of_the_tracker_is_shared_by_x_and_b_even_for_a_cookie_keeper_fingerprint(self):
        """نخِ اصلی: اثرانگشتِ «کوکی‌نگه‌دار» + نامزدِ ردیاب ⇒ هر دو درخواست همان نامزد را می‌گیرند (۱٫۱٫۴ دو شناسه می‌ساخت)."""
        from nm_insight.store import get_store
        for _ in range(2):                                           # بازدیدکنندهٔ دیگری با همین اثرانگشت که کوکی نگه می‌دارد
            self.client.get('/', HTTP_X_REAL_IP=REAL_IP, HTTP_USER_AGENT=CHROME_UA, HTTP_ACCEPT_LANGUAGE='fa', HTTP_ACCEPT='text/html')
        get_store().drain()
        cand = 'c' * 32
        rx = self._post('x', {'p': '/', 'vid': cand, 'nv': 1})
        rb = self._post('b', {'ev': [{'t': 'pageview', 'p': '/'}], 'p': '/', 'hb': 1, 'vid': cand, 'nv': 1})
        self.assertEqual(json.loads(rx.content)['v'], cand)
        self.assertEqual(rb['X-Nmi-Vid'], cand)

    def test_old_tracker_without_an_id_also_gets_one_visitor(self):
        """ردیابِ قدیمیِ کش‌شده (بی‌شناسه): «ادعای بارِ اول» دو درخواستِ همزمان را یکی می‌کند."""
        from nm_insight.store import get_store
        for _ in range(2):
            self.client.get('/', HTTP_X_REAL_IP=REAL_IP, HTTP_USER_AGENT=CHROME_UA, HTTP_ACCEPT_LANGUAGE='fa', HTTP_ACCEPT='text/html')
        get_store().drain()
        rx = self._post('x', {'p': '/'})
        rb = self._post('b', {'ev': [], 'p': '/', 'hb': 1})
        self.assertTrue(json.loads(rx.content)['v'])
        self.assertEqual(json.loads(rx.content)['v'], rb['X-Nmi-Vid'])
