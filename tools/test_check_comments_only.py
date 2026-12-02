# -*- coding: utf-8 -*-
"""
آزمونِ ابزارِ tools/check_comments_only.py و tools/gen_files_doc.py.
اجرا از ریشهٔ مخزن:  python -m unittest discover -s tools -p "test_*.py"
"""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_comments_only as C  # noqa: E402
import gen_files_doc as G  # noqa: E402


class CheckerTests(unittest.TestCase):
    """رفتارِ تشخیصِ «فقط توضیح» برای پایتون، Dart و JS/TS."""

    def ok(self, name, old, new):
        """نتیجهٔ compare را (فقط ok بودن) برمی‌گرداند."""
        return C.compare(name, old.encode('utf-8'), new.encode('utf-8'), False)[0]

    def test_python_docstring_only(self):
        """افزودنِ docstring به تابع/کلاس/ماژول مجاز است."""
        old = 'class A:\n    def f(self):\n        return 1\n'
        new = '"""ماژول"""\nclass A:\n    """کلاس"""\n    def f(self):\n        """تابع"""\n        return 1\n'
        self.assertTrue(self.ok('a.py', old, new))

    def test_python_code_change_rejected(self):
        """تغییرِ کد (حتی کوچک) رد می‌شود."""
        old = 'def f():\n    return 1\n'
        self.assertFalse(self.ok('a.py', old, 'def f():\n    """x"""\n    return 2\n'))

    def test_python_empty_module(self):
        """افزودنِ docstring به __init__.py ِ خالی مجاز است."""
        self.assertTrue(self.ok('__init__.py', '', '"""بسته"""\n'))

    def test_dart_comments_only(self):
        """افزودنِ کامنت (// و ///) به Dart مجاز است؛ رشته‌های حاوی // کامنت نیستند."""
        old = "class A { void f() { print('// x ${1 + 2}'); } }\n"
        new = "/// doc\nclass A {\n // c\n void f() { /* c */ print('// x ${1 + 2}'); } }\n"
        self.assertTrue(self.ok('a.dart', old, new))
        self.assertFalse(self.ok('a.dart', old, new.replace('2', '3')))

    def test_js_comments_only(self):
        """JS/TS: کامنت مجاز، تغییرِ رشته/عبارت رد."""
        old = "const a = 'x // y';\nfunction f(x) { return `t ${x + 1}`; }\n"
        new = "/** d */\nconst a = 'x // y'; // c\nfunction f(x) { /* c */ return `t ${x + 1}`; }\n"
        self.assertTrue(self.ok('a.js', old, new))
        self.assertFalse(self.ok('a.js', old, new.replace('+ 1', '+ 2')))

    def test_new_and_non_code_files(self):
        """فایلِ مستندِ تازه مجاز؛ فایلِ کدِ تازه و تغییرِ فایلِ غیرِکد مجاز نیست."""
        self.assertTrue(C.compare('r.md', None, b'x', False)[0])
        self.assertFalse(C.compare('n.py', None, b'x=1', False)[0])
        self.assertTrue(C.compare('n.py', None, b'x=1', True)[0])
        self.assertFalse(C.compare('a.html', b'<a>', b'<b>', False)[0])


class FilesDocTests(unittest.TestCase):
    """ساختِ فهرستِ فایل‌ها از توضیحِ سرِ فایل."""

    def test_summaries(self):
        """خلاصهٔ پایتون از docstring و خلاصهٔ Dart از کامنتِ ابتدای فایل خوانده می‌شود."""
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, 'a.py')
            open(p, 'w', encoding='utf-8').write('"""کارِ فایل.\n\nجزئیات."""\nx = 1\n')
            self.assertIn('کارِ فایل', G.py_summary(p))
            q = os.path.join(d, 'a.dart')
            open(q, 'w', encoding='utf-8').write('// صفحهٔ تست\n// ادامه\nimport "x";\n')
            self.assertEqual(G.dart_summary(q), 'صفحهٔ تست ادامه')


if __name__ == '__main__':
    unittest.main()
