"""آزمون‌های insightup در چغر (۱۴۰۵/۰۹/۲۹): ریزه‌کاری‌هایی که بازبینِ chgpolish باقی گذاشت.

- chgpolish-rollback.sh (rollback ِ تازهٔ chgpolish) فقط تکه‌های خودِ chgpolish را با «وصلهٔ معکوس» برمی‌گرداند، کارِ لاین‌های بعدی را نگه می‌دارد،
  در nginx فقط بلوکِ map را عوض می‌کند، rollback ِ امنِ chgsec را با نسخهٔ کورِ قدیمی عوض نمی‌کند و اگر همان خط‌ها بعداً عوض شده‌اند امتناع می‌کند؛
- chgpolish-nginx-xfp.sh کامنتِ فارسی بالای map می‌گذارد و کامنتِ انگلیسیِ نسخهٔ اول را (فقط همان سه خط) فارسی می‌کند؛
- همهٔ تابع‌های کمکیِ اسکریپت‌های chgpolish کامنتِ فارسی دارند.
همهٔ داده‌ها ساختگی‌اند؛ هیچ سرویس، nginx یا دیتابیسی دست نمی‌خورد (DRY=1 و --render).
"""
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from django.test import SimpleTestCase

DEPLOY = Path(__file__).resolve().parents[1] / 'deploy'
OLD_MAP = 'map $http_x_forwarded_proto $chagher_need_https {\n    default  1;\n    https    0;\n}\n'
NEW_MAP_EN = ('# chgpolish (1405/09/28): only nginx decides the scheme on :80. A client-sent X-Forwarded-Proto is trusted ONLY from the old\n'
              '# server 185.239.3.189 (it proxied to us over http during the DNS switch); from anyone else :80 always redirects to https.\n'
              '# $realip_remote_addr = the real TCP peer (before set_real_ip_from/X-Real-IP).\n'
              'map "$realip_remote_addr:$http_x_forwarded_proto" $chagher_need_https {\n'
              '    default                 1;\n    "185.239.3.189:https"   0;\n}\n')
HEAD = '# Chagher test conf\n#   - header comment\n\n'
TAIL = '\n# ---- chagher.ir\nserver {\n    listen 80;\n}\n'
PERSIAN = re.compile(r'[\u0600-\u06FF]')


def _git(cwd, *args):
    """فارسی: یک فرمانِ git در پوشهٔ cwd (با خطا ⇒ استثنا). ورودی: پوشه و آرگومان‌ها؛ خروجی: CompletedProcess."""
    return subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', *args], cwd=cwd, check=True, capture_output=True)


class ChgpolishRollbackTests(SimpleTestCase):
    """chgpolish-rollback.sh روی درختِ ساختگی: وصلهٔ معکوس، نگه‌داشتنِ کارِ بعدی، map ِ nginx، امتناع هنگامِ تداخل، ‎--check‎ بی‌نوشتن."""

    def setUp(self):
        """درختِ «پیش از chgpolish»، وصلهٔ chgpolish (تغییرِ یک فایلِ کد + CHANGELOG + یک فایلِ تازه)، پوشهٔ بکاپ و فایلِ nginx ِ ساختگی."""
        self.d = Path(tempfile.mkdtemp())
        self.live, self.bk = self.d / 'live', self.d / 'bk'
        (self.live / 'backend/gym/app').mkdir(parents=True)
        self.bk.mkdir()
        self.f = self.live / 'backend/gym/app/sms_like.py'
        self.f.write_text(''.join('line %d\n' % i for i in range(1, 41)), encoding='utf-8')
        self.md = self.live / 'CHANGELOG-fa.md'
        self.md.write_text('# old\n', encoding='utf-8')
        _git(self.live, 'init', '-q'); _git(self.live, 'add', '-A'); _git(self.live, 'commit', '-qm', 'before')
        lines = self.f.read_text(encoding='utf-8').splitlines(True)
        lines[4] = 'line 5 CHGPOLISH\n'
        self.f.write_text(''.join(lines), encoding='utf-8')
        self.md.write_text('# chgpolish\n# old\n', encoding='utf-8')
        (self.live / 'backend/gym/app/test_like.py').write_text('NEW = 1\n', encoding='utf-8')
        _git(self.live, 'add', '-A')
        (self.bk / 'chgpolish.rooted.patch').write_bytes(_git(self.live, 'diff', '--cached', '--binary').stdout)
        shutil.rmtree(self.live / '.git')                   # درختِ زنده گیت نیست
        (self.bk / 'zz-chagher.conf.before').write_text(HEAD + OLD_MAP + TAIL, encoding='utf-8')
        self.conf = self.d / 'zz-chagher.conf'
        self.conf.write_text(HEAD + NEW_MAP_EN + TAIL + '# later lane\n', encoding='utf-8')
        self.chgsec_rb = self.d / 'chgsec-rollback.sh'
        self.chgsec_rb.write_text('# safe reverse-patch rollback\n', encoding='utf-8')
        (self.bk / 'chgsec-rollback.sh.before').write_text('# OLD BLIND rollback\n', encoding='utf-8')
        shutil.copy(DEPLOY / 'chgpolish-rollback.sh', self.bk / 'rollback.sh')

    def tearDown(self):
        """پاک‌کردنِ درختِ ساختگی."""
        shutil.rmtree(self.d, ignore_errors=True)

    def _run(self, *args):
        """rollback.sh با LIVE/CONF ِ ساختگی و DRY=1 (بی nginx، pip، manage.py و systemctl). خروجی: (کد، متن)."""
        env = dict(os.environ, LIVE=str(self.live), CONF=str(self.conf), ENVFILE=str(self.d / 'none.env'), DRY='1')
        p = subprocess.run(['bash', str(self.bk / 'rollback.sh'), *args], capture_output=True, text=True, env=env, timeout=60)
        return p.returncode, p.stdout + p.stderr

    def test_check_changes_nothing(self):
        """‎--check‎ ⇒ کدِ ۰، طرح چاپ می‌شود و هیچ فایلی (کد، nginx) عوض نمی‌شود."""
        before = (self.f.read_text(encoding='utf-8'), self.conf.read_text(encoding='utf-8'))
        rc, out = self._run('--check')
        self.assertEqual(rc, 0, out)
        self.assertIn('check only', out)
        self.assertIn('map block will be replaced', out)
        self.assertEqual((self.f.read_text(encoding='utf-8'), self.conf.read_text(encoding='utf-8')), before)

    def test_reverses_only_chgpolish_hunks_and_keeps_later_work(self):
        """لاینِ بعدی خطِ ۳۵ و انتهای فایلِ nginx را عوض کرده: فقط تکه‌های chgpolish برمی‌گردند؛ کارِ بعدی و rollback ِ امنِ chgsec می‌مانند."""
        lines = self.f.read_text(encoding='utf-8').splitlines(True)
        lines[34] = 'line 35 LATER-LANE\n'
        self.f.write_text(''.join(lines), encoding='utf-8')
        rc, out = self._run()
        self.assertEqual(rc, 0, out)
        text = self.f.read_text(encoding='utf-8')
        self.assertNotIn('CHGPOLISH', text)
        self.assertIn('line 35 LATER-LANE', text)
        self.assertFalse((self.live / 'backend/gym/app/test_like.py').exists())
        self.assertEqual(self.md.read_text(encoding='utf-8'), '# old\n')
        conf = self.conf.read_text(encoding='utf-8')
        self.assertEqual(conf, HEAD + OLD_MAP + TAIL + '# later lane\n')
        self.assertEqual(self.chgsec_rb.read_text(encoding='utf-8'), '# safe reverse-patch rollback\n')
        self.assertIn('NOT restored', out)

    def test_persian_comment_block_is_reversed_too(self):
        """map ِ chgpolish با کامنتِ فارسیِ insightup هم شناخته و برگردانده می‌شود."""
        r = subprocess.run(['bash', str(DEPLOY / 'chgpolish-nginx-xfp.sh'), '--render'], capture_output=True, text=True,
                           env=dict(os.environ, CONF=str(self.conf)), timeout=60)
        self.conf.write_text(r.stdout.split('\n', 1)[1], encoding='utf-8')
        self.assertTrue(PERSIAN.search(self.conf.read_text(encoding='utf-8')))
        rc, out = self._run()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.conf.read_text(encoding='utf-8'), HEAD + OLD_MAP + TAIL + '# later lane\n')

    def test_refuses_without_touching_anything_when_the_same_lines_changed(self):
        """لاینِ بعدی همان خطِ ۵ را عوض کرده ⇒ کدِ ۳، REFUSED با نامِ فایل؛ نه کد، نه nginx، نه فایلِ تازه دست نمی‌خورد."""
        lines = self.f.read_text(encoding='utf-8').splitlines(True)
        lines[4] = 'line 5 CHGPOLISH + LATER-LANE\n'
        self.f.write_text(''.join(lines), encoding='utf-8')
        before = (self.f.read_text(encoding='utf-8'), self.conf.read_text(encoding='utf-8'))
        rc, out = self._run()
        self.assertEqual(rc, 3, out)
        self.assertIn('REFUSED', out)
        self.assertIn('sms_like.py', out)
        self.assertEqual((self.f.read_text(encoding='utf-8'), self.conf.read_text(encoding='utf-8')), before)
        self.assertTrue((self.live / 'backend/gym/app/test_like.py').exists())

    def test_a_later_patch_on_top_is_reversed_first(self):
        """لاینِ بعدی (مثلِ insightup) فایلی را که chgpolish ساخته عوض کرده: بی on-top ⇒ امتناع؛ با وصله‌اش در BK/on-top/ ⇒ اول آن، بعد chgpolish برمی‌گردد."""
        (self.live / 'backend/gym/app/test_like.py').write_text('NEW = 2\n', encoding='utf-8')
        rc, out = self._run()
        self.assertEqual(rc, 3, out)
        self.assertIn('on-top', out)
        self.assertIn('CHGPOLISH', self.f.read_text(encoding='utf-8'))          # شبیه‌سازی روی رونوشت بود؛ زنده دست نخورد
        (self.bk / 'on-top').mkdir()
        (self.bk / 'on-top/insightup.rooted.patch').write_text(
            'diff --git a/backend/gym/app/test_like.py b/backend/gym/app/test_like.py\n'
            '--- a/backend/gym/app/test_like.py\n+++ b/backend/gym/app/test_like.py\n@@ -1 +1 @@\n-NEW = 1\n+NEW = 2\n', encoding='utf-8')
        rc, out = self._run()
        self.assertEqual(rc, 0, out)
        self.assertIn('1 later patch(es) on top reversed first', out)
        self.assertFalse((self.live / 'backend/gym/app/test_like.py').exists())
        self.assertNotIn('CHGPOLISH', self.f.read_text(encoding='utf-8'))

    def test_docs_changed_later_are_left_alone(self):
        """CHANGELOG بعداً بالای همان خط نوشته شده ⇒ md دست نمی‌خورد و گفته می‌شود؛ کد برمی‌گردد."""
        self.md.write_text('# later\n# chgpolish-ish\n# old\n', encoding='utf-8')
        rc, out = self._run()
        self.assertEqual(rc, 0, out)
        self.assertIn('left as they are', out)
        self.assertNotIn('CHGPOLISH', self.f.read_text(encoding='utf-8'))
        self.assertEqual(self.md.read_text(encoding='utf-8'), '# later\n# chgpolish-ish\n# old\n')

    def test_no_chgpolish_map_means_nginx_untouched(self):
        """map ِ chgpolish در فایلِ nginx نیست (کسی دستی برگردانده) ⇒ فایل دست نمی‌خورد."""
        self.conf.write_text(HEAD + OLD_MAP + TAIL, encoding='utf-8')
        rc, out = self._run()
        self.assertEqual(rc, 0, out)
        self.assertIn('nothing to do', out)
        self.assertEqual(self.conf.read_text(encoding='utf-8'), HEAD + OLD_MAP + TAIL)

    def test_missing_patch_refuses(self):
        """بی chgpolish.rooted.patch ⇒ کدِ ۲ و هیچ تغییری."""
        (self.bk / 'chgpolish.rooted.patch').unlink()
        rc, out = self._run()
        self.assertEqual(rc, 2, out)
        self.assertIn('CHGPOLISH', self.f.read_text(encoding='utf-8'))


class XfpPersianCommentTests(SimpleTestCase):
    """chgpolish-nginx-xfp.sh --render: کامنتِ فارسی برای map ِ تازه، و تبدیلِ فقط-کامنتِ نسخهٔ انگلیسی (بی nginx)."""

    def _render(self, text):
        """فایلِ nginx ِ ساختگی ⇒ (وضعیت، متنِ خروجی) با ‎--render‎."""
        d = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d, True)
        conf = d / 'zz-chagher.conf'
        conf.write_text(text, encoding='utf-8')
        p = subprocess.run(['bash', str(DEPLOY / 'chgpolish-nginx-xfp.sh'), '--render'], capture_output=True, text=True,
                           env=dict(os.environ, CONF=str(conf)), timeout=60)
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertEqual(conf.read_text(encoding='utf-8'), text)          # --render فایل را عوض نمی‌کند
        state, _, body = p.stdout.partition('\n')
        return state, body

    def test_old_map_gets_the_new_map_with_a_persian_comment(self):
        """map ِ قدیمی ⇒ REPLACED؛ کامنتِ بالای map فارسی است و انگلیسیِ قبلی نیست."""
        state, body = self._render(HEAD + OLD_MAP + TAIL)
        self.assertEqual(state, 'REPLACED')
        block = body[len(HEAD):body.index('map "')]
        self.assertTrue(block.strip() and all(PERSIAN.search(l) for l in block.strip().splitlines()), block)
        self.assertNotIn('only nginx decides', body)
        self.assertIn('"185.239.3.189:https"   0;', body)

    def test_english_comment_is_translated_and_nothing_else_changes(self):
        """map ِ تازه با کامنتِ انگلیسی ⇒ COMMENTED؛ فقط همان سه خطِ کامنت عوض شده‌اند."""
        state, body = self._render(HEAD + NEW_MAP_EN + TAIL)
        self.assertEqual(state, 'COMMENTED')
        self.assertNotIn('only nginx decides', body)
        self.assertEqual(body.split('map "', 1)[1], NEW_MAP_EN.split('map "', 1)[1] + TAIL)
        self.assertTrue(body.startswith(HEAD))

    def test_persian_comment_is_already_done(self):
        """اجرای دوباره روی خروجیِ فارسی ⇒ ALREADY و بی‌تغییر."""
        _, body = self._render(HEAD + NEW_MAP_EN + TAIL)
        state, body2 = self._render(body)
        self.assertEqual(state, 'ALREADY')
        self.assertEqual(body2, body)


class ChgpolishScriptCommentTests(SimpleTestCase):
    """قاعدهٔ کامنتِ فارسیِ دور ۵: هر تابعِ پوسته در اسکریپت‌های chgpolish و insightup یک خطِ کامنتِ فارسی درست بالایش دارد."""

    def test_every_shell_function_has_a_persian_comment(self):
        """تابع‌های «name() {» در chgpolish-*.sh: خطِ بالایی کامنتِ فارسی است."""
        missing = []
        for path in sorted(DEPLOY.glob('chgpolish-*.sh')):
            lines = path.read_text(encoding='utf-8').splitlines()
            for i, line in enumerate(lines):
                m = re.match(r'\s*([A-Za-z_][A-Za-z0-9_]*)\(\)\s*\{', line)
                if m and not (i and lines[i - 1].lstrip().startswith('#') and PERSIAN.search(lines[i - 1])):
                    missing.append('%s:%d %s' % (path.name, i + 1, m.group(1)))
        self.assertEqual(missing, [])

    def test_all_scripts_parse(self):
        """bash -n روی همهٔ اسکریپت‌های chgpolish."""
        for path in sorted(DEPLOY.glob('chgpolish-*.sh')):
            p = subprocess.run(['bash', '-n', str(path)], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, '%s: %s' % (path.name, p.stderr))
