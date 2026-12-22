#!/bin/bash
# chgsmsdash-rollback.sh — برگشتِ chgsmsdash با «وصلهٔ معکوس»: فقط تکه‌های داشبورد برمی‌گردند؛ خودِ پیامک (chgsms)، تایمر و تنظیمات دست نمی‌خورند.
# استفاده (root):  bash chgsmsdash-rollback.sh <chgsmsdash.rooted.patch> [--check]      --check = فقط بگو می‌شود یا نه.
# متغیر: LIVE (پیش‌فرض /www/wwwroot/Cheghar)، DRY=1 (بی systemctl؛ برای آزمون). خروج: ۰ انجام شد، ۲ ورودیِ نادرست، ۳ تداخل (هیچ چیزی عوض نشد).
# دیتابیس برنمی‌گردد: ستون‌های تازه خالی‌پذیرند یا پیش‌فرضِ دیتابیسی دارند و کدِ قبلی با آن‌ها کار می‌کند.
set -u
PATCH="$(readlink -f "${1:-}" 2>/dev/null)"; LIVE="${LIVE:-/www/wwwroot/Cheghar}"; DRY="${DRY:-0}"
[ -f "$PATCH" ] && [ -d "$LIVE/backend/gym" ] || { echo "usage: $0 <chgsmsdash.rooted.patch> [--check]"; exit 2; }
[ -e "$LIVE/.git" ] && { echo "REFUSED: $LIVE is a git work tree"; exit 2; }
export GIT_CEILING_DIRECTORIES="$(dirname "$LIVE")"
cd "$LIVE" || exit 2
EXCL=()
# مستنداتی که لاینِ بعدی عوض کرده دست نمی‌خورند؛ تداخل در کد ⇒ امتناع
ERR=$(git apply -R --check -p1 "$PATCH" 2>&1) || {
  BAD=$(echo "$ERR" | sed -nE 's/^error: (.+): (patch does not apply|No such file or directory)$/\1/p' | sort -u)
  for f in $BAD; do case "$f" in *.md) EXCL+=("--exclude=$f");; *) echo "$ERR" | head -20; echo "REFUSED: later changes overlap; nothing changed"; exit 3;; esac; done
  git apply -R --check -p1 "${EXCL[@]}" "$PATCH" || { echo "REFUSED: nothing changed"; exit 3; }
  echo "docs left as they are: ${EXCL[*]}"
}
[ "${2:-}" = "--check" ] && { echo "OK: reverses cleanly"; exit 0; }
# کارگر وسطِ عوض‌شدنِ فایل‌ها اجرا نشود
[ "$DRY" = 1 ] || { systemctl stop cheghar-sms-worker.timer; while systemctl is-active -q cheghar-sms-worker.service; do sleep 2; done; }
git apply -R -p1 "${EXCL[@]}" "$PATCH"; rc=$?
if [ "$DRY" != 1 ]; then
  systemctl start cheghar-sms-worker.timer
  systemctl restart cheghar.service; sleep 5
  curl -s -o /dev/null -w 'app %{http_code}\n' -H 'Host: chagher.ir' http://127.0.0.1:8001/
fi
[ $rc = 0 ] && echo "rollback done" || { echo "FAILED: reverse apply"; exit 3; }
