#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
check_comments_only.py  -  ثابت می‌کند که یک تغییر «فقط توضیح/docstring» بوده و رفتارِ کد عوض نشده.

روش به‌ازای هر نوع فایل:
  .py            ast.dump فایلِ قدیم و جدید بعد از حذفِ همهٔ docstringها (ماژول/کلاس/تابع) باید یکی باشد.
  .dart          دنبالهٔ توکن‌ها (بدونِ کامنت و فاصله) باید یکی باشد (توکنایزرِ داخلی: رشته‌ها/${}/کامنتِ تودرتو).
  .ts .tsx .js … اگر esbuild باشد خروجیِ --minify هر دو؛ وگرنه توکنایزرِ داخلی (بدونِ کامنت) مقایسه می‌شود.
  .md .txt …     فایلِ مستند: فقط اگر «جدید» باشد مجاز است (تغییرِ فایلِ مستندِ موجود هم «تغییرِ توضیح» حساب می‌شود).
  بقیه (html/json/css/…)  هر تغییری خطاست (این ابزار فقط برای تغییرِ توضیح است).

دو حالت:
  python tools/check_comments_only.py OLD_DIR NEW_DIR [--revert] [--allow-new]
  python tools/check_comments_only.py --git [BASE] [--revert] [--allow-new]     (کارِ جاری در برابرِ BASE، پیش‌فرض HEAD)

  --revert     فایلِ ناموفق به نسخهٔ قدیم برمی‌گردد
  --allow-new  فایلِ کدِ تازه (py/dart/ts…) هم مجاز باشد (پیش‌فرض: فایلِ کدِ تازه خطاست)
خروجی: برای هر فایل OK/FAIL؛ کدِ خروج ۰ فقط اگر همه OK باشند.
"""
import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile

CODE_EXT = {'.py', '.dart', '.ts', '.tsx', '.js', '.jsx', '.mjs', '.cjs'}
DOC_EXT = {'.md', '.txt', '.rst'}
SKIP_DIRS = {'.git', 'node_modules', 'venv', '.venv', '__pycache__', 'build', 'dist', '.dart_tool'}


# ------------------------------------------------------------------ پایتون

def _strip_docstrings(tree):
    """docstringِ ماژول/کلاس/تابع را از درخت برمی‌دارد (اگر بدنه خالی شد pass می‌گذارد)."""
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            b = node.body
            if b and isinstance(b[0], ast.Expr) and isinstance(b[0].value, ast.Constant) \
                    and isinstance(b[0].value.value, str):
                node.body = b[1:] if isinstance(node, ast.Module) else (b[1:] or [ast.Pass()])
    return tree


def py_fingerprint(src):
    """اثرِ انگشتِ رفتاریِ یک فایلِ پایتون = ast.dump بدونِ docstring و بدونِ شماره خط."""
    return ast.dump(_strip_docstrings(ast.parse(src)), include_attributes=False)


# ------------------------------------------------------------------ توکنایزر (Dart / JS / TS)

_IDENT = re.compile(r'[A-Za-z_$][A-Za-z0-9_$]*')
_NUM = re.compile(r'0[xX][0-9a-fA-F]+|\d+\.?\d*(?:[eE][+-]?\d+)?')


class _Lexer:
    """توکنایزرِ ساده که کامنت و فاصله را حذف می‌کند و هر رشته (با ${} تودرتو) را یک توکن می‌شمارد."""

    def __init__(self, src, lang):
        """src متنِ فایل؛ lang یکی از 'dart' یا 'js'."""
        self.s = src
        self.n = len(src)
        self.dart = lang == 'dart'

    def skip_block_comment(self, i):
        """از /* شروع می‌کند و جایگاهِ بعد از */ را برمی‌گرداند (در Dart تودرتو)."""
        depth = 1
        i += 2
        while i < self.n and depth:
            if self.s.startswith('/*', i) and self.dart:
                depth += 1
                i += 2
            elif self.s.startswith('*/', i):
                depth -= 1
                i += 2
            else:
                i += 1
        return i

    def skip_expr(self, i):
        """داخلِ ${ ... } : تا } متناظر جلو می‌رود (رشته/کامنتِ داخلی را درست رد می‌کند)."""
        depth = 1
        while i < self.n and depth:
            c = self.s[i]
            if c == '{':
                depth += 1
                i += 1
            elif c == '}':
                depth -= 1
                i += 1
            elif c in '\'"' or (c == '`' and not self.dart):
                i = self.scan_string(i, False)
            elif self.s.startswith('//', i):
                while i < self.n and self.s[i] != '\n':
                    i += 1
            elif self.s.startswith('/*', i):
                i = self.skip_block_comment(i)
            else:
                i += 1
        return i

    def scan_string(self, i, raw):
        """از کوتیشنِ آغاز تا پایانِ رشته؛ جایگاهِ بعد از رشته را برمی‌گرداند."""
        s = self.s
        q = s[i]
        triple = self.dart and s.startswith(q * 3, i)
        i += 3 if triple else 1
        while i < self.n:
            c = s[i]
            if c == '\\' and not raw:
                i += 2
                continue
            if c == '$' and not raw and s.startswith('${', i):
                i = self.skip_expr(i + 2)
                continue
            if triple:
                if s.startswith(q * 3, i):
                    return i + 3
            elif c == q:
                return i + 1
            elif c == '\n' and self.dart:
                return i  # رشتهٔ ناقص؛ از ادامه صرف‌نظر
            i += 1
        return i

    def tokens(self):
        """فهرستِ توکن‌ها (رشته‌ها کامل و بدونِ تغییر)."""
        s, n = self.s, self.n
        out = []
        i = 0
        prev = ''
        while i < n:
            c = s[i]
            if c.isspace():
                i += 1
                continue
            if s.startswith('//', i):
                while i < n and s[i] != '\n':
                    i += 1
                continue
            if s.startswith('/*', i):
                i = self.skip_block_comment(i)
                continue
            if c == '#' and i == 0 and s.startswith('#!'):
                while i < n and s[i] != '\n':
                    i += 1
                continue
            if self.dart and c == 'r' and i + 1 < n and s[i + 1] in '\'"' and not (out and prev == '.'):
                j = self.scan_string(i + 1, True)
                out.append(s[i:j])
                prev = 's'
                i = j
                continue
            if c in '\'"' or (c == '`' and not self.dart):
                j = self.scan_string(i, False)
                out.append(s[i:j])
                prev = 's'
                i = j
                continue
            m = _IDENT.match(s, i)
            if m:
                out.append(m.group())
                prev = 'id'
                i = m.end()
                continue
            m = _NUM.match(s, i) if c.isdigit() else None
            if m:
                out.append(m.group())
                prev = 'num'
                i = m.end()
                continue
            if c == '/' and not self.dart and prev not in ('id', 'num', 's', ')', ']'):
                # literalِ regex در JS (حدسِ ساده)
                j = i + 1
                incls = False
                while j < n and s[j] != '\n':
                    if s[j] == '\\':
                        j += 2
                        continue
                    if s[j] == '[':
                        incls = True
                    elif s[j] == ']':
                        incls = False
                    elif s[j] == '/' and not incls:
                        break
                    j += 1
                j += 1
                while j < n and s[j].isalpha():
                    j += 1
                out.append(s[i:j])
                prev = 's'
                i = j
                continue
            out.append(c)
            prev = c
            i += 1
        return out


def token_fingerprint(src, lang):
    """اثرِ انگشتِ فایل = فهرستِ توکن‌های بدونِ کامنت."""
    return _Lexer(src, lang).tokens()


def js_fingerprint(path_new_or_old, src, ext):
    """برای JS/TS اگر esbuild موجود باشد خروجیِ minify، وگرنه توکنایزرِ داخلی."""
    esb = shutil.which('esbuild')
    if esb:
        loader = {'.ts': 'ts', '.tsx': 'tsx', '.jsx': 'jsx'}.get(ext, 'js')
        r = subprocess.run([esb, '--minify', '--loader=' + loader], input=src.encode('utf-8'),
                           capture_output=True, timeout=60)
        if r.returncode == 0:
            return r.stdout
    return token_fingerprint(src, 'js')


# ------------------------------------------------------------------ مقایسهٔ یک فایل

def compare(rel, old, new, allow_new):
    """(ok, پیام) برای یک فایل؛ old می‌تواند None باشد (فایلِ تازه)، new می‌تواند None باشد (حذف‌شده)."""
    ext = os.path.splitext(rel)[1].lower()
    if new is None:
        return False, 'فایل حذف شده است'
    if old is None:
        if ext in CODE_EXT and not allow_new:
            return False, 'فایلِ کدِ تازه (مجاز نیست)'
        return True, 'فایلِ تازه'
    if old == new:
        return True, 'بدون تغییر'
    try:
        o, nw = old.decode('utf-8'), new.decode('utf-8')
    except UnicodeDecodeError:
        return False, 'فایلِ باینریِ تغییریافته'
    if ext == '.py':
        try:
            a, b = py_fingerprint(o), py_fingerprint(nw)
        except SyntaxError as e:
            return False, 'SyntaxError: %s' % e
        return (a == b), ('فقط docstring' if a == b else 'AST تغییر کرده')
    if ext == '.dart':
        a, b = token_fingerprint(o, 'dart'), token_fingerprint(nw, 'dart')
        return (a == b), ('فقط کامنت' if a == b else 'توکن‌ها تغییر کرده')
    if ext in CODE_EXT:
        a, b = js_fingerprint(rel, o, ext), js_fingerprint(rel, nw, ext)
        return (a == b), ('فقط کامنت' if a == b else 'خروجی تغییر کرده')
    if ext in DOC_EXT:
        return True, 'فایلِ مستند تغییر کرده'
    return False, 'فایلِ غیرِ‌کد تغییر کرده'


# ------------------------------------------------------------------ حالت‌ها

def _walk(root):
    """همهٔ فایل‌های زیرِ root (مسیر نسبی با /) بدونِ پوشه‌های ساخت/وابستگی."""
    res = {}
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if d not in SKIP_DIRS]
        for f in fn:
            p = os.path.join(dp, f)
            res[os.path.relpath(p, root).replace(os.sep, '/')] = p
    return res


def run_dirs(old_dir, new_dir, revert, allow_new):
    """دو پوشه را مقایسه می‌کند. خروجی: (تعدادِ OK، تعدادِ FAIL)."""
    a, b = _walk(old_dir), _walk(new_dir)
    ok = bad = 0
    for rel in sorted(set(a) | set(b)):
        o = open(a[rel], 'rb').read() if rel in a else None
        n = open(b[rel], 'rb').read() if rel in b else None
        if o == n:
            continue
        good, msg = compare(rel, o, n, allow_new)
        if good:
            ok += 1
            print('OK   %s  (%s)' % (rel, msg))
        else:
            bad += 1
            print('FAIL %s  (%s)' % (rel, msg))
            if revert and o is not None:
                open(b[rel], 'wb').write(o)
                print('     -> به نسخهٔ قدیم برگردانده شد')
    return ok, bad


def run_git(base, revert, allow_new):
    """کارِ جاری را با BASE در گیت می‌سنجد."""
    top = subprocess.check_output(['git', 'rev-parse', '--show-toplevel']).decode().strip()
    out = subprocess.check_output(['git', 'diff', '--name-status', base], cwd=top).decode('utf-8')
    ok = bad = 0
    for line in out.splitlines():
        parts = line.split('\t')
        st, rel = parts[0][0], parts[-1]
        o = n = None
        if st != 'A':
            r = subprocess.run(['git', 'show', '%s:%s' % (base, parts[1])], cwd=top, capture_output=True)
            o = r.stdout if r.returncode == 0 else None
        if st != 'D' and os.path.exists(os.path.join(top, rel)):
            n = open(os.path.join(top, rel), 'rb').read()
        good, msg = compare(rel, o, n, allow_new)
        if good:
            ok += 1
            print('OK   %s  (%s)' % (rel, msg))
        else:
            bad += 1
            print('FAIL %s  (%s)' % (rel, msg))
            if revert and o is not None:
                open(os.path.join(top, rel), 'wb').write(o)
    return ok, bad


def main(argv):
    """نقطهٔ ورود: آرگومان‌ها را می‌خواند، اجرا می‌کند و کدِ خروج برمی‌گرداند."""
    revert = '--revert' in argv
    allow_new = '--allow-new' in argv
    args = [a for a in argv if not a.startswith('--')]
    if '--git' in argv:
        ok, bad = run_git(args[0] if args else 'HEAD', revert, allow_new)
    elif len(args) == 2:
        ok, bad = run_dirs(args[0], args[1], revert, allow_new)
    else:
        print(__doc__)
        return 2
    print('--- جمع: %d OK ، %d FAIL' % (ok, bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
