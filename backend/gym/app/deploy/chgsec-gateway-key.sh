#!/bin/bash
# chgsec-gateway-key.sh — کلیدِ گیت‌وی پیامک (SMS_GATEWAY_KEY) را در env سرویسِ چغر می‌سازد/عوض می‌کند و حالتِ نرم/اجباری را می‌گذارد.
#
# چرا: GET /api/next-otp بدونِ کلید همهٔ کدهای در صف (از جمله «فراموشیِ رمزِ» همهٔ کاربران) را به هر کسی می‌داد؛ docs/SECURITY-fa.md بخشِ ۴.
# استفاده (روی سرور، با root):
#   bash chgsec-gateway-key.sh            کلید را اگر نیست می‌سازد (حالتِ نرم: SMS_GATEWAY_ENFORCE=0) و راهنمای گوشی را در /root/chgsec-gateway-setup.txt (فقط root) می‌نویسد
#   bash chgsec-gateway-key.sh --status   فقط حالت را می‌گوید: open | soft | enforced (کلید را چاپ نمی‌کند)
#   bash chgsec-gateway-key.sh --enforce  اجباری (بعد از اینکه گوشی با کلید خواند و ادمین بنرِ سبز نشان داد)
#   bash chgsec-gateway-key.sh --soft     برگشت به نرم
#   bash chgsec-gateway-key.sh --rotate   کلیدِ تازه (گوشی باید دوباره تنظیم شود)
# پس از هر تغییر: systemctl restart cheghar.service (gunicorn با --preload؛ env فقط موقعِ راه‌اندازی خوانده می‌شود).
# ⚠ کلید هرگز در خروجی/لاگ/گیت چاپ نمی‌شود؛ فقط در env (۶۰۰، root) و فایلِ راهنمای root.
set -u
ENVFILE="${ENVFILE:-/etc/cheghar/cheghar.env}"
SETUP="${SETUP:-/root/chgsec-gateway-setup.txt}"
HOST_URL="${HOST_URL:-http://87.107.160.17}"
ACTION="${1:-create}"

[ -f "$ENVFILE" ] || { echo "env file not found: $ENVFILE"; exit 1; }
cur_key() { grep -E '^SMS_GATEWAY_KEY=' "$ENVFILE" | tail -1 | cut -d= -f2- | sed "s/[\"' ]//g"; }
cur_enf() { grep -E '^SMS_GATEWAY_ENFORCE=' "$ENVFILE" | tail -1 | cut -d= -f2- | sed "s/[\"' ]//g"; }
set_var() {   # name value — خطِ موجود را عوض می‌کند یا می‌افزاید
  if grep -qE "^$1=" "$ENVFILE"; then sed -i "s|^$1=.*|$1=$2|" "$ENVFILE"; else printf '%s=%s\n' "$1" "$2" >> "$ENVFILE"; fi
}
mode() {
  local k e; k=$(cur_key); e=$(cur_enf)
  if [ -z "$k" ]; then echo open; elif [ "$e" = 1 ] || [ "$e" = true ]; then echo enforced; else echo soft; fi
}
backup() { cp -p "$ENVFILE" "$ENVFILE.bak-chgsec-$(date +%Y%m%d-%H%M%S)"; }

case "$ACTION" in
  --status) echo "gateway key mode: $(mode)"; exit 0 ;;
  --enforce)
    [ -n "$(cur_key)" ] || { echo "no key yet - run without arguments first"; exit 1; }
    backup; set_var SMS_GATEWAY_ENFORCE 1; echo "enforced (restart cheghar.service to apply)"; exit 0 ;;
  --soft) backup; set_var SMS_GATEWAY_ENFORCE 0; echo "soft (restart cheghar.service to apply)"; exit 0 ;;
  create|--rotate) ;;
  *) echo "unknown option: $ACTION"; exit 2 ;;
esac

if [ -n "$(cur_key)" ] && [ "$ACTION" != "--rotate" ]; then
  echo "key already set (mode: $(mode)); nothing to do. Use --rotate for a new key."
  exit 0
fi
backup
KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')
set_var SMS_GATEWAY_KEY "$KEY"
[ -n "$(cur_enf)" ] || set_var SMS_GATEWAY_ENFORCE 0
chmod 600 "$ENVFILE"
umask 077
cat > "$SETUP" <<EOF
راهنمای کلیدِ گیت‌وی پیامک (فقط root می‌خواند؛ بعد از استفاده این فایل را پاک کنید)
=====================================================================================
در برنامهٔ گوشی (SMS-and-call / NM-Mobile) ← تنظیماتِ سرور، یکی از این دو را بگذارید:

الف) پیشنهادی (کلید در لاگِ nginx نمی‌آید):  آدرسِ سرور =
     http://gateway:${KEY}@87.107.160.17
   مسیرها همان بمانند (/chagher/api/next-otp و /chagher/api/mark-sent).

ب) اگر برنامه آدرسِ دارای «کاربر:رمز@» را نپذیرفت:
   آدرسِ سرور = ${HOST_URL}
   مسیرِ دریافت  = /chagher/api/next-otp?key=${KEY}
   مسیرِ تأیید   = /chagher/api/mark-sent?key=${KEY}

بعد: در ادمین ← صف پیامک بنرِ سبزِ «گوشی با کلید می‌خواند ✓» را ببینید؛ سپس روی سرور:
   bash /www/wwwroot/Cheghar/backend/gym/app/deploy/chgsec-gateway-key.sh --enforce
   systemctl restart cheghar.service
برگشت: ... --soft  (و ری‌استارت)
EOF
chmod 600 "$SETUP"
echo "key created in $ENVFILE (mode: $(mode)); phone instructions: $SETUP (root only). Restart cheghar.service to apply."
