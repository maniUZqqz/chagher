#!/bin/bash
# chgsec-rollback.sh — برگشتِ امنِ نصبِ chgsec با «وصلهٔ معکوس»، نه بازنویسیِ کورِ کلِ فایل‌ها (chgpolish، ۱۴۰۵/۰۹/۲۸).
#
# چرا: rollback.sh ِ قبلی کلِ فایل‌ها را از code-before.tgz برمی‌گرداند و یونیت و env را هم کامل جایگزین می‌کرد؛ بعد از نصبِ chgmkt3f و chgfield که
#   همان فایل‌ها (settings.py، settings_server.py، admin.py، views.py، views_panel.py، serializers.py، مستندات) را عوض کرده‌اند، آن کار تغییراتِ آن‌ها را
#   بی‌صدا پاک می‌کرد (و کلیدِ گیت‌وی و اجباری‌بودنش را هم از env برمی‌داشت).
# حالا:
#   ۱) کد: `git apply -R --check` با chgsec.rooted.patch ِ همین پوشه روی درختِ زنده. اگر تمیز برعکس می‌شود فقط **همان تکه‌های chgsec** برگردانده می‌شوند
#      (تغییرِ لاین‌های بعدی در جاهای دیگرِ همان فایل‌ها می‌ماند؛ فایل‌های تازهٔ chgsec اگر از آن روز دست نخورده‌اند حذف می‌شوند).
#      اگر برعکس نمی‌شود (کسی همان خط‌ها را بعداً عوض کرده) **هیچ چیزی دست نمی‌خورد**: فهرستِ فایل/تکه‌های ناسازگار چاپ و با کدِ ۳ خارج می‌شود.
#      استثنا (۱۴۰۵/۰۹/۲۹): فایل‌های مستند (*.md، مثلِ CHANGELOG-fa.md که هر لاین بالایش می‌نویسد) اگر برعکس نشوند دست‌نخورده می‌مانند و گفته می‌شود.
#   ۲) یونیت: فقط اگر تنها فرقش با نسخهٔ پیش از نصب همان خطِ SMS_RETURN_CODE_IN_RESPONSE است برگردانده می‌شود؛ وگرنه دست نمی‌خورد و گفته می‌شود.
#   ۳) env: هرگز خودکار برنمی‌گردد (کدِ قدیمی متغیرهای SMS_GATEWAY_* را نادیده می‌گیرد، پس لازم نیست؛ و بازنویسی تغییراتِ بعدیِ مالک را پاک می‌کند).
#      فرمانِ دستی چاپ می‌شود.
#   ۴) daemon-reload + ری‌استارت + سلامتِ سایت. دیتابیس دست نمی‌خورد (chgsec مهاجرتی نداشت).
# استفاده (root):  bash <پوشهٔ بکاپ>/rollback.sh [--check]     ‎--check‎ = فقط بگو چه می‌شود، هیچ تغییری نده.
# متغیرها: LIVE (پیش‌فرض /www/wwwroot/Cheghar)، UNIT، DRY=1 (بی systemctl). پوشهٔ بکاپ = پوشهٔ خودِ این فایل (BK).
set -u
BK="${BK:-$(cd "$(dirname "$(readlink -f "$0")")" && pwd)}"
LIVE="${LIVE:-/www/wwwroot/Cheghar}"
GYM="$LIVE/backend/gym"
UNIT="${UNIT:-/etc/systemd/system/cheghar.service}"
ENVFILE="${ENVFILE:-/etc/cheghar/cheghar.env}"
DRY="${DRY:-0}"
CHECK=0; [ "${1:-}" = "--check" ] && CHECK=1
PATCH="$BK/chgsec.rooted.patch"
echo "== rollback chgsec (reverse patch) from $BK -> $LIVE$([ $CHECK = 1 ] && echo '  [--check: nothing will change]')"
[ -f "$PATCH" ] || { echo "REFUSED: $PATCH not found - cannot reverse precisely; nothing changed"; exit 2; }
cd "$LIVE" || { echo "REFUSED: no live tree $LIVE"; exit 2; }
# درختِ زنده مخزنِ گیت نیست؛ نگذار git یک مخزنِ بالاتر را پیدا کند (آن‌وقت مسیرهای وصله نسبت به ریشهٔ آن مخزن خوانده می‌شدند)
export GIT_CEILING_DIRECTORIES="$(dirname "$LIVE")"
[ -e "$LIVE/.git" ] && { echo "REFUSED: $LIVE is a git work tree - use git itself to revert there"; exit 2; }

# ۱) کد. مستندات (*.md، مثلاً CHANGELOG-fa.md که هر لاین بالایش می‌نویسد) اگر برعکس نشوند کنار گذاشته می‌شوند — برگشتِ متن لازمِ برگشتِ رفتار نیست؛
#    ولی اگر حتی یک فایلِ غیرِ md برعکس نشود، امتناع (هیچ چیز دست نمی‌خورد).
EXCL=()
if ! ERR=$(git -c core.autocrlf=false apply -R --check -p1 "$PATCH" 2>&1); then
  BADF=$(echo "$ERR" | sed -nE 's/^error: (.+): patch does not apply$/\1/p' | sort -u)   # خطاهای دیگر ⇒ بررسیِ دوم شکست می‌خورد ⇒ امتناع
  NONMD=$(echo "$BADF" | grep -v '\.md$' | grep -v '^$')
  if [ -z "$NONMD" ] && [ -n "$BADF" ]; then
    for f in $BADF; do EXCL+=("--exclude=$f"); done
    if ERR=$(git -c core.autocrlf=false apply -R --check -p1 "${EXCL[@]}" "$PATCH" 2>&1); then
      echo "docs: changed by later lanes, left as they are (not reversed): $(echo $BADF)"
    else
      NONMD="(after leaving the docs out) $ERR"
    fi
  fi
  if [ -n "$NONMD" ]; then
    echo "REFUSED: the live files changed on the same lines after chgsec; reversing would overwrite later work. Nothing was changed."
    echo "Conflicting files/hunks (git apply -R --check):"
    echo "$ERR" | sed -n 's/^error: //p' | head -30 | sed 's/^/  /'
    echo "What to do: revert only the chgsec parts of these files by hand (diff: $PATCH), or switch off the single feature with its env key"
    echo "  (docs/SECURITY-fa.md section 6: CHAGHER_SECURE_COOKIES=0, CHAGHER_HSTS_SECONDS=0, CHAGHER_FORCE_HTTPS=0, SMS_GATEWAY_ENFORCE=0)."
    exit 3
  fi
fi
echo "code: the chgsec hunks reverse cleanly ($(git apply --numstat "$PATCH" | wc -l) files)"

# ۲) یونیت: فقط اگر جز خطِ SMS_RETURN_CODE_IN_RESPONSE همان نسخهٔ پیش از نصب است
UNIT_OK=0
if [ -f "$BK/cheghar.service.before" ] && [ -f "$UNIT" ]; then
  if diff -q <(grep -v '^Environment="SMS_RETURN_CODE_IN_RESPONSE=' "$UNIT") <(grep -v '^Environment="SMS_RETURN_CODE_IN_RESPONSE=' "$BK/cheghar.service.before") >/dev/null; then
    UNIT_OK=1; echo "unit: only the SMS_RETURN_CODE_IN_RESPONSE line differs -> will be restored"
  else
    echo "unit: changed by someone else since chgsec -> NOT restored (compare: diff $BK/cheghar.service.before $UNIT)"
  fi
fi
echo "env: never restored automatically (old code ignores SMS_GATEWAY_*). By hand if really needed: cp -p $BK/cheghar.env.before $ENVFILE"
[ "$CHECK" = 1 ] && { echo "check only: nothing changed"; exit 0; }

git -c core.autocrlf=false apply -R -p1 "${EXCL[@]}" "$PATCH" || { echo "FAILED: git apply -R failed after a clean check - nothing should have changed; inspect $LIVE"; exit 4; }
if [ -s "$BK/added-files.txt" ]; then
  while read -r f; do [ -n "$f" ] && [ -d "$LIVE/$(dirname "$f")" ] && rmdir --ignore-fail-on-non-empty "$LIVE/$(dirname "$f")" 2>/dev/null; done < "$BK/added-files.txt"
fi
[ "$UNIT_OK" = 1 ] && cp -p "$BK/cheghar.service.before" "$UNIT"
chown -R www:www "$GYM/gym" "$GYM/app" 2>/dev/null
if [ "$DRY" != 1 ]; then
  systemctl daemon-reload; systemctl restart cheghar.service; sleep 3
  echo "service: $(systemctl is-active cheghar.service) site: $(curl -s -o /dev/null -w '%{http_code}' --max-time 20 http://127.0.0.1:8001/)"
fi
echo "rollback done (chgsec hunks reversed; later lanes' changes kept)"
