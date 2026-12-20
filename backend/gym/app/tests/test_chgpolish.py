"""آزمون‌های chgpolish (۱۴۰۵/۰۹/۲۸): ریزه‌کاری‌هایی که بازبینِ مستقلِ chgsec باقی گذاشت.

- بازبینِ زنده UA ِ خودش را دارد و تماسِ loopback ِ آن وضعیتِ «آخرین تماسِ گوشی» ِ ادمین را عوض نمی‌کند (sms_gateway.is_selftest)؛
- env ِ سرویس از stdin به run_with_env_stdin.py می‌رود، نه argv (هیچ مقداری در خطِ فرمانِ پروسه نیست)؛
- اسکریپت‌های deploy هیچ‌جا env را در argv نمی‌گذارند و UA ِ «Dart» ِ گوشی را جعل نمی‌کنند؛ تک‌مصرف‌بودنِ کد را واقعاً می‌سنجند؛
- chgsec-gateway-key.sh راهنمای گوشی را با https می‌نویسد، کلید را چاپ نمی‌کند و با --setup بی‌تغییرِ کلید بازنویسی می‌کند؛
- chgsec-rollback.sh فقط تکه‌های خودِ chgsec را برمی‌گرداند و اگر لاینِ دیگری همان خط‌ها را عوض کرده امتناع می‌کند؛
- chgpolish-nginx-xfp.sh (فقط اگر nginx و root در دسترس است) در حالتِ --check چیزی را عوض نمی‌کند.
همهٔ داده‌ها ساختگی‌اند؛ هیچ پیامکی ساخته نمی‌شود.
"""
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from django.core.cache import cache
from django.test import SimpleTestCase, TestCase, override_settings

from app import sms_gateway

DEPLOY = Path(__file__).resolve().parents[1] / 'deploy'
LOADER = DEPLOY / 'run_with_env_stdin.py'


@override_settings(SMS_GATEWAY_KEY='', SMS_GATEWAY_ENFORCE=False)
class SelfTestNotRecordedTests(TestCase):
    """تماسِ بازبینِ زنده (UA ِ chgsec-live-check از loopback) در کشِ sms_gateway_seen نوشته نمی‌شود؛ تماسِ گوشی و تماسِ بیرونی نوشته می‌شود."""

    def setUp(self):
        """کشِ وضعیت و حافظهٔ «آخرین نوشتن» را پاک می‌کند."""
        cache.delete(sms_gateway.SEEN_KEY)
        sms_gateway._last_write.clear()

    def test_checker_poll_from_loopback_is_not_recorded(self):
        """next-otp و mark-sent با UA ِ بازبین از 127.0.0.1 جواب می‌گیرند ولی هیچ مدخلی در وضعیت نمی‌سازند."""
        r = self.client.get('/api/next-otp/', HTTP_USER_AGENT='chgsec-live-check/1.1 (server self-test)')
        self.assertEqual(r.status_code, 200)
        r = self.client.post('/api/mark-sent/', data='{"id": "00000000-0000-0000-0000-000000000000"}', content_type='application/json',
                             HTTP_USER_AGENT='chgsec-live-check/1.1 (server self-test)')
        self.assertEqual(r.status_code, 404)
        self.assertEqual(sms_gateway.gateway_status(), {})

    def test_real_phone_poll_is_still_recorded(self):
        """گوشیِ واقعی (UA ِ Dart) همچنان «poll_phone» می‌سازد (بنرِ ادمین کار می‌کند)."""
        self.client.get('/api/next-otp/', HTTP_USER_AGENT='Dart/3.13 (dart:io)')
        self.assertIn('poll_phone', sms_gateway.gateway_status())

    def test_checker_ua_from_outside_is_recorded(self):
        """همان UA از بیرون (از nginx با X-Real-IP ِ واقعی) self-test نیست و ثبت می‌شود (کسی نمی‌تواند با جعلِ UA پنهان شود)."""
        self.client.get('/api/next-otp/', HTTP_USER_AGENT='chgsec-live-check/1.1', HTTP_X_REAL_IP='198.51.100.23', REMOTE_ADDR='127.0.0.1')
        seen = sms_gateway.gateway_status()
        self.assertIn('poll_other', seen)
        self.assertEqual(seen['poll_other']['ip'], '198.51.100.23')


class EnvStdinLoaderTests(SimpleTestCase):
    """run_with_env_stdin.py: env از stdin، مقدارِ خطِ فرمان برنده، و هیچ مقداری در argv ِ پروسه."""

    def _run(self, env_text, script_body, extra_env=None):
        """یک اسکریپتِ کوچک را با لودر اجرا می‌کند؛ خروجی: (کدِ خروج، stdout). env ِ پروسه فقط PATH/HOME + extra_env."""
        with tempfile.TemporaryDirectory() as d:
            script = Path(d) / 'probe.py'
            script.write_text(script_body, encoding='utf-8')
            env = {'PATH': os.environ.get('PATH', '/usr/bin:/bin'), 'HOME': d}
            env.update(extra_env or {})
            p = subprocess.run([sys.executable, str(LOADER), str(script), 'arg1'], input=env_text, capture_output=True, text=True, env=env, timeout=60)
            return p.returncode, p.stdout + p.stderr

    def test_values_come_from_stdin_and_never_reach_argv(self):
        """متغیرهای فایل در os.environ ِ اسکریپت هستند، خطِ توضیح/خالی/نامعتبر نادیده، و مقدارِ رمز در cmdline ِ پروسه نیست."""
        body = ("import os, sys\n"
                "print('A=' + os.environ.get('A_SECRET', ''))\n"
                "print('B=' + os.environ.get('B_VAL', ''))\n"
                "print('X=' + os.environ.get('EXPORTED', ''))\n"
                "print('BAD=' + str('1BAD' in os.environ))\n"
                "print('ARGV=' + ' '.join(sys.argv[1:]))\n"
                "print('CMD=' + open('/proc/self/cmdline', 'rb').read().replace(b'\\0', b' ').decode())\n"
                "print('STDIN=' + repr(sys.stdin.read()))\n")
        rc, out = self._run("# comment\n\nA_SECRET=s3cr3t-value=with=equals\nB_VAL=from-file\nexport EXPORTED=yes\n1BAD=x\nnot a line\n",
                            body, extra_env={'B_VAL': 'from-command-line'})
        self.assertEqual(rc, 0, out)
        self.assertIn('A=s3cr3t-value=with=equals', out)
        self.assertIn('B=from-command-line', out)          # مقدارِ خطِ فرمان (env -i … B=) برنده است، مثلِ رفتارِ قبلی
        self.assertIn('X=yes', out)
        self.assertIn('BAD=False', out)
        self.assertIn('ARGV=arg1', out)
        cmd = [ln for ln in out.splitlines() if ln.startswith('CMD=')][0]
        self.assertNotIn('s3cr3t', cmd)
        self.assertIn("STDIN=''", out)                    # stdin پس از خواندنِ env بسته (‎/dev/null‎) است

    def test_without_a_script_it_explains_usage(self):
        """بی نامِ اسکریپت، کدِ ۲ و پیامِ راهنما."""
        p = subprocess.run([sys.executable, str(LOADER)], input='', capture_output=True, text=True, timeout=30)
        self.assertEqual(p.returncode, 2)
        self.assertIn('usage', p.stderr)


class DeployScriptsTests(SimpleTestCase):
    """متنِ اسکریپت‌های deploy: نحوِ درست، بی env در argv، بی جعلِ UA ِ گوشی، و آزمونِ واقعیِ تک‌مصرف‌بودن."""

    SCRIPTS = ['chgsec-live-check.sh', 'chgsec-integrate.sh', 'chgsec-gateway-key.sh', 'chgsec-rollback.sh',
               'chgpolish-nginx-xfp.sh', 'chgpolish-fix-gateway-seen.sh']

    def test_all_scripts_parse(self):
        """bash -n روی هر اسکریپت."""
        for name in self.SCRIPTS:
            p = subprocess.run(['bash', '-n', str(DEPLOY / name)], capture_output=True, text=True)
            self.assertEqual(p.returncode, 0, '%s: %s' % (name, p.stderr))

    def test_no_env_values_on_command_lines(self):
        """هیچ اسکریپتی آرایهٔ env (‎"${envs[@]}"‎) یا «sed … =کلید» را به پروسه‌ای نمی‌دهد؛ manage/mg از لودرِ stdin استفاده می‌کنند."""
        for name in self.SCRIPTS:
            text = (DEPLOY / name).read_text(encoding='utf-8')
            self.assertNotIn('"${envs[@]}"', text, name)
            self.assertNotRegex(text, r'sed -i "s\|\^\$1=', name)
        for name in ('chgsec-live-check.sh', 'chgsec-integrate.sh', 'chgpolish-fix-gateway-seen.sh'):
            self.assertIn('run_with_env_stdin.py', (DEPLOY / name).read_text(encoding='utf-8'), name)
        live = (DEPLOY / 'chgsec-live-check.sh').read_text(encoding='utf-8')
        self.assertIn('-H "@$KEYFILE"', live)            # کلیدِ گیت‌وی از فایلِ ۶۰۰، نه آرگومانِ curl

    def test_live_check_never_pretends_to_be_the_phone(self):
        """بازبینِ زنده هیچ‌جا UA ِ «Dart» نمی‌فرستد و UA ِ خودش با SELFTEST_UA ِ سرور یکی است."""
        live = (DEPLOY / 'chgsec-live-check.sh').read_text(encoding='utf-8')
        self.assertNotRegex(live, r"-A\s+'Dart")
        self.assertIn('chgsec-live-check/1.1', live)
        self.assertTrue('chgsec-live-check/1.1'.startswith(sms_gateway.SELFTEST_UA))

    def test_live_check_reuse_check_tests_single_use(self):
        """آزمونِ «کدِ مصرف‌شده»: کاربرِ آزمون پیش از آن پاک می‌شود و پاسخ باید خطای verification_code باشد، نه phone_number."""
        live = (DEPLOY / 'chgsec-live-check.sh').read_text(encoding='utf-8')
        i = live.index('test user removed before the reuse check')
        j = live.index('the 400 comes from verify_registration_code')
        self.assertLess(i, j)
        self.assertIn('"verification_code"', live[i:j + 200])
        self.assertIn('"phone_number"', live[i:j + 200])


class GatewayKeySetupTests(SimpleTestCase):
    """chgsec-gateway-key.sh روی فایل‌های موقت: ساختِ کلید، راهنمای https، --setup، --status؛ کلید هرگز در خروجی نیست."""

    def setUp(self):
        """پوشهٔ موقت با env ِ ساختگی (بی کلید)."""
        self.d = tempfile.mkdtemp()
        self.env = Path(self.d) / 'svc.env'
        self.env.write_text('DJANGO_SETTINGS_MODULE=gym.settings_server\nOTHER=1\n', encoding='utf-8')
        os.chmod(self.env, 0o600)
        self.setup_file = Path(self.d) / 'setup.txt'

    def tearDown(self):
        """پاک‌کردنِ پوشهٔ موقت."""
        shutil.rmtree(self.d, ignore_errors=True)

    def _run(self, *args):
        """اسکریپت با ENVFILE/SETUP ِ موقت؛ خروجی: (کدِ خروج، متنِ خروجی)."""
        env = dict(os.environ, ENVFILE=str(self.env), SETUP=str(self.setup_file))
        p = subprocess.run(['bash', str(DEPLOY / 'chgsec-gateway-key.sh'), *args], capture_output=True, text=True, env=env, timeout=60)
        return p.returncode, p.stdout + p.stderr

    def _key(self):
        """کلیدِ نوشته‌شده در env ِ موقت."""
        return [ln.split('=', 1)[1] for ln in self.env.read_text(encoding='utf-8').splitlines() if ln.startswith('SMS_GATEWAY_KEY=')][-1]

    def test_create_writes_https_instructions_and_never_prints_the_key(self):
        """ساختن: کلید در env (۶۰۰، بقیهٔ خط‌ها دست‌نخورده)، حالت soft، راهنما با https://gateway:KEY@chagher.ir، کلید در خروجی نیست."""
        rc, out = self._run()
        self.assertEqual(rc, 0, out)
        key = self._key()
        self.assertGreaterEqual(len(key), 24)
        self.assertNotIn(key, out)
        text = self.env.read_text(encoding='utf-8')
        self.assertIn('OTHER=1', text)
        self.assertIn('SMS_GATEWAY_ENFORCE=0', text)
        self.assertEqual(stat.S_IMODE(os.stat(self.env).st_mode), 0o600)
        guide = self.setup_file.read_text(encoding='utf-8')
        self.assertIn('https://gateway:%s@chagher.ir' % key, guide)
        self.assertIn('/api/next-otp', guide)
        self.assertEqual(stat.S_IMODE(os.stat(self.setup_file).st_mode), 0o600)
        self.assertLess(guide.index('https://gateway:'), guide.index('http://gateway:'))   # https اول؛ http فقط برای سازگاری

    def test_setup_rewrites_the_guide_without_changing_key_or_mode(self):
        """--setup: راهنما دوباره نوشته می‌شود؛ کلید و حالتِ اجباری عوض نمی‌شوند."""
        self._run()
        key = self._key()
        self.assertEqual(self._run('--enforce')[0], 0)
        self.setup_file.unlink()
        rc, out = self._run('--setup')
        self.assertEqual(rc, 0, out)
        self.assertEqual(self._key(), key)
        self.assertNotIn(key, out)
        self.assertIn('enforced', self._run('--status')[1])
        self.assertIn('https://gateway:%s@chagher.ir' % key, self.setup_file.read_text(encoding='utf-8'))


@unittest.skipUnless(shutil.which('git'), 'git لازم است')
class ReverseRollbackTests(SimpleTestCase):
    """chgsec-rollback.sh روی یک درختِ ساختگی: فقط تکه‌های chgsec برمی‌گردند؛ تداخل ⇒ امتناع بی هیچ تغییری؛ ‎--check‎ چیزی نمی‌نویسد."""

    def setUp(self):
        """درختِ «پیش از chgsec»، وصلهٔ chgsec (تغییرِ یک فایل + یک فایلِ تازه)، و پوشهٔ بکاپ با یونیت."""
        self.d = Path(tempfile.mkdtemp())
        self.live, self.bk = self.d / 'live', self.d / 'bk'
        (self.live / 'backend/gym/app').mkdir(parents=True)
        self.bk.mkdir()
        f = self.live / 'backend/gym/app/settings_like.py'
        f.write_text(''.join('line %d\n' % i for i in range(1, 41)), encoding='utf-8')
        subprocess.run(['git', 'init', '-q'], cwd=self.live, check=True)
        subprocess.run(['git', 'add', '-A'], cwd=self.live, check=True)
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'before'], cwd=self.live, check=True)
        lines = f.read_text(encoding='utf-8').splitlines(True)
        lines[4] = 'line 5 CHGSEC\n'
        f.write_text(''.join(lines), encoding='utf-8')
        (self.live / 'backend/gym/app/otp_guard_like.py').write_text('NEW = 1\n', encoding='utf-8')
        subprocess.run(['git', 'add', '-A'], cwd=self.live, check=True)
        patch = subprocess.run(['git', 'diff', '--cached', '--binary'], cwd=self.live, capture_output=True, check=True).stdout
        (self.bk / 'chgsec.rooted.patch').write_bytes(patch)
        shutil.rmtree(self.live / '.git')      # درختِ زنده گیت نیست
        self.unit = self.d / 'cheghar.service'
        self.unit.write_text('[Service]\nEnvironment="SMS_RETURN_CODE_IN_RESPONSE=0"\nExecStart=x\n', encoding='utf-8')
        (self.bk / 'cheghar.service.before').write_text('[Service]\nEnvironment="SMS_RETURN_CODE_IN_RESPONSE=1"\nExecStart=x\n', encoding='utf-8')
        shutil.copy(DEPLOY / 'chgsec-rollback.sh', self.bk / 'rollback.sh')
        self.f = f

    def tearDown(self):
        """پاک‌کردنِ درختِ ساختگی."""
        shutil.rmtree(self.d, ignore_errors=True)

    def _run(self, *args):
        """rollback.sh با LIVE/UNIT ِ ساختگی و DRY=1 (بی systemctl)."""
        env = dict(os.environ, LIVE=str(self.live), UNIT=str(self.unit), ENVFILE=str(self.d / 'none.env'), DRY='1')
        p = subprocess.run(['bash', str(self.bk / 'rollback.sh'), *args], capture_output=True, text=True, env=env, timeout=60)
        return p.returncode, p.stdout + p.stderr

    def test_reverses_only_chgsec_hunks_and_keeps_later_work(self):
        """لاینِ بعدی خطِ ۳۵ را عوض کرده: rollback خطِ ۵ را برمی‌گرداند، خطِ ۳۵ ِ لاینِ بعدی می‌ماند، فایلِ تازه حذف و یونیت برمی‌گردد."""
        lines = self.f.read_text(encoding='utf-8').splitlines(True)
        lines[34] = 'line 35 LATER-LANE\n'
        self.f.write_text(''.join(lines), encoding='utf-8')
        rc, out = self._run('--check')
        self.assertEqual(rc, 0, out)
        self.assertIn('CHGSEC', self.f.read_text(encoding='utf-8'))          # --check چیزی ننوشت
        rc, out = self._run()
        self.assertEqual(rc, 0, out)
        text = self.f.read_text(encoding='utf-8')
        self.assertNotIn('CHGSEC', text)
        self.assertIn('line 35 LATER-LANE', text)
        self.assertFalse((self.live / 'backend/gym/app/otp_guard_like.py').exists())
        self.assertIn('SMS_RETURN_CODE_IN_RESPONSE=1', self.unit.read_text(encoding='utf-8'))

    def test_refuses_without_touching_anything_when_the_same_lines_changed(self):
        """لاینِ بعدی همان خطِ ۵ را عوض کرده ⇒ کدِ ۳، پیامِ REFUSED با نامِ فایل، و هیچ فایلی (و یونیتی) عوض نمی‌شود."""
        lines = self.f.read_text(encoding='utf-8').splitlines(True)
        lines[4] = 'line 5 CHGSEC + LATER-LANE\n'
        self.f.write_text(''.join(lines), encoding='utf-8')
        before = self.f.read_text(encoding='utf-8')
        unit_before = self.unit.read_text(encoding='utf-8')
        rc, out = self._run()
        self.assertEqual(rc, 3, out)
        self.assertIn('REFUSED', out)
        self.assertIn('settings_like.py', out)
        self.assertEqual(self.f.read_text(encoding='utf-8'), before)
        self.assertTrue((self.live / 'backend/gym/app/otp_guard_like.py').exists())
        self.assertEqual(self.unit.read_text(encoding='utf-8'), unit_before)

    def test_docs_changed_by_later_lanes_are_left_alone_but_code_is_reversed(self):
        """وصله یک CHANGELOG-fa.md را هم عوض کرده و لاینِ بعدی بالای همان خط نوشته: کد برمی‌گردد، md دست نمی‌خورد و گفته می‌شود (نه امتناع)."""
        live_md = self.live / 'CHANGELOG-fa.md'
        # وصلهٔ تازه‌ای که هم کد و هم CHANGELOG را عوض می‌کند (بازسازیِ وصلهٔ setUp با یک فایلِ md)
        d2 = Path(tempfile.mkdtemp()); self.addCleanup(shutil.rmtree, d2, True)
        (d2 / 'backend/gym/app').mkdir(parents=True)
        (d2 / 'backend/gym/app/settings_like.py').write_text(''.join('line %d\n' % i for i in range(1, 41)), encoding='utf-8')
        (d2 / 'CHANGELOG-fa.md').write_text('# old\n', encoding='utf-8')
        subprocess.run(['git', 'init', '-q'], cwd=d2, check=True)
        subprocess.run(['git', 'add', '-A'], cwd=d2, check=True)
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-qm', 'b'], cwd=d2, check=True)
        shutil.copy(self.f, d2 / 'backend/gym/app/settings_like.py')
        (d2 / 'CHANGELOG-fa.md').write_text('# chgsec\n# old\n', encoding='utf-8')
        subprocess.run(['git', 'add', '-A', 'backend/gym/app/settings_like.py', 'CHANGELOG-fa.md'], cwd=d2, check=True)
        patch = subprocess.run(['git', 'diff', '--cached', '--binary'], cwd=d2, capture_output=True, check=True).stdout
        (self.bk / 'chgsec.rooted.patch').write_bytes(patch)
        (self.live / 'backend/gym/app/otp_guard_like.py').unlink()
        live_md.write_text('# later lane\n# chgsec-ish\n# old\n', encoding='utf-8')   # لاینِ بعدی همان خط‌ها را عوض کرده
        rc, out = self._run()
        self.assertEqual(rc, 0, out)
        self.assertIn('left as they are', out)
        self.assertNotIn('CHGSEC', self.f.read_text(encoding='utf-8'))
        self.assertEqual(live_md.read_text(encoding='utf-8'), '# later lane\n# chgsec-ish\n# old\n')

    def test_unit_changed_by_someone_else_is_left_alone(self):
        """اگر یونیت جز خطِ SMS_RETURN_CODE هم عوض شده، برنمی‌گردد (کد برمی‌گردد)."""
        self.unit.write_text('[Service]\nEnvironment="SMS_RETURN_CODE_IN_RESPONSE=0"\nExecStart=y --workers 3\n', encoding='utf-8')
        rc, out = self._run()
        self.assertEqual(rc, 0, out)
        self.assertIn('NOT restored', out)
        self.assertIn('--workers 3', self.unit.read_text(encoding='utf-8'))


@unittest.skipUnless(shutil.which('nginx') and hasattr(os, 'geteuid') and os.geteuid() == 0
                     and Path('/www/server/panel/vhost/nginx/zz-chagher.conf').exists(), 'فقط روی سرورِ چغر با root')
class NginxXfpCheckTests(SimpleTestCase):
    """chgpolish-nginx-xfp.sh در حالتِ --check: فایلِ زنده بایت‌به‌بایت همان می‌ماند و nginx -t روی رونوشت می‌گذرد."""

    def test_check_mode_changes_nothing(self):
        """اجرای بی ‎--apply‎ ⇒ DONE و فایلِ زنده دست‌نخورده."""
        conf = Path('/www/server/panel/vhost/nginx/zz-chagher.conf')
        before = conf.read_bytes()
        p = subprocess.run(['bash', str(DEPLOY / 'chgpolish-nginx-xfp.sh')], capture_output=True, text=True, timeout=120)
        self.assertEqual(conf.read_bytes(), before)
        self.assertIn('DONE', p.stdout, p.stdout + p.stderr)
        self.assertIn('$realip_remote_addr', p.stdout + conf.read_text(encoding='utf-8'))
