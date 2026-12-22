#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
gen_files_doc.py - فهرستِ «هر فایل چه می‌کند» (docs/FILES-fa.md) را از روی توضیحِ سرِ فایل‌ها می‌سازد.

منبعِ توضیح (قاعده: **خطِ اولِ توضیحِ سرِ فایل یک جملهٔ کاملِ «این فایل چه می‌کند» باشد**؛ بقیهٔ توضیح هرچه خواست):
  پایتون: خطِ اولِ docstringِ ماژول
  Dart  : خطِ اولِ کامنتِ ابتدای فایل (// یا ///)
فقط همان یک خط در جدول می‌آید (بریدنِ وسطِ جمله ممنوع). اگر خطِ اولِ یک فایل جملهٔ کامل نبود یا بلندتر از MAX_ROW بود،
`--check` آن را فهرست می‌کند و با کدِ ۱ تمام می‌شود؛ باید خطِ اولِ همان فایل اصلاح شود (نه اینجا).
فایل‌های غیرِکد (قالب، ایستا، دیتا، تنظیماتِ سرور) در جدولِ EXTRA پایینِ همین فایل توضیح دارند.

اجرا (از ریشهٔ مخزن):
  python tools/gen_files_doc.py > docs/FILES-fa.md
گزینه‌ها (برای ساخت از پوشه‌های دیگر):
  --py-root DIR --py-prefix backend/gym     --dart-root DIR --dart-prefix app/lib
  --dart-test-root DIR --dart-test-prefix app/test     آزمون‌های فلاتر (اگر پوشه نبود، بخشش نمی‌آید)
  --check      فقط ردیف‌های ناقص/بلند را روی stderr فهرست می‌کند؛ کدِ خروج ۱ اگر موردی بود
"""
import ast
import os
import re
import sys

# بلندترین طولِ مجازِ یک ردیف؛ از این بلندتر یعنی خطِ اولِ فایل خلاصه نیست
MAX_ROW = 360
# نشانه‌های پایانِ جمله (برای تشخیصِ «ردیفِ ناقص»)
SENTENCE_END = tuple('.!؟?)»')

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
    ('backend/gym/README.md', 'راهنمای قدیمیِ بک‌اند (امکانات، پرداخت، ارائه‌دهنده‌های AI، تنظیماتِ production). ⚠ بخش‌هایی کهنه است (دو بخشِ Cron و env اصلاح شده)؛ مرجعِ به‌روز: docs/ARCHITECTURE-fa.md.'),
    ('backend/gym/qqz.md', 'یادداشتِ داخلیِ مالک (فهرستِ دستگاه‌های نمونه برای تستِ اکانت).'),
    ('backend/gym/steps_en.json / steps_fa.json', 'جمله‌های آموزشیِ حرکت‌ها (انگلیسی) و ترجمهٔ فارسی؛ خروجیِ translate_steps.py.'),
    ('backend/gym/app/templates/app/*.html', 'قالب‌های سایتِ معرفی (خانه، امکانات، بلاگ، تماس، درباره، کتابخانهٔ حرکت‌ها، صفحهٔ پرداخت و شبیه‌ساز).'),
    ('backend/gym/app/templates/app/panel/*.html', 'قالب‌های پنلِ وبِ ورزشکار/مربی (ورود، ثبت‌نام، خانه، برنامهٔ دستی، اسکن، «من»، پوشش داده).'),
    ('backend/gym/app/templates/admin/app/uniteconomicsreport/change_list.html', 'قالبِ گزارشِ «اقتصادِ واحد» در ادمین.'),
    ('backend/gym/app/templates/robots.txt', 'robots.txt ِ سایت.'),
    ('backend/gym/accounting/templates/admin/accounting/*', 'قالب‌های صفحه‌های حسابداری در ادمین (گزارش‌ها، فرم‌های ساده، بستنِ سال، راهنما).'),
    ('backend/gym/chagher_insight/README-fa.md', 'راهنمای کوتاهِ اتصالِ چغر به «کنترل بازدید و بازخورد مارکتینگ»: فایل‌ها، اجرای آزمون، افزودنِ رویدادِ تازه.'),
    ('backend/gym/chagher_insight/templates/admin/nm_insight/*', 'قالب‌های همنامِ nm_insight که همان را extends می‌کنند و در صفحه‌های نقشهٔ حرارتی/بازپخش/سرعت یادداشتِ «فقط برای وب» می‌گذارند.'),
    ('backend/gym/app/deploy/cheghar-sms-worker.service / .timer / install_sms_worker.sh', 'chgsms: تایمرِ هر دقیقهٔ کارگرِ پیامکِ انبوه و نصب/حذفِ آن.'),
    ('backend/gym/app/deploy/chgsms-rollback.sh', 'chgsms: برگشت با وصلهٔ معکوس (بی‌دیتابیس) و خاموش‌کردنِ تایمر.'),
    ('backend/gym/app/templates/admin/app/smssettings/*, smscampaign/*', 'chgsms: صفحه‌های ادمینِ تنظیماتِ پیامک، نوشتن، پیش‌نمایش و پیشرفتِ پیامکِ انبوه.'),
    ('backend/gym/app/deploy/chgsmsdash-rollback.sh', 'chgsmsdash: برگشتِ داشبوردِ پیامک با وصلهٔ معکوس؛ خودِ پیامک و تایمرش می‌مانند.'),
    ('backend/gym/app/templates/sms/*', 'chgsmsdash: ظاهر، نمودارِ پشته‌ای، خطِ اعتبار و جدولِ ردیف‌ها؛ مشترکِ ادمین و پنلِ بازاریاب.'),
    ('backend/gym/app/templates/admin/app/sms/*', 'chgsmsdash: داشبوردِ پیامکِ ادمین و صفحهٔ ردیف‌های پشتِ هر عدد.'),
    ('docs/SMS-fa.md', 'راهنمای پیامک: کارهای مالک در sms.ir و ادمینِ چغر، پیامکِ انبوه، خطاها و بخشِ فنی.'),
    ('backend/gym/app/deploy/*', 'ابزارهای نصبِ امنیتِ کدِ پیامکی روی سرور: chgsec-gateway-key.sh (ساخت/اجباری‌کردنِ کلیدِ گیت‌وی در env)، chgsec-live-check.sh (بازبینِ زندهٔ بدونِ پیامکِ واقعی) و chgsec-integrate.sh (نصبِ کامل با بکاپ، آزمون، بازبینی و rollback)؛ از chgpolish (۱۴۰۵/۰۹/۲۸): chgsec-rollback.sh (برگشتِ chgsec با وصلهٔ معکوس؛ در تداخل امتناع می‌کند)، chgpolish-nginx-xfp.sh (هدرِ X-Forwarded-Proto ِ کلاینت روی :80 باور نمی‌شود)، chgpolish-fix-gateway-seen.sh (اصلاحِ وضعیتِ جعلیِ «آخرین تماسِ گوشی») و run_with_env_stdin.py (env ِ سرویس از stdin، نه argv)؛ فقط روی سرور اجرا می‌شوند؛ (insightup) chgpolish-rollback.sh: برگشتِ chgpolish با وصلهٔ معکوس (فقط تکه‌های خودش، فقط map ِ nginx، امتناع هنگامِ تداخل)'),
    ('backend/gym/chagher_insight/deploy/*', 'تایمرهای systemd (flush هر ۳۰ ثانیه، هشدار/یادآوری هر دقیقه، تحلیلِ شبانه، GeoIP ماهانه)، install_timers.sh و ghost_cleanup.sh (پاک‌سازیِ دستیِ «بازدیدکنندهٔ شبح»، با پشتیبانِ sqlite3-backup) و check_counts.sh (بازبینیِ فقط‌خواندنیِ «عدد == ردیف‌ها» روی دیتابیسِ زنده)؛ فقط روی سرور نصب می‌شوند.'),
    ('backend/gym/portfolio/templates/portfolio/*', 'قالب‌های رزومه و نمونه‌کارِ تیم (فهرست، رزومه، PDF، پروژه).'),
    ('backend/gym/portfolio/templates/admin/*', 'قالب‌های سفارشیِ فهرستِ ادمینِ اعضا و پروژه‌ها.'),
    ('backend/gym/pdf_generator/assets/*', 'لوگو و واترمارکِ چغر برای PDF.'),
    ('backend/gym/staticfiles_src/', 'ایستای سورس (style.css، main.js، لوگو)؛ `collectstatic` آن را به `static/` می‌برد.'),
    ('backend/gym/static/', 'خروجیِ collectstatic + ایستای ادمین/DRF (ساخته‌شده؛ دستی ویرایش نشود).'),
    ('backend/gym/media/، private_media/، logs/، db.sqlite3', 'داده‌های زنده (رسانه، رسیدها، لاگ، دیتابیس) — در گیت نیستند و بکاپ می‌شوند.'),
    ('backend/gym/**/migrations/*.py', 'تاریخچهٔ تغییرِ ساختارِ دیتابیس (خودکار با makemigrations؛ دستی ویرایش نشود).'),
    ('backend/gym/field_marketing/deploy/*', 'تایمرِ systemd ِ fm_sync ِ بازاریابانِ میدانی (هر ۱۵ دقیقه) و install_timer.sh برای نصب/حذفِ آن؛ فقط روی سرور نصب می‌شود.'),
    ('backend/gym/field_marketing/README-fa.md', 'راهنمای کوتاهِ اپِ بازاریابانِ میدانی: فایل‌ها، تغییرهای بیرون از پوشه، اجرای آزمون و fm_sync.'),
    ('backend/gym/field_marketing/templates/field_marketing/*', 'قالب‌های پنلِ بازاریاب (ورود، رمز، داشبورد، لینک و QR، کارتِ چاپی، مشتری‌ها، نقشهٔ حرارتی، ضبط، برنامه، درآمد، گزارش، توکن و شارژ، کدهای تخفیف) و قالب‌های PDF.'),
    ('backend/gym/field_marketing/templates/admin/field_marketing/*', 'قالب‌های ادمینِ بازاریابان: صفحهٔ گزارش و دکمه‌های تصمیمِ تعارض، برنامه و درخواستِ شارژ.'),
    ('docs/FIELD-MARKETERS-fa.md', 'راهنمای بازاریابانِ میدانی برای مالک، بازاریاب و توسعه‌دهنده.'),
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
    ('docs/', 'همین مستندات: ARCHITECTURE-fa.md، FILES-fa.md، SECURITY-fa.md (امنیتِ کدِ پیامکی و تنظیماتِ سرور: یافته‌ها، کلیدها، برگشت)، DOCS-PROGRESS.md.'),
    ('tools/', 'ابزارهای کمکی: check_comments_only.py (ثابت می‌کند تغییر فقط توضیح بوده)، gen_files_doc.py (ساختِ همین فهرست؛ `--check` ردیفِ ناقص را می‌گیرد) و test_check_comments_only.py (آزمونِ همین دو).'),
]


def _read(path):
    """متنِ یک فایلِ UTF-8 را می‌خواند و فایل را می‌بندد."""
    with open(path, encoding='utf-8') as fh:
        return fh.read()


def py_summary(path):
    """خلاصهٔ یک فایلِ پایتون: خطِ اولِ docstringِ ماژول (یا '')."""
    try:
        t = ast.parse(_read(path))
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
    return lines[0] if lines else ''


def dart_summary(path):
    """خلاصهٔ یک فایلِ Dart: خطِ اولِ کامنتِ ابتدای فایل (خط‌های جداکننده مثل ---- نادیده‌اند)."""
    for ln in _read(path).split('\n'):
        s = ln.strip()
        if not s:
            continue
        if not s.startswith('//'):
            break
        o = s.lstrip('/').strip()
        if o and not set(o) <= set('-=_ '):
            return o
    return ''


def walk(root, ext):
    """فهرستِ مرتبِ فایل‌های با پسوندِ ext زیرِ root (بدونِ پوشه‌های مستثنی)."""
    res = []
    for dp, dn, fn in os.walk(root):
        dn[:] = sorted(d for d in dn if d not in SKIP_DIRS)
        for f in sorted(fn):
            if f.endswith(ext):
                res.append(os.path.relpath(os.path.join(dp, f), root).replace(os.sep, '/'))
    return res


PROBLEMS = []  # (مسیر، دلیل) — ردیف‌های ناقص یا بلند؛ توسطِ --check گزارش می‌شود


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
            full = prefix + '/' + f
            if not desc:
                PROBLEMS.append((full, 'توضیحِ سرِ فایل خالی است'))
            else:
                if not desc.rstrip().endswith(SENTENCE_END):
                    PROBLEMS.append((full, 'خطِ اول جملهٔ کامل نیست: ...%s' % desc[-40:]))
                if len(desc) > MAX_ROW:
                    PROBLEMS.append((full, 'خطِ اول بلندتر از %d نویسه است (%d)' % (MAX_ROW, len(desc))))
            desc = (desc or '—').replace('|', '\\|')
            out.append('| `%s` | %s |' % (os.path.basename(f), desc))
        out.append('')
    return out


def main(argv):
    """نقطهٔ ورود: Markdown را روی stdout چاپ می‌کند."""
    def opt(name, default):
        """مقدارِ گزینهٔ خطِ فرمانِ name (مثلاً --py-root) از argv، یا default اگر داده نشده باشد."""
        return argv[argv.index(name) + 1] if name in argv else default
    py_root = opt('--py-root', 'backend/gym')
    py_prefix = opt('--py-prefix', 'backend/gym')
    dart_root = opt('--dart-root', 'app/lib')
    dart_prefix = opt('--dart-prefix', 'app/lib')
    test_root = opt('--dart-test-root', 'app/test')
    test_prefix = opt('--dart-test-prefix', 'app/test')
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
    if os.path.isdir(test_root):
        testf = walk(test_root, '.dart')
        out += section('آزمون‌های فلاتر (`%s`)' % test_prefix, test_prefix, test_root, testf, dart_summary)
    out += ['## فایل‌های غیرِکد و سرور', '', '| مسیر | چیست |', '|---|---|']
    for p, d in EXTRA:
        out.append('| `%s` | %s |' % (p, d.replace('|', '\\|')))
    out.append('')
    if '--check' in argv:
        for path, why in PROBLEMS:
            sys.stderr.write('%s: %s\n' % (path, why))
        sys.stderr.write('%d ردیفِ ناقص/بلند\n' % len(PROBLEMS))
        return 1 if PROBLEMS else 0
    print('\n'.join(out))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
