#!/usr/bin/env bash
# چغر ⇒ GitHub maniuzqqz/chagher (جدا از Qasem ِ NMarketing).
# منبعِ حقیقت = /www/wwwroot/Cheghar روی همین سرور؛ دیتابیس، مدیا، لاگ و رمزها هرگز در گیت نمی‌روند.
# استثنا: اپِ فلاتر (app/) و فایل‌های متنیِ ریشه را مالک ممکن است مستقیم در GitHub عوض کند ⇒
#   تغییرِ کسی جز همین سرور در این مسیرها اول به سرور آورده می‌شود، بعد سرور به مخزن آینه می‌شود.
# از /var/www/NM/upmarket/deploy/nm/git-autopush.sh (تایمرِ nm-git-autopush، هر ۶ ساعت) صدا زده می‌شود؛ دستی:
#   chagher-git-autopush.sh "پیام"
set -u
CH=/www/wwwroot/Cheghar
REPO=/root/chagher-repo
REMOTE=https://github.com/maniuzqqz/chagher.git
BOT="Chagher server"
export GIT_TERMINAL_PROMPT=0
MSG="${1:-auto: $(date '+%Y-%m-%d %H:%M') from site server}"
[ -d "$CH/backend/gym" ] || { echo "no Chagher at $CH"; exit 0; }

if [ ! -d "$REPO/.git" ]; then
  git clone -q "$REMOTE" "$REPO" || { echo "clone failed"; exit 1; }
fi
cd "$REPO" || exit 1

# ---- 1) owner's own pushes to app/ or root text files ⇒ server first
before=$(git rev-parse HEAD)
if git pull -q --ff-only origin main 2>/tmp/chagher-pull.err; then
  for c in $(git rev-list --reverse "$before..HEAD"); do
    [ "$(git log -1 --format=%an "$c")" = "$BOT" ] && continue
    git diff-tree --no-commit-id --name-status -r "$c" | while IFS=$'\t' read -r st path _; do
      case "$path" in
        app/build/*|app/.dart_tool/*) continue ;;
        app/*) ;;
        */*) continue ;;
        *.txt|*.md) ;;
        *) continue ;;
      esac
      if [ "$st" = "D" ]; then rm -f "$CH/$path"; else mkdir -p "$CH/$(dirname "$path")"; cp -f "$path" "$CH/$path"; fi
      echo "from GitHub: $st $path"
    done
  done
else
  echo "pull failed (pushing server state anyway): $(tail -n 1 /tmp/chagher-pull.err)"
fi

# ---- 2) server ⇒ repo
rsync -rlptD --delete --exclude='/.git' --exclude='/deploy/' --exclude='venv/' --exclude='.venv/' --exclude='__pycache__/' \
      --exclude='*.pyc' --exclude='*.log' --exclude='db.sqlite3*' --exclude='backend/gym/media/' \
      --exclude='backend/gym/private_media/' --exclude='backend/gym/logs/' --exclude='.env' \
      --exclude='app/build/' --exclude='app/.dart_tool/' "$CH/" "$REPO/"
mkdir -p "$REPO/deploy"
cp -f /www/server/panel/vhost/nginx/zz-chagher.conf /www/server/panel/vhost/nginx/zz-chagher-ip.conf \
      /www/server/nginx/conf/chagher-proxy.conf /etc/systemd/system/cheghar.service \
      /usr/local/bin/chagher-watchdog.sh /usr/local/bin/chagher-backup.sh /usr/local/bin/chagher-git-autopush.sh \
      "$REPO/deploy/" 2>/dev/null
cat > "$REPO/deploy/README-fa.md" <<'EOF2'
# چغر روی سرورِ مشترک (87.107.160.17، کنارِ تموز و NMarketing)

| فایل | جایش روی سرور |
|---|---|
| `zz-chagher.conf`, `zz-chagher-ip.conf` | `/www/server/panel/vhost/nginx/` (nginx ِ aaPanel؛ پیشوندِ zz تا tamouz پیش‌فرضِ 443 بماند) |
| `chagher-proxy.conf` | `/www/server/nginx/conf/` |
| `cheghar.service` | `/etc/systemd/system/` — gunicorn روی 127.0.0.1:8001، کاربر www |
| `chagher-watchdog.sh`, `chagher-backup.sh` | `/usr/local/bin/` — cron ِ root: هر ۲ دقیقه / هر شب ۳:۳۰ |
| `chagher-git-autopush.sh` | `/usr/local/bin/` — همین مخزن را هر ۶ ساعت به‌روز می‌کند |

کد: `/www/wwwroot/Cheghar` (ریشهٔ همین مخزن). venv با پایتون 3.12 (`/opt/uv/python`).
در گیت نیست: `db.sqlite3`، `media/` و `private_media/`، لاگ‌ها، `/etc/cheghar/cheghar.env` (رمزها)، `/etc/letsencrypt` (گواهی‌ها) — این‌ها در `/root/backups` ِ سرورند.
EOF2
cat > "$REPO/README.md" <<'EOF'
# چغر (chagher.ir)

| پوشه | چیست |
|---|---|
| `backend/gym/` | سرورِ جنگو (API، پنلِ مدیریت، ساختِ برنامه و PDF) |
| `app/` | اپِ فلاتر (مربی و ورزشکار) — منبعِ فرانت؛ نسخهٔ وبِ ساخته‌شده‌اش در `frontend/web/` |
| `frontend/web/` | همان چیزی که chagher.ir نشان می‌دهد (خروجیِ `flutter build web`) |
| `dataset/` | دادهٔ حرکاتِ ورزشی |
| `deploy/` | تنظیماتِ سرور (nginx، systemd، بکاپ) |
| `prampt.txt` | خواسته‌های مالک برای این نسخه |

این مخزن خودکار از سرور به‌روز می‌شود. تغییری که مستقیم در GitHub روی `app/` یا فایل‌های متنیِ ریشه بدهی، دفعهٔ بعد به سرور آورده می‌شود؛
تغییرِ مستقیمِ بقیهٔ پوشه‌ها در GitHub با نسخهٔ سرور جایگزین می‌شود.
EOF
cat > "$REPO/.gitignore" <<'EOF'
__pycache__/
*.pyc
*.log
db.sqlite3*
.env
venv/
.venv/
app/build/
app/.dart_tool/
EOF

git add -A >/dev/null 2>&1
if git diff --cached --quiet; then
  echo "chagher: nothing to commit"
else
  git -c user.name="$BOT" -c user.email="server@chagher.local" commit -q -m "$MSG" && echo "chagher committed: $MSG"
fi
if git push -q origin HEAD:main 2>/tmp/chagher-push.err; then
  echo "chagher pushed to origin/main"
else
  echo "chagher push failed: $(tail -n 2 /tmp/chagher-push.err)"; exit 1
fi
