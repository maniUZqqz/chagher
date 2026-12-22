# -*- coding: utf-8 -*-
"""ابزارِ متن و شمارهٔ پیامک: یکدست‌کردن و پاک‌کردنِ تکراریِ شماره‌ها، شمارِ «بخش»ِ پیامک (فارسی ۷۰/۶۷، لاتین ۱۶۰/۱۵۳) و جای‌گذاریِ {نام}؛ بی‌دیتابیس."""
import re

_DIGITS = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')
_MOBILE = re.compile(r'^09\d{9}$')
#: الفبای پیش‌فرضِ GSM 03.38؛ متنی که فقط همین‌ها را دارد ۱۶۰ نویسه‌ای است
_GSM = set('@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !"#¤%&\'()*+,-./0123456789:;<=>?¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà')
_GSM_EXT = set('^{}\\[~]|€\f')       # هر کدام دو نویسه حساب می‌شود
#: جای‌گذارِ نام در متنِ شخصی‌سازی‌شده و جانشینش وقتی نامی نداریم
NAME_TAG = '{نام}'
NAME_FALLBACK = 'کاربر گرامی'


def normalize(raw):
    """هر شکلی از شماره (فارسی، +۹۸، ۰۰۹۸، ۹۸، بی‌صفر، با فاصله/خط تیره) ⇒ «09xxxxxxxxx»؛ نامعتبر ⇒ ''."""
    s = re.sub(r'[\s\-().\u200c\u200e\u200f\u202a-\u202e\u2066-\u2069]', '', str(raw or '')).translate(_DIGITS)
    for prefix in ('+98', '0098'):
        if s.startswith(prefix):
            s = '0' + s[len(prefix):].lstrip('0')
            break
    else:
        if len(s) == 12 and s.startswith('98'):
            s = '0' + s[2:]
        elif len(s) == 10 and s.startswith('9'):
            s = '0' + s
    return s if _MOBILE.match(s) and s.isascii() else ''


def _split_spaces(token):
    """تکه‌ای که با فاصله جدا شده را باز می‌کند: «شماره شماره …» ⇒ همهٔ شماره‌ها، «شماره نام» ⇒ شماره و نام؛ بقیه دست‌نخورده."""
    words = token.split()
    if len(words) < 2 or normalize(token) or not normalize(words[0]):
        return [token]
    if all(normalize(w) for w in words):
        return words
    return [words[0], ' '.join(words[1:])]


def parse_list(text):
    """فهرستِ چسبانده‌شده را می‌خواند: هر سطر «شماره» یا «شماره، نام»؛ چند شماره در یک سطر هم با ویرگول/نقطه‌ویرگول جدا می‌شوند.

    خروجی: (فهرستِ (شماره، نام) بی‌تکرار و به ترتیب، شمارِ تکراری‌ها، فهرستِ تکه‌های نامعتبر)."""
    rows, seen, dup, bad = [], set(), 0, []
    for line in str(text or '').splitlines():
        tokens = [piece for t in re.split(r'[,،;؛\t]', line) if t.strip() for piece in _split_spaces(t.strip())]
        last = None
        for tok in tokens:
            phone = normalize(tok)
            if phone:
                if phone in seen:
                    dup, last = dup + 1, None
                    continue
                seen.add(phone)
                last = len(rows)
                rows.append((phone, ''))
            elif re.search(r'\d{5,}', tok.translate(_DIGITS)) or not (rows and tokens and normalize(tokens[0])):
                bad.append(tok[:40])
                last = None
            elif last is not None:
                rows[last] = (rows[last][0], tok[:120])
                last = None
    return rows, dup, bad


def parts(text):
    """(شمارِ بخش‌های پیامک، شمارِ نویسه، یونیکد؟): فارسی ۷۰ نویسه در یک بخش و ۶۷ در چندبخشی؛ لاتین ۱۶۰ و ۱۵۳. متنِ خالی ⇒ صفر بخش."""
    text = str(text or '')
    if all(c in _GSM or c in _GSM_EXT for c in text):
        n, single, multi, uni = len(text) + sum(c in _GSM_EXT for c in text), 160, 153, False
    else:
        n, single, multi, uni = len(text.encode('utf-16-le')) // 2, 70, 67, True
    if not n:
        return 0, 0, uni
    return (1 if n <= single else -(-n // multi)), n, uni


def render(text, name=''):
    """متنِ نهاییِ یک گیرنده: {نام} با نامش (یا «کاربر گرامی») جایگزین می‌شود."""
    return str(text or '').replace(NAME_TAG, (name or '').strip() or NAME_FALLBACK)


def is_personal(text):
    """آیا متن برای هر گیرنده فرق می‌کند (شاملِ {نام})؟ ⇒ likeToLike به‌جای bulk."""
    return NAME_TAG in str(text or '')
