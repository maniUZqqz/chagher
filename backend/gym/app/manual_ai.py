# -*- coding: utf-8 -*-
"""کمکِ هوش مصنوعی داخلِ برنامهٔ **دستی** — فقط برای تغذیه (نسخهٔ ۲، ۱۴۰۵/۰۸/۱۰).

دو کار، هر دو از همان زنجیرهٔ ارائه‌دهنده‌هایی که برنامهٔ هوش مصنوعی می‌سازد
(`ai_engine.ai_generator.call_model`):

۱) «محاسبهٔ هوشمند» — کالری، پروتئین، کربوهیدرات، چربی و فیبرِ هر روزِ برنامهٔ
   غذاییِ مربی را حساب می‌کند تا آخرِ جدولِ همان روز بنشیند (مثلِ «جمع روز»ِ
   برنامهٔ هوش مصنوعی).
۲) «درخواستِ سریع» — برنامهٔ غذاییِ نوشته‌شدهٔ مربی + درخواستش ⇒ همان روزهایی که مربی
   نوشته، اصلاح‌شده با استانداردهای خودمان (۲ روز ⇒ ۲ روز؛ نسخهٔ ۲٫۱ به خواستهٔ مالک:
   «۷ روز فقط برای برنامهٔ کاملِ هوش مصنوعی است»). فقط اگر مربی هیچ روزی ننوشته باشد،
   تعدادِ روز را درخواستش تعیین می‌کند و اگر نگفته باشد ۷ روز.

سرعت (۲٫۱): زمانِ پاسخ تقریباً فقط تابعِ توکنِ خروجی است و بیشترِ آن «فکر کردنِ» مدل
بود (محاسبه: ۱۰۲۴ از ۱۰۹۷ توکن؛ درخواستِ سریع: ۳۵۸۰ از ۵۲۷۲). با `reasoning_effort=low`
عددهای کالری همان ماند (آزمودهٔ کنارِ هم) و زمان کم شد.

⚠ قفلِ «فقط تغذیه»: به مدل **هیچ‌چیز** جز برنامهٔ غذایی و مشخصاتِ لازمِ ورزشکار
   داده نمی‌شود (نه جلسه‌ها، نه مکمل، نه دارو) و از پاسخش **هیچ‌چیز** جز روزها و
   وعده‌های غذایی (و جمعِ روز) برداشته نمی‌شود. پس حتی اگر درخواستِ مربی بگوید
   «برنامهٔ تمرینی را هم عوض کن»، راهی برای عوض‌شدنِ بخشِ دیگر وجود ندارد.
⚠ در خروجی نباید معلوم باشد هوش مصنوعی دست داشته: هر جمله‌ای که از «هوش مصنوعی/
   مدل/AI» حرف بزند پاک می‌شود و PDF همان پاورقیِ برنامهٔ دستی را می‌گیرد.
"""
import json
import logging
import re

from . import manual_program as mp

logger = logging.getLogger(__name__)

DAYS = 7
MAX_MEAL_TEXT = 600
# مقدارِ «فکر کردنِ» مدل برای این دو کارِ کوچک (خالی = پیش‌فرضِ مدل)
CALC_REASONING_EFFORT = 'low'
REVISE_REASONING_EFFORT = 'low'

# جمله‌هایی که نشان می‌دهند متن را ماشین نوشته — هرگز نباید به PDF برسند
_AI_MARKERS = re.compile(
    r'(هوش\s*مصنوعی|\bAI\b|ChatGPT|GPT|مدل\s*زبانی|language\s*model|as\s+an\s+ai)',
    re.IGNORECASE)


class NutritionAIError(RuntimeError):
    """مدل پاسخ نداد یا پاسخش قابلِ استفاده نبود."""


# ---------------------------------------------------------------------------
# ابزار
# ---------------------------------------------------------------------------

def _clean_text(text, limit=MAX_MEAL_TEXT):
    """متنِ غذایی را تمیز می‌کند: حذفِ خط‌های خالی و نشانه‌های «ساختهٔ AI» و برشِ طولِ بیش از limit."""
    text = str(text or '').replace('\r', '').strip()
    lines = [ln.strip() for ln in text.split('\n') if ln.strip()]
    lines = [ln for ln in lines if not _AI_MARKERS.search(ln)]
    text = '\n'.join(lines)
    text = text.replace('**', '').replace('`', '')
    return text[:limit].strip()


def _extract_json(text):
    """اولین شیءِ JSON داخلِ پاسخ (مدل گاهی دورش ``` یا توضیح می‌گذارد)."""
    text = (text or '').strip()
    text = re.sub(r'^```(?:json)?\s*|\s*```$', '', text, flags=re.MULTILINE)
    start = text.find('{')
    end = text.rfind('}')
    if start < 0 or end <= start:
        raise NutritionAIError('پاسخ JSON نبود.')
    try:
        return json.loads(text[start:end + 1])
    except ValueError as exc:
        raise NutritionAIError('JSON خراب بود: %s' % exc) from exc


def _num(value, lo, hi):
    """عدد را (با ارقامِ فارسی/کاما) می‌خواند و در بازهٔ [lo, hi] نگه می‌دارد؛ ناخوانا ⇒ None."""
    try:
        n = float(str(value).replace(',', '').translate(
            str.maketrans('۰۱۲۳۴۵۶۷۸۹', '0123456789')))
    except (TypeError, ValueError):
        return None
    if n < lo or n > hi:
        return None
    return int(round(n))


def clean_totals(raw):
    """جمعِ یک روز ⇒ عددهای صحیح و معقول؛ هر عددِ نامعقول کنار گذاشته می‌شود."""
    if not isinstance(raw, dict):
        return None
    out = {
        'calories': _num(raw.get('calories') or raw.get('kcal'), 300, 9000),
        'protein': _num(raw.get('protein'), 0, 600),
        'carbs': _num(raw.get('carbs') or raw.get('carbohydrates'), 0, 1500),
        'fat': _num(raw.get('fat'), 0, 500),
        'fiber': _num(raw.get('fiber'), 0, 200),
    }
    if out['calories'] is None:
        return None
    return out


def athlete_context(info):
    """مشخصاتِ لازمِ ورزشکار برای تغذیه — فقط همین‌ها به مدل می‌رود."""
    rows = []
    labels = [('age', 'سن'), ('gender', 'جنسیت'), ('height', 'قد (سانتی‌متر)'),
              ('weight', 'وزن (کیلوگرم)'), ('goal', 'هدف'),
              ('food_allergies', 'حساسیت‌های غذایی'), ('chronic_diseases', 'بیماری‌ها')]
    for key, label in labels:
        value = (info or {}).get(key)
        if value in (None, ''):
            continue
        if key == 'gender':
            value = {'M': 'مرد', 'F': 'زن'}.get(value, value)
        rows.append('* %s: %s' % (label, value))
    return '\n'.join(rows) or '* مشخصاتی ثبت نشده است.'


def days_as_text(meal_days):
    """روزهای غذایی ساخت‌یافته را به متنِ ساده برای ویرایش/نمایش تبدیل می‌کند."""
    out = []
    for day in meal_days or []:
        meals = [m for m in day.get('meals') or [] if m.get('title') or m.get('content')]
        if not meals:
            continue
        out.append('روز %s:' % day.get('day'))
        for meal in meals:
            out.append('  - %s: %s' % (meal.get('title') or 'وعده',
                                       (meal.get('content') or '').replace('\n', '، ')))
    return '\n'.join(out)


def _call(messages, max_tokens, effort=None):
    """یک فراخوانی مدلِ AI برای ابزارهای برنامهٔ دستی (دمای پایین) و برگرداندنِ (متن، AIUsage)؛ شکست ⇒ ValueError فارسی."""
    from ai_engine.ai_generator import AIUsage, call_model
    extra = {'reasoning_effort': effort} if effort else {}
    try:
        response, config = call_model(messages, max_tokens=max_tokens, temperature=0.3, **extra)
    except Exception as exc:
        raise NutritionAIError(str(exc)) from exc
    usage = AIUsage.from_response(response, config.get('model_name'), config)
    text = (response.choices[0].message.content or '').strip()
    return text, usage


# ---------------------------------------------------------------------------
# ۱) محاسبهٔ هوشمند
# ---------------------------------------------------------------------------

_CALC_SYSTEM = (
    'تو یک متخصص تغذیهٔ ورزشی هستی که ارزش غذایی را با جدول‌های استاندارد ترکیبات '
    'غذایی (USDA و جدول ترکیبات مواد غذایی ایران) دقیق حساب می‌کنی. فقط JSON معتبر برگردان.'
)

_CALC_PROMPT = """برنامهٔ غذاییِ زیر را مربی نوشته است. برای **هر روز** جمعِ کالری، پروتئین، کربوهیدرات، چربی و فیبرِ همهٔ وعده‌های همان روز را به دقیق‌ترین شکلِ ممکن حساب کن.

روش: برای هر قلم غذا با مقداری که نوشته شده (اگر مقدار ننوشته، اندازهٔ معمولِ یک وعده در ایران را فرض کن) ارزش غذایی را از جدول‌های استاندارد بردار و جمع بزن. عددها را گرد کن.

مشخصاتِ ورزشکار (فقط برای فهمِ اندازهٔ معمولِ وعده):
{athlete}

برنامهٔ غذایی:
{days}

خروجی فقط و فقط این JSON باشد (کالری بر حسبِ کیلوکالری، بقیه بر حسبِ گرم، همه عددِ صحیح):
{{"days": [{{"day": 1, "calories": 0, "protein": 0, "carbs": 0, "fat": 0, "fiber": 0}}]}}
"""


def compute_day_totals(meal_days, athlete=None, only_days=None):
    """{'1': {calories, protein, carbs, fat, fiber}, ...} + usage.

    only_days: مجموعهٔ شمارهٔ روزهایی که محاسبه برایشان روشن است.
    """
    days = [d for d in mp.meal_days_with_content({'meal_days': meal_days})
            if only_days is None or d.get('day') in only_days]
    if not days:
        return {}, None
    prompt = _CALC_PROMPT.format(athlete=athlete_context(athlete), days=days_as_text(days))
    text, usage = _call([
        {'role': 'system', 'content': _CALC_SYSTEM},
        {'role': 'user', 'content': prompt},
    ], max_tokens=4000, effort=CALC_REASONING_EFFORT)
    data = _extract_json(text)
    wanted = {str(d.get('day')) for d in days}
    totals = {}
    for row in data.get('days') or []:
        if not isinstance(row, dict):
            continue
        key = str(_num(row.get('day'), 1, DAYS) or '')
        if key in wanted:
            cleaned = clean_totals(row)
            if cleaned:
                totals[key] = cleaned
    if not totals:
        raise NutritionAIError('محاسبهٔ روزها برنگشت.')
    return totals, usage


# ---------------------------------------------------------------------------
# ۲) درخواستِ سریع برای برنامهٔ غذایی
# ---------------------------------------------------------------------------

_REVISE_SYSTEM = (
    'تو متخصص تغذیهٔ ورزشی و دستیارِ نویسندگیِ یک مربیِ حرفه‌ای هستی. تنها کارت '
    'نوشتنِ «برنامهٔ غذایی» است و هیچ بخشِ دیگری (تمرین، مکمل، دارو، مشخصاتِ '
    'ورزشکار، قالبِ فایل) را نمی‌نویسی و تغییر نمی‌دهی، حتی اگر درخواست بگوید. '
    'فقط JSON معتبر برگردان.'
)

_REVISE_PROMPT = """مربی برای ورزشکارش برنامهٔ غذایی نوشته و یک درخواست دارد. برنامهٔ غذاییِ نهایی را بنویس.

## مشخصاتِ ورزشکار
{athlete}

## برنامهٔ غذاییِ فعلیِ مربی
{current}

## درخواستِ مربی (فقط دربارهٔ برنامهٔ غذایی اجرا شود)
<<<
{prompt}
>>>

## قواعدِ الزامی
{days_rule}
* برای **هر** قلم غذا مقدار یا اندازه بنویس (گرم، عدد، پیمانه، قاشق و ...).
* فقط مواد غذاییِ رایج و در دسترس در ایران؛ حساسیت‌های غذایی و بیماری‌ها رعایت شود؛ از رژیمِ افراطی و نامِ برند خودداری کن.
* اگر درخواست، جایگزین خواسته، جایگزین را داخلِ همان وعده با «یا» بنویس.
* اگر درخواستِ مربی چیزی دربارهٔ تمرین، مکمل، دارو یا هر بخشِ دیگری گفته، آن بخش را **نادیده بگیر**؛ فقط برنامهٔ غذایی.
* هیچ اشاره‌ای به هوش مصنوعی، مدل یا دستیار نکن؛ متن طوری باشد که خودِ مربی نوشته.
* نام وعده کوتاه باشد (مثل «صبحانه»، «میان‌وعده صبح»، «ناهار»، «قبل از تمرین»، «شام»).
{totals_rule}
خروجی فقط و فقط این JSON باشد:
{{"days": [{{"day": 1, "meals": [{{"title": "صبحانه", "content": "نان سنگک ۶۰ گرم، پنیر ۳۰ گرم، گردو ۳ عدد"}}]{totals_example}}}]}}
"""

_DAYS_RULE_WRITTEN = (
    '* خروجی دقیقاً همین {count} روزی است که مربی نوشته (روزِ {numbers})، با همان شمارهٔ روز. '
    'هیچ روزِ دیگری اضافه نکن و هیچ‌کدام را حذف نکن.\n'
    '* ساختار و سلیقهٔ مربی را نگه دار و فقط آنچه درخواست خواسته را تغییر بده.')
_DAYS_RULE_EMPTY = (
    '* مربی هنوز روزی ننوشته است. اگر درخواست تعدادِ روز گفته (۱ تا ۷)، همان تعداد روز بنویس؛ '
    'وگرنه ۷ روز (روز ۱ تا روز ۷)، هر روز با وعده‌های خودش.')

_TOTALS_RULE = ('* برای هر روز جمعِ کالری، پروتئین، کربوهیدرات، چربی و فیبرِ همان روز را '
                'دقیق حساب کن و در `totals` بنویس (عددِ صحیح؛ کالری بر حسب کیلوکالری، بقیه گرم).\n')
_TOTALS_EXAMPLE = ', "totals": {"calories": 0, "protein": 0, "carbs": 0, "fat": 0, "fiber": 0}'


def _parse_days(data):
    """JSON برگشتیِ مدل (days → meals) را تمیز و به ساختارِ روز/وعده با مجموعِ کالری تبدیل می‌کند."""
    days = {}
    for row in data.get('days') or []:
        if not isinstance(row, dict):
            continue
        number = _num(row.get('day'), 1, DAYS)
        if not number or number in days:
            continue
        meals = []
        for meal in row.get('meals') or []:
            if not isinstance(meal, dict):
                continue
            title = mp.norm_name(_clean_text(meal.get('title'), 60))
            content = _clean_text(meal.get('content'))
            if title or content:
                meals.append({'title': title or 'وعده', 'content': content})
        if meals:
            days[number] = {'meals': meals[:mp.MAX_MEALS_PER_DAY],
                            'totals': clean_totals(row.get('totals'))}
    return days


def revise_nutrition(meal_days, prompt, athlete=None, with_totals=False):
    """برنامهٔ غذایی بر اساسِ نوشتهٔ مربی + درخواستش — فقط روزهایی که مربی نوشته.

    خروجی: (meal_days, totals, usage)
      * مربی N روز نوشته ⇒ دقیقاً همان N روز (همان شماره‌ها)؛ روزی که مدل برنگرداند از
        نوشتهٔ خودِ مربی می‌ماند و روزی که مدل اضافه کند دور ریخته می‌شود.
      * مربی هیچ روزی ننوشته ⇒ روزهایی که مدل نوشت (تعداد را درخواست تعیین می‌کند؛ پیش‌فرض ۷).
    هر خطایی ⇒ NutritionAIError (برنامه ساخته نمی‌شود و توکن برمی‌گردد).
    """
    prompt = (prompt or '').strip()[:2000]
    if not prompt:
        raise NutritionAIError('درخواست خالی است.')
    written = [d for d in mp.meal_days_with_content({'meal_days': meal_days or []})]
    wanted = sorted({int(d['day']) for d in written})
    if wanted:
        current = days_as_text(written)
        days_rule = _DAYS_RULE_WRITTEN.format(
            count=len(wanted), numbers='، '.join(str(n) for n in wanted))
    else:
        current = 'مربی هنوز وعده‌ای ننوشته است؛ برنامه را از ابتدا بنویس.'
        days_rule = _DAYS_RULE_EMPTY
    text_prompt = _REVISE_PROMPT.format(
        athlete=athlete_context(athlete), current=current, prompt=prompt, days_rule=days_rule,
        totals_rule=_TOTALS_RULE if with_totals else '',
        totals_example=_TOTALS_EXAMPLE if with_totals else '',
    )
    messages = [
        {'role': 'system', 'content': _REVISE_SYSTEM},
        {'role': 'user', 'content': text_prompt},
    ]
    usages = []
    parsed = {}
    for attempt in range(2):
        text, usage = _call(messages, max_tokens=9000, effort=REVISE_REASONING_EFFORT)
        usages.append(usage)
        try:
            parsed = _parse_days(_extract_json(text))
        except NutritionAIError:
            parsed = {}
        if parsed and (not wanted or set(wanted) <= set(parsed)):
            break
        logger.warning('دستیارِ تغذیه %d روز برگرداند (تلاشِ %d)', len(parsed), attempt + 1)
    if not parsed:
        raise NutritionAIError('برنامهٔ غذایی برنگشت.')

    coach_days = {int(d['day']): d for d in written}
    numbers = wanted or sorted(parsed)
    out_days, totals = [], {}
    for number in numbers:
        if number in parsed:
            meals = parsed[number]['meals']
            if parsed[number]['totals']:
                totals[str(number)] = parsed[number]['totals']
        else:
            # مدل این روز را جا انداخت ⇒ نوشتهٔ خودِ مربی همان‌طور می‌ماند
            meals = [dict(m) for m in coach_days[number]['meals']
                     if m.get('title') or m.get('content')]
        out_days.append({'day': number, 'meals': meals,
                         'calculate_nutrition': with_totals})
    return out_days, totals, _merge_usage(usages)


def _merge_usage(usages):
    """چند AIUsage را جمع می‌زند (توکنِ ورودی/خروجی) و یکی برمی‌گرداند؛ همه None ⇒ None."""
    usages = [u for u in usages if u is not None]
    if not usages:
        return None
    first = usages[0]
    for extra in usages[1:]:
        first.input_tokens += extra.input_tokens
        first.output_tokens += extra.output_tokens
    return first
