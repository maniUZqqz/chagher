"""آزمونِ «مستندات با واقعیت می‌خوانند» (nm_insight ۱٫۱٫۶): شمارِ آزمون‌ها، نسخهٔ بسته و wheelِ requirements در همهٔ فایل‌های مستند یکی است.

بازبینیِ مستقلِ ۱۴۰۵/۰۹/۱۵ در مستندات «۹۴ آزمون» و «۹۶ آزمون» و «نسخهٔ سنجیده‌شده ۱٫۱٫۳» (در حالی‌که ۱٫۱٫۴ نصب بود) و `requirements.txt` با wheelِ ۱٫۰٫۲ دید؛ این آزمون جلوی
تکرارش را می‌گیرد. اگر پوشهٔ `docs/` کنارِ کد نباشد (مثلاً یک نسخهٔ کپی‌شدهٔ فقط‌بک‌اند) آزمون «رد» می‌شود، نه شکست.
"""
import os
import re
import unittest

from django.conf import settings

FA = str.maketrans('۰۱۲۳۴۵۶۷۸۹٫', '0123456789.')


def _docs_dir():
    """پوشهٔ docs/ ِ مخزن (دو یا یک سطح بالاتر از backend/gym) یا None."""
    base = str(settings.BASE_DIR)
    for cand in (os.path.join(base, '..', '..', 'docs'), os.path.join(base, '..', 'docs')):
        if os.path.isfile(os.path.join(cand, 'INSIGHT-fa.md')):
            return os.path.normpath(cand)
    return None


def _read(path):
    """متنِ UTF-8 یک فایل."""
    with open(path, encoding='utf-8') as fh:
        return fh.read()


def actual_test_count():
    """شمارِ واقعیِ آزمون‌های پوشهٔ chagher_insight/tests (همین آزمون هم حساب می‌شود)."""
    import chagher_insight.tests as pkg
    start = os.path.dirname(pkg.__file__)
    return unittest.defaultTestLoader.discover(start, pattern='test*.py', top_level_dir=str(settings.BASE_DIR)).countTestCases()


class DocsConsistentTests(unittest.TestCase):
    """شمار و نسخهٔ نوشته‌شده در مستندات == واقعیت."""

    def setUp(self):
        """پوشهٔ مستندات را پیدا می‌کند یا آزمون را رد می‌کند."""
        self.docs = _docs_dir()
        if self.docs is None:
            self.skipTest('پوشهٔ docs/ کنارِ کد نیست')

    def test_test_count_is_the_same_in_every_document(self):
        """«N آزمون» در INSIGHT-fa.md، ARCHITECTURE-fa.md و chagher_insight/README-fa.md برابرِ شمارِ واقعیِ آزمون‌های chagher_insight است."""
        n = actual_test_count()
        readme = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'README-fa.md')
        found = {}
        for name, path, pattern in (('INSIGHT-fa.md', os.path.join(self.docs, 'INSIGHT-fa.md'), r'manage\.py test chagher_insight`?\s*\(([۰-۹0-9]+) آزمون'),
                                    ('ARCHITECTURE-fa.md', os.path.join(self.docs, 'ARCHITECTURE-fa.md'), r'manage\.py test chagher_insight`?\s*\(([۰-۹0-9]+) آزمون'),
                                    ('chagher_insight/README-fa.md', readme, r'\| `tests/` \| ([۰-۹0-9]+) آزمون')):
            m = re.search(pattern, _read(path))
            self.assertIsNotNone(m, '%s: عبارتِ «N آزمون» پیدا نشد' % name)
            found[name] = int(m.group(1).translate(FA))
        self.assertEqual(found, {k: n for k in found}, 'شمارِ واقعی %d است؛ عددِ مستندات را اصلاح کنید' % n)

    def test_documented_package_version_matches_the_installed_one(self):
        """«نسخهٔ سنجیده‌شده» در ARCHITECTURE-fa.md == نسخهٔ نصب‌شدهٔ nm_insight؛ و wheelِ requirements.txt هم همان یا جدیدتر است (نه ۱٫۰٫۲ قدیمی)."""
        import nm_insight
        ver = nm_insight.__version__
        arch = _read(os.path.join(self.docs, 'ARCHITECTURE-fa.md'))
        m = re.search(r'نسخهٔ سنجیده‌شده ([۰-۹0-9٫.]+)', arch)
        self.assertIsNotNone(m, 'نسخهٔ سنجیده‌شده در ARCHITECTURE-fa.md نیست')
        self.assertEqual(m.group(1).translate(FA), ver)
        req = _read(os.path.join(str(settings.BASE_DIR), 'requirements.txt'))
        w = re.search(r'nm_insight-(\d+\.\d+\.\d+)-py3-none-any\.whl', req)
        self.assertIsNotNone(w, 'requirements.txt باید wheelِ nm_insight را بگوید')
        as_t = lambda v: tuple(int(x) for x in v.split('.'))      # noqa: E731
        self.assertGreaterEqual(as_t(ver), as_t(w.group(1)))
        self.assertEqual(w.group(1), ver, 'requirements.txt باید همان نسخهٔ نصب‌شده را بگوید')

    def test_install_step_names_the_current_wheel_and_its_real_hash(self):
        """گامِ «۲) بسته» در راهنمای نصبِ INSIGHT-fa.md همان wheel (نسخه + sha256) را می‌گوید که requirements.txt می‌گوید؛ و اگر wheel روی دیسک هست، هشِ نوشته‌شده هشِ واقعیِ فایل است.

        ایرادِ بازبینیِ مستقل (۱۴۰۵/۰۹/۱۶): این گام هنوز `nm_insight-1.1.1` و هشِ ۱٫۱٫۱ را می‌گفت؛ کسی که از روی راهنما نصبِ تازه می‌کرد نسخه‌ای می‌گرفت که ادمینِ فعلی کار نمی‌کرد.
        خطوطِ «تاریخچه» (به‌روزرسانیِ ۱٫۱٫۱، ۱٫۱٫۳ ...) عمداً قدیمی می‌مانند و سنجیده نمی‌شوند."""
        import hashlib
        import nm_insight
        ver = nm_insight.__version__
        doc = _read(os.path.join(self.docs, 'INSIGHT-fa.md'))
        step = [ln for ln in doc.splitlines() if ln.startswith('۲) **بسته**')]
        self.assertEqual(len(step), 1, 'گامِ «۲) **بسته**» باید دقیقاً یک بار در INSIGHT-fa.md باشد')
        w = re.search(r'nm_insight-(\d+\.\d+\.\d+)-py3-none-any\.whl', step[0])
        self.assertIsNotNone(w, 'گامِ بسته باید نامِ wheel را بگوید')
        self.assertEqual(w.group(1), ver, 'گامِ نصب در INSIGHT-fa.md باید wheelِ نصب‌شدهٔ %s را بگوید' % ver)
        doc_sha = re.search(r'sha256[^`]*`([0-9a-f]{64})`', step[0])
        self.assertIsNotNone(doc_sha, 'هشِ sha256 در گامِ بسته نیست')
        req = _read(os.path.join(str(settings.BASE_DIR), 'requirements.txt'))
        req_sha = re.search(r'sha256 ([0-9a-f]{64})', req)
        self.assertIsNotNone(req_sha, 'requirements.txt باید هشِ wheel را بگوید')
        self.assertEqual(doc_sha.group(1), req_sha.group(1), 'هشِ INSIGHT-fa.md با هشِ requirements.txt فرق دارد')
        whl = '/opt/nm-insight/dist/nm_insight-%s-py3-none-any.whl' % ver
        if os.path.isfile(whl):
            with open(whl, 'rb') as fh:
                self.assertEqual(hashlib.sha256(fh.read()).hexdigest(), doc_sha.group(1), 'هشِ نوشته‌شده هشِ واقعیِ wheel نیست')

