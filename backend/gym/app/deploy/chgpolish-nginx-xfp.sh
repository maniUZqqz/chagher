#!/bin/bash
# chgpolish-nginx-xfp.sh — بلوکِ :80 ِ chagher.ir دیگر هدرِ X-Forwarded-Proto ِ فرستادهٔ کلاینت را باور نمی‌کند (chgpolish، ۱۴۰۵/۰۹/۲۸).
#
# مشکل: در zz-chagher.conf ِ nginx، ‎map $http_x_forwarded_proto $chagher_need_https‎ بود ⇒ هر کس روی http ِ ساده هدرِ «X-Forwarded-Proto: https»
#   می‌فرستاد، جنگو را بی‌ریدایرکت روی http می‌گرفت و جنگو درخواست را https می‌پنداشت (کوکیِ Secure روی http …). مرورگرها این هدر را نمی‌فرستند، پس خطر کم
#   بود ولی SECURITY-fa می‌گفت «:80 ِ chagher.ir ریدایرکت است» و درست نبود.
# اصلاح: کلیدِ map «آدرسِ واقعیِ اتصال:هدر» است و فقط سرورِ قبلی (185.239.3.189، که هنگامِ جابه‌جاییِ DNS روی http به ما پروکسی می‌کرد) می‌تواند
#   https را اعلام کند؛ از هر کسِ دیگر :80 همیشه ۳۰۱ به https می‌دهد. مسیرهای گوشیِ پیامک (next-otp/mark-sent) که بلوکِ جدای خودشان را دارند
#   مثلِ قبل بی‌ریدایرکت جواب می‌گیرند و X-Forwarded-Proto را خودِ nginx می‌گذارد.
# insightup (۱۴۰۵/۰۹/۲۹): کامنتِ بالای map در فایلِ nginx فارسی شد (قاعدهٔ کامنتِ فارسیِ دور ۵)؛ اگر map ِ تازه هست ولی کامنتش هنوز انگلیسی است،
#   فقط همان سه خطِ کامنت عوض می‌شود (رفتارِ nginx بی‌تغییر). حالتِ تازهٔ --render فقط فایلِ خروجی را روی stdout می‌نویسد (برای آزمون؛ بی nginx).
# استفاده (root):
#   bash chgpolish-nginx-xfp.sh            (= --check) فایلِ تازه را در یک رونوشتِ موقتِ پیکربندی می‌سازد و با «nginx -t» می‌سنجد؛ زنده دست نمی‌خورد
#   bash chgpolish-nginx-xfp.sh --render   خطِ اول وضعیت (REPLACED/COMMENTED/ALREADY)، بعد متنِ فایلِ تازه روی stdout (هیچ nginx/فایلی دست نمی‌خورد)
#   bash chgpolish-nginx-xfp.sh --apply    بکاپ ⇒ جایگزینی ⇒ nginx -t ⇒ reload ⇒ آزمونِ curl؛ هر شکست ⇒ برگشتِ خودکار به فایلِ قبلی + reload
# متغیرها: CONF (پیش‌فرض /www/server/panel/vhost/nginx/zz-chagher.conf)، BK (پوشهٔ بکاپ؛ پیش‌فرض /root/backups/chg_chgpolish-<تاریخ>)
# آخرین خط: DONE یا FAILED. اجرای دوباره بی‌اثر است (اگر map ِ تازه هست فقط می‌سنجد).
set -u
CONF="${CONF:-/www/server/panel/vhost/nginx/zz-chagher.conf}"
NGX_CONF_DIR="${NGX_CONF_DIR:-/www/server/nginx/conf}"
VHOST_DIR="$(dirname "$CONF")"
BK="${BK:-/root/backups/chg_chgpolish-$(date +%Y%m%d)}"
MODE="${1:---check}"
OLD_SERVER="${OLD_SERVER:-185.239.3.189}"
# فارسی: log — یک خطِ گزارش با ساعت روی stdout. ورودی: متن.
log() { echo "[$(date +%H:%M:%S)] $*"; }
# فارسی: fail — علت را چاپ می‌کند، خطِ آخرِ FAILED می‌نویسد و با کدِ ۱ بیرون می‌رود. ورودی: علت.
fail() { echo "$*"; echo FAILED; exit 1; }
# فارسی: code — فقط کدِ HTTP ِ یک درخواستِ curl (با UA ِ بازبینِ زنده، نه UA ِ گوشی) را چاپ می‌کند. ورودی: آرگومان‌های curl. اثر: یک درخواستِ شبکه.
code() { curl -s -o /dev/null -w '%{http_code}' --max-time 20 -A 'chgsec-live-check/1.1 (nginx xfp)' "$@"; }

[ -f "$CONF" ] || fail "no $CONF"
NEW=$(mktemp); trap 'rm -f "$NEW"' EXIT
# بلوکِ map را (از «map $http_x_forwarded_proto $chagher_need_https {» تا «}») با نسخهٔ امن عوض می‌کند؛ بقیهٔ فایل بایت‌به‌بایت همان می‌ماند.
OLD_SERVER="$OLD_SERVER" python3 - "$CONF" "$NEW" <<'PY'
import os, re, sys
src, dst = sys.argv[1], sys.argv[2]
text = open(src, encoding="utf-8").read()
# فارسی (insightup): کامنتِ فارسیِ بالای map — همین سه خط در فایلِ nginx می‌نشیند.
COMMENT_FA = ("# chgpolish (۱۴۰۵/۰۹/۲۸): روی :80 فقط خودِ nginx دربارهٔ http یا https تصمیم می‌گیرد. هدرِ X-Forwarded-Proto ِ فرستادهٔ کلاینت\n"
              "# فقط از سرورِ قبلی %s پذیرفته می‌شود (هنگامِ جابه‌جاییِ DNS روی http به ما پروکسی می‌کرد)؛ از هر کسِ دیگر :80 همیشه به https می‌رود.\n"
              "# کلید «آدرسِ واقعیِ اتصال:هدر» است؛ $realip_remote_addr = آدرسِ واقعیِ اتصالِ TCP (پیش از set_real_ip_from/X-Real-IP)؛ مقدارِ ۱ = ریدایرکت.\n"
              ) % os.environ["OLD_SERVER"]
# فارسی: کامنتِ انگلیسیِ نسخهٔ اولِ chgpolish (اگر هنوز در فایل است فقط همین سه خط با COMMENT_FA عوض می‌شود)
OLD_COMMENT_RX = re.compile(r"# chgpolish \(1405/09/28\): only nginx decides the scheme on :80\.[^\n]*\n#[^\n]*\n# \$realip_remote_addr = the real TCP peer[^\n]*\n")
if 'map "$realip_remote_addr:$http_x_forwarded_proto" $chagher_need_https' in text:
    if len(OLD_COMMENT_RX.findall(text)) == 1:
        open(dst, "w", encoding="utf-8").write(OLD_COMMENT_RX.sub(lambda m: COMMENT_FA, text, count=1)); print("COMMENTED"); sys.exit(0)
    open(dst, "w", encoding="utf-8").write(text); print("ALREADY"); sys.exit(0)
rx = re.compile(r"map \$http_x_forwarded_proto \$chagher_need_https \{.*?\n\}\n", re.S)
if len(rx.findall(text)) != 1:
    print("NOMAP"); sys.exit(3)
new = (COMMENT_FA +
       'map "$realip_remote_addr:$http_x_forwarded_proto" $chagher_need_https {\n'
       "    default                 1;\n"
       '    "%s:https"   0;\n'
       "}\n") % os.environ["OLD_SERVER"]
open(dst, "w", encoding="utf-8").write(rx.sub(lambda m: new, text, count=1)); print("REPLACED")
PY
RC=$?
[ "$RC" = 0 ] || fail "could not find exactly one old map block in $CONF (rc=$RC) - nothing changed"
# فارسی (insightup): --render ⇒ فقط متنِ فایلِ تازه روی stdout (بی nginx، بی diff، بی DONE)؛ برای آزمونِ تبدیل.
[ "$MODE" = "--render" ] && { cat "$NEW"; exit 0; }
diff -u "$CONF" "$NEW" | sed -n '1,30p'

# nginx -t روی رونوشتِ موقتِ کلِ پیکربندی (پوشهٔ conf + vhost ها، با فایلِ تازه به‌جای zz-chagher.conf)
T=$(mktemp -d); trap 'rm -f "$NEW"; python3 -c "import shutil,sys; shutil.rmtree(sys.argv[1], ignore_errors=True)" "$T"' EXIT
cp -a "$NGX_CONF_DIR/." "$T/conf/" 2>/dev/null || { mkdir -p "$T/conf"; cp -a "$NGX_CONF_DIR/." "$T/conf/"; }
mkdir -p "$T/vhost"; cp -a "$VHOST_DIR/." "$T/vhost/"; cp "$NEW" "$T/vhost/$(basename "$CONF")"
sed -i "s#include $VHOST_DIR/\*\.conf;#include $T/vhost/*.conf;#" "$T/conf/nginx.conf"
grep -q "include $T/vhost/\*.conf;" "$T/conf/nginx.conf" || fail "could not point the temp nginx.conf at the temp vhost dir"
nginx -t -c "$T/conf/nginx.conf" > "$T/t.log" 2>&1 || { cat "$T/t.log" | tail -5; fail "nginx -t on the temp copy failed - nothing changed"; }
log "nginx -t on a temp copy with the new map: ok"

if [ "$MODE" != "--apply" ]; then echo "check only (use --apply to install)"; echo DONE; exit 0; fi
cmp -s "$CONF" "$NEW" && { log "already installed - checking behaviour only"; }

mkdir -p "$BK"; chmod 700 "$BK"
[ -f "$BK/zz-chagher.conf.before" ] || cp -p "$CONF" "$BK/zz-chagher.conf.before"
# فارسی: restore — نسخهٔ پیش از نصب (BK/zz-chagher.conf.before) را برمی‌گرداند و اگر nginx -t گذشت reload می‌کند. اثر: نوشتنِ فایلِ زنده + reload.
restore() { cp -p "$BK/zz-chagher.conf.before" "$CONF"; nginx -t >/dev/null 2>&1 && nginx -s reload; log "restored the previous zz-chagher.conf"; }
BEFORE_200=$(code --resolve chagher.ir:443:127.0.0.1 https://chagher.ir/)
cat "$NEW" > "$CONF"
nginx -t > /dev/null 2>&1 || { restore; fail "nginx -t failed with the new file - restored"; }
nginx -s reload || { restore; fail "reload failed - restored"; }
sleep 2
R1=$(code --resolve chagher.ir:80:127.0.0.1 -H 'X-Forwarded-Proto: https' http://chagher.ir/admin/login/)
R2=$(code --resolve chagher.ir:80:127.0.0.1 http://chagher.ir/admin/login/)
R3=$(code --resolve chagher.ir:443:127.0.0.1 https://chagher.ir/)
R4=$(code --resolve chagher.ir:80:127.0.0.1 http://chagher.ir/api/next-otp)
R5=$(code -H 'Host: 87.107.160.17' http://127.0.0.1/chagher/api/next-otp)
log "after: forged-xfp http=$R1 (want 301) plain http=$R2 (301) https=$R3 (was $BEFORE_200) phone http path=$R4 / ip path=$R5 (not 301)"
if [ "$R1" = 301 ] && [ "$R2" = 301 ] && [ "$R3" = "$BEFORE_200" ] && [ "$R4" != 301 ] && [ "$R5" != 301 ] && [ "$R4" != 000 ]; then
  log "installed; backup: $BK/zz-chagher.conf.before (rollback: cp -p it back + nginx -s reload)"
  echo DONE
else
  restore; fail "behaviour check failed - restored"
fi
