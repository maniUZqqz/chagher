#!/bin/bash
# chgsec-integrate.sh — نصبِ وصلهٔ «امنیتِ کدِ پیامکی و تنظیماتِ سرور» (chgsec، ۱۴۰۵/۰۹/۲۱) روی چغرِ زنده، با بکاپ، آزمون، بازبینی و rollback خودکار.
#
# اجرا (ریشه؛ قفلِ استقرارِ چغر را می‌گیرد تا با کارهای دیگر قاطی نشود):
#   setsid nohup flock -w 14400 /root/chg-deploy.lock bash /root/integrate-chgsec.sh > /root/stage/chgsec-integrate.log 2>&1 < /dev/null &
# آخرین خطِ لاگ: DONE یا FAILED. هیچ مهاجرتِ دیتابیسی و بستهٔ تازه‌ای ندارد؛ یک ری‌استارتِ cheghar.service (~۲ ثانیه، gunicorn با --preload) لازم است.
# ترتیب (کاربرِ واقعی نباید خطا ببیند): پیش‌پرواز → آزمونِ کامل روی **کپیِ موقتِ** درختِ زنده + وصله (زنده هنوز دست‌نخورده؛ ۱۴۰۵/۰۹/۲۲: قبلاً آزمون
#   بعد از اعمال روی درختِ زنده می‌دوید و ~۱۰ دقیقه کدِ نو روی دیسک کنارِ کدِ کهنه در حافظه بود) → بکاپ + rollback.sh → اعمالِ وصله → یونیت/env →
#   ری‌استارت → بازبینِ زنده (بدونِ پیامکِ واقعی: شمارهٔ آزمونِ 0000…) → ۹۰ ثانیه دیدبانیِ journal → push به GitHub. هر شکستِ پس از دست‌زدن ⇒ rollback.
# متغیرها (برای آزمونِ اسکریپت روی کپی): LIVE، ENVFILE، UNIT، PATCH، BK، WORK، DRY=1 (بدونِ systemctl/ری‌استارت/آزمون/push)، SKIPTESTS=1، HEAVY_WAIT (ثانیه‌های صبر برای قفلِ nm-heavy؛ پیش‌فرض ۳۶۰۰).
# chgpolish (۱۴۰۵/۰۹/۲۸): env ِ سرویس دیگر در argv ِ هیچ پروسه‌ای نیست (manage() و گامِ آزمون از راهِ stdin و app/deploy/run_with_env_stdin.py)؛
#   rollback.sh ِ پوشهٔ بکاپ = app/deploy/chgsec-rollback.sh (وصلهٔ معکوس با --check؛ اگر لاین‌های بعدی همان خط‌ها را عوض کرده‌اند امتناع می‌کند)؛
#   برگشتِ کامل از tar فقط داخلِ همین اجرا (restore_now).
set -u
echo 800 > /proc/self/oom_score_adj 2>/dev/null
LIVE="${LIVE:-/www/wwwroot/Cheghar}"
GYM="$LIVE/backend/gym"
PY="$GYM/venv/bin/python"
PATCH="${PATCH:-/root/stage/chgsec.rooted.patch}"
ENVFILE="${ENVFILE:-/etc/cheghar/cheghar.env}"
UNIT="${UNIT:-/etc/systemd/system/cheghar.service}"
DRY="${DRY:-0}"
TS=$(date +%Y%m%d-%H%M%S)
BK="${BK:-/root/backups/chg_chgsec-$TS}"
WORK="${WORK:-/root/stage/chgsec-int-work}"
HEALTH="${HEALTH:-http://127.0.0.1:8001}"
HEAVY=/root/nm-heavy.lock
LIVE_TOUCHED=0
log() { echo "[$(date +%H:%M:%S)] $*"; }
http() { curl -s -o /dev/null -w '%{http_code}' --max-time 25 "$@"; }
sysctl_() { [ "$DRY" = 1 ] && { log "  (dry) systemctl $*"; return 0; }; systemctl "$@"; }
manage() {   # با کاربرِ www و envِ سرویس؛ chgpolish: env از stdin (run_with_env_stdin.py)، نه argv — DJANGO_SECRET_KEY/SMS_GATEWAY_KEY در ps دیده نمی‌شوند
  ( cd "$GYM" && grep -vE '^\s*(#|$)' "$ENVFILE" | runuser -u www -- env -i HOME=/tmp PATH="$GYM/venv/bin:/usr/local/bin:/usr/bin:/bin" \
      DJANGO_SETTINGS_MODULE=gym.settings_server PYTHONDONTWRITEBYTECODE=1 "$PY" -X utf8 "$GYM/app/deploy/run_with_env_stdin.py" manage.py "$@" )
}
die_early() { echo "$*"; echo "INTEGRATE-END FAILED-CLEAN (nothing was changed)"; echo FAILED; exit 1; }
restore_now() {   # برگشتِ کاملِ همین اجرا (فقط داخلِ همین نصب و زیرِ قفلِ استقرار، پس هیچ لاینِ دیگری در این فاصله چیزی عوض نکرده): tar + یونیت + env
  tar -xzf "$BK/code-before.tgz" -C "$LIVE"
  if [ -s "$BK/added-files.txt" ]; then while read -r f; do [ -n "$f" ] && { rm -f "$LIVE/$f"; rmdir --ignore-fail-on-non-empty "$(dirname "$LIVE/$f")" 2>/dev/null; }; done < "$BK/added-files.txt"; fi
  cp -p "$BK/cheghar.service.before" "$UNIT"; cp -p "$BK/cheghar.env.before" "$ENVFILE"; chmod 600 "$ENVFILE"
  chown -R www:www "$GYM/gym" "$GYM/app" 2>/dev/null
  if [ "$DRY" != 1 ]; then systemctl daemon-reload; systemctl restart cheghar.service; sleep 3; echo "service: $(systemctl is-active cheghar.service)"; fi
}
rollback_now() {
  log "!! FAILURE after live changes: $* -> rollback"
  restore_now
  sleep 4
  log "after rollback: service=$([ "$DRY" = 1 ] && echo dry || systemctl is-active cheghar.service) site=$([ "$DRY" = 1 ] && echo dry || http $HEALTH/)"
  echo "INTEGRATE-END ROLLED-BACK"; echo FAILED; exit 1
}
fail() { if [ "$LIVE_TOUCHED" = 1 ]; then rollback_now "$@"; else die_early "$*"; fi; }

log "== 0) PRE-FLIGHT"
[ "$(id -u)" = 0 ] || die_early "must run as root"
FREE=$(df -m / | awk 'NR==2{print $4}'); log "disk free: ${FREE} MB"; [ "$FREE" -gt 600 ] || die_early "disk too low (<600 MB)"
[ -f "$PATCH" ] || die_early "patch not found: $PATCH"
[ -f "$UNIT" ] && [ -f "$ENVFILE" ] || die_early "unit or env file missing"
mkdir -p "$WORK"
cd "$LIVE" || die_early "no live tree"
git apply --numstat "$PATCH" | awk '{print $3}' | sort -u > "$WORK/files.txt"
git -c core.autocrlf=false apply --check -p1 "$PATCH" 2> "$WORK/check.err" || { head -6 "$WORK/check.err"; die_early "patch does not apply to the live tree - re-base by hand"; }
log "patch touches $(wc -l < "$WORK/files.txt") files; applies cleanly"
if grep -nE '^\+.*(gho_[A-Za-z0-9]{10}|ghp_[A-Za-z0-9]{10}|sk-[A-Za-z0-9]{20}|AIza[0-9A-Za-z_-]{20}|BEGIN [A-Z ]*PRIVATE KEY|django-insecure-[A-Za-z0-9=)%$@^&*(-]{20})' "$PATCH" | head -2 | grep -q .; then die_early "secret-like string in the patch"; fi
KEYLEN=$(grep -E '^DJANGO_SECRET_KEY=' "$ENVFILE" | tail -1 | cut -d= -f2- | tr -d "\"' " | wc -c)
[ "$KEYLEN" -gt 30 ] || die_early "DJANGO_SECRET_KEY is missing/short in $ENVFILE - settings_server would refuse to start"
if [ "$DRY" != 1 ]; then
  [ "$(systemctl is-active cheghar.service)" = active ] || die_early "cheghar.service is not active"
  [ "$(http $HEALTH/)" = 200 ] || die_early "the live site is not healthy before the deploy"
fi

if [ "$DRY" != 1 ] && [ "${SKIPTESTS:-0}" != 1 ]; then
  log "== 0b) TESTS on a temp COPY of the live tree + this patch (live code and DB untouched)"
  TC="$WORK/copy"; rm -rf "$TC"; mkdir -p "$TC/backend" "$TC/tmp/priv"; chmod 777 "$TC/tmp" "$TC/tmp/priv"
  rsync -a --exclude venv --exclude 'db.sqlite3*' --exclude media --exclude private_media --exclude logs --exclude staticfiles \
        --exclude __pycache__ "$GYM/" "$TC/backend/gym/" || die_early "copy of the live tree failed"
  ln -sfn "$GYM/venv" "$TC/backend/gym/venv"
  for d in docs tools; do [ -d "$LIVE/$d" ] && rsync -a --exclude __pycache__ "$LIVE/$d/" "$TC/$d/"; done
  # فایل‌های دیگری که وصله ویرایش می‌کند و بیرونِ این پوشه‌هایند (مثلاً CHANGELOG-fa.md ِ ریشه؛ ۱۴۰۵/۰۹/۲۲: بدونِ این، git apply روی کپی شکست می‌خورد)
  while read -r f; do [ -e "$LIVE/$f" ] && [ ! -e "$TC/$f" ] && { mkdir -p "$TC/$(dirname "$f")"; cp -p "$LIVE/$f" "$TC/$f"; }; done < "$WORK/files.txt"
  ( cd "$TC" && git -c core.autocrlf=false apply -p1 "$PATCH" ) || die_early "patch does not apply to the copy"
  exec 9>"$HEAVY"
  # قاعدهٔ سرور (۱۴۰۵/۰۹/۲۲): کارِ سنگین فقط زیرِ قفلِ nm-heavy با flock -w 3600؛ اجرای بی‌قفل (پیش‌تر پس از ۹۰۰ ثانیه) حذف شد.
  # نگرفتنِ قفل ⇒ توقفِ تمیز (زنده دست‌نخورده)؛ بعداً دوباره اجرا شود.
  #   مدتِ صبر: HEAVY_WAIT (ثانیه؛ پیش‌فرض ۳۶۰۰) — وقتی صفِ قفل شلوغ است می‌شود بیشترش کرد (مثلاً HEAVY_WAIT=10800).
  flock -w "${HEAVY_WAIT:-3600}" 9 || die_early "could not get $HEAVY within ${HEAVY_WAIT:-3600} s (other heavy jobs) - run again later"; HMODE=locked
  log "  heavy lock: $HMODE"
  # chgpolish: env ِ سرویس از stdin به run_with_env_stdin.py (کپیِ همان فایل در درختِ کپی)، نه argv
  ( cd "$TC/backend/gym" && renice -n 10 -p $BASHPID >/dev/null 2>&1; grep -vE '^\s*(#|$)' "$ENVFILE" | env -i HOME=/tmp PATH="$GYM/venv/bin:/usr/local/bin:/usr/bin:/bin" \
      DJANGO_SETTINGS_MODULE=gym.settings_server PYTHONDONTWRITEBYTECODE=1 TMPDIR="$TC/tmp" DJANGO_PRIVATE_MEDIA_ROOT="$TC/tmp/priv" \
      timeout 3300 "$PY" -X utf8 "$TC/backend/gym/app/deploy/run_with_env_stdin.py" manage.py test app accounting portfolio chagher_insight --noinput > "$WORK/tests.log" 2>&1 )
  flock -u 9 2>/dev/null; exec 9>&-
  grep -E '^(Ran|OK|FAILED)' "$WORK/tests.log" | tail -3 | while read -r l; do log "  tests: $l"; done
  # خطِ پایه: ۳ شکستِ شناخته‌شده؛ هر چیزِ دیگر ⇒ توقف پیش از دست‌زدن به زنده
  grep -E '^(FAIL|ERROR):' "$WORK/tests.log" | sed -E 's/ \(.*//' | sort -u > "$WORK/failed.txt"
  UNKNOWN=$(grep -vxE 'FAIL: test_get_profile|ERROR: test_get_profile|FAIL: test_athlete_panel_redirects_when_split_is_on|ERROR: test_athlete_panel_redirects_when_split_is_on|FAIL: test_panel_host_goes_straight_to_athlete_panel|ERROR: test_panel_host_goes_straight_to_athlete_panel' "$WORK/failed.txt")
  [ -z "$UNKNOWN" ] || { echo "$UNKNOWN" | head; die_early "new test failures (only the 3 known baseline failures are allowed)"; }
  grep -qE '^(OK|FAILED)' "$WORK/tests.log" || die_early "the test run did not finish"
  log "  tests ok on the copy (known baseline failures: $(wc -l < "$WORK/failed.txt"))"
  rm -rf "$TC"
fi

log "== 1) BACKUP -> $BK (never a chagher- prefix)"
mkdir -p "$BK"; chmod 700 "$BK"
$PY - <<PYX || die_early "db backup failed"
import sqlite3
s = sqlite3.connect('$GYM/db.sqlite3'); d = sqlite3.connect('$BK/db.sqlite3'); s.backup(d); d.close(); s.close()
print('db backup ok')
PYX
chk=$($PY -c "import sqlite3;print(sqlite3.connect('$BK/db.sqlite3').execute('pragma integrity_check').fetchone()[0])"); [ "$chk" = ok ] || die_early "db backup integrity: $chk"
: > "$BK/added-files.txt"; : > "$WORK/existing.txt"
while read -r f; do if [ -e "$LIVE/$f" ]; then echo "$f" >> "$WORK/existing.txt"; else echo "$f" >> "$BK/added-files.txt"; fi; done < "$WORK/files.txt"
tar -czf "$BK/code-before.tgz" -C "$LIVE" -T "$WORK/existing.txt" || die_early "tar of the touched files failed"
cp -p "$UNIT" "$BK/cheghar.service.before"; cp -p "$ENVFILE" "$BK/cheghar.env.before"; chmod 600 "$BK/cheghar.env.before"
cp -f "$PATCH" "$BK/chgsec.rooted.patch"
# chgpolish (۱۴۰۵/۰۹/۲۸): rollback.sh ِ ماندگار = وصلهٔ معکوس (app/deploy/chgsec-rollback.sh)، نه بازنویسیِ کورِ فایل‌ها از tar:
# اگر لاین‌های بعدی همان خط‌ها را عوض کرده باشند، هیچ چیز را دست نمی‌زند و می‌گوید کدام فایل/تکه. بازگرداندنِ کامل از tar فقط در خودِ همین
# اجرا (rollback_now، زیرِ قفلِ استقرار و پیش از هر لاینِ دیگری) انجام می‌شود.
cp -f "$GYM/app/deploy/chgsec-rollback.sh" "$BK/rollback.sh" 2>/dev/null || cp -f "$(dirname "$(readlink -f "$0")")/chgsec-rollback.sh" "$BK/rollback.sh" \
  || die_early "chgsec-rollback.sh not found"
chmod +x "$BK/rollback.sh"; bash -n "$BK/rollback.sh" || die_early "rollback.sh syntax"
log "  backup $(du -sh "$BK" | cut -f1); rollback: $BK/rollback.sh"

log "== 2) APPLY the patch (the service still runs the old code in memory)"
LIVE_TOUCHED=1
git -c core.autocrlf=false apply -p1 "$PATCH" || rollback_now "git apply failed"
while read -r f; do [ -e "$LIVE/$f" ] && chown --reference="$GYM/app" "$LIVE/$f" 2>/dev/null; done < "$WORK/files.txt"
chmod +x "$GYM"/app/deploy/*.sh 2>/dev/null
for f in $(grep -E '\.py$' "$WORK/files.txt"); do [ -e "$LIVE/$f" ] && { $PY -c "compile(open('$LIVE/$f','rb').read(), '$f', 'exec')" || rollback_now "syntax error in $f"; }; done
bash -n "$GYM/app/deploy/chgsec-live-check.sh" && bash -n "$GYM/app/deploy/chgsec-gateway-key.sh" || rollback_now "deploy scripts syntax"
DOCCHK=$(cd "$LIVE" && python3 tools/gen_files_doc.py --check --py-root "$GYM" --py-prefix backend/gym --dart-root "$LIVE/app/lib" --dart-prefix app/lib --dart-test-root "$LIVE/app/test" --dart-test-prefix app/test 2>&1 >/dev/null | tail -3 | tr '\n' ' ')
log "  applied, python files compile, ownership kept; docs gate: ${DOCCHK:-clean}"

if [ "$DRY" != 1 ]; then
  log "== 3) quick check of the applied live tree (manage.py check; the full suite already ran on the copy in 0b)"
  manage check > "$WORK/check.log" 2>&1 || { tail -5 "$WORK/check.log"; rollback_now "manage.py check failed on the live tree"; }
  log "  $(tail -1 "$WORK/check.log")"
fi

log "== 4) UNIT + ENV (SMS_RETURN_CODE_IN_RESPONSE=0; gateway key in soft mode)"
if grep -q '^Environment="SMS_RETURN_CODE_IN_RESPONSE=' "$UNIT"; then
  sed -i 's/^Environment="SMS_RETURN_CODE_IN_RESPONSE=.*"/Environment="SMS_RETURN_CODE_IN_RESPONSE=0"/' "$UNIT"
  log "  unit: SMS_RETURN_CODE_IN_RESPONSE=0"
fi
ENVFILE="$ENVFILE" SETUP="${SETUP:-/root/chgsec-gateway-setup.txt}" bash "$GYM/app/deploy/chgsec-gateway-key.sh" | sed 's/^/  /'
sysctl_ daemon-reload

log "== 5) RESTART + LIVE CHECK"
if [ "$DRY" != 1 ]; then
  START=$(date '+%Y-%m-%d %H:%M:%S')
  systemctl restart cheghar.service
  for i in $(seq 1 30); do [ "$(http $HEALTH/)" = 200 ] && break; sleep 2; done
  [ "$(http $HEALTH/)" = 200 ] || rollback_now "the site does not answer after the restart"
  log "  service=$(systemctl is-active cheghar.service) site=$(http $HEALTH/)"
  bash "$GYM/app/deploy/chgsec-live-check.sh" --register > "$WORK/live-check.log" 2>&1; LC=$?
  sed 's/^/  /' "$WORK/live-check.log"
  [ "$LC" = 0 ] || rollback_now "the live check failed"
  log "  journal watch (90 s)"; sleep 90
  BADLINES=$(journalctl -u cheghar.service --since "$START" --no-pager 2>/dev/null | grep -E 'Traceback|ImproperlyConfigured|" 500 |Internal Server Error' | head -5)
  [ -z "$BADLINES" ] || { echo "$BADLINES"; rollback_now "errors in the journal after the restart"; }
  log "  journal clean; ports: $(ss -ltn 2>/dev/null | grep -c ':8001 ') on :8001"
  log "== 6) PUSH to GitHub (mirror of the live tree)"
  /usr/local/bin/chagher-git-autopush.sh "Chagher security round (chgsec): OTP not in the API response, gateway key, rate limits, emergency code behind staff approval, CORS allowlist, Secure cookies + small HSTS, fail-fast secret key." 2>&1 | tail -3 | sed 's/^/  /'
fi
log "INTEGRATE-END OK  (backup + rollback: $BK)"
echo DONE
