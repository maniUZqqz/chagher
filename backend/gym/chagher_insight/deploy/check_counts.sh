#!/bin/bash
# فارسی: بازبینیِ «عددی که می‌بینید == ردیف‌هایی که با کلیک می‌بینید» روی دیتابیسِ زندهٔ چغر (/www/wwwroot/Cheghar/backend/gym) با فرمانِ nm_insight_check_counts (nm_insight ۱٫۱٫۷).
#   بدونِ آرگومان : داشبورد ۷/۳۰/۹۰/۳۶۵ روز (با و بی ربات) + فهرستِ هر بخشِ «کنترل بازدید» + صفحهٔ جزئیاتِ تازه‌ترین ردیف‌ها + همهٔ کمپین‌ها
#   آرگومان‌ها    : مستقیم به فرمان داده می‌شوند، مثلاً  check_counts.sh --days 30 --details 10
# کی بزنم؟ بعد از اولین خریدِ واقعیِ کمپین‌دار (لینک‌های «پرداختِ همین کمپین» تا آن روز ردیفِ ۰ و بی‌لینک‌اند) و هر وقتِ جدولی که خالی بود دادهٔ واقعی گرفت.
# English: read-only crawl of the marketing admin on the live database (RequestFactory + an existing admin user: no login, no session, no tracker hit, no writes).
# خروجیِ ۰ = همه‌چیز یکی است؛ ۱ = دست‌کم یک عدد با ردیف‌هایش یکی نبود (جزئیات چاپ می‌شود). هیچ سرویسی را ری‌استارت نمی‌کند و چیزی نمی‌نویسد.
set -euo pipefail
# فارسی: فرمانِ manage.py با کاربر و محیطِ همان سرویس (فایل‌های کنارِ دیتابیس نباید مالکِ root شوند)
manage() {
  ( set -a; . /etc/cheghar/cheghar.env; set +a; cd /www/wwwroot/Cheghar/backend/gym && runuser -u www -- venv/bin/python manage.py "$@" )
}
if manage showmigrations nm_insight 2>/dev/null | grep -q '\[ \]'; then
  echo "ERROR: nm_insight has unapplied migrations; run manage.py migrate nm_insight first" >&2
  exit 1
fi
manage nm_insight_check_counts "$@"
