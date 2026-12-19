"""آزمونِ «فیلترِ یکپارچه» ِ کنترل بازدید در پنلِ بازاریاب: فقط مشتری‌های خودِ بازاریاب با همان فیلترها، و لایهٔ پایه بدونِ آن.

با nm_insight ≥ ۱٫۲ (پلِ chagher_insight.scoped) آزمون‌های یکپارچه اجرا می‌شوند؛ روی venv ِ قدیمی‌تر رد می‌شوند و فقط آزمونِ لایهٔ پایه اجرا می‌شود."""
from datetime import timedelta
from unittest import mock, skipUnless

from django.utils import timezone

from field_marketing import analytics, attribution

from .base import FMTestCase


def _seed_activity(user, vid, path='/', clicks=3):
    """دادهٔ ساختگیِ «کنترل بازدید» برای یک کاربر: یک بازدیدکننده، یک نشست، بازدیدِ صفحه و چند کلیک."""
    from nm_insight.models import Event, Session, Visitor
    now = timezone.now() - timedelta(hours=2)
    v = Visitor.objects.create(vid=vid, user=user, first_seen=now, last_seen=now)
    s = Session.objects.create(sid=vid + 's', visitor=v, user=user, started_at=now, ended_at=now + timedelta(minutes=5), duration_s=300,
                               pageviews=1, entry_path=path, exit_path=path, platform='web')
    Event.objects.create(ts=now, visitor=v, session=s, user=user, type='pageview', path=path, vw=1280)
    for i in range(clicks):
        Event.objects.create(ts=now + timedelta(seconds=10 + i), visitor=v, session=s, user=user, type='click', path=path, x=3000 + i * 100, y=300,
                             vw=1280, vh=800, dh=2000, element='a.cta', name='شروع')
    return v


class UnifiedTests(FMTestCase):
    """پنلِ بازاریاب و فیلترِ یکپارچه."""

    def setUp(self):
        """دو بازاریاب، هر کدام یک مشتریِ ثبت‌نام‌کرده با بازدید؛ A وارد است."""
        super().setUp()
        self.a, self.b = self.make_marketer('fm_a'), self.make_marketer('fm_b')
        self.ua, self.ub = self.make_user('09900000801'), self.make_user('09900000802')
        self.ra, _ = attribution.claim(self.a, self.ua.phone_number, user=self.ua, source='link', created_by='system', new_signup=True)
        self.rb, _ = attribution.claim(self.b, self.ub.phone_number, user=self.ub, source='link', created_by='system', new_signup=True)
        self.ra.full_name, self.rb.full_name = 'مشتری‌الف', 'مشتری‌بِ‌محرمانه'
        self.ra.save()
        self.rb.save()
        _seed_activity(self.ua, 'fmunivisa')
        _seed_activity(self.ub, 'fmunivisb', clicks=7)
        self.login_marketer(self.a)

    def test_params_whitelist(self):
        """به بسته فقط بازه، مقایسه و ابعادِ نوار داده می‌شود؛ f_user/f_vis/export نه (دیوار را بازاریاب نمی‌تواند عوض کند)."""
        p = analytics.unified_params({'days': '7', 'cmp': 'prev', 'f_dev': 'pc', 'f_user': str(self.ub.pk), 'f_vis': '1', 'export': 'pdf'})
        self.assertEqual(p, {'days': '7', 'cmp': 'prev', 'f_dev': 'pc'})

    @skipUnless(analytics.unified_available(), 'nm_insight 1.2+ (scoped) نصب نیست')
    def test_unified_reports_only_my_customers(self):
        """گزارش‌ها: بلوکِ یکپارچه فقط مشتریِ خودم را دارد، حتی با f_user ِ مشتریِ بازاریابِ دیگر در نشانی."""
        r = self.client.get('/marketer/reports/', {'days': '30', 'f_user': self.ub.pk, 'cmp': 'prev'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'فقط مشتری‌های من')
        self.assertContains(r, 'مشتری‌الف')
        self.assertNotContains(r, 'محرمانه')
        uni = r.context['uni']
        self.assertEqual([c['pk'] for c in uni['customers']], [self.ra.pk])
        self.assertEqual(uni['summary']['kpis']['visits'], 1)

    @skipUnless(analytics.unified_available(), 'nm_insight 1.2+ (scoped) نصب نیست')
    def test_unified_customer_page_and_filters(self):
        """صفحهٔ مشتری: نوارِ فیلترِ یکپارچه (نوعِ دستگاه، صفحه …) و شاخص‌ها؛ فیلترِ ناجور (f_dev=bot) صفر می‌دهد نه خطا."""
        r = self.client.get('/marketer/customers/%d/' % self.ra.pk)
        self.assertEqual(r.status_code, 200)
        self.assertIsNotNone(r.context['uni'])
        self.assertContains(r, 'بازدید (نشست)')
        r2 = self.client.get('/marketer/customers/%d/' % self.ra.pk, {'f_dev': 'bot', 'days': '7'})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.context['uni']['summary']['kpis']['visits'], 0)

    @skipUnless(analytics.unified_available(), 'nm_insight 1.2+ (scoped) نصب نیست')
    def test_unified_heatmap_is_walled(self):
        """نقشهٔ حرارتیِ یکپارچه فقط کلیک‌های همین مشتری (۳ تا، نه ۷ ِ مشتریِ دیگر) با عرضِ قاب و بخش‌ها."""
        r = self.client.get('/marketer/customers/%d/heatmap/' % self.ra.pk, {'page': '/', 'days': '30'})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.context['unified'])
        self.assertEqual(r.context['hm']['total_clicks'], 3)
        self.assertIn('frame_w', r.context['data'])
        self.assertIn('nmi_hm=1', r.context['data']['frame'])

    def test_basic_fallback_without_unified(self):
        """بدونِ فیلترِ یکپارچه: جدولِ پایهٔ «مشتری‌های من» با نشستِ همین مشتری و بی‌نامِ مشتریِ دیگر."""
        with mock.patch.object(analytics, 'unified_available', return_value=False):
            r = self.client.get('/marketer/reports/')
            self.assertEqual(r.status_code, 200)
            self.assertIsNone(r.context['uni'])
            rows = r.context['basic']
            self.assertEqual([(x['pk'], x['sessions']) for x in rows], [(self.ra.pk, 1)])
            self.assertNotContains(r, 'محرمانه')
            h = self.client.get('/marketer/customers/%d/heatmap/' % self.ra.pk, {'page': '/'})
            self.assertEqual(h.status_code, 200)
            self.assertFalse(h.context['unified'])
            self.assertEqual(h.context['hm']['total_clicks'], 3)
