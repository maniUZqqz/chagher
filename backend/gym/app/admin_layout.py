# -*- coding: utf-8 -*-
"""گروه‌بندیِ فارسیِ مدل‌های صفحهٔ اولِ جنگو ادمین (مالی، حسابداری، کاربران، برنامه‌ها، کتابخانه، سایت، تنظیمات، امنیت) با نشانِ تعدادِ کارهای منتظر؛ فقط نمایش را عوض می‌کند؛ بخشِ «کنترل بازدید و بازخورد مارکتینگ» (nm_insight) را هم یک گروهِ جدا می‌کند.

چیدمانِ صفحهٔ اولِ جنگو ادمین — ۱۴۰۵/۰۷/۲۱

مالک: «اصلاً درست و یک‌جا نیست… مثلاً تأییدِ رسیدِ پرداخت جا نداشت. همه‌چیز
خیلی شلوغ توی پنجرهٔ app است و مرتب نیست.»

جنگو همهٔ مدل‌ها را زیرِ نامِ اپلیکیشن (app) می‌ریزد — ۳۹ ردیفِ پشتِ هم،
بی‌ترتیب و بی‌معنا. این فایل همان فهرست را به گروه‌های فارسیِ کاری تقسیم
می‌کند، به ترتیبی که مالک واقعاً سراغشان می‌رود.

⚠ هیچ مدلی حذف یا جابه‌جا نمی‌شود: فقط **نمایشِ** صفحهٔ اول عوض می‌شود. مسیرها،
مجوزها و خودِ صفحه‌ها دست‌نخورده‌اند. اگر مدلی اضافه شود و این‌جا نامش نیاید،
خودکار در گروهِ «سایر» می‌افتد تا هیچ‌وقت ناپدید نشود.
"""
from django.contrib import admin

# (عنوانِ گروه، توضیحِ کوتاه، [نامِ مدل‌ها به ترتیبِ دلخواه])
GROUPS = [
    ('💳 مالی، توکن و پرداخت',
     ['tokenpurchase', 'tokenrequest', 'tokenpackage', 'pricingrule',
      'discountcode', 'discountcodeusage', 'cardpaymentaccount',
      'paymentgatewayconfig', 'ledgerentry', 'accountstatement',
      'uniteconomicsreport', 'aiusagelog']),

    # اپِ جدای accounting (۱۴۰۵/۰۸/۰۳): دفترِ دوطرفه؛ «داشبورد» و «راهنما» را خودِ
    # accounting/admin.py بالای همین گروه اضافه می‌کند.
    ('📒 حسابداری (سود، زیان و شرکا)',
     ['journalentry', 'partner', 'account', 'fiscalyear', 'accountingsettings']),

    ('👥 کاربران و باشگاه‌ها',
     ['customuser', 'gymbrand', 'gymclient', 'athleteprofile',
      'programsharecode']),

    ('🏋 برنامه‌ها',
     ['clientprogram', 'coachtemplate', 'aijob']),

    ('📚 کتابخانهٔ حرکت و دستگاه',
     ['exerciselibrary', 'unmatchedexercise', 'exercisealias',
      'equipmentcatalog', 'equipment', 'equipmentcategory',
      'equipmentscan', 'formchecksession', 'meal']),

    ('🌐 سایت و محتوا',
     ['homepage', 'blogpost', 'teammember', 'portfolioproject', 'portfoliocategory',
      'feature', 'contactmessage']),

    # اپِ field_marketing (۱۴۰۵/۰۹/۲۲): بازاریابانِ میدانی، مشتری‌ها، تعارض، برنامه، گزارش، دفترِ تغییرات، درآمد و پرداخت
    ('🧭 بازاریابانِ میدانی',
     ['fieldmarketer', 'fieldcustomer', 'attributionconflict', 'marketingplan', 'marketerreport',
      'fieldchangelog', 'earningentry', 'payout', 'marketerloginaudit',
      # chgfield3: صفِ «درخواست‌های شارژ» (تأییدِ مالک) و کدهای تخفیفی که بازاریابان ساخته‌اند
      'marketertopup', 'marketerdiscountcode',
      # chgsms: پیامکِ انبوهِ بازاریابان (تأییدِ مالک)
      'marketersms']),

    # chgsms: روشِ ارسال و حسابِ sms.ir، انبوه، فهرستِ لغو، گزارشِ کدها + روشِ قبلی (سرویس‌ها و صفِ گوشی)
    ('✉️ پیامک',
     ['smssettings', 'smscampaign', 'smsoptout', 'smsproviderlog', 'smsoutbox', 'smsconfig']),

    ('⚙️ تنظیمات سامانه',
     ['platformsettings', 'apiconfig']),

    ('🔑 دسترسی و امنیت',
     ['group', 'tokenproxy']),
]

# مدل‌هایی که «کارِ منتظر» دارند: عددش کنارِ نامشان می‌آید تا توی چشم بزند
PENDING = {
    # ⚠ وضعیتِ «منتظرِ تأییدِ مدیر» در این مدل `under_review` است، نه `pending`
    #   (آن یکی یعنی «هنوز پرداخت نشده»).
    'tokenpurchase': ('رسیدِ منتظرِ تأیید',
                      lambda M: M.objects.filter(status='under_review').count()),
    'tokenrequest': ('درخواستِ باز',
                     lambda M: M.objects.filter(status='pending').count()),
    'unmatchedexercise': ('بررسی‌نشده',
                          lambda M: M.objects.filter(status='new').count()),
    'contactmessage': ('خوانده‌نشده',
                       lambda M: M.objects.filter(is_read=False).count()),
    # بازاریابانِ میدانی: تعارضِ باز، پیشنهادِ برنامهٔ منتظر، درآمدِ منتظرِ تأیید
    'attributionconflict': ('تعارضِ باز',
                            lambda M: M.objects.filter(status='open').count()),
    'marketingplan': ('پیشنهادِ منتظر',
                      lambda M: M.objects.filter(status='proposed').count()),
    'earningentry': ('منتظرِ تأیید',
                     lambda M: M.objects.filter(status='pending').count()),
    # chgfield3: درخواستِ شارژِ بازاریاب که هنوز تأیید/رد نشده
    'marketertopup': ('درخواستِ شارژِ منتظر',
                      lambda M: M.objects.filter(status='pending').count()),
    # chgsms: پیامکِ بازاریابِ منتظرِ تأیید؛ ارسالِ متوقف؛ خطا یا کمبودِ اعتبارِ sms.ir (فقط وقتی انتخاب شده) یا خوابیدنِ برنامهٔ گوشی
    'marketersms': ('پیامکِ منتظرِ تأیید',
                    lambda M: M.objects.filter(campaign__status='approval').count()),
    'smscampaign': ('متوقف‌شده',
                    lambda M: M.objects.filter(status='paused').count()),
    'smssettings': ('هشدار',
                    lambda M: sum((int(s.is_low) + int(s.has_open_error) if s.uses_smsir else 0) + int(bool(s.phone_stalled))
                                  for s in M.objects.all())),
}


# بخشِ «کنترل بازدید و بازخورد مارکتینگ» (اپِ nm_insight): همهٔ مدل‌ها و گزارش‌هایش یک گروهِ جدا می‌شوند،
# پس از گروهِ «سایت و محتوا»؛ ترتیبِ داخلِ گروه را خودِ بسته می‌دهد (داشبورد اول، تنظیمات آخر).
INSIGHT_APP_LABEL = 'nm_insight'
INSIGHT_AFTER = '🌐 سایت و محتوا'
INSIGHT_TITLE = '📈 کنترل بازدید و بازخورد مارکتینگ'


def _insight_ordered(apps):
    """ترتیبِ مدل‌های اپِ nm_insight را (داشبورد اول) روی فهرستِ apps می‌گذارد؛ اگر بسته نصب نباشد فهرست را همان‌طور برمی‌گرداند."""
    try:
        from nm_insight.admin_menu import order_app_list
        return order_app_list(apps)
    except Exception:
        return apps


def _insight_group(insight_apps):
    """گروهِ «کنترل بازدید و بازخورد مارکتینگ» برای صفحهٔ اول از روی اپِ nm_insight (یا None اگر نیست / مجوزش را ندارد)."""
    models = [m for a in _insight_ordered(insight_apps) for m in a['models']]
    if not models:
        return None
    return {
        'name': INSIGHT_TITLE,
        'app_label': 'grp_insight',
        'app_url': insight_apps[0].get('app_url', '/admin/'),
        'has_module_perms': True,
        'models': models,
    }


def _badge(model_name, model):
    """«(۳ رسیدِ منتظرِ تأیید)» — اگر چیزی منتظر باشد."""
    spec = PENDING.get(model_name)
    if not spec:
        return ''
    label, fn = spec
    try:
        n = fn(model)
    except Exception:
        return ''          # ستونی عوض شده؟ صفحهٔ ادمین نباید بشکند
    return '  ●  %d %s' % (n, label) if n else ''


def grouped_app_list(request, app_label=None):
    """فهرستِ صفحهٔ اول، دسته‌بندی‌شده."""
    original = admin.AdminSite.get_app_list(admin.site, request, app_label)

    # وقتی کاربر روی خودِ یک اپ کلیک کرده، همان صفحهٔ استانداردِ جنگو بماند (مدل‌های nm_insight به ترتیبِ خودشان)
    if app_label:
        return _insight_ordered(original)

    insight_apps = [a for a in original if a.get('app_label') == INSIGHT_APP_LABEL]
    original = [a for a in original if a.get('app_label') != INSIGHT_APP_LABEL]

    by_name, order = {}, []
    for app in original:
        for m in app['models']:
            key = m['object_name'].lower()
            m['_app_url'] = app['app_url']
            by_name[key] = m
            order.append(key)

    out, used = [], set()
    for title, names in GROUPS:
        models = []
        for nm in names:
            m = by_name.get(nm)
            if not m:
                continue        # مدلی که ثبت نشده یا کاربر مجوزش را ندارد
            used.add(nm)
            mdl = admin.site._registry and _model_of(nm)
            if mdl is not None:
                b = _badge(nm, mdl)
                if b:
                    m = dict(m, name=m['name'] + b)
            models.append(m)
        if 'smssettings' in names and models:
            from . import admin_sms_dash          # chgsmsdash: داشبورد اولین ردیفِ «✉️ پیامک»
            if admin_sms_dash.allowed(request.user):
                models.insert(0, admin_sms_dash.menu_item())
        if models:
            out.append({
                'name': title,
                'app_label': 'grp_%d' % len(out),
                'app_url': next((m['_app_url'] for m in models if m.get('_app_url')), '/admin/'),
                'has_module_perms': True,
                'models': models,
            })

    insight = _insight_group(insight_apps) if insight_apps else None
    if insight:
        at = next((i + 1 for i, g in enumerate(out) if g['name'] == INSIGHT_AFTER), len(out))
        out.insert(at, insight)

    rest = [by_name[n] for n in order if n not in used]
    if rest:
        out.append({
            'name': '📦 سایر',
            'app_label': 'grp_rest',
            'app_url': rest[0].get('_app_url', '/admin/'),
            'has_module_perms': True,
            'models': rest,
        })
    return out


def _model_of(model_name):
    """کلاسِ مدلِ ثبت‌شده در ادمین با نامِ model_name را برمی‌گرداند (یا None)."""
    for m in admin.site._registry:
        if m._meta.model_name == model_name:
            return m
    return None


def install():
    """چیدمانِ گروه‌بندی‌شدهٔ منوی ادمین را روی admin.site سوار می‌کند و عنوان‌ها را فارسی می‌گذارد؛ در ready ادمین صدا زده می‌شود."""
    admin.site.get_app_list = grouped_app_list
    admin.site.site_header = 'مدیریتِ چغر'
    admin.site.site_title = 'چغر'
    admin.site.index_title = 'از کجا شروع کنم؟'
