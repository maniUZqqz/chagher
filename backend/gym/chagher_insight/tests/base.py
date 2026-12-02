"""کلاسِ پایهٔ آزمون‌های chagher_insight: صفِ درون‌پروسه‌ایِ nm_insight (بدونِ ردیس)، هدرِ X-Real-IP مثلِ nginx و ابزارهای خواندنِ صف.

چرا X-Real-IP: درخواستِ بی‌هدرِ nginx از 127.0.0.1 «درخواستِ محلی» حساب می‌شود و عمداً ثبت نمی‌شود (identity.is_local_probe)؛
آزمونی که می‌خواهد ثبت را ببیند باید مثلِ درخواستِ واقعی از nginx بیاید.
"""
import json
import shutil
import tempfile

from django.conf import settings
from django.core.cache import cache
from django.test import override_settings

from app.tests.utils import BaseAPITestCase

REAL_IP = '203.0.113.7'
DART_UA = 'Dart/3.4 (dart:io)'
CHROME_UA = ('Mozilla/5.0 (Linux; Android 14; SM-A546B) AppleWebKit/537.36 (KHTML, like Gecko) '
             'Chrome/124.0.0.0 Mobile Safari/537.36')


def reset_insight_state():
    """حافظه‌های درون‌پروسه‌ایِ nm_insight (صف، تنظیمِ اجرایی، کش‌ها) را پاک می‌کند تا آزمون‌ها به هم نریزند."""
    from nm_insight import experiments, flusher, geoip, runtime, store, views
    store.reset_store()
    runtime.reset()
    experiments.reset_cache()
    views._LINK_CACHE.clear()
    geoip.reset()
    flusher.reset_caches()
    cache.clear()


class InsightCase(BaseAPITestCase):
    """پایهٔ همهٔ آزمون‌ها: صفِ حافظه، کلاینتِ اپِ دارت پشتِ «nginx»."""

    @classmethod
    def setUpClass(cls):
        """MEDIA_ROOT و PRIVATE_MEDIA_ROOT را به پوشه‌های موقت می‌برد (رسیدِ آزمایشی هرگز در private_media ِ واقعی نمی‌نشیند)."""
        cls._media_dirs = [tempfile.mkdtemp(prefix='chg-insight-media-'), tempfile.mkdtemp(prefix='chg-insight-private-')]
        cls._media_override = override_settings(MEDIA_ROOT=cls._media_dirs[0], PRIVATE_MEDIA_ROOT=cls._media_dirs[1])
        cls._media_override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        """پوشه‌های موقت را پاک می‌کند."""
        super().tearDownClass()
        cls._media_override.disable()
        for d in cls._media_dirs:
            shutil.rmtree(d, ignore_errors=True)

    def setUp(self):
        """تنظیماتِ nm_insight را درون‌پروسه‌ای می‌کند و هدرهای پیش‌فرضِ کلاینت (آی‌پیِ واقعی، User-Agent دارت) را می‌گذارد."""
        super().setUp()
        ov = override_settings(NM_INSIGHT=dict(settings.NM_INSIGHT, REDIS_URL=None, ASYNC_PUSH=False,
                                               FLUSH_THREAD=False, KEY_PREFIX='chgtest:'))
        ov.enable()
        self.addCleanup(ov.disable)
        reset_insight_state()
        self.addCleanup(reset_insight_state)
        self.client.defaults.update(HTTP_X_REAL_IP=REAL_IP, HTTP_USER_AGENT=DART_UA)

    def queued(self, kind='ev'):
        """همهٔ رکوردهای صفِ nm_insight را برمی‌دارد و (فقط نوعِ kind) به‌صورتِ فهرستِ دیکشنری برمی‌گرداند؛ صف خالی می‌شود."""
        from nm_insight.store import get_store
        recs = [json.loads(x) for x in get_store().pop_batch(5000)]
        return [r for r in recs if kind is None or r.get('k') == kind]

    def flush(self):
        """صف را همین حالا در دیتابیسِ آزمون می‌نویسد (مثلِ فلاشرِ واقعی) و نتیجه را برمی‌گرداند."""
        from nm_insight import flusher
        return flusher.flush()
