#!/bin/bash
# نصبِ تایمرِ systemd ِ «fm_sync» ِ بازاریابانِ میدانی برای چغر (chgfield2؛ idempotent). اجرا به‌عنوان root:
#   bash /www/wwwroot/Cheghar/backend/gym/field_marketing/deploy/install_timer.sh            # نصب و روشن‌کردن
#   bash .../install_timer.sh --remove                                                       # خاموش و حذف
# ورودی: ندارد (مسیرهای چغر داخلِ فایل‌های واحد هست). خروجی: وضعیتِ تایمر. اثرِ جانبی: فایل‌ها در /etc/systemd/system و enable ِ تایمر.
set -eu
SRC="$(cd "$(dirname "$0")" && pwd)"
U=cheghar-fm-sync
if [ "${1:-}" = "--remove" ]; then
  systemctl disable --now "$U.timer" 2>/dev/null || true
  rm -f "/etc/systemd/system/$U.service" "/etc/systemd/system/$U.timer"
  systemctl daemon-reload
  echo "removed"; exit 0
fi
install -m 0644 "$SRC/$U.service" "$SRC/$U.timer" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now "$U.timer"
systemctl list-timers "$U*" --no-pager
