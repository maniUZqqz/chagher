"""ورودِ جدای بازاریاب به پنلِ /marketer/: نشستِ جنگو با کلیدِ مخصوص (نه request.user)، محدودیتِ تلاشِ ناموفق، ثبتِ ورودها و دکوراتورِ marketer_required.

چرا جدا: بازاریاب کاربرِ چغر نیست و نباید به ادمین یا پنلِ مربی‌ها راه داشته باشد. ورودِ بازاریاب هیچ اثری روی request.user ندارد
و خروجش هم کاربرِ چغرِ همان مرورگر را بیرون نمی‌اندازد (فقط کلیدهای خودش پاک می‌شود و کلیدِ نشست عوض می‌شود).
اعتبارِ نشست به هشِ رمز گره خورده (مثلِ خودِ جنگو): تغییرِ رمز یا غیرفعال‌شدن ⇒ نشست‌های قبلی همان لحظه باطل.
محدودیت (کشِ پیش‌فرضِ پروژه): ۵ تلاشِ ناموفق برای یک نامِ کاربری یا ۲۰ تلاش از یک آی‌پی در ۱۵ دقیقه ⇒ قفلِ موقت. هیچ پیامکی فرستاده نمی‌شود.
"""
import functools
import hashlib

from django.core.cache import cache
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare, salted_hmac

from .changelog import client_ip, device_label
from .models import FieldMarketer, MarketerLoginAudit

SESSION_ID = '_fm_marketer_id'
SESSION_HASH = '_fm_marketer_hash'
MAX_USER_FAILS = 5
MAX_IP_FAILS = 20
LOCK_SECONDS = 15 * 60


def _session_hash(marketer):
    """هشِ نشست از روی هشِ رمز (با کلیدِ مخفیِ پروژه)؛ با عوض‌شدنِ رمز عوض می‌شود."""
    return salted_hmac('field_marketing.session', marketer.password or '', algorithm='sha256').hexdigest()


def _key(kind, value):
    """کلیدِ امنِ کش برای شمارندهٔ تلاش (ASCII و کوتاه، هرچه value باشد)."""
    return 'fm:fail:%s:%s' % (kind, hashlib.sha1(str(value or '').lower().encode('utf-8')).hexdigest()[:24])


def is_locked(username, ip):
    """آیا ورود برای این نامِ کاربری یا این آی‌پی موقتاً قفل است؟"""
    return (cache.get(_key('u', username), 0) >= MAX_USER_FAILS) or (cache.get(_key('ip', ip), 0) >= MAX_IP_FAILS)


def _bump(kind, value):
    """یک واحد به شمارندهٔ تلاشِ ناموفق اضافه می‌کند (با عمرِ LOCK_SECONDS)."""
    k = _key(kind, value)
    try:
        cache.add(k, 0, LOCK_SECONDS)
        cache.incr(k)
    except ValueError:
        cache.set(k, 1, LOCK_SECONDS)


def audit(request, username, marketer, success, reason):
    """یک ردیفِ «ورودِ بازاریاب» با آی‌پی و دستگاه ثبت می‌کند (خطا را می‌بلعد)."""
    try:
        MarketerLoginAudit.objects.create(marketer=marketer, username=(username or '')[:60], success=success, reason=reason[:60],
                                          ip=client_ip(request), device=device_label(request.META.get('HTTP_USER_AGENT', '')))
    except Exception:
        pass


def authenticate(request, username, password):
    """نامِ کاربری و رمز را می‌سنجد. خروجی: (بازاریاب یا None، پیامِ خطای فارسی یا ''). قفل و ثبتِ ورود همین‌جاست."""
    username = (username or '').strip()
    ip = client_ip(request) or '-'
    if is_locked(username, ip):
        audit(request, username, None, False, 'قفلِ موقت')
        return None, 'تلاش‌های ناموفق زیاد بود؛ ۱۵ دقیقهٔ دیگر دوباره امتحان کنید.'
    m = FieldMarketer.objects.filter(username__iexact=username).first() if username else None
    if m is None or not m.check_password(password or ''):
        _bump('u', username)
        _bump('ip', ip)
        audit(request, username, m, False, 'رمز یا نامِ کاربری نادرست')
        return None, 'نامِ کاربری یا رمز درست نیست.'
    if not m.is_active:
        audit(request, username, m, False, 'حسابِ غیرفعال')
        return None, 'حسابِ شما غیرفعال است؛ با مدیرِ چغر تماس بگیرید.'
    cache.delete(_key('u', username))
    audit(request, username, m, True, 'ورودِ موفق')
    return m, ''


def login(request, marketer):
    """بازاریاب را در نشست وارد می‌کند: کلیدِ نشست عوض می‌شود (ضدِ تثبیتِ نشست) و زمانِ آخرین ورود ثبت می‌شود."""
    request.session.cycle_key()
    request.session[SESSION_ID] = marketer.pk
    request.session[SESSION_HASH] = _session_hash(marketer)
    FieldMarketer.objects.filter(pk=marketer.pk).update(last_login_at=timezone.now())


def refresh_session(request, marketer):
    """بعد از تغییرِ رمزِ خودِ بازاریاب، هشِ نشستِ فعلی را تازه می‌کند تا بیرون نیفتد (بقیهٔ نشست‌هایش باطل می‌شوند)."""
    request.session[SESSION_HASH] = _session_hash(marketer)


def logout(request):
    """فقط کلیدهای بازاریاب را از نشست برمی‌دارد و کلیدِ نشست را عوض می‌کند (کاربرِ چغرِ همان مرورگر بیرون نمی‌افتد)."""
    request.session.pop(SESSION_ID, None)
    request.session.pop(SESSION_HASH, None)
    request.session.cycle_key()


def current(request):
    """بازاریابِ واردشدهٔ همین درخواست یا None (اگر غیرفعال شده یا رمزش عوض شده، نشستش پاک می‌شود)."""
    mid = request.session.get(SESSION_ID)
    if not mid:
        return None
    m = FieldMarketer.objects.filter(pk=mid).first()
    if m is None or not m.is_active or not constant_time_compare(request.session.get(SESSION_HASH, ''), _session_hash(m)):
        request.session.pop(SESSION_ID, None)
        request.session.pop(SESSION_HASH, None)
        return None
    return m


def marketer_required(view=None, *, allow_password_change=False):
    """دکوراتورِ ویوهای پنل: بی‌ورود ⇒ صفحهٔ ورود (با next)؛ اگر باید رمز را عوض کند ⇒ صفحهٔ تغییرِ رمز. بازاریاب در request.fm_marketer."""
    def deco(fn):
        """ویو را با بررسیِ ورودِ بازاریاب می‌پوشاند."""
        @functools.wraps(fn)
        def wrapper(request, *args, **kwargs):
            """بررسیِ ورود و تغییرِ اجباریِ رمز، بعد اجرای ویو."""
            m = current(request)
            if m is None:
                return redirect('%s?next=%s' % (reverse('field_marketing:login'), request.path))
            if m.must_change_password and not allow_password_change:
                return redirect('field_marketing:password')
            request.fm_marketer = m
            return fn(request, *args, **kwargs)
        return wrapper
    return deco(view) if view is not None else deco
