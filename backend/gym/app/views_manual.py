# -*- coding: utf-8 -*-
"""برنامهٔ دستیِ مربی — ساخت، ویرایش و وضعیتِ سهمِ رایگان.

چرا جدا از views.py نوشته شد: آن‌جا همه‌چیز حولِ هوش مصنوعی است (هزینهٔ مدل،
لاگِ مصرف، بازگشتِ توکن پس از خطای مدل). این‌جا برنامه را خودِ مربی می‌نویسد؛
قاعده این است: چند برنامهٔ اول رایگان است و بعد از آن توکن کم می‌شود. همهٔ عددها
از تنظیماتِ جنگو ادمین خوانده می‌شوند.

مسیرها:
    GET  api/programs/manual/quota/     سهمِ رایگان و هزینهٔ بعدی (+ هزینهٔ کمکِ هوش مصنوعی)
    POST api/programs/manual/           ساختِ برنامه
    GET  api/programs/manual/<id>/      ساختارِ برنامه برای ویرایش
    PATCH api/programs/manual/<id>/     ویرایش (رایگان — نوشتهٔ خودِ مربی است)

نسخهٔ ۲ (۱۴۰۵/۰۸/۱۰):
  · `validity_days` — اعتبارِ برنامه؛ پایانش ورزشکار را به صفِ تمدیدِ داشبورد می‌برد.
  · پروفایلِ خودکار — نامِ تازه ⇒ پروفایلِ تازه؛ همان نام ⇒ همان پروفایل.
  · `meal_days` (۷ روز)، `medications`، سوپرست (`superset`، `superset_rounds`).
  · «محاسبهٔ هوشمند» (`calculate_nutrition` روی هر روز یا `smart_calc`) و
    «درخواستِ سریع» (`nutrition_prompt`) — هر دو فقط روی برنامهٔ غذایی.
"""
import logging

from django.db import transaction
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from . import coach_profiles as cp
from . import manual_program as mp
from .models import (AIUsageLog, ClientProgram, ExerciseLibrary, GymClient,
                     LedgerEntry, PlatformSettings)
from .serializers import ClientProgramSerializer

logger = logging.getLogger(__name__)

# فیلدهای اختیاریِ مشخصاتِ ورزشکار که مربی می‌تواند با برنامه بفرستد
_PROFILE_FIELDS = [
    'age', 'gender', 'height', 'weight', 'injuries', 'food_allergies',
    'body_issues', 'chronic_diseases', 'extra_notes', 'exercise_history',
    'training_place',
]


def _resolve_athlete(user, src):
    """(ورزشکارِ باشگاه یا None، نام) — خطا را به‌صورت ValueError برمی‌گرداند.

    اگر شناسه نیامده ولی همین نام پروفایل دارد، همان پروفایل برمی‌گردد (بدونِ
    ساختن؛ ساختنِ پروفایلِ تازه فقط هنگامِ ثبتِ برنامه انجام می‌شود).
    """
    gc_id = src.get('gym_client') or src.get('athlete_id')
    gym_client = None
    if gc_id:
        gym_client = GymClient.objects.filter(pk=gc_id, gym_owner=user).first()
        if gym_client is None:
            raise ValueError('این ورزشکار در باشگاهِ شما ثبت نشده است.')
    name = mp.norm_name(src.get('name'))
    if not name and gym_client is not None:
        name = mp.norm_name(gym_client.name) or 'ورزشکار'
    if not name:
        raise ValueError('نامِ ورزشکار را بنویسید.')
    if gym_client is None and getattr(user, 'is_coach', False):
        gym_client = cp.find_profile(user, name)
    return gym_client, name


def _profile_payload(src):
    """فیلدهای مشخصات را برمی‌دارد و اعتبارِ گزینه‌ای‌ها را چک می‌کند."""
    out = {}
    for f in _PROFILE_FIELDS:
        if f in src and src.get(f) not in (None, ''):
            out[f] = src.get(f)
    gender = out.get('gender')
    if gender and gender not in dict(ClientProgram.GENDER_CHOICES):
        raise ValueError('جنسیت باید M یا F باشد.')
    place = out.get('training_place')
    if place and place not in dict(ClientProgram.TRAINING_PLACE_CHOICES):
        raise ValueError('محیطِ تمرین درست نیست.')
    for f in ('age',):
        if f in out:
            try:
                out[f] = int(out[f])
            except (TypeError, ValueError):
                raise ValueError('سن باید عدد باشد.')
    for f in ('height', 'weight'):
        if f in out:
            try:
                out[f] = float(out[f])
            except (TypeError, ValueError):
                raise ValueError('قد و وزن باید عدد باشند.')
    return out


def _fill_from_profile(profile, gym_client):
    """مشخصاتی که با برنامه نیامده از پروفایلِ ورزشکار برداشته می‌شود."""
    if gym_client is None:
        return profile
    for f in ('age', 'gender', 'height', 'weight', 'injuries', 'food_allergies'):
        value = getattr(gym_client, f, None)
        if f not in profile and value not in (None, ''):
            profile[f] = value
    return profile


def _program_type(plan):
    """نوعِ برنامه از روی چیزی که مربی واقعاً نوشته است."""
    has_workout = bool(plan.get('days'))
    has_meal = bool(mp.render_meal_text(plan))
    if has_workout and has_meal:
        return 'both'
    return 'meal' if has_meal else 'workout'


def _program_days(plan):
    """تعدادِ روزِ سربرگِ PDF: جلسه‌های تمرین، وگرنه روزهای تغذیه (۱ تا ۷)."""
    n = len(plan.get('days') or []) or len(mp.meal_days_with_content(plan))
    return min(max(n, 1), 7)


def _library_names():
    """نگاشتِ {شناسهٔ حرکت: نامِ فارسی} از کتابخانهٔ حرکت‌ها."""
    return dict(
        ExerciseLibrary.objects.filter(is_active=True).values_list('external_id', 'name_fa')
    )


def _note_manual_unmatched(plan):
    """حرکت‌های دست‌نوشتهٔ بی‌تطبیق را برای تصمیمِ ادمین ثبت می‌کند."""
    try:
        from .exercise_match import find_exercise, note_unmatched
    except Exception:
        return
    for day in plan.get('days') or []:
        for ex in day.get('exercises') or []:
            if ex.get('exercise_id'):
                continue            # از کتابخانه انتخاب شده
            nm = (ex.get('name') or '').strip()
            if not nm:
                continue
            try:
                if find_exercise(nm) is None:
                    note_unmatched(nm, nm, source='manual')
            except Exception:
                pass


def _apply_rule_to_quota(user, quota, gym_client, name):
    """اگر قاعدهٔ قیمت هست، عددی که به پنل نشان می‌دهیم همان قاعده باشد."""
    try:
        from .pricing import resolve as _r, free_runs_left, F_MANUAL
    except Exception:
        return quota
    key = gym_client.id if gym_client else name
    d = _r(user, F_MANUAL, key)
    if d is None:
        # قاعده‌ای نیست ⇒ حالتی که مالک در تنظیمات انتخاب کرده
        st = PlatformSettings.get_solo()
        if st.manual_billing_mode == PlatformSettings.MANUAL_BILL_FREE:
            return dict(quota, access='always_free', next_cost=0, next_is_free=True)
        if st.manual_billing_mode == PlatformSettings.MANUAL_BILL_TOKENS:
            return dict(quota, access='tokens')
        return quota
    left = free_runs_left(user, F_MANUAL, key)
    return dict(quota,
                source='rule', rule=d.rule.title, access='rule',
                next_cost=d.cost, next_is_free=(d.mode == 'free'),
                blocked=(d.mode == 'blocked'),
                blocked_message=d.rule.blocked_message or '',
                free_remaining=(left if left is not None else quota.get('free_remaining')))


def _base_cost(request, gym_client, name):
    """هزینهٔ خودِ برنامهٔ دستی (بدونِ کمکِ هوش مصنوعی).

    خروجی: (cost, quota, reason, days_left) یا Response (۴۰۲) اگر اجازه نیست.
    همان منطقِ پیش از نسخهٔ ۲ — فقط این‌جا جمع شده.
    """
    quota = mp.quota_state(request.user, gym_client, name)
    cost = quota['next_cost']

    # قاعده‌های قیمتِ ادمین، اگر نوشته شده باشند، بر همه‌چیز مقدم‌اند.
    from .pricing import resolve as _price, F_MANUAL
    _athlete_key = gym_client.id if gym_client else name
    _d = _price(request.user, F_MANUAL, _athlete_key)
    if _d is not None:
        if _d.mode == 'blocked':
            return Response({
                'error': _d.rule.blocked_message or 'برنامهٔ دستی الان در دسترس نیست.',
                'rule': _d.rule.title,
            }, status=status.HTTP_402_PAYMENT_REQUIRED)
        cost, allowed, reason, days_left = _d.cost, True, 'rule', 0
        quota = dict(quota, access='rule', rule=_d.rule.title,
                     next_cost=cost, next_is_free=cost == 0)
    else:
        allowed = None

    # حالتِ محاسبه را مالک در «تنظیمات سامانه» انتخاب می‌کند:
    #   · «با توکن»      ⇒ تا سهمِ رایگان مجانی، بعدش توکن.
    #   · «همیشه رایگان» ⇒ هیچ‌وقت توکن کم نمی‌شود.
    #   · «آزمایشی…»     ⇒ رفتارِ قبلی.
    _mode = PlatformSettings.get_solo().manual_billing_mode
    if allowed is None and _mode == PlatformSettings.MANUAL_BILL_TOKENS:
        allowed, reason, days_left = (cost == 0), 'tokens', 0
        quota = dict(quota, access='tokens', next_cost=cost, next_is_free=cost == 0)
        _d = _d or False
    elif allowed is None and _mode == PlatformSettings.MANUAL_BILL_FREE:
        cost, allowed, reason, days_left = 0, True, 'always_free', 0
        quota = dict(quota, access='always_free', next_cost=0, next_is_free=True)
        _d = _d or False

    if allowed is None:
        allowed, reason, days_left = request.user.manual_plan_status()
    if _d:
        pass            # حکمِ قاعده قطعی است
    elif _d is False:
        pass            # حالتِ انتخابیِ مالک
    elif allowed:
        cost = 0
        quota = dict(quota, access=reason, days_left=days_left,
                     next_cost=0, next_is_free=True)
    elif not cost:
        price = PlatformSettings.get_solo().manual_plan_annual_price
        return Response({
            'error': 'دورهٔ رایگانِ برنامهٔ دستی تمام شده است.',
            'need_subscription': True,
            'annual_price': int(price),
            'message': 'برای ادامه، اشتراکِ سالانهٔ برنامهٔ دستی (%s تومان) '
                       'را فعال کنید.' % '{:,}'.format(int(price)),
        }, status=status.HTTP_402_PAYMENT_REQUIRED)
    return cost, quota, reason, days_left


def _athlete_info(profile, gym_client):
    """مشخصاتِ ورزشکار برای هوش مصنوعی از پروفایل + هدفِ ثبت‌شدهٔ مشتریِ باشگاه."""
    info = dict(profile)
    if gym_client is not None and gym_client.goal:
        info.setdefault('goal', gym_client.goal)
    return info


def _record_ai(program, user, usage, tokens):
    """مصرفِ AI یک برنامه را روی خودش و در دفترِ توکن ثبت می‌کند و هزینه را برمی‌گرداند (usage خالی ⇒ None)."""
    if usage is None:
        return None
    cost = program.record_ai_usage(usage.model_name, usage.input_tokens,
                                   usage.output_tokens, config=usage.provider_config)
    AIUsageLog.record(program=program, user=user, operation=AIUsageLog.OP_GENERATE,
                      program_type='meal', usage=usage, tokens_charged=tokens, cost=cost)
    if cost:
        LedgerEntry.record(LedgerEntry.TYPE_AI_COST, user=user, amount=-cost,
                           reference='program#%s' % program.id,
                           description='هزینهٔ مدل %s (تغذیهٔ برنامهٔ دستی)' % usage.model_name)
    return cost


class ManualProgramQuotaView(APIView):
    """«برای این ورزشکار چند برنامهٔ رایگان مانده و بعدی چند توکن است؟»"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        """سهمیه و قیمتِ برنامه‌سازِ دستی را برای ورزشکارِ انتخابی نشان می‌دهد (اولی رایگان، بعد توکن)."""
        try:
            gym_client, name = _resolve_athlete(request.user, request.query_params)
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        q = mp.quota_state(request.user, gym_client, name)
        return Response(_apply_rule_to_quota(request.user, q, gym_client, name))


class ManualProgramView(APIView):
    """ساختِ برنامهٔ دستی."""
    permission_classes = [IsAuthenticated]

    def post(self, request):
        """ساختِ برنامهٔ دستی: اعتبارسنجیِ جلسه‌ها/غذا، کسرِ توکن (یا سهمیهٔ رایگان)، ذخیرهٔ ClientProgram(source=manual)، تکمیلِ اختیاریِ تغذیه با AI و ساختِ PDF؛ هر شکستی توکن را برمی‌گرداند."""
        data = request.data
        try:
            gym_client, name = _resolve_athlete(request.user, data)
            profile = _fill_from_profile(_profile_payload(data), gym_client)
            plan = mp.clean_plan(data, library_names=_library_names())
            validity = mp.clean_validity(data.get('validity_days'))
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        _note_manual_unmatched(plan)

        base = _base_cost(request, gym_client, name)
        if isinstance(base, Response):
            return base
        cost, quota, reason, days_left = base

        # ── کمکِ هوش مصنوعی فقط برای تغذیه — هیچ‌وقت رایگان مگر مدیر ۰ بگذارد ──
        st = PlatformSettings.get_solo()
        prompt = (data.get('nutrition_prompt') or '').strip()
        calc_days = {d['day'] for d in plan['meal_days'] if d.get('calculate_nutrition')}
        if data.get('smart_calc') is True:
            calc_days = {d['day'] for d in mp.meal_days_with_content(plan)} or set(range(1, 8))
        want_calc = bool(calc_days) and (bool(prompt) or bool(mp.meal_days_with_content(plan)))
        prompt_cost = st.manual_ai_prompt_token_cost if prompt else 0
        calc_cost = st.manual_smart_calc_token_cost if want_calc else 0
        total = cost + prompt_cost + calc_cost

        # کسرِ توکن قبل از ساختِ رکورد (و قبل از هوش مصنوعی) تا دو درخواستِ
        # همزمان نتوانند با یک موجودی دو برنامه بسازند؛ هر شکستی ⇒ بازگشت.
        charged = 0
        if total:
            if not request.user.deduct_tokens(total):
                return Response({
                    'error': 'توکنِ کافی ندارید.' if cost == 0 else
                             'سهمِ رایگان تمام شده و توکنِ کافی ندارید.',
                    'required_tokens': total,
                    'breakdown': {'program': cost, 'nutrition_prompt': prompt_cost,
                                  'smart_calc': calc_cost},
                    'quota': quota,
                }, status=status.HTTP_402_PAYMENT_REQUIRED)
            charged = total

        def refund(amount, why):
            """توکنِ کسرشده را به کاربر برمی‌گرداند و «بازگشت توکن» در دفتر ثبت می‌کند."""
            if amount:
                request.user.add_tokens(amount)
                LedgerEntry.record(LedgerEntry.TYPE_TOKEN_REFUND, user=request.user,
                                   tokens=amount, description=why)

        warnings, usages = [], []
        athlete = _athlete_info(profile, gym_client)
        if prompt:
            from .manual_ai import NutritionAIError, revise_nutrition
            try:
                new_days, totals, usage = revise_nutrition(
                    plan['meal_days'], prompt, athlete=athlete,
                    with_totals=bool(calc_days))
            except NutritionAIError as exc:
                logger.warning('دستیارِ تغذیهٔ برنامهٔ دستی شکست خورد: %s', exc)
                refund(charged, 'بازگشت توکن — دستیارِ تغذیه پاسخ نداد')
                return Response({
                    'error': 'نوشتنِ برنامهٔ غذایی با درخواستِ سریع انجام نشد؛ هیچ توکنی '
                             'کم نشد. چند لحظهٔ دیگر دوباره بزنید یا درخواست را حذف کنید.',
                }, status=status.HTTP_502_BAD_GATEWAY)
            # ⚠ فقط روزهای غذایی عوض می‌شوند — جلسه، مکمل و دارو دست‌نخورده
            plan['meal_days'] = new_days
            plan['meal_sections'] = []
            if totals:
                plan['nutrition_totals'] = totals
            usages.append((usage, prompt_cost + (calc_cost if totals else 0)))
            if calc_days and not totals and calc_cost:
                refund(calc_cost, 'بازگشت توکنِ محاسبهٔ هوشمند')
                charged -= calc_cost
                warnings.append('محاسبهٔ کالری و درشت‌مغذی‌ها انجام نشد.')
            plan['nutrition_prompt'] = prompt[:2000]
        elif want_calc:
            from .manual_ai import NutritionAIError, compute_day_totals
            try:
                totals, usage = compute_day_totals(plan['meal_days'], athlete=athlete,
                                                   only_days=calc_days)
                plan['nutrition_totals'] = totals
                usages.append((usage, calc_cost))
            except NutritionAIError as exc:
                logger.warning('محاسبهٔ هوشمند شکست خورد: %s', exc)
                if calc_cost:
                    refund(calc_cost, 'بازگشت توکنِ محاسبهٔ هوشمند')
                    charged -= calc_cost
                warnings.append('محاسبهٔ کالری و درشت‌مغذی‌ها انجام نشد؛ برنامه بدونِ آن ساخته شد.')

        try:
            with transaction.atomic():
                created_profile = False
                if gym_client is None and getattr(request.user, 'is_coach', False):
                    gym_client, created_profile = cp.get_or_create_profile(
                        request.user, name, profile)
                elif gym_client is not None:
                    cp.get_or_create_profile(request.user, gym_client.name or name, profile)
                program = ClientProgram.objects.create(
                    user=request.user,
                    gym_client=gym_client,
                    name=name,
                    source=ClientProgram.SOURCE_MANUAL,
                    program_type=_program_type(plan),
                    program_days=_program_days(plan),
                    validity_days=validity,
                    generated_workout=mp.render_workout_text(plan) if plan['days'] else None,
                    generated_meal_plan=mp.render_meal_text(plan),
                    manual_plan=plan,
                    tokens_consumed=charged,
                    **profile
                )
                for usage, tokens in usages:
                    _record_ai(program, request.user, usage, tokens)
                if usages:
                    program.save(update_fields=['ai_model_name', 'ai_input_tokens',
                                                'ai_output_tokens', 'ai_cost'])
        except Exception:
            logger.exception('ساختِ برنامهٔ دستی شکست خورد (کاربر %s)', request.user.phone_number)
            refund(charged, 'بازگشت توکن پس از خطای ساختِ برنامهٔ دستی')
            return Response(
                {'error': 'ذخیرهٔ برنامه ناموفق بود؛ توکنی کم نشد. دوباره تلاش کنید.'},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        if charged:
            parts = []
            if cost:
                parts.append('برنامه %d' % cost)
            if prompt_cost:
                parts.append('درخواستِ تغذیه %d' % prompt_cost)
            if calc_cost and charged - cost - prompt_cost > 0:
                parts.append('محاسبهٔ هوشمند %d' % calc_cost)
            LedgerEntry.record(
                LedgerEntry.TYPE_TOKEN_SPEND,
                user=request.user,
                tokens=-charged,
                reference='program#%s' % program.id,
                description='برنامهٔ دستیِ مربی (%s)%s' % (
                    name, (' — ' + '، '.join(parts)) if parts else ''),
            )

        logger.info('برنامهٔ دستی #%s برای %s ساخته شد (%s توکن)', program.id, name, charged)
        message = ('برنامه ساخته شد.' if charged == 0
                   else '%d توکن کسر شد و برنامه ساخته شد.' % charged)
        if warnings:
            message += ' ' + ' '.join(warnings)
        return Response({
            'program': ClientProgramSerializer(program).data,
            'manual_plan': program.manual_plan,
            'charged_tokens': charged,
            'was_free': charged == 0,
            'remaining_tokens': request.user.get_effective_token_balance(),
            'athlete': {'id': gym_client.id, 'name': gym_client.name,
                        'created': created_profile} if gym_client else None,
            'warnings': warnings,
            'message': message,
            'quota': dict(mp.quota_state(request.user, gym_client, name),
                          access=reason, days_left=days_left),
        }, status=status.HTTP_201_CREATED)


class ManualProgramDetailView(APIView):
    """خواندن و ویرایشِ برنامهٔ دستی. ویرایش رایگان است."""
    permission_classes = [IsAuthenticated]

    def _get(self, request, program_id):
        """برنامهٔ دستیِ خودِ کاربر با شناسهٔ program_id یا None."""
        return ClientProgram.objects.filter(
            pk=program_id, user=request.user, source=ClientProgram.SOURCE_MANUAL
        ).first()

    def get(self, request, program_id):
        """جزئیاتِ برنامهٔ دستی (جلسه‌ها، روزهای غذایی، آیتم‌ها)."""
        program = self._get(request, program_id)
        if program is None:
            return Response({'error': 'برنامهٔ دستی پیدا نشد.'}, status=status.HTTP_404_NOT_FOUND)
        return Response({
            'program': ClientProgramSerializer(program).data,
            'manual_plan': program.manual_plan,
        })

    def patch(self, request, program_id):
        """ویرایشِ برنامهٔ دستی: متن/جلسه‌ها/غذا/اعتبار را به‌روز و PDF را دوباره می‌سازد."""
        program = self._get(request, program_id)
        if program is None:
            return Response({'error': 'برنامهٔ دستی پیدا نشد.'}, status=status.HTTP_404_NOT_FOUND)

        data = request.data
        stored = program.manual_plan or {}
        payload = dict(data)
        # ویرایشِ جزئی: بخش‌هایی که نیامده‌اند سرِ جایشان می‌مانند
        for key in ('days', 'notes', 'meal_text', 'meal_sections', 'meal_days',
                    'supplements', 'medications', 'nutrition_totals'):
            if key not in payload:
                payload[key] = stored.get(key)
        payload.pop('nutrition_prompt', None)   # ویرایش هوش مصنوعی صدا نمی‌زند

        try:
            profile = _profile_payload(data)
            plan = mp.clean_plan(payload, library_names=_library_names())
            validity = mp.clean_validity(data['validity_days']) if 'validity_days' in data else program.validity_days
        except ValueError as exc:
            return Response({'error': str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        new_name = mp.norm_name(data.get('name'))
        if new_name:
            program.name = new_name
        for field, value in profile.items():
            setattr(program, field, value)
        program.manual_plan = plan
        program.validity_days = validity
        program.program_days = _program_days(plan)
        program.program_type = _program_type(plan)
        program.generated_workout = mp.render_workout_text(plan) if plan['days'] else None
        program.generated_meal_plan = mp.render_meal_text(plan)
        program.save()

        return Response({
            'program': ClientProgramSerializer(program).data,
            'manual_plan': program.manual_plan,
            'charged_tokens': 0,
            'message': 'ویرایش ذخیره شد (رایگان — چیزی از توکن کم نشد).',
        })
