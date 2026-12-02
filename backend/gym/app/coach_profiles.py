# -*- coding: utf-8 -*-
"""پروفایلِ ورزشکارها از دیدِ مربی + صفِ تمدید (نسخهٔ ۲، ۱۴۰۵/۰۸/۱۰).

خواستِ مالک:
  «وقتی مربی روی انتخابِ ورزشکار کلیک کرد، فهرستِ ورزشکارهایی که تا حالا برایشان
   برنامه نوشته بیاید … اگر برنامه‌ای با اسمِ جدید نوشت برای آن اسم پروفایل بساز
   و هر وقت دوباره آن اسم را داد، برنامه را به سوابقِ همین پروفایل اضافه کن.»

پروفایل همان `GymClient` است (اپ هم همان را می‌خواند و ویرایش می‌کند)؛ پروفایلِ
خودکار با `auto_created=True` و **کدِ دسترسیِ منقضی** ساخته می‌شود تا کدی که
مربی به کسی نداده، راهِ ورود نشود. مربی هر وقت خواست می‌تواند اعتبارِ کد را
تمدید کند و به ورزشکار بدهد.
"""
from django.db.models import Q
from django.utils import timezone

from . import manual_program as mp

PROFILE_FIELDS = ('age', 'gender', 'height', 'weight', 'goal', 'injuries', 'food_allergies')


def find_profile(coach, name):
    """پروفایلِ همین نام در باشگاهِ همین مربی (با یکسان‌سازیِ ی/ک و فاصله)."""
    key = mp.norm_name(name)
    if not key:
        return None
    from .models import GymClient
    exact = GymClient.objects.filter(gym_owner=coach, name=key).order_by('id').first()
    if exact is not None:
        return exact
    for client in GymClient.objects.filter(gym_owner=coach).exclude(name__isnull=True).order_by('id'):
        if mp.norm_name(client.name) == key:
            return client
    return None


def _apply_profile_fields(client, info):
    """مشخصاتِ تازه روی پروفایل — فقط مقدارِ پُر، تا خالیِ یک برنامه چیزی را پاک نکند."""
    changed = []
    for field in PROFILE_FIELDS:
        value = (info or {}).get(field)
        if value in (None, ''):
            continue
        if getattr(client, field) != value:
            setattr(client, field, value)
            changed.append(field)
    return changed


def get_or_create_profile(coach, name, info=None):
    """(پروفایل، تازه‌ساخته؟) — فقط برای حسابِ مربی."""
    from .models import GymClient
    client = find_profile(coach, name)
    if client is not None:
        changed = _apply_profile_fields(client, info)
        if changed:
            client.save(update_fields=changed + ['updated_at'])
        return client, False
    client = GymClient(gym_owner=coach, name=mp.norm_name(name)[:100], auto_created=True)
    _apply_profile_fields(client, info)
    # کدی که مربی به کسی نداده نباید راهِ ورود باشد: از همان لحظه منقضی است
    client.access_code_expires_at = timezone.now()
    client.save()
    return client, True


def programs_of(coach, client, base_qs=None):
    """همهٔ برنامه‌های یک پروفایل: وصل‌شده با شناسه، برنامه‌های قدیمیِ همان نام، و
    برنامه‌هایی که خودِ ورزشکار با حسابش ساخته."""
    from .models import ClientProgram
    qs = base_qs if base_qs is not None else ClientProgram.objects.all()
    cond = Q(gym_client=client)
    if client.name:
        cond |= Q(user=coach, gym_client__isnull=True, name=mp.norm_name(client.name))
        if client.name != mp.norm_name(client.name):
            cond |= Q(user=coach, gym_client__isnull=True, name=client.name)
    if client.client_user_id:
        cond |= Q(user_id=client.client_user_id)
    return qs.filter(cond)


def program_summary(program, now=None):
    """خلاصهٔ یک برنامه برای کارتِ مربی: وضعیتِ اعتبار، روزهای باقیمانده، تاریخِ انقضا و دارا بودنِ محتوا (dict)."""
    state, days_left = program.validity_state(now)
    expires = program.expires_at
    return {
        'id': program.id,
        'name': program.name,
        'program_type': program.program_type,
        'program_days': program.program_days,
        'source': program.source,
        'created_at': program.created_at.isoformat() if program.created_at else None,
        'validity_days': program.validity_days,
        'expires_at': expires.isoformat() if expires else None,
        'remaining_days': days_left,
        'validity_status': state,
        'exercise_history': program.exercise_history or '',
        'renewal_dismissed': bool(program.renewal_dismissed_at),
    }


def _program_has_content(program):
    """آیا برنامه متنِ ورزشی یا غذایی دارد؟"""
    return bool((program.generated_workout or '').strip() or (program.generated_meal_plan or '').strip())


def athletes_with_programs(coach, search=''):
    """همهٔ پروفایل‌های مربی، هر کدام با فهرستِ برنامه‌ها (جدیدترین اول)."""
    from .models import ClientProgram, GymClient
    from .serializers import GymClientSerializer
    now = timezone.now()
    clients = list(GymClient.objects.filter(gym_owner=coach).order_by('-updated_at', '-id'))
    if search:
        key = mp.norm_name(search)
        clients = [c for c in clients if key in mp.norm_name(c.name or '')]

    client_user_ids = [c.client_user_id for c in clients if c.client_user_id]
    programs = list(ClientProgram.objects.filter(
        Q(user=coach) | Q(user_id__in=client_user_ids)).order_by('-created_at', '-id'))
    programs = [p for p in programs if _program_has_content(p)]
    by_client, by_name, by_user = {}, {}, {}
    for p in programs:
        if p.gym_client_id:
            by_client.setdefault(p.gym_client_id, []).append(p)
        elif p.user_id == coach.id:
            by_name.setdefault(mp.norm_name(p.name), []).append(p)
        else:
            by_user.setdefault(p.user_id, []).append(p)

    out = []
    for c in clients:
        own = list(by_client.get(c.id, []))
        own += by_name.get(mp.norm_name(c.name or ''), []) if c.name else []
        own += by_user.get(c.client_user_id, []) if c.client_user_id else []
        own = sorted({p.id: p for p in own}.values(), key=lambda p: p.created_at, reverse=True)
        row = GymClientSerializer(c).data
        summaries = [program_summary(p, now) for p in own]
        latest = summaries[0] if summaries else None
        row.update({
            'auto_created': c.auto_created,
            'program_count': len(summaries),
            'last_program_at': latest['created_at'] if latest else None,
            'latest_validity_status': latest['validity_status'] if latest else 'none',
            'latest_remaining_days': latest['remaining_days'] if latest else None,
            'programs': summaries,
        })
        out.append(row)
    # کسی که تازه برنامه گرفته بالاتر
    out.sort(key=lambda r: r['last_program_at'] or r.get('created_at') or '', reverse=True)
    return out


def renewal_queue(coach, now=None):
    """ورزشکارهایی که آخرین برنامه‌شان تمام شده و مربی کنارشان نگذاشته.

    · برنامهٔ تازه بسازد ⇒ «آخرین برنامه» تازه است ⇒ خودکار از صف بیرون می‌رود.
    · «فعلاً بی‌خیال» بزند ⇒ همان برنامه علامت می‌خورد ⇒ دیگر نمی‌آید، ولی
      پروفایل و سابقه سرِ جایش می‌ماند. اگر برنامهٔ بعدی هم تمام شود، دوباره می‌آید.
    """
    now = now or timezone.now()
    queue = []
    for row in athletes_with_programs(coach):
        if not row['programs']:
            continue
        latest = row['programs'][0]
        if latest['validity_status'] != 'expired':
            continue
        if latest.get('renewal_dismissed'):
            continue
        athlete = {k: v for k, v in row.items() if k != 'programs'}
        queue.append({
            'athlete': athlete,
            'program': latest,
            'expired_at': latest['expires_at'],
        })
    queue.sort(key=lambda r: r['expired_at'] or '')
    return queue
