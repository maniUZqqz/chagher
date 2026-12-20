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
#   bash chgsec-gateway-key.sh --setup    (chgpolish) فقط راهنمای گوشی را با کلیدِ فعلی دوباره می‌نویسد (کلید و حالت عوض نمی‌شوند)
# پس از هر تغییر: systemctl restart cheghar.service (gunicorn با --preload؛ env فقط موقعِ راه‌اندازی خوانده می‌شود).
# ⚠ کلید هرگز در خروجی/لاگ/گیت چاپ نمی‌شود؛ فقط در env (۶۰۰، root) و فایلِ راهنمای root. (chgpolish) در خطِ فرمانِ هیچ پروسه‌ای هم نمی‌رود:
#   set_var مقدار را از راهِ متغیرِ محیطِ awk می‌دهد، نه آرگومانِ sed (پیش‌تر «sed -i s|^KEY=.*|KEY=<کلید>|» در ps دیده می‌شد).
# (chgpolish) آدرسِ پیشنهادیِ گوشی https://chagher.ir است (کلید و کدها رمزنگاری‌شده می‌روند)؛ http://87.107.160.17 تا وقتی مالک گوشی را
#   دوباره تنظیم کند همچنان کار می‌کند (بلوک‌های :80 ِ nginx مسیرهای next-otp/mark-sent را بی‌ریدایرکت جواب می‌دهند).
set -u
ENVFILE="${ENVFILE:-/etc/cheghar/cheghar.env}"
SETUP="${SETUP:-/root/chgsec-gateway-setup.txt}"
HOST_URL="${HOST_URL:-https://chagher.ir}"
OLD_URL="${OLD_URL:-http://87.107.160.17}"
ACTION="${1:-create}"

[ -f "$ENVFILE" ] || { echo "env file not found: $ENVFILE"; exit 1; }
cur_key() { grep -E '^SMS_GATEWAY_KEY=' "$ENVFILE" | tail -1 | cut -d= -f2- | sed "s/[\"' ]//g"; }
cur_enf() { grep -E '^SMS_GATEWAY_ENFORCE=' "$ENVFILE" | tail -1 | cut -d= -f2- | sed "s/[\"' ]//g"; }
set_var() {   # name value — خطِ موجود را عوض می‌کند یا می‌افزاید؛ مقدار فقط از محیطِ awk (نه argv) و فایل با cat بازنویسی می‌شود (مالک/دسترسی می‌ماند)
  local tmp; tmp=$(umask 077; mktemp) || return 1
  SETVAR_VALUE="$2" awk -v n="$1" 'BEGIN{v=ENVIRON["SETVAR_VALUE"]} index($0, n "=")==1 {print n "=" v; f=1; next} {print} END{if(!f) print n "=" v}' "$ENVFILE" > "$tmp" \
    && cat "$tmp" > "$ENVFILE"
  rm -f "$tmp"
}
mode() {
  local k e; k=$(cur_key); e=$(cur_enf)
  if [ -z "$k" ]; then echo open; elif [ "$e" = 1 ] || [ "$e" = true ]; then echo enforced; else echo soft; fi
}
backup() { cp -p "$ENVFILE" "$ENVFILE.bak-chgsec-$(date +%Y%m%d-%H%M%S)"; }

# راهنمای گوشی را با کلیدِ $1 در $SETUP (۶۰۰، فقط root) می‌نویسد؛ چیزی چاپ نمی‌کند. آدرسِ پیشنهادی https (HOST_URL)، آدرسِ قدیمیِ http (OLD_URL) فقط برای سازگاری.
write_setup() {
  local KEY="$1" HOST_NOPROTO="${HOST_URL#https://}"
  HOST_NOPROTO="${HOST_NOPROTO#http://}"
  ( umask 077; cat > "$SETUP" <<EOF
راهنمای کلیدِ گیت‌وی پیامک (فقط root می‌خواند؛ بعد از استفاده این فایل را پاک کنید)
=====================================================================================
در برنامهٔ گوشی (SMS-and-call / NM-Mobile) ← تنظیماتِ سرور، یکی از این‌ها را بگذارید (حالتِ فعلی: $(mode)):

الف) پیشنهادی — رمزنگاری‌شده (https) و کلید در لاگِ nginx نمی‌آید:
     آدرسِ سرور  = https://gateway:${KEY}@${HOST_NOPROTO}
     مسیرِ دریافت = /api/next-otp      مسیرِ تأیید = /api/mark-sent
   (مسیرهای قدیمیِ /chagher/api/next-otp و /chagher/api/mark-sent هم روی همین آدرس کار می‌کنند.)

ب) اگر برنامه آدرسِ دارای «کاربر:رمز@» را نپذیرفت (کلید در لاگِ دسترسیِ nginx دیده می‌شود، ولی روی https رمزنگاری‌شده می‌رود):
     آدرسِ سرور  = ${HOST_URL}
     مسیرِ دریافت = /api/next-otp?key=${KEY}
     مسیرِ تأیید  = /api/mark-sent?key=${KEY}

ج) فقط برای سازگاری با تنظیمِ قدیمیِ گوشی (http ِ ساده؛ کلید و کدها رمزنگاری نمی‌شوند — هر وقت شد به «الف» بروید):
     آدرسِ سرور  = http://gateway:${KEY}@${OLD_URL#http://}      مسیرها: /chagher/api/next-otp و /chagher/api/mark-sent

بعد: در ادمین ← صف پیامک بنرِ سبزِ «گوشی با کلید می‌خواند ✓» را ببینید. اگر هنوز اجباری نیست، روی سرور:
   bash /www/wwwroot/Cheghar/backend/gym/app/deploy/chgsec-gateway-key.sh --enforce
   systemctl restart cheghar.service
برگشت: ... --soft  (و ری‌استارت)
EOF
  )
  chmod 600 "$SETUP"
}

case "$ACTION" in
  --status) echo "gateway key mode: $(mode)"; exit 0 ;;
  --enforce)
    [ -n "$(cur_key)" ] || { echo "no key yet - run without arguments first"; exit 1; }
    backup; set_var SMS_GATEWAY_ENFORCE 1; echo "enforced (restart cheghar.service to apply)"; exit 0 ;;
  --soft) backup; set_var SMS_GATEWAY_ENFORCE 0; echo "soft (restart cheghar.service to apply)"; exit 0 ;;
  --setup)
    [ -n "$(cur_key)" ] || { echo "no key yet - run without arguments first"; exit 1; }
    write_setup "$(cur_key)"; echo "phone instructions rewritten (https first): $SETUP (root only; key and mode unchanged: $(mode))"; exit 0 ;;
  create|--rotate) ;;
  *) echo "unknown option: $ACTION"; exit 2 ;;
esac

if [ -n "$(cur_key)" ] && [ "$ACTION" != "--rotate" ]; then
  echo "key already set (mode: $(mode)); nothing to do. Use --rotate for a new key, --setup to rewrite the phone instructions."
  exit 0
fi
backup
KEY=$(python3 -c 'import secrets; print(secrets.token_urlsafe(24))')
set_var SMS_GATEWAY_KEY "$KEY"
[ -n "$(cur_enf)" ] || set_var SMS_GATEWAY_ENFORCE 0
chmod 600 "$ENVFILE"
write_setup "$KEY"
echo "key created in $ENVFILE (mode: $(mode)); phone instructions: $SETUP (root only). Restart cheghar.service to apply."
