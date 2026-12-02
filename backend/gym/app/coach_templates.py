# -*- coding: utf-8 -*-
"""تمپلیت‌های برنامهٔ دستی — تمیزکاریِ محتوا، شکلِ JSONِ اپ و متنِ سادهٔ ادمین.

اپِ فلاتر (`coach_template.dart`) این شکل را می‌فرستد و می‌خواند:
    {id, title, category_path: [..], apply_mode: replace|prepend|append,
     sessions: [{title, note, exercises: [{exercise_id, name, sets, reps, rest,
                                            superset, superset_rounds}]}],
     meal_days: [{day, meals: [{title, content}]}], supplements: [..], medications: [..],
     server_owned, owner_type, can_edit}

مدیر در جنگو ادمین JSON نمی‌نویسد؛ چهار جعبهٔ متنیِ ساده دارد (همین‌جا ⇄ JSON):

    تمرین:                      تغذیه:                       مکمل/دارو:
      جلسه: پایین‌تنه              روز 1                         کراتین: روزی ۵ گرم
      پرس پا | 4 | 12 | 60        صبحانه: نان و پنیر و گردو     ویتامین D: هفته‌ای یک عدد
      + اسکوات | 4 | 10           ناهار: مرغ ۱۵۰ گرم و برنج
    («+» یعنی سوپرست با حرکتِ بالایی؛ ستون‌ها: نام | ست | تکرار | استراحت)
"""
import re

from . import manual_program as mp
from .models import CoachTemplate

MODES = {m for m, _ in CoachTemplate.MODE_CHOICES}


def _library_names():
    """نگاشتِ {شناسهٔ حرکت: نامِ فارسی} از کتابخانهٔ حرکت‌ها."""
    from .models import ExerciseLibrary
    return dict(ExerciseLibrary.objects.filter(is_active=True)
                .values_list('external_id', 'name_fa'))


def split_category(value):
    """دسته‌بندیِ تمپلیت (رشته یا لیست؛ جداکنندهٔ / ، >) را به لیستِ بخش‌های نرمال‌شده می‌شکند."""
    if isinstance(value, (list, tuple)):
        parts = [mp.norm_name(p) for p in value]
    else:
        parts = [mp.norm_name(p) for p in re.split(r'[/،>]', str(value or ''))]
    return [p for p in parts if p][:5]


def clean_content(data, library_names=None):
    """ورودیِ اپ یا ادمین ⇒ محتوای تمیزِ تمپلیت. خطا ⇒ ValueError فارسی."""
    if library_names is None:
        library_names = _library_names()
    sessions_in = data.get('sessions')
    if sessions_in is None:
        sessions_in = data.get('days') or []
    sessions = mp.clean_sessions(sessions_in or [], library_names=library_names, strict=False)
    meal_days = [d for d in mp.clean_meal_days(data.get('meal_days'))
                 if any(m.get('title') or m.get('content') for m in d['meals'])]
    for d in meal_days:
        d.pop('calculate_nutrition', None)
    content = {
        'sessions': sessions,
        'meal_days': meal_days,
        'supplements': mp.clean_items(data.get('supplements')),
        'medications': mp.clean_items(data.get('medications')),
    }
    if not (sessions or meal_days or content['supplements'] or content['medications']):
        raise ValueError('تمپلیت خالی است: حداقل یک حرکت، وعده، مکمل یا دارو بنویسید.')
    return content


def validate_payload(data, instance=None):
    """(فیلدهای مدل، محتوا) از ورودیِ اپ."""
    title = mp.norm_name(data.get('title') if 'title' in data else getattr(instance, 'title', ''))
    if not title:
        raise ValueError('عنوانِ تمپلیت لازم است.')
    mode = (data.get('apply_mode') or data.get('mode')
            or getattr(instance, 'apply_mode', None) or CoachTemplate.MODE_REPLACE)
    mode = str(mode).strip().lower()
    if mode not in MODES:
        raise ValueError('نوعِ تمپلیت باید replace، prepend یا append باشد.')
    if 'category_path' in data or 'category' in data:
        path = split_category(data.get('category_path') if 'category_path' in data
                              else data.get('category'))
        category = ' / '.join(path)
    else:
        category = getattr(instance, 'category', '') or ''
    fields = {
        'title': title[:120],
        'apply_mode': mode,
        'category': category[:200],
        'summary': (data.get('summary') if 'summary' in data
                    else getattr(instance, 'summary', '')) or '',
    }
    content_keys = ('sessions', 'days', 'meal_days', 'supplements', 'medications')
    if instance is not None and not any(k in data for k in content_keys):
        content = instance.content or {}
    else:
        merged = dict(instance.content or {}) if instance is not None else {}
        for key in content_keys:
            if key in data:
                merged['sessions' if key == 'days' else key] = data[key]
        content = clean_content(merged)
    return fields, content


def serialize(template, user=None):
    """تمپلیت را برای پاسخِ API به dict تبدیل می‌کند (با پرچمِ «مالکِ آن کاربرم»)."""
    content = template.content or {}
    own = user is not None and template.owner_id == getattr(user, 'id', None)
    return {
        'id': template.id,
        'title': template.title,
        'category': template.category,
        'category_path': template.category_path,
        'summary': template.summary,
        'apply_mode': template.apply_mode,
        'server_owned': template.is_global,
        'owner_type': 'server' if template.is_global else 'coach',
        'can_edit': own,
        'can_delete': own,
        'sessions': content.get('sessions') or [],
        'meal_days': content.get('meal_days') or [],
        'supplements': content.get('supplements') or [],
        'medications': content.get('medications') or [],
        'sort_order': template.sort_order,
        'updated_at': template.updated_at.isoformat() if template.updated_at else None,
    }


# ---------------------------------------------------------------------------
# متنِ سادهٔ ادمین ⇄ محتوا
# ---------------------------------------------------------------------------

_SESSION_HEAD = re.compile(r'^(?:#+\s*)?جلسه\s*[0-9۰-۹]*\s*[:：\-—]?\s*(.*)$')
_DAY_HEAD = re.compile(r'^(?:#+\s*)?روز\s*([0-9۰-۹]+)\s*[:：]?\s*$')
_FA = str.maketrans('۰۱۲۳۴۵۶۷۸۹', '0123456789')


def parse_workout_text(text, library_names=None):
    """متنِ تمرینِ ادمین ⇒ جلسه‌ها. نامِ دقیقِ کتابخانه خودش شناسه می‌گیرد."""
    if library_names is None:
        library_names = _library_names()
    by_name = {mp.norm_name(v): k for k, v in library_names.items() if v}
    sessions, current, group, last_line_ex = [], None, 0, None
    for raw in (text or '').splitlines():
        line = raw.strip()
        if not line:
            continue
        head = _SESSION_HEAD.match(line)
        if head and '|' not in line:
            current = {'title': mp.norm_name(head.group(1)), 'exercises': []}
            sessions.append(current)
            last_line_ex = None
            continue
        joined = line.startswith('+')
        if joined:
            line = line.lstrip('+').strip()
        cols = [c.strip() for c in line.split('|')]
        name = mp.norm_name(cols[0])
        if not name:
            continue
        if current is None:
            current = {'title': '', 'exercises': []}
            sessions.append(current)
        ex = {'name': name, 'exercise_id': by_name.get(name),
              'sets': cols[1] if len(cols) > 1 else '',
              'reps': cols[2] if len(cols) > 2 else '',
              'rest': cols[3] if len(cols) > 3 else '',
              'note': cols[4] if len(cols) > 4 else ''}
        if joined and last_line_ex is not None:
            if not last_line_ex.get('superset'):
                group += 1
                last_line_ex['superset'] = group
            ex['superset'] = last_line_ex['superset']
        current['exercises'].append(ex)
        last_line_ex = ex
    return sessions


def render_workout_text(sessions):
    """جلسه‌های تمرین را به متنِ قابلِ ویرایش («جلسه n: عنوان …») درمی‌آورد."""
    out = []
    for i, s in enumerate(sessions or [], 1):
        out.append('جلسه %d%s' % (i, (': ' + s['title']) if s.get('title') else ''))
        prev_group = None
        for ex in s.get('exercises') or []:
            cols = [ex.get('name') or '', ex.get('sets') or '', ex.get('reps') or '',
                    ex.get('rest') or '']
            if ex.get('note'):
                cols.append(ex['note'])
            while len(cols) > 1 and not cols[-1]:
                cols.pop()
            prefix = '+ ' if ex.get('superset') and ex.get('superset') == prev_group else ''
            out.append(prefix + ' | '.join(str(c) for c in cols))
            prev_group = ex.get('superset')
        out.append('')
    return '\n'.join(out).strip()


def parse_meal_text(text):
    """متنِ برنامهٔ غذایی (روز n، وعده، اقلام) را به ساختارِ روزها/وعده‌ها تجزیه می‌کند."""
    days, current = {}, None
    for raw in (text or '').splitlines():
        line = raw.strip()
        if not line:
            continue
        head = _DAY_HEAD.match(line)
        if head:
            number = int(head.group(1).translate(_FA))
            current = days.setdefault(number, {'day': number, 'meals': []})
            continue
        if current is None:
            current = days.setdefault(1, {'day': 1, 'meals': []})
        title, sep, body = line.partition(':')
        if not sep:
            title, sep, body = line.partition('：')
        if sep and len(title.strip()) <= 40:
            current['meals'].append({'title': title.strip(), 'content': body.strip()})
        else:
            current['meals'].append({'title': '', 'content': line})
    return [days[k] for k in sorted(days)]


def render_meal_text(meal_days):
    """ساختارِ روزهای غذایی را به متنِ ویرایشی برمی‌گرداند."""
    out = []
    for d in meal_days or []:
        out.append('روز %s' % d.get('day'))
        for m in d.get('meals') or []:
            out.append('%s: %s' % (m.get('title') or 'وعده', m.get('content') or ''))
        out.append('')
    return '\n'.join(out).strip()


def parse_items_text(text):
    """متنِ «عنوان: توضیح» (هر خط) را به فهرستِ آیتم‌ها تبدیل می‌کند."""
    items = []
    for raw in (text or '').splitlines():
        line = raw.strip()
        if not line:
            continue
        title, sep, body = line.partition(':')
        items.append({'title': title.strip(), 'content': body.strip()} if sep
                     else {'title': line, 'content': ''})
    return items


def render_items_text(items):
    """فهرستِ آیتم‌ها را به متنِ «عنوان: توضیح» برمی‌گرداند."""
    return '\n'.join(('%s: %s' % (i.get('title'), i.get('content'))) if i.get('content')
                     else (i.get('title') or '') for i in items or [])
