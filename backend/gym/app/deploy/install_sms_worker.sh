#!/bin/bash
# نصبِ تایمرِ کارگرِ پیامکِ انبوه (chgsms؛ تکرارش بی‌خطر). اجرا با root:
#   bash /www/wwwroot/Cheghar/backend/gym/app/deploy/install_sms_worker.sh            # نصب و روشن
#   bash .../install_sms_worker.sh --remove                                            # خاموش و حذف
# خروجی: وضعیتِ تایمر. اثرِ جانبی: دو فایل در /etc/systemd/system.
set -eu
SRC="$(cd "$(dirname "$0")" && pwd)"
U=cheghar-sms-worker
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
