#!/bin/bash
# chgpolish-rollback.sh — برگشتِ امنِ نصبِ chgpolish با «وصلهٔ معکوس»، نه بازنویسیِ کورِ کلِ فایل‌ها (insightup، ۱۴۰۵/۰۹/۲۹).
#
# چرا: rollback.sh ِ اولیهٔ chgpolish کلِ فایل‌های وصله را از files.tar برمی‌گرداند (tar -xpf)، کلِ zz-chagher.conf را با نسخهٔ پیش از نصب
#   عوض می‌کرد و rollback.sh ِ کورِ قدیمیِ chgsec را هم پس می‌گذاشت؛ اگر لاین‌های بعدی (chgfield، chgmkt3 …) همان فایل‌ها را عوض کرده بودند،
#   کارشان بی‌صدا پاک می‌شد. حالا (همان روشِ chgsec-rollback.sh):
#   ۱) کد: `git apply -R --check` با chgpolish.rooted.patch ِ پوشهٔ بکاپ روی درختِ زنده. اگر تمیز برعکس می‌شود فقط **همان تکه‌های chgpolish**
#      برمی‌گردند (فایل‌های تازهٔ chgpolish حذف می‌شوند؛ تغییرِ لاین‌های بعدی در جاهای دیگرِ همان فایل‌ها می‌ماند). اگر برعکس نمی‌شود **هیچ چیزی
#      دست نمی‌خورد** (کدِ ۳ + فهرستِ تکه‌های ناسازگار). مستندها (*.md) اگر برعکس نشوند دست‌نخورده می‌مانند و گفته می‌شود.
#   ۲) nginx: فقط بلوکِ map ِ chgpolish (با کامنت‌های درست بالایش) با بلوکِ map ِ نسخهٔ پیش از نصب عوض می‌شود؛ بقیهٔ فایل (تغییرِ دیگران) می‌ماند.
#      map ِ chgpolish نیست ⇒ کاری نمی‌کند. بعد nginx -t و reload؛ شکست ⇒ فایلِ لحظهٔ پیش برمی‌گردد.
#   ۳) nm_insight: فقط اگر نسخهٔ نصب‌شده هنوز همان ۱٫۲٫۴ ِ chgpolish است به نسخهٔ پیشین (nm_insight-version.txt) برمی‌گردد؛ نسخهٔ تازه‌ترِ
#      لاینِ بعدی دست نمی‌خورد. علامتِ رباتِ بازطبقه‌بندی (reclassified.json) فقط برای همان شناسه‌ها و فقط اگر دلیل هنوز «scanner:» است برداشته می‌شود.
#   ۴) rollback.sh ِ امنِ chgsec و راهنمای گوشی **برنمی‌گردند** (نسخهٔ کورِ قدیمی خطرناک بود)؛ فرمانِ دستی چاپ می‌شود.
#   ۵) ری‌استارت + سلامت. دیتابیس برنمی‌گردد (chgpolish مهاجرت نداشت).
# استفاده (root):  bash <پوشهٔ بکاپ>/rollback.sh [--check]     ‎--check‎ = فقط بگو چه می‌شود، هیچ تغییری نده.
# متغیرها: LIVE (پیش‌فرض /www/wwwroot/Cheghar)، CONF (فایلِ nginx)، DRY=1 (بی nginx -t/reload، pip، manage.py و systemctl؛ برای آزمون).
#   پوشهٔ بکاپ = پوشهٔ خودِ این فایل (BK). نیاز در BK: chgpolish.rooted.patch؛ اختیاری: zz-chagher.conf.before، reclassified.json، nm_insight-version.txt،
#   on-top/*.patch (وصله‌های بعدی روی همان فایل‌ها، مثلِ insightup.rooted.patch؛ اول برعکس می‌شوند). بررسی اول روی رونوشتِ موقت انجام می‌شود.
set -u
BK="${BK:-$(cd "$(dirname "$(readlink -f "$0")")" && pwd)}"
LIVE="${LIVE:-/www/wwwroot/Cheghar}"
GYM="$LIVE/backend/gym"
CONF="${CONF:-/www/server/panel/vhost/nginx/zz-chagher.conf}"
ENVFILE="${ENVFILE:-/etc/cheghar/cheghar.env}"
DRY="${DRY:-0}"
CHGPOLISH_VER="${CHGPOLISH_VER:-1.2.4}"
CHECK=0; [ "${1:-}" = "--check" ] && CHECK=1
PATCH="$BK/chgpolish.rooted.patch"
echo "== rollback chgpolish (reverse patch) from $BK -> $LIVE$([ $CHECK = 1 ] && echo '  [--check: nothing will change]')"
[ -f "$PATCH" ] || { echo "REFUSED: $PATCH not found - cannot reverse precisely; nothing changed"; exit 2; }
cd "$LIVE" || { echo "REFUSED: no live tree $LIVE"; exit 2; }
# درختِ زنده مخزنِ گیت نیست؛ نگذار git مخزنِ بالاتری را پیدا کند (آن‌وقت مسیرهای وصله نسبت به ریشهٔ آن خوانده می‌شدند)
export GIT_CEILING_DIRECTORIES="$(dirname "$LIVE")"
[ -e "$LIVE/.git" ] && { echo "REFUSED: $LIVE is a git work tree - use git itself to revert there"; exit 2; }

# ---------------------------------------------------------------- ۱) کد (پشته: اول وصله‌های رویِ chgpolish، بعد خودِ chgpolish)
# وصله‌هایی که بعداً روی همان فایل‌های chgpolish نشسته‌اند (مثلِ insightup که chgpolish-nginx-xfp.sh را عوض کرد) در BK/on-top/*.patch می‌آیند و
# **اول** برعکس می‌شوند (تازه‌ترین نام اول)؛ بی آن‌ها برگشتِ فایلی که chgpolish ساخته و بعد عوض شده امتناع می‌شد.
STACK=()
for p in $(ls "$BK"/on-top/*.patch 2>/dev/null | sort -r); do STACK+=("$p"); done
STACK+=("$PATCH")
# فارسی: rev_one — یک وصله را در پوشهٔ dir برعکس می‌کند؛ فایل‌های *.md ِ ناسازگار کنار گذاشته و گفته می‌شوند.
#   ورودی: dir، patch؛ خروجی: کدِ ۰ (برعکس شد) یا ۳ (تداخلِ کد؛ هیچ چیزی از این وصله نوشته نشد) + پیام روی stdout. اثر: نوشتن در dir.
rev_one() {
  local dir=$1 patch=$2 err badf nonmd f; local excl=()
  if ! err=$(cd "$dir" && git -c core.autocrlf=false apply -R --check -p1 "$patch" 2>&1); then
    badf=$(echo "$err" | sed -nE 's/^error: (.+): patch does not apply$/\1/p' | sort -u)
    nonmd=$(echo "$badf" | grep -v '\.md$' | grep -v '^$')
    if [ -z "$nonmd" ] && [ -n "$badf" ]; then
      for f in $badf; do excl+=("--exclude=$f"); done
      if err=$(cd "$dir" && git -c core.autocrlf=false apply -R --check -p1 "${excl[@]}" "$patch" 2>&1); then
        echo "docs: changed by later lanes, left as they are (not reversed) [$(basename "$patch")]: $(echo $badf)"
      else
        nonmd="(after leaving the docs out) $err"
      fi
    fi
    if [ -n "$nonmd" ]; then
      echo "Conflicting files/hunks of $(basename "$patch") (git apply -R --check):"
      echo "$err" | sed -n 's/^error: //p' | head -30 | sed 's/^/  /'
      return 3
    fi
  fi
  (cd "$dir" && git -c core.autocrlf=false apply -R -p1 "${excl[@]}" "$patch") || return 3
  return 0
}
# بررسی روی رونوشتِ موقتِ همان فایل‌ها (وصله‌ها پشتِ سرِ هم برعکس می‌شوند؛ زنده دست نمی‌خورد)
SIM=$(mktemp -d); trap 'rm -f "${NGX_NEW:-}"; python3 -c "import shutil,sys; shutil.rmtree(sys.argv[1], ignore_errors=True)" "$SIM"' EXIT
export GIT_CEILING_DIRECTORIES="$(dirname "$LIVE"):$(dirname "$SIM")"
for p in "${STACK[@]}"; do
  sed -nE 's#^diff --git a/(.+) b/.*#\1#p' "$p"
done | sort -u | while read -r f; do
  [ -e "$LIVE/$f" ] && { mkdir -p "$SIM/$(dirname "$f")"; cp -p "$LIVE/$f" "$SIM/$f"; }
done
for p in "${STACK[@]}"; do
  if ! OUT=$(rev_one "$SIM" "$p"); then
    echo "$OUT"
    echo "REFUSED: the live files changed on the same lines after chgpolish; reversing would overwrite later work. Nothing was changed."
    echo "What to do: put the later patch that touched these lines into $BK/on-top/ (it is reversed first), or revert the chgpolish parts by hand (diff: $PATCH)."
    exit 3
  fi
  [ -n "$OUT" ] && echo "$OUT"
done
echo "code: the chgpolish hunks reverse cleanly ($(git apply --numstat "$PATCH" | wc -l) files; $((${#STACK[@]} - 1)) later patch(es) on top reversed first)"

# ---------------------------------------------------------------- ۲) nginx: فقط بلوکِ map ِ chgpolish
NGX_NEW=$(mktemp)
NGX_STATE=none
if [ -f "$CONF" ] && [ -f "$BK/zz-chagher.conf.before" ]; then
  # فارسی: بلوکِ map ِ chgpolish (و کامنت‌های چسبیده بالایش) را با بلوکِ map ِ نسخهٔ پیش از نصب عوض می‌کند؛ خروجی: ALREADY|REVERSED|NOOLD
  NGX_STATE=$(python3 - "$CONF" "$BK/zz-chagher.conf.before" "$NGX_NEW" <<'PY'
import re, sys
live, before, dst = sys.argv[1:4]
text = open(live, encoding="utf-8").read()
old = open(before, encoding="utf-8").read()
new_rx = re.compile(r'(?:#[^\n]*\n)*map "\$realip_remote_addr:\$http_x_forwarded_proto" \$chagher_need_https \{.*?\n\}\n', re.S)
old_rx = re.compile(r'map \$http_x_forwarded_proto \$chagher_need_https \{.*?\n\}\n', re.S)
if len(new_rx.findall(text)) != 1:
    open(dst, "w", encoding="utf-8").write(text); print("ALREADY"); sys.exit(0)
m = old_rx.findall(old)
if len(m) != 1:
    open(dst, "w", encoding="utf-8").write(text); print("NOOLD"); sys.exit(0)
open(dst, "w", encoding="utf-8").write(new_rx.sub(lambda _m: m[0], text, count=1)); print("REVERSED")
PY
)
fi
case "$NGX_STATE" in
  REVERSED) echo "nginx: the chgpolish map block will be replaced by the pre-chgpolish one (the rest of $CONF is kept)";;
  ALREADY)  echo "nginx: no chgpolish map in $CONF - nothing to do";;
  NOOLD)    echo "nginx: the backup has no old map block - $CONF NOT changed";;
  *)        echo "nginx: $CONF or $BK/zz-chagher.conf.before missing - NOT changed";;
esac

# ---------------------------------------------------------------- ۳) nm_insight (فقط اگر هنوز نسخهٔ chgpolish است)
PREV_VER=$(sed -nE 's/^Version: *//p' "$BK/nm_insight-version.txt" 2>/dev/null | head -1)
CUR_VER=""
[ -x "$GYM/venv/bin/pip" ] && CUR_VER=$("$GYM/venv/bin/pip" show nm_insight 2>/dev/null | sed -nE 's/^Version: *//p')
WHEEL_BACK=0
if [ -n "$PREV_VER" ] && [ "$CUR_VER" = "$CHGPOLISH_VER" ] && [ -f "/opt/nm-insight/dist/nm_insight-$PREV_VER-py3-none-any.whl" ]; then
  WHEEL_BACK=1; echo "nm_insight: $CUR_VER -> $PREV_VER (wheel + collectstatic)"
else
  echo "nm_insight: installed '${CUR_VER:-?}' is not chgpolish's $CHGPOLISH_VER (or no previous wheel) - NOT changed"
fi
[ -s "$BK/reclassified.json" ] && echo "bots: the visitors/sessions in reclassified.json lose their scanner flag (only if the reason is still scanner:)"
echo "chgsec rollback.sh / phone guide: NOT restored (the old blind rollback was unsafe). By hand only if really needed:"
echo "  cp -p $BK/chgsec-gateway-setup.txt.before /root/chgsec-gateway-setup.txt"
[ "$CHECK" = 1 ] && { echo "check only: nothing changed"; exit 0; }

# ---------------------------------------------------------------- اجرا
for p in "${STACK[@]}"; do
  rev_one "$LIVE" "$p" > /dev/null || { echo "FAILED: reversing $(basename "$p") failed on the live tree after a clean simulation - inspect $LIVE"; exit 4; }
done
chown -R www:www "$GYM/app" "$GYM/gym" "$LIVE/docs" "$LIVE/tools" 2>/dev/null
if [ "$NGX_STATE" = REVERSED ]; then
  PREV=$(mktemp); cp -p "$CONF" "$PREV"
  cat "$NGX_NEW" > "$CONF"
  if [ "$DRY" != 1 ]; then
    if nginx -t >/dev/null 2>&1 && nginx -s reload; then echo "nginx: map restored + reloaded"
    else cp -p "$PREV" "$CONF"; nginx -t >/dev/null 2>&1 && nginx -s reload; echo "nginx: test/reload failed - kept the chgpolish map"; fi
  else echo "nginx: map restored (DRY: no nginx -t/reload)"; fi
  rm -f "$PREV"
fi
if [ "$DRY" != 1 ]; then
  # فارسی: env ِ سرویس (۶۰۰، فقط root) را root می‌خواند و از stdin به پوستهٔ www می‌دهد (نه argv).
  mng() { grep -vE '^\s*(#|$)' "$ENVFILE" | runuser -u www -- bash -c "set -a; eval \"\$(cat)\"; set +a; cd $GYM && $GYM/venv/bin/python -X utf8 manage.py \"\$@\" --settings=gym.settings_server" _ "$@"; }
  if [ -s "$BK/reclassified.json" ]; then
    install -m 644 "$BK/reclassified.json" /tmp/chgpolish-recl.json
    mng shell -c "
import json
from nm_insight.models import Visitor, Session
d = json.load(open('/tmp/chgpolish-recl.json'))
print('un-flagged visitors', Visitor.objects.filter(pk__in=d['visitors'], bot_reason__startswith='scanner:').update(is_bot=False, bot_reason=''),
      'sessions', Session.objects.filter(pk__in=d['sessions']).update(is_bot=False))"
    rm -f /tmp/chgpolish-recl.json
  fi
  if [ "$WHEEL_BACK" = 1 ]; then
    "$GYM/venv/bin/pip" install --no-deps --no-cache-dir --force-reinstall -q "/opt/nm-insight/dist/nm_insight-$PREV_VER-py3-none-any.whl"
    mng collectstatic --noinput -v 0; chown -R www:www "$GYM/static/nm_insight" 2>/dev/null
  fi
  systemctl restart cheghar.service; sleep 5
  echo "service: $(systemctl is-active cheghar.service) site: $(curl -s -o /dev/null -w '%{http_code}' --max-time 20 http://127.0.0.1:8001/)"
fi
echo "rollback done (chgpolish hunks reversed; later lanes' changes kept)"
