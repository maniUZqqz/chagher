"""اجرای یک اسکریپتِ پایتون (معمولاً manage.py) با env ِ سرویس که از **stdin** خوانده می‌شود، نه از خطِ فرمان (chgpolish، ۱۴۰۵/۰۹/۲۸).

چرا: اسکریپت‌های نصب/بازبین پیش‌تر env ِ سرویس را این‌طور می‌دادند: `runuser -u www -- env -i ... DJANGO_SECRET_KEY=... SMS_GATEWAY_KEY=... python manage.py`
⇒ کلیدها در argv ِ پروسه‌ها بودند و هر کاربرِ سرور با `ps` می‌دیدشان. حالا پروسهٔ root فایلِ env (۶۰۰) را می‌خواند و از راهِ لوله به همین اسکریپت
می‌دهد؛ این اسکریپت (با کاربرِ www) خط‌ها را در os.environ می‌گذارد، stdin را به ‎/dev/null‎ می‌بندد و اسکریپتِ هدف را در همین پروسه اجرا می‌کند.

استفاده (bash):
    grep -vE '^\\s*(#|$)' /etc/cheghar/cheghar.env | runuser -u www -- env -i HOME=/tmp PATH=... DJANGO_SETTINGS_MODULE=gym.settings_server \\
        venv/bin/python -X utf8 app/deploy/run_with_env_stdin.py manage.py shell -c "..."
قاعده‌ها:
  * هر خطِ «نام=مقدار» (مقدار دقیقاً همان‌طور که در فایل است، مثلِ رفتارِ قبلی) با os.environ.setdefault گذاشته می‌شود: متغیری که در خطِ فرمان
    (env -i ... DJANGO_SETTINGS_MODULE=...) آمده **برنده است**، همان‌طور که پیش‌تر مقدارِ بعدی در خطِ env برنده بود.
  * خطِ خالی، توضیح (#) و خطِ بی «=» یا با نامِ نامعتبر نادیده گرفته می‌شود. «export » ِ ابتدای خط برداشته می‌شود.
  * هیچ مقداری چاپ یا لاگ نمی‌شود.
خروجی: کدِ خروجیِ اسکریپتِ هدف (SystemExit آن عبور داده می‌شود).
"""
import os
import re
import runpy
import sys

_NAME = re.compile(r'^[A-Za-z_][A-Za-z0-9_]*$')


def load_env(stream):
    """خط‌های «نام=مقدار» ِ stream را در os.environ می‌گذارد (setdefault؛ مقدارِ موجود دست نمی‌خورد). خروجی: تعدادِ نام‌های خوانده‌شده."""
    n = 0
    for raw in stream:
        line = raw.rstrip('\r\n')
        s = line.strip()
        if not s or s.startswith('#') or '=' not in s:
            continue
        if s.startswith('export '):
            s = s[len('export '):].lstrip()
        name, _, value = s.partition('=')
        name = name.strip()
        if not _NAME.match(name):
            continue
        os.environ.setdefault(name, value)
        n += 1
    return n


def main(argv):
    """env را از stdin می‌خواند، stdin را به ‎/dev/null‎ وصل می‌کند و argv[1] (مثلاً manage.py) را با بقیهٔ آرگومان‌ها به‌عنوانِ __main__ اجرا می‌کند."""
    if len(argv) < 2:
        sys.stderr.write('usage: run_with_env_stdin.py <script.py> [args...]  (env lines on stdin)\n')
        return 2
    load_env(sys.stdin)
    try:
        devnull = open(os.devnull, 'r')
        os.dup2(devnull.fileno(), 0)
        sys.stdin = devnull
    except OSError:
        pass
    script = argv[1]
    sys.argv = [script] + argv[2:]
    sys.path.insert(0, os.path.dirname(os.path.abspath(script)))
    runpy.run_path(script, run_name='__main__')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
