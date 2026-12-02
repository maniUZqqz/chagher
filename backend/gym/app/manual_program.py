# -*- coding: utf-8 -*-
"""برنامهٔ دستیِ مربی — بدونِ هوش مصنوعی.

مربی خودش جلسه‌ها و حرکت‌ها را می‌چیند. این ماژول سه کار می‌کند:

۱) ساختارِ چیده‌شده را وارسی و تمیز می‌کند (`clean_plan`). ساختارِ تمیزشده در
   `ClientProgram.manual_plan` می‌ماند و PDFِ برنامهٔ دستی **مستقیم از همین
   ساختار** کشیده می‌شود (نه از متن)، تا سوپرست، لینکِ آموزشِ هر حرکت (با شناسهٔ
   کتابخانه) و جدولِ روزانهٔ تغذیه بی‌خطا چاپ شوند.
۲) همان ساختار را به **متنِ** خوانا تبدیل می‌کند (`render_workout_text` و
   `render_meal_text`) — برای نمایش در اپ، تاریخچه و ویرایشِ بعدی.
۳) حسابِ «چند برنامهٔ رایگان مانده» را نگه می‌دارد؛ سهمِ رایگان، هزینهٔ توکن و
   این‌که سهم «برای هر مربی» شمرده شود یا «برای هر ورزشکار»، همه از تنظیماتِ
   جنگو ادمین خوانده می‌شوند، نه از کد.

عددها عمداً انگلیسی نوشته می‌شوند؛ خودِ سازندهٔ PDF آن‌ها را فارسی می‌کند و
«4×10» را در جاسازیِ چپ‌به‌راست می‌پیچد تا وارونه چاپ نشود.

نسخهٔ ۲ (۱۴۰۵/۰۸/۱۰):
  · سوپرست: هر حرکت می‌تواند `superset` (شمارهٔ گروه) و `superset_rounds`
    (تعداد دور = ستِ هر دو حرکت) داشته باشد. اپ‌های قدیمی که سوپرست را فقط در
    یادداشت («سوپرست 1، 3 دور») می‌فرستادند هم فهمیده می‌شوند.
  · تغذیهٔ روزانه: `meal_days` = [{day, meals: [{title, content}], calculate_nutrition}]
  · دارو: `medications` کنارِ `supplements`، هر کدام کادرِ خودش را در PDF دارد.
"""
import re

# نویسه‌های عربیِ پرتکرار که باید فارسی شوند تا شمارشِ «همین ورزشکار» درست باشد
_ARABIC_FIX = {'ي': 'ی', 'ك': 'ک', 'ۀ': 'ه', 'إ': 'ا', 'أ': 'ا', 'ء': ''}
MAX_DAYS = 7
MAX_EXERCISES_PER_DAY = 30
MAX_MEAL_DAYS = 7
MAX_MEALS_PER_DAY = 15
MAX_VALIDITY_DAYS = 3650

# «سوپرست 2» یا «سوپرست 2، 3 دور» — قالبی که اپ پیش از نسخهٔ ۲ در یادداشت می‌فرستاد
_LEGACY_SUPERSET_RE = re.compile(
    r'سوپر\s*ست\s*([0-9۰-۹]+)\s*(?:[،,]\s*([0-9۰-۹]+)\s*دور)?')
_FA_TO_EN = str.maketrans('۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩', '01234567890123456789')


def norm_name(name):
    """نامِ ورزشکار را یکدست می‌کند تا «رضا  احمدي» و «رضا احمدی» یکی شمرده شوند."""
    s = (name or '').strip() if isinstance(name, str) else str(name or '').strip()
    for a, b in _ARABIC_FIX.items():
        s = s.replace(a, b)
    return re.sub(r'\s+', ' ', s).strip()


def _num(v):
    """عددِ ورودی را به رشتهٔ تمیز تبدیل می‌کند (ورودیِ کاربر ممکن است هر چیزی باشد)."""
    if v is None:
        return ''
    s = str(v).strip().translate(_FA_TO_EN)
    s = re.sub(r'[^0-9\-–]', '', s)
    return s.strip('-–')


def _int_or_none(v):
    """مقدار را به int می‌رساند (ارقامِ فارسی هم)؛ ناممکن ⇒ None."""
    try:
        s = str(v).strip().translate(_FA_TO_EN)
        return int(float(s)) if s else None
    except (TypeError, ValueError):
        return None


def exercise_line(ex):
    """یک حرکت → یک خطِ متنِ برنامه، بدونِ شمارهٔ ردیف."""
    name = norm_name(ex.get('name'))
    sets, reps = _num(ex.get('sets')), _num(ex.get('reps'))
    bits = []
    if sets and reps:
        bits.append('%s×%s' % (sets, reps))
    elif reps:
        bits.append('%s تکرار' % reps)
    elif sets:
        bits.append('%s ست' % sets)
    dur = norm_name(ex.get('duration'))
    if dur:
        bits.append(dur)
    rest = _num(ex.get('rest'))
    if rest:
        bits.append('استراحت %s ثانیه' % rest)
    line = name
    if bits:
        line += ' — ' + ' · '.join(bits)
    note = norm_name(ex.get('note'))
    if note:
        # داخلِ پرانتز می‌آید چون تطبیق‌دهندهٔ لینک، پرانتزها را نادیده می‌گیرد
        line += ' (%s)' % note
    return line


# ---------------------------------------------------------------------------
# سوپرست
# ---------------------------------------------------------------------------

def superset_detail(members, rounds=''):
    """«تعداد ست - تکرارِ حرکتِ اول تکرارِ حرکتِ دوم» — قالبی که مالک خواست.

    تعدادِ ست برای همهٔ حرکت‌های گروه یکی است: اگر مربی «تعداد دور» داده باشد
    همان، وگرنه ستِ اولین حرکت. تکرارِ هر حرکت جدا و به ترتیب می‌آید.
    """
    sets = _num(rounds) or next((_num(m.get('sets')) for m in members if _num(m.get('sets'))), '')
    reps = [_num(m.get('reps')) or '-' for m in members]
    if not any(r != '-' for r in reps):
        reps = []
    if sets and reps:
        return '%s - %s' % (sets, ' '.join(reps))
    if reps:
        return ' '.join(reps)
    return sets


def group_session_items(exercises):
    """حرکت‌های یک جلسه ⇒ ردیف‌های چاپی: هر حرکتِ تنها یک ردیف، هر سوپرست یک ردیف.

    خروجی: [{'kind': 'single', 'exercise': ex} | {'kind': 'superset',
             'members': [ex, ex, ...], 'rounds': '3'}]
    اعضای یک سوپرست حتی اگر بعداً جابه‌جا شده باشند، جای اولین عضو کنارِ هم
    می‌نشینند تا یک گروه دو تکه نشود.
    """
    items, by_group = [], {}
    for ex in exercises or []:
        group = ex.get('superset')
        if group in (None, '', 0):
            items.append({'kind': 'single', 'exercise': ex})
            continue
        key = str(group)
        if key in by_group:
            by_group[key]['members'].append(ex)
            if not by_group[key]['rounds'] and _num(ex.get('superset_rounds')):
                by_group[key]['rounds'] = _num(ex.get('superset_rounds'))
            continue
        item = {'kind': 'superset', 'members': [ex],
                'rounds': _num(ex.get('superset_rounds'))}
        by_group[key] = item
        items.append(item)
    # گروهِ یک‌عضوی سوپرست نیست
    out = []
    for item in items:
        if item['kind'] == 'superset' and len(item['members']) < 2:
            out.append({'kind': 'single', 'exercise': item['members'][0]})
        else:
            out.append(item)
    return out


def _superset_line(item):
    """متنِ یک سوپرست «حرکتِ ۱ × حرکتِ ۲ — ۳ دور، استراحت …»."""
    names = ' × '.join(norm_name(m.get('name')) for m in item['members'])
    detail = superset_detail(item['members'], item.get('rounds'))
    rest = next((_num(m.get('rest')) for m in reversed(item['members']) if _num(m.get('rest'))), '')
    line = names
    if detail:
        line += ' — ' + detail
    if rest:
        line += ' · استراحت %s ثانیه' % rest
    return line


def render_workout_text(plan):
    """ساختار → متنِ برنامهٔ ورزشی.

    plan = {'days': [{'title': str, 'exercises': [{...}]}], 'notes': str}
    """
    out = []
    days = plan.get('days') or []
    for i, day in enumerate(days, 1):
        out.append('## جلسه %d' % i)
        title = norm_name(day.get('title'))
        if title:
            out.append(title)
        for j, item in enumerate(group_session_items(day.get('exercises')), 1):
            if item['kind'] == 'superset':
                out.append('%d. %s' % (j, _superset_line(item)))
            else:
                out.append('%d. %s' % (j, exercise_line(item['exercise'])))
        note = norm_name(day.get('note'))
        if note:
            out.append(note)
        if i == len(days):
            # نکتهٔ کلیِ مربی هم داخلِ آخرین جلسه می‌آید؛ سرتیترِ تازه ساخته
            # نمی‌شود چون سازندهٔ PDF فقط سرتیترِ «جلسه» و «روز» را می‌شناسد.
            notes = norm_name(plan.get('notes'))
            if notes:
                out.append(notes)
        out.append('')
    return '\n'.join(out).strip() + '\n'


# ---------------------------------------------------------------------------
# تغذیه، مکمل و دارو
# ---------------------------------------------------------------------------

TOTAL_KEYS = (
    ('calories', 'کالری', ''),
    ('protein', 'پروتئین', ' گرم'),
    ('carbs', 'کربوهیدرات', ' گرم'),
    ('fat', 'چربی', ' گرم'),
    ('fiber', 'فیبر', ' گرم'),
)


def totals_text(totals):
    """«کالری 2200 | پروتئین 140 گرم | …» — همان شکلِ جمعِ روزِ برنامهٔ هوش مصنوعی."""
    if not totals:
        return ''
    parts = []
    for key, label, unit in TOTAL_KEYS:
        value = totals.get(key)
        if value in (None, ''):
            continue
        parts.append('%s %s%s' % (label, value, unit))
    return ' | '.join(parts)


def _item_lines(items):
    """آیتم‌های «عنوان/توضیح» (مکمل، دارو…) را به متنِ چندخطی درمی‌آورد."""
    out = []
    for item in items or []:
        title = norm_name(item.get('title'))
        body = (item.get('content') or '').strip()
        if title and body:
            out.append('%s: %s' % (title, body))
        elif title or body:
            out.append(title or body)
    return out


def meal_days_with_content(plan):
    """روزهای غذایی‌ای که حداقل یک وعدهٔ دارای محتوا دارند."""
    return [d for d in plan.get('meal_days') or []
            if any((m.get('title') or m.get('content')) for m in d.get('meals') or [])]


def render_meal_text(plan):
    """متنِ برنامهٔ غذاییِ دستی.

    دو شکلِ ورودی پذیرفته می‌شود:
      · نسخهٔ ۲: `meal_days` (۷ روز، هر روز چند وعده) ⇒ همان قالبِ برنامهٔ هوش
        مصنوعی («### روز N»، «**صبحانه:**»، «جمع روز N: …»).
      · قدیمی: `meal_sections` (تیترِ آزاد) و `meal_text` — تا نسخه‌های قبلیِ
        اپ و پنلِ وب نشکنند.
    مکمل‌ها و داروها هر کدام تیترِ خودشان را دارند و در PDF کادرِ جدا می‌گیرند.
    """
    parts = []
    totals = plan.get('nutrition_totals') or {}
    for day in meal_days_with_content(plan):
        number = day.get('day')
        parts.append('### روز %s' % number)
        for meal in day.get('meals') or []:
            title = norm_name(meal.get('title')) or 'وعده'
            body = (meal.get('content') or '').strip()
            if not (meal.get('title') or body):
                continue
            parts.append('**%s:**' % title)
            if body:
                parts.extend(line.rstrip() for line in body.splitlines() if line.strip())
            parts.append('---------')
        line = totals_text(totals.get(str(number)))
        if line:
            parts.append('جمع روز %s: %s' % (number, line))
        parts.append('')

    for section in plan.get('meal_sections') or []:
        title = norm_name(section.get('title'))
        body = (section.get('content') or '').strip()
        if not title and not body:
            continue
        if title:
            parts.append('## %s' % title)
        if body:
            parts.extend(line.rstrip() for line in body.splitlines())
        parts.append('')

    supplements = plan.get('supplements') or []
    if isinstance(supplements, str):
        supplements = [{'title': '', 'content': supplements}]
    supp_lines = _item_lines(supplements)
    if supp_lines:
        # سرتیترِ «مکمل» را سازندهٔ PDF می‌شناسد و کادرِ جدا می‌کشد
        parts.append('## مکمل‌ها و ویتامین‌ها')
        parts.extend(supp_lines)
        parts.append('')

    med_lines = _item_lines(plan.get('medications') or [])
    if med_lines:
        parts.append('## داروها')
        parts.extend(med_lines)
        parts.append('')

    legacy = (plan.get('meal_text') or '').strip()
    if legacy:
        parts.append(legacy)

    text = '\n'.join(parts).strip()
    return text or None


def plan_has_meal(plan):
    """آیا برنامه بخشِ غذاییِ غیرخالی دارد؟"""
    return bool(render_meal_text(plan))


# ---------------------------------------------------------------------------
# سهمِ رایگان و هزینه
# ---------------------------------------------------------------------------

def settings_snapshot():
    """(سهمِ رایگان، هزینهٔ توکن) از تنظیماتِ ادمین."""
    from .models import PlatformSettings
    st = PlatformSettings.get_solo()
    return st.manual_program_free_quota, st.manual_program_token_cost


def free_scope():
    """دامنهٔ رایگانِ برنامه‌سازِ دستی را از تنظیماتِ پلتفرم می‌خواند (اولی رایگان…)."""
    from .models import PlatformSettings
    return PlatformSettings.get_solo().manual_free_scope


def count_manual(coach, gym_client=None, name=None, scope=None):
    """چند برنامهٔ دستی تا حالا شمرده می‌شود (پایهٔ سهمِ رایگان).

    scope = 'account' ⇒ همهٔ برنامه‌های دستیِ همین مربی (نسخهٔ ۲: «یک بار رایگان»).
    scope = 'athlete' ⇒ فقط برنامه‌های همین ورزشکار (رفتارِ قبلی).
    """
    from django.db.models import Q
    from .models import ClientProgram, PlatformSettings
    scope = scope or free_scope()
    qs = ClientProgram.objects.filter(source=ClientProgram.SOURCE_MANUAL)
    if scope == PlatformSettings.MANUAL_FREE_PER_ACCOUNT:
        return qs.filter(user=coach).count()
    if gym_client is not None:
        # ورزشکارِ ثبت‌شده: شمارش روی خودِ رکورد، حتی اگر نامش عوض شود؛
        # برنامه‌های قدیمیِ همان نام که هنوز به پروفایل وصل نیستند هم حساب‌اند.
        cond = Q(gym_client=gym_client)
        if gym_client.name:
            cond |= Q(user=coach, gym_client__isnull=True, name=norm_name(gym_client.name))
        return qs.filter(cond).count()
    return qs.filter(user=coach, gym_client__isnull=True, name=norm_name(name)).count()


def quota_state(coach, gym_client=None, name=None):
    """وضعیتِ سهمِ رایگانِ این ورزشکار (یا این مربی) و هزینهٔ برنامهٔ بعدی."""
    from .models import PlatformSettings
    st = PlatformSettings.get_solo()
    free_quota, cost = st.manual_program_free_quota, st.manual_program_token_cost
    scope = st.manual_free_scope
    used = count_manual(coach, gym_client, name, scope=scope)
    remaining = max(0, free_quota - used)
    next_cost = 0 if remaining > 0 else cost
    return {
        'athlete_name': norm_name(name) if name else (gym_client.name if gym_client else ''),
        'gym_client': gym_client.id if gym_client else None,
        'free_scope': scope,
        'free_quota': free_quota,
        'used': used,
        'free_remaining': remaining,
        'token_cost': cost,
        'next_is_free': next_cost == 0,
        'next_cost': next_cost,
        'ai_prompt_cost': st.manual_ai_prompt_token_cost,
        'smart_calc_cost': st.manual_smart_calc_token_cost,
        'balance': coach.get_effective_token_balance(),
    }


# ---------------------------------------------------------------------------
# وارسی و تمیزکاریِ ورودی
# ---------------------------------------------------------------------------

def _clean_exercise(ex, i, j, library_names, strict_library=True):
    """یک حرکتِ جلسه را اعتبارسنجی/تمیز می‌کند (شناسهٔ کتابخانه، ست/تکرار/استراحت)؛ نامعتبر ⇒ ValueError فارسی با شمارهٔ جلسه/حرکت."""
    if not isinstance(ex, dict):
        raise ValueError('حرکتِ %d از جلسهٔ %d درست نیست.' % (j, i))
    ext = (str(ex.get('exercise_id') or '')).strip() or None
    name = norm_name(ex.get('name'))
    if ext and library_names is not None:
        if ext in library_names:
            name = library_names[ext] or name
        elif strict_library:
            raise ValueError('حرکتِ «%s» در کتابخانه نیست.' % ext)
        else:
            ext = None
    note = norm_name(ex.get('note'))
    group = ex.get('superset')
    rounds = _num(ex.get('superset_rounds'))
    # اپِ پیش از نسخهٔ ۲ سوپرست را فقط در یادداشت می‌فرستاد
    legacy = _LEGACY_SUPERSET_RE.search(note or '')
    if legacy and group in (None, '', 0):
        group = legacy.group(1).translate(_FA_TO_EN)
        rounds = rounds or (legacy.group(2) or '').translate(_FA_TO_EN)
        note = norm_name(_LEGACY_SUPERSET_RE.sub('', note)).strip(' ،,') or ''
    group = _int_or_none(group) if group not in (None, '') else None
    return {
        'exercise_id': ext,
        'name': name,
        'sets': _num(ex.get('sets')),
        'reps': _num(ex.get('reps')),
        'rest': _num(ex.get('rest')),
        'duration': norm_name(ex.get('duration')),
        'note': note,
        'superset': group or None,
        'superset_rounds': rounds if group else '',
    }


def _renumber_supersets(exercises):
    """شمارهٔ گروه‌ها در هر جلسه از ۱، به ترتیبِ ظاهرشدن؛ گروهِ تک‌عضوی حذف."""
    counts = {}
    for ex in exercises:
        if ex.get('superset'):
            counts[ex['superset']] = counts.get(ex['superset'], 0) + 1
    mapping, nxt = {}, 1
    for ex in exercises:
        g = ex.get('superset')
        if not g:
            continue
        if counts.get(g, 0) < 2:
            ex['superset'], ex['superset_rounds'] = None, ''
            continue
        if g not in mapping:
            mapping[g] = nxt
            nxt += 1
        ex['superset'] = mapping[g]
    # تعدادِ دور برای همهٔ اعضای یک گروه یکی باشد
    rounds = {}
    for ex in exercises:
        if ex.get('superset') and ex.get('superset_rounds'):
            rounds.setdefault(ex['superset'], ex['superset_rounds'])
    for ex in exercises:
        if ex.get('superset'):
            ex['superset_rounds'] = rounds.get(ex['superset'], '')
    return exercises


def clean_sessions(days_in, library_names=None, strict=True):
    """جلسه‌ها را وارسی می‌کند. strict=False (برای تمپلیت) جلسه/حرکتِ خالی را رد نمی‌کند."""
    if not isinstance(days_in, list):
        raise ValueError('ساختارِ جلسه‌ها درست نیست.')
    if len(days_in) > MAX_DAYS:
        raise ValueError('بیشتر از %d جلسه نمی‌شود.' % MAX_DAYS)
    days = []
    for i, d in enumerate(days_in, 1):
        if not isinstance(d, dict):
            raise ValueError('جلسهٔ %d درست نیست.' % i)
        ex_in = d.get('exercises')
        if not isinstance(ex_in, list):
            ex_in = []
        if strict:
            ex_in_usable = ex_in
        else:
            ex_in_usable = [e for e in ex_in if isinstance(e, dict)
                            and (norm_name(e.get('name')) or e.get('exercise_id'))]
        if not ex_in_usable:
            if strict:
                raise ValueError('جلسهٔ %d هیچ حرکتی ندارد.' % i)
            continue
        if len(ex_in_usable) > MAX_EXERCISES_PER_DAY:
            raise ValueError('جلسهٔ %d بیشتر از %d حرکت دارد.' % (i, MAX_EXERCISES_PER_DAY))
        exercises = []
        for j, ex in enumerate(ex_in_usable, 1):
            cleaned = _clean_exercise(ex, i, j, library_names, strict_library=strict)
            if not cleaned['name']:
                raise ValueError('نامِ حرکتِ %d از جلسهٔ %d خالی است.' % (j, i))
            exercises.append(cleaned)
        days.append({
            'title': norm_name(d.get('title')),
            'note': norm_name(d.get('note')),
            'exercises': _renumber_supersets(exercises),
        })
    return days


def clean_items(raw, limit=40):
    """فهرستِ آیتم‌های «عنوان/محتوا» را (رشته یا لیست، تا limit مورد) تمیز می‌کند."""
    out = []
    if isinstance(raw, str):
        raw = [{'title': '', 'content': raw}] if raw.strip() else []
    for item in (raw if isinstance(raw, list) else [])[:limit]:
        if not isinstance(item, dict):
            continue
        title = norm_name(item.get('title'))
        content = (item.get('content') or '').strip()
        if title or content:
            out.append({'title': title[:120], 'content': content[:2000]})
    return out


def clean_meal_days(raw):
    """روزهای تغذیه: [{day: 1..7, meals: [{title, content}], calculate_nutrition}]."""
    out = {}
    for d in (raw if isinstance(raw, list) else []):
        if not isinstance(d, dict):
            continue
        number = _int_or_none(d.get('day') if d.get('day') is not None else d.get('day_number'))
        if not number or number < 1 or number > MAX_MEAL_DAYS:
            continue
        meals = clean_items(d.get('meals'), limit=MAX_MEALS_PER_DAY)
        calc = bool(d.get('calculate_nutrition') or d.get('smart_calc'))
        if number in out:
            out[number]['meals'].extend(meals)
            out[number]['calculate_nutrition'] = out[number]['calculate_nutrition'] or calc
        else:
            out[number] = {'day': number, 'meals': meals, 'calculate_nutrition': calc}
    return [out[k] for k in sorted(out)]


def clean_validity(value):
    """مدتِ اعتبارِ برنامه (روز) را می‌خواند: خالی ⇒ None؛ خارج از ۱..MAX_VALIDITY_DAYS ⇒ ValueError."""
    if value in (None, ''):
        return None
    n = _int_or_none(value)
    if n is None or n < 1 or n > MAX_VALIDITY_DAYS:
        raise ValueError('اعتبارِ برنامه باید بینِ ۱ تا %d روز باشد.' % MAX_VALIDITY_DAYS)
    return n


def clean_plan(data, library_names=None):
    """ساختارِ ورودیِ کاربر را وارسی و تمیز می‌کند. خطا → ValueError با پیامِ فارسی.

    library_names: {external_id: name_fa} — اگر مربی حرکت را از کتابخانه انتخاب
    کرده باشد، نامِ رسمیِ کتابخانه جای نامِ تایپ‌شده می‌نشیند تا لینکِ PDF بخورد.
    """
    days_in = data.get('days') or []
    meal_sections_in = data.get('meal_sections') or []
    meal_days = clean_meal_days(data.get('meal_days'))
    supplements = clean_items(data.get('supplements'))
    medications = clean_items(data.get('medications'))
    has_prompt = bool((data.get('nutrition_prompt') or '').strip())
    has_meal = bool(meal_sections_in or supplements or medications or has_prompt
                    or meal_days_with_content({'meal_days': meal_days})
                    or (data.get('meal_text') or '').strip())
    # برنامه می‌تواند فقط ورزشی، فقط غذایی، یا هر دو باشد
    if not isinstance(days_in, list):
        raise ValueError('ساختارِ جلسه‌ها درست نیست.')
    if not days_in and not has_meal:
        raise ValueError('حداقل یک جلسهٔ تمرین یا یک بخشِ غذایی لازم است.')

    days = clean_sessions(days_in, library_names=library_names, strict=True)

    # بخش‌های غذاییِ قدیمی: تیتر آزاد، محتوای آزاد، بی‌محدودیتِ تعداد (سقفِ ۴۰
    # فقط برای جلوگیری از ورودیِ بی‌انتها)
    meal_sections = []
    for section in (meal_sections_in if isinstance(meal_sections_in, list) else [])[:40]:
        if not isinstance(section, dict):
            continue
        title = norm_name(section.get('title'))
        content = (section.get('content') or '').strip()
        if title or content:
            meal_sections.append({'title': title, 'content': content})

    plan = {
        'version': 2,
        'days': days,
        'notes': norm_name(data.get('notes')),
        'meal_sections': meal_sections,
        'meal_days': meal_days,
        'supplements': supplements,
        'medications': medications,
        'meal_text': (data.get('meal_text') or '').strip() or None,
    }
    totals = data.get('nutrition_totals')
    if isinstance(totals, dict) and totals:
        plan['nutrition_totals'] = totals
    return plan
