#!/bin/bash
# chgsec-live-check.sh — بازبینِ زندهٔ امنیتِ کدِ پیامکی روی سرویسِ cheghar (بدونِ فرستادنِ پیامکِ واقعی؛ فقط روی شمارهٔ آزمونِ غیرِ واقعی).
#
# هر بررسی یک خطِ PASS/FAIL چاپ می‌کند؛ کدِ خروج ۰ فقط اگر هیچ FAIL نباشد. بیشترِ درخواست‌ها مستقیم به gunicorn (http://127.0.0.1:8001) می‌روند و
# هدرهای nginx را (Host، X-Forwarded-Proto) خودشان می‌گذارند؛ بدونِ X-Real-IP، پس «کنترل بازدید» آن‌ها را ثبت نمی‌کند. چند بررسیِ آخر از خودِ nginx
# (https://panel.، https://app.، http://app.، آدرسِ آی‌پیِ گوشیِ پیامک) با --resolve به 127.0.0.1 می‌گذرند (NGINX=0 خاموششان می‌کند).
# شمارهٔ آزمون (پیش‌فرض 00000000007) با پیشوندِ SMS_TEST_PHONE_PREFIX (0000) است: ردیفِ صفش هرگز به گوشیِ پیامک داده نمی‌شود (sms_gateway.rows_for_gateway)
# و هیچ موبایلی با 0000 شروع نمی‌شود ⇒ هیچ پیامکِ واقعی‌ای ساخته نمی‌شود. بازبین همین را هم زنده می‌سنجد (next-otp ردیفِ آزمون را نمی‌دهد).
# چرخهٔ ثبت‌نامِ آزمایشی (--register): کد را از ردیفِ صف می‌خواند و ردیف را «ارسال‌شده + بی‌کد» می‌کند، شمارهٔ آزمون را ثبت‌نام و وارد می‌کند و در پایان
# کاربر/توکن/ردیف‌ها را پاک می‌کند (trap).
# استفاده: bash chgsec-live-check.sh [--register]   (متغیرها: BASE، TESTPHONE، GYM، ENVFILE، NGINX، RUNAS=کاربرِ manage.py، پیش‌فرض www)
#
# chgpolish (۱۴۰۵/۰۹/۲۸) — سه اصلاح پس از بازبینیِ مستقل:
#   ۱) هر درخواست UA ِ خودِ بازبین را دارد (SELFTEST_UA، نه «Dart» ِ گوشی)؛ سرور تماسِ loopback با این UA را در وضعیتِ «آخرین تماسِ گوشی»
#      (کشِ sms_gateway_seen) ثبت نمی‌کند ⇒ بازبین دیگر بنرِ «گوشی آخرین بار … خواند» ِ ادمین را جعل نمی‌کند و به آن کش دست نمی‌زند.
#   ۲) «کدِ مصرف‌شده دوباره کار نمی‌کند» واقعاً تک‌مصرف‌بودنِ verify_registration_code را می‌سنجد: کاربرِ آزمون اول پاک می‌شود تا ۴۰۰ از
#      خطای یکتاییِ شماره نیاید، بعد همان کد دوباره فرستاده می‌شود و پاسخ باید خطای verification_code باشد.
#   ۳) env ِ سرویس (DJANGO_SECRET_KEY، SMS_GATEWAY_KEY …) دیگر در خطِ فرمان نیست (در ps دیده نمی‌شد): از راهِ stdin به run_with_env_stdin.py می‌رود.
set -u
UA="${SELFTEST_UA:-chgsec-live-check/1.1 (server self-test)}"
case "$UA" in chgsec-live-check*) ;; *) echo "SELFTEST_UA must start with chgsec-live-check"; exit 2 ;; esac
BASE="${BASE:-http://127.0.0.1:8001}"
TESTPHONE="${TESTPHONE:-00000000007}"
NGINX="${NGINX:-1}"
case "$TESTPHONE" in 0000*) ;; *) echo "TESTPHONE must start with 0000 (never a real mobile)"; exit 2 ;; esac
GYM="${GYM:-/www/wwwroot/Cheghar/backend/gym}"
ENVFILE="${ENVFILE:-/etc/cheghar/cheghar.env}"
PY="$GYM/venv/bin/python"
FAILS=0
ok()   { echo "PASS $*"; }
bad()  { echo "FAIL $*"; FAILS=$((FAILS+1)); }
check() { local name="$1"; shift; if "$@"; then ok "$name"; else bad "$name"; fi; }
# curl با هدرهای nginx و UA ِ خودِ بازبین؛ $1=میزبان $2=پروتکلِ X-Forwarded-Proto، بقیه آرگومان‌های curl
req() { local host="$1" proto="$2"; shift 2; curl -s --max-time 25 -A "$UA" -H "Host: $host" -H "X-Forwarded-Proto: $proto" "$@"; }
code() { req "$1" "$2" -o /dev/null -w '%{http_code}' "${@:3}"; }
mg() {   # دستورِ manage.py با کاربرِ RUNAS (پیش‌فرض www) و envِ سرویس از stdin (نه argv؛ run_with_env_stdin.py) — برای خواندنِ ردیفِ صف و پاک‌سازی
  ( cd "$GYM" && grep -vE '^\s*(#|$)' "$ENVFILE" | runuser -u "${RUNAS:-www}" -- env -i HOME=/tmp PATH="$GYM/venv/bin:/usr/local/bin:/usr/bin:/bin" \
      DJANGO_SETTINGS_MODULE=gym.settings_server "$PY" -X utf8 "$GYM/app/deploy/run_with_env_stdin.py" manage.py "$@" )
}

echo "== chgsec live check ($BASE)"
check "site answers 200 (watchdog probe: no proxy headers)" test "$(curl -s -o /dev/null -w '%{http_code}' --max-time 20 $BASE/)" = 200
check "chagher.ir / over https headers = 200" test "$(code chagher.ir https $BASE/)" = 200
check "app.chagher.ir / over https headers = 200" test "$(code app.chagher.ir https $BASE/)" = 200
check "panel.chagher.ir api answers (not 5xx)" test "$(code panel.chagher.ir https $BASE/api/features/)" -lt 500

# پاک‌سازیِ هرچه این بازبین برای شمارهٔ آزمون ساخته (کاربر، توکن، ردیفِ صف، کلیدهای کش)؛ همیشه در پایان اجرا می‌شود
cleanup() { mg shell -c "
from app.models import CustomUser, SMSOutbox
from django.core.cache import cache
from rest_framework.authtoken.models import Token
u = CustomUser.objects.filter(phone_number='$TESTPHONE')
Token.objects.filter(user__in=u).delete(); u.delete()
SMSOutbox.objects.filter(phone='$TESTPHONE').delete()
for k in ('reg_otp:$TESTPHONE', 'reg_otp_tries:$TESTPHONE', 'otpg:send:register:$TESTPHONE', 'reg_otp_emerg:$TESTPHONE'):
    cache.delete(k)
left = CustomUser.objects.filter(phone_number='$TESTPHONE').count() + SMSOutbox.objects.filter(phone='$TESTPHONE').count()
print('CLEAN=%d' % left)" 2>&1 | grep -q '^CLEAN=0$' && echo "cleanup: test user/rows removed" || echo "WARN cleanup: test rows for $TESTPHONE may remain - remove them by hand"; }
HDR=$(mktemp); KEYFILE=$(umask 077; mktemp); trap 'cleanup; rm -f "$HDR" "$KEYFILE"' EXIT

# حالتِ کلیدِ گیت‌وی و کلید (برای خواندنِ next-otp مثلِ خودِ گوشی)؛ کلید هرگز چاپ نمی‌شود و (chgpolish) در argv ِ curl هم نمی‌رود:
# هدر در یک فایلِ موقتِ ۶۰۰ نوشته و با «-H @فایل» خوانده می‌شود (ps فقط نامِ فایل را می‌بیند).
MODE=$(bash "$GYM/app/deploy/chgsec-gateway-key.sh" --status 2>/dev/null | awk '{print $NF}')
KEYHDR=()
if [ -n "$MODE" ] && [ "$MODE" != open ]; then
  printf 'X-Gateway-Key: %s\n' "$(grep -E '^SMS_GATEWAY_KEY=' "$ENVFILE" | tail -1 | cut -d= -f2- | sed "s/[\"' ]//g")" > "$KEYFILE"
  KEYHDR=(-H "@$KEYFILE")
fi

# ۱) کد در پاسخ نیست؛ peek و webhook ناپیدا
RESP=$(req chagher.ir https -X POST -H 'Content-Type: application/json' -d "{\"phone_number\":\"$TESTPHONE\"}" $BASE/api/auth/send-register-code/ -D "$HDR")
echo "$RESP" | grep -q '"debug"' && bad "send-register-code leaks debug.code" || ok "send-register-code response has no debug/code ($(echo "$RESP" | head -c 90))"
# ردیفِ شمارهٔ آزمون هرگز به گوشی داده نمی‌شود (با کلید، یعنی کامل‌ترین فهرستی که گوشی می‌بیند)
NEXT=$(req chagher.ir https "${KEYHDR[@]}" $BASE/api/next-otp/)
echo "$NEXT" | grep -q "$TESTPHONE" && bad "next-otp hands the TEST phone to the SMS phone" || ok "next-otp never hands the test phone to the SMS phone"
# ردیفِ آزمون را «ارسال‌شده + بی‌کد» می‌کنیم (کد را برای چرخهٔ ثبت‌نام نگه می‌داریم)
CODE=$(mg shell -c "
from app.models import SMSOutbox
rows = SMSOutbox.objects.filter(phone='$TESTPHONE', sent=False)
c = rows.values_list('code', flat=True).first() or ''
rows.update(sent=True, code='')
print('CODE=' + c)
" 2>/dev/null | sed -n 's/^CODE=//p')
check "peek endpoint is 404" test "$(code chagher.ir https "$BASE/api/auth/peek-register-code/?phone_number=$TESTPHONE")" = 404
check "sms webhook is 404" test "$(code chagher.ir https -X POST -H 'Content-Type: application/json' -d '{"0912":"1234"}' $BASE/api/sms/webhook/)" = 404

# ۲) گوشیِ پیامک هنوز جواب می‌گیرد (باز/نرم)؛ شناسهٔ ناموجود ۴۰۴ می‌دهد؛ کلیدِ اشتباه رد می‌شود (اگر کلید تنظیم است)
echo "gateway key mode: ${MODE:-?}"
if [ "$MODE" = enforced ]; then
  check "next-otp without key is 403 (enforced)" test "$(code chagher.ir https $BASE/api/next-otp/)" = 403
else
  check "next-otp still answers the phone ($MODE)" test "$(code chagher.ir https $BASE/api/next-otp/)" = 200
fi
if [ "$MODE" != open ] && [ -n "$MODE" ]; then
  check "next-otp with a wrong key is 403" test "$(code chagher.ir https -H 'X-Gateway-Key: wrong-key' $BASE/api/next-otp/)" = 403
fi
check "mark-sent with a keyed unknown id is 404 (reachable)" test "$(code chagher.ir https -X POST -H 'Content-Type: application/json' "${KEYHDR[@]}" -d '{"id":"00000000-0000-0000-0000-000000000000"}' $BASE/api/mark-sent/)" = 404

# ۳) CORS
ACAO_BAD=$(req chagher.ir https -D - -o /dev/null -X OPTIONS -H 'Origin: https://evil.example' -H 'Access-Control-Request-Method: POST' $BASE/api/auth/login/ | tr -d '\r' | grep -i '^access-control-allow-origin' | head -1)
ACAO_OK=$(req chagher.ir https -D - -o /dev/null -X OPTIONS -H 'Origin: https://panel.chagher.ir' -H 'Access-Control-Request-Method: POST' $BASE/api/auth/login/ | tr -d '\r' | grep -i '^access-control-allow-origin' | head -1)
[ -z "$ACAO_BAD" ] && ok "CORS: evil.example gets no Access-Control-Allow-Origin" || bad "CORS leaks to evil.example: $ACAO_BAD"
echo "$ACAO_OK" | grep -qi 'https://panel.chagher.ir' && ok "CORS: panel.chagher.ir is allowed" || bad "CORS: panel.chagher.ir not allowed ($ACAO_OK)"

# ۴) کوکیِ Secure + HSTS روی https؛ http (به‌گفتهٔ nginx) برای app./my. ریدایرکت می‌شود
HEAD=$(req chagher.ir https -D - -o /dev/null $BASE/admin/login/ | tr -d '\r')
echo "$HEAD" | grep -i '^set-cookie: csrftoken' | grep -qi 'secure' && ok "csrftoken cookie is Secure" || bad "csrftoken cookie is not Secure"
echo "$HEAD" | grep -qi '^strict-transport-security: max-age=' && ok "HSTS header present ($(echo "$HEAD" | grep -i '^strict-transport-security' | tr -d '\r'))" || bad "no HSTS header"
echo "$HEAD" | grep -i '^strict-transport-security' | grep -qi 'preload\|includesubdomains' && bad "HSTS must stay small (no preload/subdomains)" || ok "HSTS without preload/includeSubDomains"
HLOC=$(req my.chagher.ir http -D - -o /dev/null $BASE/panel/login/ | tr -d '\r' | grep -i '^location' | head -1)
echo "$HLOC" | grep -qi 'https://my.chagher.ir/panel/login/' && ok "http on my.chagher.ir redirects to https" || bad "no https redirect for my.chagher.ir ($HLOC)"
check "gateway paths are never redirected" test "$(code chagher.ir http $BASE/api/next-otp/)" != 301

# ۵) از خودِ nginx (همان راهی که کاربر و گوشی می‌آیند؛ --resolve به همین سرور، بدونِ DNS)
if [ "$NGINX" = 1 ]; then
  ng() { curl -s -o /dev/null -w '%{http_code}' --max-time 25 -A "$UA" "$@"; }
  R=$(ng --resolve panel.chagher.ir:443:127.0.0.1 https://panel.chagher.ir/); case "$R" in 200|301|302) ok "https://panel.chagher.ir/ via nginx = $R" ;; *) bad "https://panel.chagher.ir/ via nginx = $R" ;; esac
  R=$(ng --resolve app.chagher.ir:443:127.0.0.1 https://app.chagher.ir/); case "$R" in 200|301|302) ok "https://app.chagher.ir/ via nginx = $R" ;; *) bad "https://app.chagher.ir/ via nginx = $R" ;; esac
  R=$(ng --resolve chagher.ir:443:127.0.0.1 https://chagher.ir/); case "$R" in 200|301|302) ok "https://chagher.ir/ via nginx = $R" ;; *) bad "https://chagher.ir/ via nginx = $R" ;; esac
  R=$(ng --resolve app.chagher.ir:80:127.0.0.1 http://app.chagher.ir/panel/login/); test "$R" = 301 && ok "http://app.chagher.ir via nginx redirects to https (301)" || bad "http://app.chagher.ir via nginx = $R (expected 301)"
  # آدرسِ آی‌پیِ گوشیِ پیامک (بدونِ ریدایرکت، همان‌طور که برنامهٔ گوشی می‌خواند)؛ خروجی دور ریخته می‌شود
  R=$(ng -H 'Host: 87.107.160.17' "${KEYHDR[@]}" http://127.0.0.1/chagher/api/next-otp); test "$R" = 200 && ok "phone path http://<ip>/chagher/api/next-otp via nginx = 200" || bad "phone path via nginx = $R"
  # همان مسیرِ گوشی روی https ِ دامنه (baseUrl ِ پیشنهادیِ تازهٔ گوشی: https://chagher.ir؛ بی‌ریدایرکت)
  R=$(ng --resolve chagher.ir:443:127.0.0.1 "${KEYHDR[@]}" https://chagher.ir/api/next-otp); test "$R" = 200 && ok "phone path https://chagher.ir/api/next-otp via nginx = 200" || bad "https phone path via nginx = $R"
  # nginx نباید X-Forwarded-Proto ِ فرستادهٔ کلاینت را باور کند (chgpolish): http با هدرِ جعلیِ https باید باز هم ۳۰۱ شود
  R=$(ng --resolve chagher.ir:80:127.0.0.1 -H 'X-Forwarded-Proto: https' http://chagher.ir/admin/login/); test "$R" = 301 && ok "client-sent X-Forwarded-Proto is not trusted on :80 (301)" || bad "client-sent X-Forwarded-Proto on :80 = $R (expected 301)"
fi
# وضعیتِ «آخرین تماسِ گوشی» نباید از این بازبین یا هر تماسِ دیگرِ خودِ سرور آمده باشد (UA ِ بازبین، یا آی‌پیِ loopback/خودِ سرور)
SEEN=$(mg shell -c "
from app.sms_gateway import gateway_status
bad = [k for k, v in gateway_status().items() if isinstance(v, dict) and (str(v.get('ua', '')).startswith('chgsec-live-check') or v.get('ip') in ('127.0.0.1', '::1', '87.107.160.17'))]
print('SEEN_BAD=' + ','.join(bad))" 2>/dev/null | sed -n 's/^SEEN_BAD=//p')
[ -z "$SEEN" ] && ok "the admin 'last phone poll' state was not written by this checker" || bad "gateway seen-state holds checker/loopback entries: $SEEN (fix: app/deploy/chgpolish-fix-gateway-seen.sh --apply)"

# ۶) چرخهٔ ثبت‌نام/ورودِ آزمایشی (فقط با --register)؛ بی‌پیامک: شمارهٔ آزمون هرگز به گوشی نمی‌رسد (بالا سنجیده شد)
if [ "${1:-}" = "--register" ]; then
  if [ -z "$CODE" ]; then
    bad "register round trip: could not read the test code"
  else
    R=$(code chagher.ir https -X POST -H 'Content-Type: application/json' -d "{\"phone_number\":\"$TESTPHONE\",\"password\":\"Chg-Live-Check-9\",\"password_confirm\":\"Chg-Live-Check-9\",\"verification_code\":\"0000\"}" $BASE/api/auth/register/)
    check "register with a wrong code is refused (400)" test "$R" = 400
    R=$(code chagher.ir https -X POST -H 'Content-Type: application/json' -d "{\"phone_number\":\"$TESTPHONE\",\"password\":\"Chg-Live-Check-9\",\"password_confirm\":\"Chg-Live-Check-9\",\"verification_code\":\"$CODE\"}" $BASE/api/auth/register/)
    check "register with the real code works (201)" test "$R" = 201
    R=$(code chagher.ir https -X POST -H 'Content-Type: application/json' -d "{\"phone_number\":\"$TESTPHONE\",\"password\":\"Chg-Live-Check-9\"}" $BASE/api/auth/login/)
    check "login with the new test user works (200)" test "$R" = 200
    # تک‌مصرف‌بودن (chgpolish): کاربرِ آزمون پاک می‌شود تا شماره دوباره «آزاد» باشد؛ پس ۴۰۰ ِ بعدی فقط می‌تواند از کدِ مصرف‌شده باشد
    GONE=$(mg shell -c "
from app.models import CustomUser
from rest_framework.authtoken.models import Token
u = CustomUser.objects.filter(phone_number='$TESTPHONE')
Token.objects.filter(user__in=u).delete(); u.delete()
print('LEFT=%d' % CustomUser.objects.filter(phone_number='$TESTPHONE').count())" 2>/dev/null | sed -n 's/^LEFT=//p')
    check "test user removed before the reuse check" test "$GONE" = 0
    BODY=$(req chagher.ir https -X POST -H 'Content-Type: application/json' -w '\n%{http_code}' -d "{\"phone_number\":\"$TESTPHONE\",\"password\":\"Chg-Live-Check-9\",\"password_confirm\":\"Chg-Live-Check-9\",\"verification_code\":\"$CODE\"}" $BASE/api/auth/register/)
    R=$(echo "$BODY" | tail -1); BODY=$(echo "$BODY" | sed '$d')
    check "the used code cannot register again (400)" test "$R" = 400
    if echo "$BODY" | grep -q '"verification_code"' && ! echo "$BODY" | grep -q '"phone_number"'; then
      ok "the 400 comes from verify_registration_code (single use), not from phone uniqueness"
    else
      bad "reuse 400 is not a verification_code error: $(echo "$BODY" | head -c 160)"
    fi
  fi
fi
echo "== result: $FAILS failure(s)"
[ "$FAILS" = 0 ]
