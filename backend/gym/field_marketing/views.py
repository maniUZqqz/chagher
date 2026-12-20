"""ویوهای پنلِ بازاریاب (/marketer/…) و لینکِ ارجاعِ عمومیِ /m/<کد>/.

ایزوله‌سازی: هر ویوی پنل با marketer_required فقط بازاریابِ واردشده را می‌شناسد و هر رکورد را با «marketer=خودش» می‌گیرد؛
رکوردِ بازاریابِ دیگر ⇒ ۴۰۴ (نه ۴۰۳، تا حتی وجودش معلوم نشود). دادهٔ تحلیلی فقط برای پروندهٔ پذیرفتهٔ وصل‌شده و فقط اگر مالک اجازه داده.
هیچ ویویی پیامک/ایمیل نمی‌فرستد؛ «پیامِ معرفی» فقط متنی است که بازاریاب کپی می‌کند.
chgfield3: «توکن و شارژ» (قیمتِ توکن + درخواستِ شارژ با تأییدِ مالک) و «کدهای تخفیفِ من» (ساخت/ویرایش/حذف یا غیرفعال‌سازی) با همان ایزوله‌سازی.
"""
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.http import Http404, HttpResponse, HttpResponseRedirect, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST

from . import analytics, attribution, auth, charts, codes, earnings, exports, fmt, reports, services, wallet
from .forms import (CustomerCreateForm, CustomerEditForm, DiscountCodeForm, LoginForm, NoteForm, PasswordChangeForm, PlanForm,
                    TopUpForm)
from .models import EarningEntry, FieldCustomer, MarketerDiscountCode, MarketerTopUp, MarketingPlan
from .permissions import CUSTOMER_FIELDS, FIELD_LABELS, editable_for, mask_phone

_UTM_KEYS = ('utm_source', 'utm_medium', 'utm_campaign', 'utm_term', 'utm_content')
#: chgfield2: پیامِ یکسانِ «مشتری ثبت شد» برای هر نتیجه (پذیرفته یا رفته به صفِ تعارض) — بی‌اشاره به اینکه شماره مالِ کیست
NEUTRAL_ADDED = 'مشتری ثبت شد. اگر این شماره نیاز به بررسی داشته باشد، مالک بررسی می‌کند و نتیجه در همین پرونده دیده می‌شود.'


def _ctx(request, page, **extra):
    """زمینهٔ مشترکِ قالب‌های پنل: بازاریاب، صفحهٔ فعال برای منو، و قالب‌بندها."""
    return dict(m=request.fm_marketer, page=page, **extra)


# ---------------------------------------------------------------- لینکِ ارجاع (عمومی)
@never_cache
def ref_redirect(request, code):
    """/m/<کد>/: کوکیِ ارجاعِ ۶۰روزه (اولین لمس می‌ماند) و رفتن به صفحهٔ مقصدِ بازاریاب با همان UTM؛ کدِ ناشناخته/غیرفعال ⇒ صفحهٔ اول."""
    m = attribution.marketer_for_code(code)
    if m is None:
        return HttpResponseRedirect('/')
    source = 'qr' if (request.GET.get('via') == 'qr' or request.GET.get('utm_medium') == 'qr') else 'link'
    target = m.safe_landing()
    utm = {k: request.GET[k][:150] for k in _UTM_KEYS if request.GET.get(k)}
    if utm:
        target += ('&' if '?' in target else '?') + urlencode(utm)
    resp = HttpResponseRedirect(target)
    old = attribution.parse_ref(request.COOKIES.get(attribution.REF_COOKIE))
    if old is None or attribution.marketer_for_code(old[0]) is None:
        resp.set_cookie(attribution.REF_COOKIE, attribution.make_ref_cookie(m.code, source), max_age=attribution.REF_MAX_AGE,
                        samesite='Lax', secure=request.is_secure(), httponly=True, path='/')
    return resp


# ---------------------------------------------------------------- ورود و رمز
@never_cache
def login_view(request):
    """صفحهٔ ورودِ بازاریاب (نامِ کاربری و رمز)؛ بعد از ورود به next (فقط مسیرِ داخلی) یا داشبورد."""
    if auth.current(request) is not None:
        return redirect('field_marketing:dashboard')
    form = LoginForm(request.POST or None)
    error = ''
    if request.method == 'POST' and form.is_valid():
        m, error = auth.authenticate(request, form.cleaned_data['username'], form.cleaned_data['password'])
        if m is not None:
            auth.login(request, m)
            nxt = request.POST.get('next') or request.GET.get('next') or ''
            if nxt.startswith('/marketer/') and url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}):
                return redirect(nxt)
            return redirect('field_marketing:dashboard')
    return render(request, 'field_marketing/login.html', {'form': form, 'error': error, 'next': request.GET.get('next', '')})


@require_POST
def logout_view(request):
    """خروجِ بازاریاب (فقط POST با CSRF)."""
    auth.logout(request)
    return redirect('field_marketing:login')


@never_cache
@auth.marketer_required(allow_password_change=True)
def password_view(request):
    """تغییرِ رمزِ خودِ بازاریاب (در اولین ورود اجباری)؛ نشست‌های دیگرش باطل می‌شوند."""
    m = request.fm_marketer
    form = PasswordChangeForm(m, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        m.set_password(form.cleaned_data['new1'])
        m.must_change_password = False
        m.save(update_fields=['password', 'password_changed_at', 'must_change_password', 'updated_at'])
        auth.refresh_session(request, m)
        from . import changelog
        changelog.record(actor_kind='marketer', actor_label=m.full_name, marketer=m, object_type='marketer', object_id=m.pk,
                         action='update', field='password', field_label='رمزِ ورود', old='***', new='*** (عوض شد)', request=request)
        messages.success(request, 'رمز عوض شد.')
        return redirect('field_marketing:dashboard')
    return render(request, 'field_marketing/password.html', _ctx(request, 'password', form=form))


# ---------------------------------------------------------------- داشبورد
@never_cache
@auth.marketer_required
def dashboard(request):
    """داشبورد: همین هفته، کلِ دوره، درآمدِ در انتظار/پرداخت‌شده، برنامه‌های فعال با پیشرفت، پیگیری‌های نزدیک و نمودارِ هفتگی."""
    m = request.fm_marketer
    attribution.maybe_sweep()
    week = reports.this_week(m, marketer_view=True)          # chgfield2: «در انتظارِ مالک» برای بازاریاب جدا شمرده نمی‌شود
    total = reports.summary(m, marketer_view=True)
    plans = [{'plan': p, 'progress': reports.plan_progress(p)} for p in reports.active_plans(m)]
    ser = reports.series([m], 'week', 8)
    return render(request, 'field_marketing/dashboard.html', _ctx(
        request, 'home', week=week, total=total, plans=plans, follow=reports.follow_ups(m), by_status=reports.counts_by_status(m),
        chart_new=charts.bar_chart(ser, 'new', 'مشتریِ تازه در ۸ هفتهٔ اخیر'),
        chart_earned=charts.bar_chart(ser, 'earned', 'درآمد در ۸ هفتهٔ اخیر (تومان)', money=True),
        share=attribution.share_url(m, request)))


# ---------------------------------------------------------------- لینک و QR
@auth.marketer_required
def link_view(request):
    """«لینک و QR من»: لینکِ رسمی (کمپینِ nm_insight با UTM)، QR برای دانلود/چاپ، کارتِ PDF و متنِ پیامِ آماده."""
    m = request.fm_marketer
    if not m.campaign_slug:
        attribution.ensure_campaign(m)
    share = attribution.share_url(m, request)
    return render(request, 'field_marketing/link.html', _ctx(
        request, 'link', share=share, share_qr=attribution.share_url(m, request, qr=True), message=m.message_text(share),
        qr_svg=exports.qr_bytes(attribution.share_url(m, request, qr=True), 'svg', scale=6).decode('utf-8')))


@auth.marketer_required
def link_qr(request, kind):
    """تصویرِ QR ِ لینکِ بازاریاب (png یا svg)؛ با ?download=1 به‌صورتِ فایل."""
    if kind not in ('png', 'svg'):
        raise Http404
    m = request.fm_marketer
    raw = exports.qr_bytes(attribution.share_url(m, request, qr=True), kind, scale=12)
    resp = HttpResponse(raw, content_type='image/svg+xml' if kind == 'svg' else 'image/png')
    if request.GET.get('download'):
        resp['Content-Disposition'] = 'attachment; filename="chagher-qr-%s.%s"' % (m.code, kind)
    resp['Cache-Control'] = 'private, max-age=600'
    return resp


@auth.marketer_required
def link_card(request):
    """کارتِ چاپیِ معرفی با لوگوی چغر، QR، نام و لینک؛ HTML برای چاپ یا با ?pdf=1 فایلِ PDF (اندازهٔ A6)."""
    m = request.fm_marketer
    share_qr = attribution.share_url(m, request, qr=True)
    ctx = {'m': m, 'share': attribution.share_url(m, request), 'qr': exports.data_uri(exports.qr_bytes(share_qr, 'svg', 8), 'image/svg+xml'),
           'logo': exports.logo_data_uri(), 'for_pdf': bool(request.GET.get('pdf'))}
    if request.GET.get('pdf'):
        pdf = exports.pdf_from_template('field_marketing/card.html', ctx)
        if pdf is None:
            messages.error(request, 'ساختِ PDF روی سرور ممکن نشد؛ از نسخهٔ چاپیِ همین صفحه استفاده کنید.')
            return redirect('field_marketing:link')
        return exports.download(pdf, 'chagher-card-%s.pdf' % m.code, 'application/pdf')
    return render(request, 'field_marketing/card.html', ctx)


# ---------------------------------------------------------------- مشتری‌ها
def _customer(request, pk):
    """پروندهٔ pk فقط اگر مالِ همین بازاریاب است؛ وگرنه ۴۰۴."""
    return get_object_or_404(FieldCustomer, pk=pk, marketer=request.fm_marketer)


@auth.marketer_required
def customers(request):
    """فهرستِ فقط مشتری‌های خودِ بازاریاب با جست‌وجو (نام/شماره/باشگاه/شهر) و فیلترِ وضعیت و انتساب."""
    m = request.fm_marketer
    attribution.maybe_sweep()
    rows = reports.customer_rows(m, see_phone=m.see_phone, see_payments=m.see_payments, marketer_view=True)
    q = (request.GET.get('q') or '').strip()
    st = request.GET.get('status') or ''
    claim = request.GET.get('claim') or ''
    if q:
        digits = attribution.normalize_phone(q) or q
        rows = [r for r in rows if q in r['name'] or q in (r['gym'] or '') or q in (r['city'] or '')
                or (m.see_phone and digits in (r['phone'] or ''))]
    if st:
        rows = [r for r in rows if r['status'] == dict(FieldCustomer.STATUS_CHOICES).get(st)]
    if claim:
        rows = [r for r in rows if r['claim_state'] == claim]
    return render(request, 'field_marketing/customers.html', _ctx(
        request, 'customers', rows=rows, q=q, st=st, claim=claim, statuses=FieldCustomer.STATUS_CHOICES,
        claims=reports.MARKETER_CLAIM_CHOICES))


@auth.marketer_required
def customer_new(request):
    """ثبتِ مشتریِ تازه (اگر مالک اجازه داده). شمارهٔ تکراریِ خودِ بازاریاب ⇒ همان پرونده باز می‌شود.

    chgfield2: پیام برای پروندهٔ پذیرفته و پرونده‌ای که به صفِ تعارض رفت یکی است (خنثی)، تا ثبتِ یک شماره نشان ندهد که مالِ یک کاربرِ
    موجودِ چغر یا مشتریِ بازاریابِ دیگری است؛ جزئیات فقط در «صفِ تعارض» ِ ادمینِ مالک."""
    m = request.fm_marketer
    if not m.can_add_customers:
        raise PermissionDenied
    form = CustomerCreateForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        row, result = services.create_customer(m, form.cleaned_data, request=request)
        if result == 'exists':
            messages.warning(request, 'این شماره را قبلاً ثبت کرده‌اید؛ همان پرونده باز شد.')
        else:
            messages.success(request, NEUTRAL_ADDED)
        return redirect('field_marketing:customer', pk=row.pk)
    return render(request, 'field_marketing/customer_form.html', _ctx(request, 'customers', form=form, new=True))


@auth.marketer_required
def customer_detail(request, pk):
    """صفحهٔ کاملِ مشتری: اطلاعاتِ پرونده، یادداشت‌ها، خریدها و درآمد، تاریخچهٔ تغییرات و دادهٔ «کنترل بازدید» با فیلتر؛ خروجیِ PDF/اکسل."""
    m = request.fm_marketer
    row = _customer(request, pk)
    if request.method == 'POST':
        form = NoteForm(request.POST)
        if form.is_valid():
            services.add_note(m, row, form.cleaned_data['text'], request=request)
            messages.success(request, 'یادداشت ثبت شد.')
        return redirect('field_marketing:customer', pk=row.pk)
    f = analytics.parse_filters(request.GET)
    data = analytics.customer_analytics(row, f, see_payments=m.see_payments, see_heatmap=m.see_heatmap,
                                        see_replay=m.see_replay) if m.see_analytics else None
    uni = _unified_block(m, [row.user_id], request.GET, ('summary', 'sessions', 'options')) if (data and row.user_id) else None
    rep = reports.customer_report(row, see_payments=m.see_payments, marketer_view=True)
    export = request.GET.get('export')
    if export in ('xlsx', 'pdf'):
        return _export_customer(request, m, row, rep, data, export)
    claim_state, claim_label = reports.marketer_claim(row)      # chgfield2: «در انتظار» ⇒ «ثبت‌شده» برای بازاریاب
    return render(request, 'field_marketing/customer_detail.html', _ctx(
        request, 'customers', c=row, claim_state=claim_state, claim_label=claim_label,
        phone=row.phone if m.see_phone else mask_phone(row.phone), rep=rep, a=data, f=f, uni=uni,
        qs=analytics.query_string(f), note_form=NoteForm(), editable=editable_for(m), sections=analytics.SECTIONS, days=analytics.DAYS,
        devices=analytics.DEVICES, platforms=analytics.PLATFORMS, insight=analytics.available()))


def _unified_block(m, user_ids, params, parts):
    """بلوکِ «فیلترِ یکپارچه» (nm_insight ≥ ۱٫۲) برای قالب: نوارِ فیلتر، شاخص‌ها با مقایسه، جدول‌ها، نشست‌ها، مشتری‌ها و هفتگی؛ None اگر در دسترس نیست.
    user_ids فقط کاربرانِ پرونده‌های پذیرفتهٔ همین بازاریاب‌اند (دیوارِ بسته هم بیرون از آن‌ها را صفر می‌کند)؛ برچسبِ مشتری از پروندهٔ خودِ بازاریاب
    (نام و شمارهٔ پوشیده اگر اجازه ندارد) — نه از حسابِ چغر."""
    if not m.see_analytics:
        return None
    data = analytics.unified_report(user_ids, params, parts)
    if not data:
        return None
    labels = {}
    for c in FieldCustomer.objects.filter(marketer=m, claim_state=FieldCustomer.CLAIM_ACCEPTED, user_id__in=list(user_ids)):
        labels[c.user_id] = (c.pk, '%s · %s' % (c.full_name or 'بی‌نام', c.phone if m.see_phone else mask_phone(c.phone)))
    sessions = []
    for s in (data.get('sessions') or [])[:50]:
        sessions.append(dict(s, duration=fmt.duration(s.get('duration_s')), pages=fmt.fa(s.get('pageviews') or 0)))
    customers = []
    for r in data.get('customers') or []:
        pk, label = labels.get(r.get('user_id'), (None, 'کاربر'))
        customers.append(dict(r, label=label, pk=pk, revenue=fmt.money(r.get('revenue')) if m.see_payments else '',
                              last=fmt.jdate(_parse_iso(r.get('last_visit')), True) if r.get('last_visit') else '—'))
    weekly = data.get('weekly') or []
    for w in weekly:
        w['short'] = (w.get('label') or '').replace('هفتهٔ ', '')[5:]
    summary = data.get('summary') or {}
    return {'bar': analytics.unified_bar(data.get('options'), params), 'kpis': analytics.unified_kpis(summary, m.see_payments),
            'summary': summary, 'sessions': sessions, 'customers': customers, 'weekly': weekly, 'filters': data.get('filters') or '',
            'compare': bool(summary.get('compare')),
            'chart': charts.bar_chart(weekly, 'sessions', 'بازدیدِ مشتری‌های من در هر هفته') if weekly else None}


def _parse_iso(value):
    """رشتهٔ ISO (خروجیِ JSON ِ بسته) ⇒ datetime؛ نامعتبر ⇒ None."""
    from datetime import datetime
    try:
        return datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _export_customer(request, m, row, rep, data, kind):
    """خروجیِ گزارشِ کاملِ یک مشتری (اکسلِ چندبرگه یا PDF)."""
    phone = row.phone if m.see_phone else mask_phone(row.phone)
    info = [('نام', row.full_name), ('شماره', phone), ('نقش', row.get_role_display()), ('باشگاه', row.gym_name), ('شهر', row.city),
            ('وضعیت', row.get_status_display()), ('انتساب', reports.marketer_claim(row)[1]), ('راهِ جذب', row.get_source_display()),
            ('ثبت', fmt.jdate(row.created_at, True)), ('وصل به حسابِ چغر', fmt.jdate(row.attributed_at, True))]
    if kind == 'xlsx':
        sheets = [('پرونده', ['مورد', 'مقدار'], info),
                  ('خریدها', ['زمان', 'وضعیت', 'توکن', 'مبلغ', 'کمیسیون دارد'],
                   [[p['when'], p['status'], p['tokens'], p['amount'], p['counted']] for p in rep['purchases']]),
                  ('درآمدِ من', ['زمان', 'نوع', 'مبلغِ پایه', 'درصد', 'درآمد', 'وضعیت', 'توضیح'],
                   [[e['when'], e['kind'], e['base'], e['rate'], e['amount'], e['status'], e['note']] for e in rep['earnings']]),
                  ('یادداشت‌ها', ['زمان', 'نویسنده', 'متن'], [[n['when'], n['who'], n['text']] for n in rep['notes']]),
                  ('تغییرات', ['زمان', 'چه کسی', 'کار', 'فیلد', 'قبلی', 'تازه'],
                   [[c['when'], c['who'], c['action'], c['field'], c['old'], c['new']] for c in rep['logs']])]
        if data:
            sheets.append(('نشست‌ها', ['زمان', 'مدت', 'صفحه', 'دستگاه', 'شهر', 'ورود', 'خروج', 'کمپین', 'پلتفرم'],
                           [[s['when'], s['duration'], s['pages'], s['device'], s['city'], s['entry'], s['exit'], s['campaign'], s['platform']]
                            for s in data['sessions']]))
            sheets.append(('رویدادها', ['زمان', 'نوع', 'نام', 'مسیر', 'مبلغ'],
                           [[e['when'], e['type'], e['name'], e['path'], e['value']] for e in data['events']]))
        return exports.download(exports.xlsx(sheets), 'customer-%d.xlsx' % row.pk, exports.XLSX_TYPE)
    pdf = exports.pdf_from_template('field_marketing/pdf_customer.html', {'m': m, 'c': row, 'info': info, 'rep': rep, 'a': data})
    if pdf is None:
        messages.error(request, 'ساختِ PDF ممکن نشد؛ خروجیِ اکسل را بگیرید.')
        return redirect('field_marketing:customer', pk=row.pk)
    return exports.download(pdf, 'customer-%d.pdf' % row.pk, 'application/pdf')


@auth.marketer_required
def customer_edit(request, pk):
    """ویرایشِ پرونده فقط با فیلدهای مجاز؛ هر تغییر با مقدارِ قبلی/تازه ثبت می‌شود و فیلدِ قفلِ فرستاده‌شده «ردشده» ثبت می‌شود."""
    m = request.fm_marketer
    row = _customer(request, pk)
    allowed = editable_for(m)
    if row.claim_state == FieldCustomer.CLAIM_REJECTED or not allowed:
        messages.error(request, 'اجازهٔ ویرایشِ این پرونده را ندارید.')
        return redirect('field_marketing:customer', pk=row.pk)
    form = CustomerEditForm(allowed, row, request.POST or None)
    if request.method == 'POST' and form.is_valid():
        changed = services.apply_edit(m, row, form.cleaned_data, posted_keys=list(request.POST.keys()), request=request)
        messages.success(request, ('%s مورد عوض شد.' % fmt.fa(len(changed))) if changed else 'چیزی عوض نشد.')
        return redirect('field_marketing:customer', pk=row.pk)
    locked = [FIELD_LABELS[k] for k, _l, _i in CUSTOMER_FIELDS if k not in allowed]
    return render(request, 'field_marketing/customer_form.html', _ctx(request, 'customers', form=form, new=False, c=row, locked=locked))


@auth.marketer_required
def customer_heatmap(request, pk):
    """نقشهٔ حرارتیِ کلیک و عمقِ اسکرولِ همین مشتری روی یک صفحه (اگر مالک اجازه داده)؛ فقط صفحه‌هایی که خودِ او دیده."""
    m = request.fm_marketer
    row = _customer(request, pk)
    if not (m.see_analytics and m.see_heatmap and row.is_accepted and row.user_id and analytics.available()):
        raise Http404
    f = analytics.parse_filters(request.GET)
    paths = analytics.heatmap_paths(row.user_id, f)
    allowed = {p['path'] for p in paths}
    path = request.GET.get('page') or (paths[0]['path'] if paths else '')
    if path and path not in allowed:
        raise Http404
    unified = analytics.unified_available()
    layer = request.GET.get('layer') or 'click'
    if unified and path:
        # nm_insight ≥ ۱٫۲: لایه‌ها، بخش‌های صفحه و عرضِ دستگاه با همان فیلترهای نوار (f_dev، f_wb، f_sec، …)؛ دیوار = همین مشتری
        hm = analytics.unified_heatmap(row.user_id, path, request.GET, layer)
        data = hm
        uni = _unified_block(m, [row.user_id], request.GET, ('options',))
    else:
        hm, data = analytics.heatmap(row.user_id, path, f) if path else (None, None)
        uni = None
    return render(request, 'field_marketing/heatmap.html', _ctx(request, 'customers', c=row, paths=paths, path=path, hm=hm, data=data, f=f,
                                                                days=analytics.DAYS, devices=analytics.DEVICES, unified=unified, uni=uni,
                                                                layer=layer, layers=analytics.HM_LAYERS))


@auth.marketer_required
def customer_replay(request, pk):
    """پخشِ ضبطِ نشست‌های همین مشتری (فقط اگر مالک «دیدنِ ضبط» را داده)؛ ?json=1&session= رویدادهای یک نشستِ خودِ او."""
    m = request.fm_marketer
    row = _customer(request, pk)
    if not (m.see_analytics and m.see_replay and row.is_accepted and row.user_id and analytics.available()):
        raise Http404
    if request.GET.get('json'):
        try:
            sid = int(request.GET.get('session') or 0)
        except ValueError:
            raise Http404
        events = analytics.replay_events(row.user_id, sid)
        if events is None:
            raise Http404
        return JsonResponse({'events': events})
    return render(request, 'field_marketing/replay.html', _ctx(request, 'customers', c=row, sessions=analytics.replay_sessions(row.user_id)))


#: فایل‌های ایستای بستهٔ nm_insight که پنل لازم دارد (نامِ درخواستی ⇒ مسیر داخلِ static/nm_insight و نوع)
_ASSETS = {'heatmap.js': ('heatmap.js', 'application/javascript'),
           'rrweb-player.min.js': ('vendor/rrweb-player.min.js', 'application/javascript'),
           'rrweb-player.css': ('vendor/rrweb-player.css', 'text/css')}


@auth.marketer_required
def asset(request, name):
    """اسکریپت/استایلِ نقشهٔ حرارتی و پخش‌کنندهٔ ضبط را مستقیم از بستهٔ نصب‌شدهٔ nm_insight می‌دهد (بی‌وابستگی به collectstatic)."""
    if name not in _ASSETS or not analytics.available():
        raise Http404
    import os
    import nm_insight
    rel, ctype = _ASSETS[name]
    path = os.path.join(os.path.dirname(nm_insight.__file__), 'static', 'nm_insight', rel)
    try:
        with open(path, 'rb') as fh:
            raw = fh.read()
    except OSError:
        raise Http404
    resp = HttpResponse(raw, content_type=ctype + '; charset=utf-8')
    resp['Cache-Control'] = 'private, max-age=86400'
    return resp


# ---------------------------------------------------------------- برنامه‌ها
def _plan(request, pk):
    """برنامهٔ pk فقط اگر مالِ همین بازاریاب و برای او قابلِ دیدن است (پیش‌نویسِ مالک نه)؛ وگرنه ۴۰۴."""
    try:
        pk = int(pk)
    except (TypeError, ValueError):
        raise Http404
    p = get_object_or_404(MarketingPlan, pk=pk, marketer=request.fm_marketer)
    if not p.visible_to_marketer:
        raise Http404
    return p


@auth.marketer_required
def plans(request):
    """برنامه‌های مارکتینگِ بازاریاب (داده‌شدهٔ مالک و پیشنهادهای خودش) با پیشرفتِ برنامه‌های فعال."""
    m = request.fm_marketer
    items = [{'plan': p, 'progress': reports.plan_progress(p) if p.status == 'active' else None}
             for p in MarketingPlan.objects.filter(marketer=m).exclude(status='draft')]
    return render(request, 'field_marketing/plans.html', _ctx(request, 'plans', items=items))


@auth.marketer_required
def plan_new(request):
    """پیشنهادِ برنامهٔ تازه یا (با ?based_on=) پیشنهادِ تغییرِ برنامهٔ فعال؛ تا تأییدِ مالک «پیشنهاد» می‌ماند."""
    m = request.fm_marketer
    base = None
    if request.GET.get('based_on') or request.POST.get('based_on'):
        base = _plan(request, request.GET.get('based_on') or request.POST.get('based_on'))
    initial = {k: getattr(base, k) for k in services.PLAN_FIELDS if k != 'marketer_note'} if base else None
    form = PlanForm(request.POST or None, initial=initial)
    if request.method == 'POST' and form.is_valid():
        plan = services.propose_plan(m, form.cleaned_data, based_on=base, request=request)
        messages.success(request, 'پیشنهاد برای مالک فرستاده شد (پیامکی فرستاده نمی‌شود؛ مالک در پنل می‌بیند).')
        return redirect('field_marketing:plan', pk=plan.pk)
    return render(request, 'field_marketing/plan_form.html', _ctx(request, 'plans', form=form, base=base))


@auth.marketer_required
def plan_detail(request, pk):
    """جزئیاتِ یک برنامه با پیشرفت (اگر فعال است)، نظرِ مالک و تاریخچهٔ تغییراتش."""
    m = request.fm_marketer
    p = _plan(request, pk)
    from .models import FieldChangeLog
    logs = FieldChangeLog.objects.filter(marketer=m, object_type='plan', object_id=p.pk)[:50]
    return render(request, 'field_marketing/plan_detail.html', _ctx(
        request, 'plans', p=p, progress=reports.plan_progress(p) if p.status in ('active', 'done', 'replaced') else None, logs=logs,
        jd=fmt.jdate))


@auth.marketer_required
def plan_edit(request, pk):
    """ویرایشِ پیشنهادِ خود (فقط در «پیشنهاد» یا «اصلاح خواسته»)."""
    m = request.fm_marketer
    p = _plan(request, pk)
    if p.origin != 'marketer' or p.status not in ('proposed', 'changes'):
        messages.error(request, 'این برنامه دیگر قابلِ ویرایش نیست.')
        return redirect('field_marketing:plan', pk=p.pk)
    form = PlanForm(request.POST or None, instance=p)
    if request.method == 'POST' and form.is_valid():
        services.update_proposal(m, MarketingPlan.objects.get(pk=p.pk), form.cleaned_data, request=request)
        messages.success(request, 'پیشنهاد به‌روز شد و دوباره منتظرِ تأییدِ مالک است.')
        return redirect('field_marketing:plan', pk=p.pk)
    return render(request, 'field_marketing/plan_form.html', _ctx(request, 'plans', form=form, base=p.based_on, editing=p))


# ---------------------------------------------------------------- درآمد و گزارش
@auth.marketer_required
def earnings_view(request):
    """درآمد: جمعِ کل به تفکیکِ وضعیت، ریزِ ردیف‌ها (هر مشتری)، صورت‌حسابِ هفتگی/ماهانه، پرداخت‌های مالک و (chgfield3) شارژهای حساب و استفاده از کدهای تخفیفِ من."""
    m = request.fm_marketer
    kind = 'month' if request.GET.get('by') == 'month' else 'week'
    ser = reports.series([m], kind, 12 if kind == 'week' else 6)
    entries = EarningEntry.objects.filter(marketer=m).select_related('customer').order_by('-earned_at')[:300]
    per_customer = {}
    for e in EarningEntry.objects.filter(marketer=m).exclude(status='void').select_related('customer'):
        key = e.customer_id or 0
        d = per_customer.setdefault(key, {'name': (e.customer.full_name if e.customer_id else 'اصلاحِ مالک') or 'بی‌نام', 'id': e.customer_id,
                                          'fee': 0, 'commission': 0, 'total': 0})
        d['fee' if e.kind == 'fee' else ('commission' if e.kind == 'commission' else 'total')] += int(e.amount)
    for d in per_customer.values():
        d['total'] += d['fee'] + d['commission']
    return render(request, 'field_marketing/earnings.html', _ctx(
        request, 'earnings', t=earnings.totals(EarningEntry.objects.filter(marketer=m)), entries=entries, series=ser, by=kind,
        per_customer=sorted(per_customer.values(), key=lambda d: -d['total']), payouts=m.payouts.all()[:50],
        topups=wallet.summary(m), cs=codes.summary(m),                       # chgfield3: شارژها و استفاده از کدهای من
        chart=charts.bar_chart(ser, 'earned', 'درآمد به تفکیکِ %s (تومان)' % ('ماه' if kind == 'month' else 'هفته'), money=True)))


@auth.marketer_required
def reports_view(request):
    """گزارش‌ها: کلی، هفتگی، ماهانه و جدولِ مشتری‌ها با نمودار؛ خروجیِ اکسل و PDF فقط از دادهٔ خودِ بازاریاب (chgfield3: + شارژها و کدهای تخفیف)."""
    m = request.fm_marketer
    total = reports.summary(m, marketer_view=True)
    weekly = reports.series([m], 'week', 12)
    monthly = reports.series([m], 'month', 6)
    rows = reports.customer_rows(m, see_phone=m.see_phone, see_payments=m.see_payments, marketer_view=True)
    # «📈 کنترل بازدید» برای همهٔ مشتری‌های پذیرفتهٔ خودم (فیلترِ یکپارچه اگر nm_insight ≥ ۱٫۲؛ وگرنه جدولِ سادهٔ بازدیدِ هر مشتری)
    my_users = list(FieldCustomer.objects.filter(marketer=m, claim_state=FieldCustomer.CLAIM_ACCEPTED, user__isnull=False)
                    .values_list('user_id', flat=True))
    uni = _unified_block(m, my_users, request.GET, ('summary', 'customers', 'weekly', 'options'))
    basic = analytics.basic_activity(m, my_users) if (m.see_analytics and uni is None and analytics.available()) else None
    topups, cs = wallet.summary(m), codes.summary(m)              # chgfield3
    export = request.GET.get('export')
    if export == 'xlsx':
        return exports.download(exports.xlsx(_report_sheets(total, weekly, monthly, rows, m.see_payments) + _wallet_sheets(topups, cs, m.see_payments)),
                                'marketer-report-%s.xlsx' % m.code, exports.XLSX_TYPE)
    if export == 'pdf':
        pdf = exports.pdf_from_template('field_marketing/pdf_report.html', {
            'title': 'گزارشِ بازاریاب: %s' % m.full_name, 'total': total, 'weekly': weekly, 'monthly': monthly, 'rows': rows,
            'see_payments': m.see_payments, 'chart_w': charts.bar_chart(weekly, 'new', 'مشتریِ تازه در هر هفته'),
            'chart_e': charts.bar_chart(weekly, 'earned', 'درآمد در هر هفته (تومان)', money=True), 'logo': exports.logo_data_uri()})
        if pdf is None:
            messages.error(request, 'ساختِ PDF ممکن نشد؛ خروجیِ اکسل را بگیرید.')
            return redirect('field_marketing:reports')
        return exports.download(pdf, 'marketer-report-%s.pdf' % m.code, 'application/pdf')
    return render(request, 'field_marketing/reports.html', _ctx(
        request, 'reports', total=total, weekly=weekly, monthly=monthly, rows=rows, uni=uni, basic=basic, topups=topups, cs=cs,
        chart_w=charts.bar_chart(weekly, 'new', 'مشتریِ تازه در هر هفته'),
        chart_s=charts.bar_chart(weekly, 'signups', 'ثبت‌نام در چغر در هر هفته'),
        chart_r=charts.bar_chart(weekly, 'revenue', 'فروش از مشتری‌ها در هر هفته (تومان)', money=True) if m.see_payments else None,
        chart_m=charts.bar_chart(monthly, 'earned', 'درآمد در هر ماه (تومان)', money=True)))


def _wallet_sheets(topups, cs, see_payments):
    """chgfield3 — برگه‌های اکسلِ «شارژهای حساب» و «کدهای تخفیفِ من» برای خروجیِ گزارشِ بازاریاب."""
    t_rows = [[fmt.jdate(t.created_at, True), t.token_amount, t.amount, t.get_status_display(), t.approved_tokens or '',
               t.received_amount if t.received_amount is not None else '', t.paid_reference, t.owner_note] for t in topups['rows']]
    c_head = ['کد', 'درصد', 'استفاده', 'سقف', 'وضعیت'] + (['خرید (تومان)'] if see_payments else []) + ['تخفیف (تومان)']
    c_rows = [[r['code'], r['percent'], r['used'], r['max_uses'] if r['max_uses'] is not None else 'بی‌سقف', 'فعال' if r['active'] else 'غیرفعال']
              + ([r['sales']] if see_payments else []) + [r['discounts']] for r in cs['rows']]
    return [('شارژهای حساب', ['زمان', 'توکن', 'مبلغ', 'وضعیت', 'توکنِ شارژشده', 'دریافتی', 'پیگیری', 'یادداشتِ مالک'], t_rows),
            ('کدهای تخفیف', c_head, c_rows)]


def _report_sheets(total, weekly, monthly, rows, see_payments):
    """برگه‌های اکسلِ گزارش: خلاصه، هفتگی، ماهانه، مشتری‌ها (مشترک بینِ پنلِ بازاریاب و ادمینِ مالک)."""
    labels = [('customers', 'همهٔ پرونده‌ها'), ('accepted', 'پذیرفته'), ('pending', 'در انتظارِ مالک'), ('leads', 'سرنخِ بی‌حساب'),
              ('signups', 'ثبت‌نام در چغر'), ('paying', 'خریدار'), ('revenue', 'فروش (تومان)'), ('conversion', 'درصدِ ثبت‌نام'),
              ('pay_conversion', 'درصدِ خرید'), ('fees', 'دستمزدِ جذب'), ('commission', 'کمیسیون'), ('earned', 'کلِ درآمد'),
              ('pending_amount', 'در انتظارِ تأیید'), ('approved_amount', 'تأییدشده'), ('paid_amount', 'پرداخت‌شده')]
    summary_rows = [[lbl, total.get(k, 0)] for k, lbl in labels if see_payments or k != 'revenue']
    head = ['بازه', 'مشتریِ تازه', 'ثبت‌نام', 'خریدارِ تازه'] + (['فروش (تومان)'] if see_payments else []) + ['درآمد (تومان)']

    def line(b):
        """یک سطرِ سری."""
        return [b['label'], b['new'], b['signups'], b['paying']] + ([b['revenue']] if see_payments else []) + [b['earned']]
    cust = [[r['name'], r['phone'], r['role'], r['city'], r['gym'], r['status'], r['claim'], r['source'], r['created'], r['signed'],
             r['purchases']] + ([r['revenue']] if see_payments else []) + [r['earned']] for r in rows]
    cust_head = ['نام', 'شماره', 'نقش', 'شهر', 'باشگاه', 'وضعیت', 'انتساب', 'راهِ جذب', 'ثبت', 'ثبت‌نام', 'خریدها'] + \
                (['فروش'] if see_payments else []) + ['درآمدِ من']
    return [('خلاصه', ['شاخص', 'مقدار'], summary_rows), ('هفتگی', head, [line(b) for b in weekly]),
            ('ماهانه', head, [line(b) for b in monthly]), ('مشتری‌ها', cust_head, cust)]


# ---------------------------------------------------------------- chgfield3: توکن و شارژِ حساب
def _topup(request, pk):
    """درخواستِ شارژِ pk فقط اگر مالِ همین بازاریاب است؛ وگرنه ۴۰۴."""
    return get_object_or_404(MarketerTopUp, pk=pk, marketer=request.fm_marketer)


@never_cache
@auth.marketer_required
def wallet_view(request):
    """«توکن و شارژ»: قیمتِ زندهٔ توکن (تعرفه‌ها و هزینهٔ هر کار از تنظیماتِ مالک)، موجودیِ حسابِ چغرِ خودِ بازاریاب، کارتِ واریز،
    فرمِ درخواستِ شارژ (اگر اجازه دارد) و فهرستِ درخواست‌های خودش. هیچ شارژی بی‌تأییدِ مالک انجام نمی‌شود و پیامکی فرستاده نمی‌شود."""
    m = request.fm_marketer
    why = wallet.blocker(m)
    form = TopUpForm(request.POST or None)
    if request.method == 'POST':
        if why:
            messages.error(request, why)
            return redirect('field_marketing:wallet')
        if form.is_valid():
            try:
                t = wallet.request_topup(m, form.cleaned_data['token_amount'], form.cleaned_data['paid_reference'],
                                         form.cleaned_data['note'], request=request)
            except PermissionDenied as e:
                messages.error(request, str(e) or 'اجازهٔ این کار را ندارید.')
            except ValidationError as e:
                form.add_error('token_amount', e)
            else:
                messages.success(request, 'درخواستِ شارژِ %s توکن ثبت شد و منتظرِ تأییدِ مالک است. پس از تأیید، توکن به حسابِ چغرِ شما می‌رود.'
                                 % fmt.fa(t.token_amount))
                return redirect('field_marketing:wallet')
    preview = None
    tokens = request.GET.get('tokens')
    if tokens:
        try:
            amount, _pkg = wallet.price_for(wallet.validate_tokens(tokens))
            preview = {'tokens': int(tokens), 'amount': amount}
        except (ValidationError, ValueError):
            preview = None
    return render(request, 'field_marketing/wallet.html', _ctx(
        request, 'wallet', sheet=wallet.price_sheet(), balance=wallet.balance(m), card=wallet.card_account(), why=why, form=form,
        topups=MarketerTopUp.objects.filter(marketer=m)[:100], preview=preview, max_open=wallet.MAX_OPEN_REQUESTS))


@require_POST
@auth.marketer_required
def topup_cancel(request, pk):
    """لغوِ درخواستِ شارژِ منتظرِ خودِ بازاریاب (فقط POST)؛ درخواستِ دیگران ⇒ ۴۰۴."""
    t = _topup(request, pk)
    try:
        wallet.cancel(request.fm_marketer, t, request=request)
        messages.success(request, 'درخواست لغو شد.')
    except PermissionDenied as e:
        messages.error(request, str(e) or 'این درخواست دیگر لغوشدنی نیست.')
    return redirect('field_marketing:wallet')


# ---------------------------------------------------------------- chgfield3: کدهای تخفیفِ من
def _mcode(request, pk):
    """کدِ تخفیفِ pk فقط اگر مالِ همین بازاریاب است؛ وگرنه ۴۰۴."""
    return get_object_or_404(MarketerDiscountCode.objects.select_related('discount'), pk=pk, marketer=request.fm_marketer)


def _form_errors(form, err):
    """ValidationError ِ سرویس (dict یا متن) را روی فیلدهای فرم می‌نشاند."""
    if hasattr(err, 'error_dict'):
        for field, msgs in err.message_dict.items():
            form.add_error(field if field in form.fields else None, msgs)
    else:
        form.add_error(None, err)


@never_cache
@auth.marketer_required
def codes_view(request):
    """«کدهای تخفیفِ من»: فقط کدهایی که خودِ بازاریاب ساخته با استفاده، باقی‌مانده و جمعِ خرید/تخفیف، ریزِ استفاده‌ها و سقف‌های مالک."""
    m = request.fm_marketer
    summary = codes.summary(m)
    return render(request, 'field_marketing/codes.html', _ctx(
        request, 'codes', s=summary, usages=codes.usage_rows(m, see_phone=m.see_phone), why=codes.blocker(m),
        active_now=summary['active']))


@auth.marketer_required
def code_new(request):
    """ساختِ کدِ تخفیفِ تازه (اگر مالک اجازه داده و حسابِ چغر وصل است) در حدِ سقف‌های ماتریسِ دسترسی."""
    m = request.fm_marketer
    why = codes.blocker(m)
    if why:
        messages.error(request, why)
        return redirect('field_marketing:codes')
    form = DiscountCodeForm(m, request.POST or None, initial={'is_active': True, 'max_uses': m.max_code_uses,
                                                             'discount_percent': m.max_discount_percent})
    if request.method == 'POST' and form.is_valid():
        d = form.cleaned_data
        try:
            mc = codes.create(m, d['code'], d['discount_percent'], d.get('max_uses'), d.get('note'), request=request)
        except PermissionDenied as e:
            messages.error(request, str(e) or 'اجازهٔ این کار را ندارید.')
            return redirect('field_marketing:codes')
        except ValidationError as e:
            _form_errors(form, e)
        else:
            if not d.get('is_active', True):
                codes.update(m, mc, {'is_active': False}, request=request)
            messages.success(request, 'کدِ %s ساخته شد.' % mc.discount.code)
            return redirect('field_marketing:codes')
    return render(request, 'field_marketing/code_form.html', _ctx(request, 'codes', form=form, new=True))


@auth.marketer_required
def code_edit(request, pk):
    """ویرایشِ کدِ خودِ بازاریاب (درصد، سقف، فعال‌بودن؛ متنِ کد فقط اگر استفاده نشده). کدِ دیگران ⇒ ۴۰۴."""
    m = request.fm_marketer
    mc = _mcode(request, pk)
    d = mc.discount
    used = codes.is_used(d)
    if not (m.is_active and m.can_create_discount_codes):
        messages.error(request, 'مالک اجازهٔ ویرایشِ کدِ تخفیف را برای شما باز نکرده است.')
        return redirect('field_marketing:codes')
    form = DiscountCodeForm(m, request.POST or None, used=used, initial={
        'code': d.code, 'discount_percent': d.discount_percent, 'max_uses': d.max_uses, 'is_active': d.is_active, 'note': mc.note})
    if request.method == 'POST' and form.is_valid():
        data = dict(form.cleaned_data)
        if used:
            data.pop('code', None)
        try:
            changed = codes.update(m, mc, data, request=request)
        except PermissionDenied as e:
            messages.error(request, str(e) or 'اجازهٔ این کار را ندارید.')
            return redirect('field_marketing:codes')
        except ValidationError as e:
            _form_errors(form, e)
        else:
            note = (data.get('note') or '').strip()[:200]
            if note != mc.note:
                from . import changelog
                changelog.record(actor_kind='marketer', actor_label=m.full_name, marketer=m, object_type='discount', object_id=mc.pk,
                                 action='update', field='note', field_label='یادداشتِ کد', old=mc.note, new=note, request=request)
                mc.note = note
                mc.save(update_fields=['note'])
                changed.append('یادداشت')
            messages.success(request, ('%s مورد عوض شد.' % fmt.fa(len(changed))) if changed else 'چیزی عوض نشد.')
            return redirect('field_marketing:codes')
    return render(request, 'field_marketing/code_form.html', _ctx(request, 'codes', form=form, new=False, mc=mc, used=used))


@require_POST
@auth.marketer_required
def code_delete(request, pk):
    """حذفِ کدِ خودِ بازاریاب (فقط POST): استفاده‌نشده ⇒ پاک؛ استفاده‌شده ⇒ غیرفعال با توضیحِ فارسی. کدِ دیگران ⇒ ۴۰۴."""
    mc = _mcode(request, pk)
    try:
        result = codes.delete(request.fm_marketer, mc, request=request)
    except PermissionDenied as e:
        messages.error(request, str(e) or 'اجازهٔ این کار را ندارید.')
    else:
        (messages.success if result == 'deleted' else messages.warning)(request, codes.DELETE_MESSAGES[result])
    return redirect('field_marketing:codes')
