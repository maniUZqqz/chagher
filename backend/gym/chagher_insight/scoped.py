"""پلِ «پنلِ بازاریابِ میدانی» به «کنترل بازدید و بازخورد مارکتینگ» (nm_insight ۱٫۲٫۰، فیلترِ یکپارچه).

درخواستِ مالک (۱۴۰۵/۰۹/۲۲): بازاریابِ میدانی در پنلِ خودش فقط **مشتری‌هایی را که خودش گرفته** ببیند — نه هر مشتری — با همان فیلترهای بخشِ
«📈 کنترل بازدید و بازخورد مارکتینگ» (بازه و مقایسه، دستگاه، عرضِ صفحه، صفحه و بخشِ صفحه، کمپین/QR، کانال و UTM، شهر، تازه/بازگشتی، دما …)
و گزارشِ کلی و هفتگی. این ماژول همان API ِ دیوارکشی‌شدهٔ بسته (`nm_insight.scoped`) است با برچسبِ کاربرِ چغر (شماره/ماسک/شناسه طبقِ USER_LABEL)؛
پنلِ بازاریاب (مسیرِ chgfield) فقط فهرستِ شمارهٔ کاربرانِ مشتری‌های همان بازاریاب را می‌دهد و خروجیِ JSON می‌گیرد.

قول‌ها:
* هیچ داده‌ای بیرون از مشتری‌های داده‌شده برنمی‌گردد (فهرستِ خالی ⇒ همه‌چیز صفر)، حتی اگر نشانی f_user ِ کسِ دیگری را بخواهد؛
* خروجی هیچ نشانیِ ادمینی ندارد (بازاریاب کارمندِ ادمین نیست)؛
* اگر nm_insight نصب نباشد یا قدیمی‌تر از ۱٫۲ باشد، `available()` ⇐ False و توابع پاسخِ «در دسترس نیست» می‌دهند (هرگز خطای ۵۰۰).

نمونه (در نمای پنلِ بازاریاب):
    from chagher_insight import scoped
    ids = list(marketer.customers.values_list('user_id', flat=True))       # مدلِ مشتری‌های بازاریاب مالِ مسیرِ chgfield است
    data = scoped.report(ids, request.GET, parts=('summary', 'customers', 'weekly'))
    hm = scoped.heatmap(ids, '/', request.GET)
"""
from django.apps import apps

#: بخش‌هایی که report() می‌سازد
PARTS = ('summary', 'customers', 'weekly', 'sessions', 'options')


def available():
    """آیا nm_insight ِ دارای فیلترِ یکپارچه (۱٫۲ یا جدیدتر) نصب و فعال است؟ خروجی: bool. بی‌اثرِ جانبی."""
    if not apps.is_installed('nm_insight'):
        return False
    try:
        import nm_insight
        from nm_insight import scoped  # noqa: F401
        major, minor = (int(x) for x in nm_insight.__version__.split('.')[:2])
        return (major, minor) >= (1, 2)
    except Exception:
        return False


def _labels(user_ids):
    """{شناسهٔ کاربر: برچسب} برای کاربرانِ داده‌شده (طبقِ تنظیمِ USER_LABEL: شماره، ماسک یا «کاربر N»)."""
    from django.contrib.auth import get_user_model
    from .adapters import label_for
    model = get_user_model()
    field = 'phone_number' if any(f.name == 'phone_number' for f in model._meta.fields) else None
    out = {}
    cols = ('pk', field) if field else ('pk',)
    for row in model.objects.filter(pk__in=list(user_ids)).values_list(*cols):
        out[row[0]] = label_for(row[0], row[1] if field else '')
    return out


def _ids(user_ids):
    """شمارهٔ کاربرانِ معتبر (عددِ صحیحِ مثبت) از هر iterable؛ None ⇒ []."""
    return [int(u) for u in (user_ids or []) if str(u).isdigit() and int(u) > 0]


def report(user_ids, params=None, parts=('summary', 'customers', 'weekly'), weeks=8):
    """گزارشِ «فقط مشتری‌های من» با فیلترهای نشانی.

    ورودی: user_ids (شمارهٔ کاربرانِ مشتری)، params (request.GET یا dict؛ همان نام‌های نوارِ فیلتر: days/from/to/cmp و f_*)، parts (از PARTS)، weeks (گزارشِ هفتگی).
    خروجی: dict ِ قابلِ JSON با کلیدهای خواسته‌شده + filters (توضیحِ فارسیِ فیلترها) + available. فقط می‌خواند."""
    if not available():
        return {'available': False, 'message': 'بخشِ «کنترل بازدید» روی این سرور در دسترس نیست.'}
    from nm_insight import scoped as nmi
    ids = _ids(user_ids)
    fs = nmi.scope(params or {}, user_ids=ids)
    out = {'available': True, 'filters': fs.describe(), 'customers_count': len(ids)}
    if 'summary' in parts:
        out['summary'] = nmi.summary(fs)
    if 'customers' in parts:
        labels = _labels(ids)
        rows = nmi.customers(fs)
        for r in rows:
            r['label'] = labels.get(r['user_id'], 'کاربر %s' % r['user_id'])
        seen = {r['user_id'] for r in rows}
        # مشتری‌ای که در این فیلتر هیچ بازدیدی ندارد هم در فهرست بیاید (با صفر) تا بازاریاب ببیند چه کسی سر نزده است
        for uid in ids:
            if uid not in seen:
                rows.append({'user_id': uid, 'label': labels.get(uid, 'کاربر %s' % uid), 'sessions': 0, 'pageviews': 0, 'purchases': 0, 'revenue': 0.0,
                             'last_visit': None, 'converted_sessions': 0, 'temperature': '', 'lead_score': 0.0, 'first_campaign': ''})
        out['customers'] = rows
    if 'weekly' in parts:
        out['weekly'] = nmi.weekly(fs, weeks=weeks)
    if 'sessions' in parts:
        out['sessions'] = nmi.sessions(fs)
    if 'options' in parts:
        out['options'] = nmi.options(fs)
    return out


def heatmap(user_ids, path, params=None, layer='click'):
    """نقشهٔ حرارتیِ یک صفحه فقط برای مشتری‌های داده‌شده (نقطه‌ها، بخش‌های صفحه با سهمِ کلیک و رسیدن، عمقِ اسکرول، عنصرها)؛ بی‌نشانیِ ادمین.
    ورودی: user_ids، path (مسیرِ صفحه، با «/» شروع شود)، params (فیلترها)، layer (click/rage/dead/move). خروجی: dict ِ JSON."""
    if not available():
        return {'available': False}
    if not isinstance(path, str) or not path.startswith('/') or path.startswith('//'):
        return {'available': True, 'error': 'مسیرِ صفحه نامعتبر است.'}
    from nm_insight import scoped as nmi
    fs = nmi.scope(params or {}, user_ids=_ids(user_ids))
    return dict(nmi.heatmap(fs, path, layer if layer in ('click', 'rage', 'dead', 'move') else 'click'), available=True)
