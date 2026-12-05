#!/bin/bash
# نصبِ سه تایمرِ systemd ِ «کنترل بازدید» برای چغر (idempotent). اجرا به‌عنوان root:
# (از ۱٫۱٫۱ تایمرِ GeoIP نیست: فایلِ GeoIP بینِ NM، چغر و InstAI مشترک است و فقط تایمرِ `nm-insight-geoip.timer` ِ سرور آن را تازه می‌کند.)
#   bash /www/wwwroot/Cheghar/backend/gym/chagher_insight/deploy/install_timers.sh            # نصب و روشن‌کردن
#   bash .../install_timers.sh --remove                                                       # خاموش و حذف
# فایل‌ها بدونِ ویرایش قابلِ نصب‌اند (مسیرهای چغر داخلشان هست). فقط تایمرها فعال می‌شوند؛ سرویس‌ها را تایمرها صدا می‌زنند.
set -eu
SRC="$(cd "$(dirname "$0")" && pwd)"
UNITS="cheghar-insight-flush cheghar-insight-minutely cheghar-insight-nightly"
OLD_UNITS="cheghar-insight-geoip"      # تایمرِ قدیمیِ GeoIP (پیش از ۱٫۱٫۱): خاموش و پاک می‌شود
if [ "${1:-}" = "--remove" ]; then
  for u in $UNITS $OLD_UNITS; do
    systemctl disable --now "$u.timer" 2>/dev/null || true
    rm -f "/etc/systemd/system/$u.service" "/etc/systemd/system/$u.timer"
  done
  systemctl daemon-reload
  echo "removed"; exit 0
fi
# پوشهٔ دادهٔ GeoIP: بیرونِ درختِ کد (کد به گیت‌هاب آینه می‌شود) و قابلِ نوشتن برای www
install -d -o www -g www -m 0750 /var/lib/cheghar-insight
for u in $OLD_UNITS; do                # تایمرِ قدیمیِ GeoIP: فایلِ مشترک را فقط یک تایمرِ سرور تازه می‌کند
  systemctl disable --now "$u.timer" 2>/dev/null || true
  rm -f "/etc/systemd/system/$u.service" "/etc/systemd/system/$u.timer"
done
for u in $UNITS; do
  install -m 0644 "$SRC/$u.service" "$SRC/$u.timer" /etc/systemd/system/
done
systemctl daemon-reload
for u in $UNITS; do systemctl enable --now "$u.timer"; done
systemctl list-timers 'cheghar-insight-*' --no-pager
