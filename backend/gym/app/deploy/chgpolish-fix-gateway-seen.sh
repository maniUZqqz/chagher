#!/bin/bash
# chgpolish-fix-gateway-seen.sh — وضعیتِ جعلیِ «آخرین تماسِ گوشیِ پیامک» را که بازبینِ نصبِ chgsec ساخت درست می‌کند (chgpolish، ۱۴۰۵/۰۹/۲۸).
#
# مشکل: chgsec-live-check.sh ِ ۱۴۰۵/۰۹/۲۲ با UA ِ «Dart» ِ گوشی next-otp را خواند ⇒ در کشِ sms_gateway_seen کلیدِ poll_phone شد
#   {at: 2026-12-13T08:45:54, ip: 127.0.0.1, ua: Dart…} و بنرِ ادمین ← «صف پیامک» می‌گوید «گوشی ۲۵ دقیقه پیش کدها را خواند» در حالی که گوشیِ واقعی
#   از ۲۰ نوامبر نخوانده است. (بازبینِ تازه UA ِ خودش را دارد و سرور تماسِ loopback ِ آن را ثبت نمی‌کند، پس این دیگر تکرار نمی‌شود.)
# کار: هر مدخلِ این کش که از خودِ سرور آمده (127.0.0.1 / ::1 / آی‌پیِ عمومیِ سرور در SELF_IPS؛ بازبین‌ها و curl ِ نصب، با هر UA) یا UA ِ بازبین را دارد جعلی است:
#   - برای poll_phone آخرین خواندنِ **واقعیِ** گوشی از لاگ‌های nginx (Dart، پاسخِ ۲۰۰، آی‌پیِ غیرِ محلی) جایش می‌نشیند (زمان + آی‌پی + UA)؛
#     اگر در لاگ پیدا نشد، مدخل حذف می‌شود (بنر «هنوز تماسی ثبت نشده» می‌گوید که از «۲۵ دقیقه پیش» درست‌تر است)؛
#   - بقیهٔ مدخل‌های جعلی حذف می‌شوند. مدخل‌های واقعی (مثلاً mark_phone ِ ۲۲ نوامبر، denied_phone ِ ۱۵ دسامبر) دست نمی‌خورند.
# استفاده (root):  bash chgpolish-fix-gateway-seen.sh           فقط گزارش (هیچ نوشتنی)
#                  bash chgpolish-fix-gateway-seen.sh --apply   نوشتن در کش (جدولِ کشِ دیتابیسِ چغر؛ فقط همین یک کلید)
# env ِ سرویس از stdin به run_with_env_stdin.py می‌رود (نه argv). کلید/کد چاپ نمی‌شود.
# متغیرها: GYM (پیش‌فرض درختِ زنده)، ENVFILE، SELF_IPS (آی‌پی‌های خودِ سرور، با ویرگول؛ پیش‌فرض 87.107.160.17)، LOGS (لاگ‌های nginx)، RUNAS (کاربرِ manage.py، پیش‌فرض www؛ برای آزمون روی رونوشتِ استیج: root).
set -u
GYM="${GYM:-/www/wwwroot/Cheghar/backend/gym}"
ENVFILE="${ENVFILE:-/etc/cheghar/cheghar.env}"
LOGS="${LOGS:-/www/wwwlogs/chagher-ip.access.log /www/wwwlogs/chagher.ir.access.log}"
APPLY=0; [ "${1:-}" = "--apply" ] && APPLY=1
PY="$GYM/venv/bin/python"

# آخرین خواندنِ موفقِ واقعیِ گوشی (Dart، ۲۰۰، نه از خودِ سرور) از لاگ‌های nginx ⇒ «IP|[dd/Mon/yyyy:HH:MM:SS +0000]|UA»
LAST=""
for f in $LOGS; do
  [ -r "$f" ] || continue
  l=$(grep -E '"GET /(chagher/)?api/next-otp' "$f" | grep -E '" 200 ' | grep -i '"Dart/' | grep -vE '^(127\.0\.0\.1|::1|87\.107\.160\.17) ' | tail -1)
  [ -n "$l" ] || continue
  ts=$(echo "$l" | sed -E 's/^[^[]*\[([^]]+)\].*/\1/'); ip=${l%% *}; ua=$(echo "$l" | awk -F'"' '{print $6}')
  e=$(date -u -d "$(echo "$ts" | sed -E 's#^([0-9]+)/([A-Za-z]+)/([0-9]+):([0-9:]+) .*#\1 \2 \3 \4#')" +%s 2>/dev/null || echo 0)
  if [ -z "$LAST" ] || [ "$e" -gt "${LAST%%|*}" ]; then LAST="$e|$ip|$ua"; fi
done
echo "last real phone poll in the nginx logs: ${LAST:-none}" | sed -E 's/^(last real phone poll in the nginx logs: )[0-9]+\|/\1/'

cd "$GYM" || { echo "no $GYM"; echo FAILED; exit 1; }
grep -vE '^\s*(#|$)' "$ENVFILE" | runuser -u "${RUNAS:-www}" -- env -i HOME=/tmp PATH="$GYM/venv/bin:/usr/bin:/bin" \
  DJANGO_SETTINGS_MODULE=gym.settings_server REAL_POLL="$LAST" APPLY="$APPLY" SELF_IPS="${SELF_IPS:-87.107.160.17}" PYTHONDONTWRITEBYTECODE=1 \
  "$PY" -X utf8 "$GYM/app/deploy/run_with_env_stdin.py" manage.py shell -c "
import os, datetime
from django.core.cache import cache
from app.sms_gateway import SEEN_KEY, SELFTEST_UA
seen = cache.get(SEEN_KEY) or {}
SELF_IPS = ('127.0.0.1', '::1', '') + tuple(x for x in os.environ.get('SELF_IPS', '').split(',') if x)
def fake(v):
    # هر تماس از خودِ سرور (loopback یا آی‌پیِ عمومیِ همین سرور) گوشی نیست: بازبین‌ها/curl ِ نصب؛ UA ِ بازبین هم از هر جا
    ua = str(v.get('ua', '')); ip = str(v.get('ip', ''))
    return isinstance(v, dict) and (ua.startswith(SELFTEST_UA) or ip in SELF_IPS)
bad = [k for k, v in seen.items() if isinstance(v, dict) and fake(v)]
print('entries: %s' % ', '.join('%s@%s(%s)' % (k, v.get('at', '?'), v.get('ip', '?')) for k, v in seen.items() if isinstance(v, dict)))
print('fake entries: %s' % (', '.join(bad) or 'none'))
real = os.environ.get('REAL_POLL', '')
new = dict(seen)
for k in bad:
    new.pop(k, None)
if 'poll_phone' in bad and real:
    e, ip, ua = real.split('|', 2)
    at = datetime.datetime.fromtimestamp(int(e), datetime.timezone.utc).isoformat()
    new['poll_phone'] = {'at': at, 'ip': ip, 'ua': ua[:120], 'auth': 'open', 'restored_from': 'nginx log (chgpolish)'}
    print('poll_phone -> %s from %s (nginx log)' % (at, ip))
if os.environ.get('APPLY') == '1':
    if bad:
        cache.set(SEEN_KEY, new, None)
        print('APPLIED')
    else:
        print('NOTHING TO DO')
else:
    print('dry run (use --apply to write)')
"
RC=$?
[ "$RC" = 0 ] && echo DONE || { echo FAILED; exit 1; }
