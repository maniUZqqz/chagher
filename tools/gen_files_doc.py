#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gen_files_doc.py - فهرستِ «هر فایل چه می‌کند» (docs/FILES-fa.md) را از روی توضیحِ سرِ فایل‌ها می‌سازد.

منبعِ توضیح:
  پایتون: خطِ(های) اولِ docstringِ ماژول
  Dart  : خط‌های کامنتِ ابتدای فایل (// یا ///)
فایل‌های غیرِکد (قالب، ایستا، دیتا، تنظیماتِ سرور) در جدولِ EXTRA پایینِ همین فایل توضیح دارند.

اجرا (از ریشهٔ مخزن):
  python tools/gen_files_doc.py > docs/FILES-fa.md
گزینه‌ها (برای ساخت از پوشه‌های دیگر):
  --py-root DIR --py-prefix backend/gym     --dart-root DIR --dart-prefix app/lib
"""
import ast
import os
import re
import sys

SKIP_DIRS = {'venv', '__pycache__', 'node_modules', 'static', 'media', 'private_media', 'logs', 'staticfiles', '.git'}

# توضیحِ دستی برای فایل‌هایی که توضیحِ سرِ فایلشان کافی نیست (مسیر نسبی به پوشهٔ پایتون)
OVERRIDE = {
    'manage.py': 'ورودیِ دستورهای مدیریتیِ جنگو (runserver، migrate، test، …).',
    'gym/wsgi.py': 'ورودیِ WSGI ِ جنگو که gunicorn (`gym.wsgi:application`) از آن استفاده می‌کند.',
    'gym/asgi.py': 'ورودیِ ASGI ِ جنگو (فعلاً استفاده نمی‌شود).',
}

# فایل‌های غیرِکد: (الگوی مسیر نسبی به ریشهٔ مخزن) ⇒ توضیح
EXTRA = [
    ('backend/gym/requirements.txt', 'فهرستِ بسته‌های پایتون (Django، DRF، openai، WeasyPrint، ReportLab، …).'),
    ('backend/gym/README.md', 'راهنمای قدیمیِ بک‌اند (امکانات، پرداخت، ارائه‌دهنده‌های AI، تنظیماتِ production).'),
    ('backend/gym/qqz.md', 'یادداشتِ داخلیِ مالک (فهرستِ دستگاه‌های نمونه برای تستِ اکانت).'),
    ('backend/gym/steps_en.json / steps_fa.json', 'جمله‌های آموزشیِ حرکت‌ها (انگلیسی) و ترجمهٔ فارسی؛ خروجیِ translate_steps.py.'),
    ('backend/gym/app/templates/app/*.html', 'قالب‌های سایتِ معرفی (خانه، امکانات، بلاگ، تماس، درباره، کتابخانهٔ حرکت‌ها، صفحهٔ پرداخت و شبیه‌ساز).'),
    ('backend/gym/app/templates/app/panel/*.html', 'قالب‌های پنلِ وبِ ورزشکار/مربی (ورود، ثبت‌نام، خانه، برنامهٔ دستی، اسکن، «من»، پوشش داده).'),
    ('backend/gym/app/templates/admin/app/uniteconomicsreport/change_list.html', 'قالبِ گزارشِ «اقتصادِ واحد» در ادمین.'),
    ('backend/gym/app/templates/robots.txt', 'robots.txt ِ سایت.'),
    ('backend/gym/accounting/templates/admin/accounting/*', 'قالب‌های صفحه‌های حسابداری در ادمین (گزارش‌ها، فرم‌های ساده، بستنِ سال، راهنما).'),
    ('backend/gym/portfolio/templates/portfolio/*', 'قالب‌های رزومه و نمونه‌کارِ تیم (فهرست، رزومه، PDF، پروژه).'),
    ('backend/gym/portfolio/templates/admin/*', 'قالب‌های سفارشیِ فهرستِ ادمینِ اعضا و پروژه‌ها.'),
    ('backend/gym/pdf_generator/assets/*', 'لوگو و واترمارکِ چغر برای PDF.'),
    ('backend/gym/staticfiles_src/', 'ایستای سورس (style.css، main.js، لوگو)؛ `collectstatic` آن را به `static/` می‌برد.'),
    ('backend/gym/static/', 'خروجیِ collectstatic + ایستای ادمین/DRF (ساخته‌شده؛ دستی ویرایش نشود).'),
    ('backend/gym/media/، private_media/، logs/، db.sqlite3', 'داده‌های زنده (رسانه، رسیدها، لاگ، دیتابیس) — در گیت نیستند و بکاپ می‌شوند.'),
    ('backend/gym/**/migrations/*.py', 'تاریخچهٔ تغییرِ ساختارِ دیتابیس (خودکار با makemigrations؛ دستی ویرایش نشود).'),
    ('backend/gym/app/*.py.bak-*، models.py.bak-* …', 'نسخه‌های پشتیبانِ قدیمیِ ویرایش‌ها؛ کدِ فعال نیستند و می‌شود نادیده‌شان گرفت.'),
    ('app/pubspec.yaml', 'وابستگی‌ها و دارایی‌های اپِ فلاتر.'),
    ('app/assets/', 'تصاویرِ اپ (لوگو، سکه، آیکنِ PDF).'),
    ('app/web/، android/، ios/، linux/، macos/، windows/', 'پوستهٔ هر پلتفرمِ اپِ فلاتر (تولیدِ خودکارِ فلاتر؛ به‌ندرت ویرایش می‌شود).'),
    ('frontend/web/', 'خروجیِ `flutter build web` که panel.chagher.ir سرو می‌کند (ساخته‌شده).'),
    ('dataset/', 'دادهٔ حرکت‌های ورزشی (JSON)، گزارش‌ها و ابزارهای ساخت؛ جزئیات در dataset/README-fa.md.'),
    ('flutter_patch/', 'صفحه‌های Dart ِ آمادهٔ کپی در اپ (اسکن، فرم‌چک، برنامهٔ دستی) + پلِ وب؛ جزئیات در flutter_patch/README-fa.md.'),
    ('deploy/', 'نسخهٔ کپیِ تنظیماتِ سرور: nginx، systemd، نگهبان، بکاپ، autopush (توسطِ chagher-git-autopush.sh نوشته می‌شود؛ ویرایشِ دستی نکنید).'),
    ('CHANGELOG-fa.md', 'تاریخچهٔ نسخه‌ها (فارسی).'),
    ('prampt.txt', 'خواسته‌های مالک برای نسخهٔ جاری.'),
    ('docs/', 'همین مستندات: ARCHITECTURE-fa.md، FILES-fa.md، DOCS-PROGRESS.md.'),
    ('tools/', 'ابزارهای کمکی: check_comments_only.py (ثابت می‌کند تغییر فقط توضیح بوده)، gen_files_doc.py (ساختِ همین فهرست) و test_check_comments_only.py (آزمونِ همین دو).'),
]


def py_summary(path):
    """خلاصهٔ یک فایلِ پایتون: ۱ تا ۲ خطِ اولِ docstringِ ماژول (یا '')."""
    try:
        t = ast.parse(open(path, encoding='utf-8').read())
    except SyntaxError:
        return ''
    d = ast.get_docstring(t) or ''
    if not d:
        # docstringِ جاماندهٔ بعد از import (مثل settings_server)
        for n in t.body[:3]:
            if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
                d = n.value.value.strip()
                break
    lines = [l.strip() for l in d.split('\n') if l.strip()]
    return ' '.join(lines[:2])


def dart_summary(path):
    """خلاصهٔ یک فایلِ Dart: کامنتِ ابتدای فایل (تا ۲ خط)."""
    out = []
    for ln in open(path, encoding='utf-8').read().split('\n'):
        s = ln.strip()
        if not s:
            if out:
                break
            continue
        if s.startswith('//'):
            out.append(s.lstrip('/').strip())
        else:
            break
    out = [o for o in out if o and not set(o) <= set('-=_ ')]
    return ' '.join(out[:2])


def walk(root, ext):
    """فهرستِ مرتبِ فایل‌های با پسوندِ ext زیرِ root (بدونِ پوشه‌های مستثنی)."""
    res = []
    for dp, dn, fn in os.walk(root):
        dn[:] = sorted(d for d in dn if d not in SKIP_DIRS)
        for f in sorted(fn):
            if f.endswith(ext):
                res.append(os.path.relpath(os.path.join(dp, f), root).replace(os.sep, '/'))
    return res


def section(title, prefix, root, files, summarizer, override=None):
    """بخشِ Markdown برای یک گروه فایل، دسته‌شده بر پایهٔ پوشه."""
    out = ['## %s' % title, '']
    groups = {}
    for f in files:
        d = os.path.dirname(f) or '.'
        groups.setdefault(d, []).append(f)
    for d in sorted(groups):
        out.append('### `%s/`' % (prefix + ('/' + d if d != '.' else '')))
        out.append('')
        out.append('| فایل | کار |')
        out.append('|---|---|')
        for f in groups[d]:
            desc = (override or {}).get(f) or summarizer(os.path.join(root, f))
            if '/migrations/' in '/' + f and not desc:
                desc = 'مایگریشن (خودکار)'
            desc = (desc or '—').replace('|', '\\|')
            if len(desc) > 330:
                desc = desc[:327].rstrip() + '…'
            out.append('| `%s` | %s |' % (os.path.basename(f), desc))
        out.append('')
    return out


def main(argv):
    """نقطهٔ ورود: Markdown را روی stdout چاپ می‌کند."""
    def opt(name, default):
        return argv[argv.index(name) + 1] if name in argv else default
    py_root = opt('--py-root', 'backend/gym')
    py_prefix = opt('--py-prefix', 'backend/gym')
    dart_root = opt('--dart-root', 'app/lib')
    dart_prefix = opt('--dart-prefix', 'app/lib')
    sys.stdout.reconfigure(encoding='utf-8')
    out = ['# فهرستِ فایل‌های چغر', '',
           'این فایل با `python tools/gen_files_doc.py` از روی توضیحِ سرِ هر فایل ساخته می‌شود؛ برای تغییر، **توضیحِ سرِ همان فایل** را عوض کنید و دوباره بسازید.',
           'ساختار و جریان‌ها: [ARCHITECTURE-fa.md](ARCHITECTURE-fa.md).', '']
    pyf = walk(py_root, '.py')
    mig = [f for f in pyf if '/migrations/' in '/' + f]
    code = [f for f in pyf if f not in mig]
    out += section('بک‌اند جنگو — کد (`%s`)' % py_prefix, py_prefix, py_root, code, py_summary, OVERRIDE)
    out += ['## مایگریشن‌ها', '',
            'پوشهٔ `migrations/` هر اپ (`app`، `accounting`، `portfolio`) فایل‌های شماره‌دارِ خودکار دارد (مجموعاً %d فایل). مثلاً `0001_initial.py` ساختِ اولیه؛ هر `00NN_*.py` یک تغییرِ ساختار. دستی ویرایش نشوند؛ با `makemigrations` ساخته می‌شوند.' % len(mig), '']
    dartf = walk(dart_root, '.dart')
    out += section('اپِ فلاتر (`%s`)' % dart_prefix, dart_prefix, dart_root, dartf, dart_summary)
    out += ['## فایل‌های غیرِکد و سرور', '', '| مسیر | چیست |', '|---|---|']
    for p, d in EXTRA:
        out.append('| `%s` | %s |' % (p, d.replace('|', '\\|')))
    out.append('')
    print('\n'.join(out))


if __name__ == '__main__':
    main(sys.argv[1:])
