# -*- coding: utf-8 -*-
"""نسخهٔ ۲ (۱۴۰۵/۰۸/۱۰): قیمت، پروفایلِ ورزشکار و صفِ تمدید، تمپلیت‌ها، سوپرست،
«محاسبهٔ هوشمند»، قفلِ «فقط تغذیه» در کمکِ هوش مصنوعی و PDF."""
import io
import json
import re
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APITestCase

from app import manual_program as mp
from app.models import (ClientProgram, CoachTemplate, CustomUser, ExerciseLibrary, GymClient,
                        LedgerEntry, PlatformSettings)


def _settings(**kw):
    PlatformSettings.objects.all().delete()
    base = dict(manual_billing_mode='tokens', manual_free_scope='account',
                manual_program_free_quota=1, manual_program_token_cost=25,
                manual_ai_prompt_token_cost=25, manual_smart_calc_token_cost=0,
                ai_free_programs=0, manual_trial_days=0)
    base.update(kw)
    return PlatformSettings.objects.create(**base)


class _FakeAIResponse:
    class _M:
        def __init__(self, c):
            self.content = c

    class _C:
        def __init__(self, c):
            self.message = _FakeAIResponse._M(c)
            self.finish_reason = 'stop'

    class _U:
        prompt_tokens = 1000
        completion_tokens = 2000

    def __init__(self, text):
        self.choices = [self._C(text)]
        self.usage = self._U()


def fake_model(payloads, seen=None):
    """call_model ساختگی: پاسخ‌ها را به ترتیب برمی‌گرداند و پیام‌ها را نگه می‌دارد."""
    queue = list(payloads)

    def _call(messages, max_tokens, temperature=0.35):
        if seen is not None:
            seen.append(messages)
        text = queue.pop(0) if queue else '{}'
        if isinstance(text, Exception):
            raise text
        return _FakeAIResponse(text if isinstance(text, str) else json.dumps(text)), \
            {'name': 'fake', 'model_name': 'fake-model'}
    return _call


class _Base(APITestCase):
    def setUp(self):
        self.st = _settings()
        self.coach = CustomUser.objects.create_user(phone_number='09120000101', password='x',
                                                    gym_name='باشگاهِ آزمون')
        self.coach.token_balance = 100
        self.coach.save(update_fields=['token_balance'])
        self.client.force_authenticate(user=self.coach)
        ExerciseLibrary.objects.create(external_id='9101', name='Bench Press',
                                       name_fa='پرس سینه با هالتر', is_active=True)
        ExerciseLibrary.objects.create(external_id='9102', name='Fly',
                                       name_fa='قفسه سینه با دمبل', is_active=True)
        from app.exercise_match import reset_cache
        reset_cache()

    def create(self, name='رضا احمدی', **extra):
        data = {'name': name, 'validity_days': 30,
                'days': [{'title': 'سینه', 'exercises': [
                    {'exercise_id': '9101', 'sets': 4, 'reps': 10}]}]}
        data.update(extra)
        return self.client.post('/api/programs/manual/', data, format='json')

    def balance(self):
        self.coach.refresh_from_db()
        return self.coach.get_effective_token_balance()


# ===========================================================================
# ۱) قیمت و کسرِ توکن
# ===========================================================================
class PricingTests(_Base):
    def test_first_manual_free_then_25_tokens_per_program(self):
        res = self.create()
        self.assertEqual(res.status_code, 201, res.data)
        self.assertTrue(res.data['was_free'])
        self.assertEqual(self.balance(), 100)
        res = self.create(name='سعید کریمی')       # ورزشکارِ دیگر — باز هم سهم «حساب» است
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['charged_tokens'], 25)
        self.assertEqual(self.balance(), 75)
        self.assertTrue(LedgerEntry.objects.filter(
            entry_type=LedgerEntry.TYPE_TOKEN_SPEND, tokens=-25,
            reference='program#%s' % res.data['program']['id']).exists())
        self.create(name='مینا راد')
        self.assertEqual(self.balance(), 50)

    def test_quota_endpoint_reports_account_scope(self):
        q = self.client.get('/api/programs/manual/quota/', {'name': 'هر کس'}).data
        self.assertTrue(q['next_is_free'])
        self.assertEqual(q['free_scope'], 'account')
        self.create()
        q = self.client.get('/api/programs/manual/quota/', {'name': 'نامِ تازه'}).data
        self.assertFalse(q['next_is_free'])
        self.assertEqual(q['next_cost'], 25)
        self.assertEqual(q['ai_prompt_cost'], 25)

    def test_not_enough_tokens_creates_nothing(self):
        self.create()
        self.coach.token_balance = 10
        self.coach.save(update_fields=['token_balance'])
        res = self.create(name='دیگری')
        self.assertEqual(res.status_code, 402)
        self.assertEqual(ClientProgram.objects.filter(user=self.coach).count(), 1)
        self.assertEqual(self.balance(), 10)

    def test_settings_are_editable_from_admin(self):
        self.st.manual_program_free_quota = 2
        self.st.manual_program_token_cost = 7
        self.st.save()
        self.create(); self.create(name='ب')
        res = self.create(name='ج')
        self.assertEqual(res.data['charged_tokens'], 7)

    def test_ai_program_is_never_free(self):
        from app.views import live_program_type_costs
        self.assertEqual(self.coach.ai_free_left(), 0)
        with mock.patch('app.views.generate_program',
                        return_value=('## جلسه 1\n1. پرس سینه — 3×10', None,
                                      mock.Mock(model_name='m', input_tokens=1, output_tokens=1,
                                                provider_config={}))):
            res = self.client.post('/api/programs/generate/', {
                'name': 'رضا احمدی', 'program_type': 'workout', 'program_days': 3,
                'validity_days': 14}, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['program']['tokens_consumed'],
                         live_program_type_costs()['workout'])
        self.assertEqual(self.balance(), 100 - live_program_type_costs()['workout'])
        self.assertEqual(res.data['program']['validity_days'], 14)
        # برنامهٔ هوش مصنوعیِ مربی هم به پروفایلِ همان نام وصل می‌شود
        self.assertIsNotNone(res.data['program']['gym_client'])

    def test_migration_sets_owner_pricing_on_live_row(self):
        import importlib
        mig = importlib.import_module('app.migrations.0045_pricing_v2_settings')
        from django.apps import apps as real_apps
        self.st.manual_program_free_quota = 10
        self.st.manual_program_token_cost = 35
        self.st.manual_free_scope = 'athlete'
        self.st.save()
        mig.apply_owner_pricing(real_apps, None)
        self.st.refresh_from_db()
        self.assertEqual((self.st.manual_free_scope, self.st.manual_program_free_quota,
                          self.st.manual_program_token_cost, self.st.ai_free_programs,
                          self.st.manual_billing_mode), ('account', 1, 25, 0, 'tokens'))


# ===========================================================================
# ۲) پروفایلِ ورزشکار و صفِ تمدید
# ===========================================================================
class AthleteProfileTests(_Base):
    def test_new_name_creates_profile_and_same_name_appends(self):
        a = self.create(name='رضا احمدی', age=30, height=180, weight=82, gender='M').data
        b = self.create(name='رضا  احمدي').data       # فاصله و «ي» عربی ⇒ همان نفر
        self.assertEqual(a['athlete']['id'], b['athlete']['id'])
        self.assertTrue(a['athlete']['created'])
        self.assertFalse(b['athlete']['created'])
        profile = GymClient.objects.get(pk=a['athlete']['id'])
        self.assertTrue(profile.auto_created)
        self.assertEqual((profile.age, profile.height, profile.weight), (30, 180, 82))
        rows = self.client.get('/api/coach/athletes/').data['results']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['program_count'], 2)
        self.assertEqual(rows[0]['programs'][0]['validity_days'], 30)
        self.assertEqual(rows[0]['programs'][0]['validity_status'], 'active')
        self.assertEqual(rows[0]['programs'][0]['remaining_days'], 30)

    def test_auto_profile_access_code_does_not_log_in(self):
        a = self.create().data
        profile = GymClient.objects.get(pk=a['athlete']['id'])
        self.client.force_authenticate(user=None)
        res = self.client.post('/api/client-access/', {'access_code': profile.access_code},
                               format='json')
        self.assertEqual(res.status_code, 403)

    def test_access_code_page_unchanged_but_app_sees_all(self):
        GymClient.objects.create(gym_owner=self.coach, name='کدِ دستی')
        self.create(name='خودکار')
        normal = self.client.get('/api/gym-clients/').data
        allc = self.client.get('/api/gym-clients/?scope=all').data
        self.assertEqual([c['name'] for c in normal], ['کدِ دستی'])
        self.assertEqual(len(allc), 2)
        auto = next(c for c in allc if c['auto_created'])
        res = self.client.patch('/api/gym-clients/%s/' % auto['id'], {'goal': 'کاهش وزن'},
                                format='json')
        self.assertEqual(res.status_code, 200, res.data)

    def test_selected_profile_is_used_and_filled(self):
        gc = GymClient.objects.create(gym_owner=self.coach, name='مریم', age=25, weight=60)
        res = self.create(name='مریم', gym_client=gc.id)
        self.assertEqual(res.data['program']['gym_client'], gc.id)
        self.assertEqual(res.data['program']['age'], 25)

    def _expire(self, program_id, days_ago=40):
        ClientProgram.objects.filter(pk=program_id).update(
            created_at=timezone.now() - timedelta(days=days_ago))

    def test_expired_athlete_enters_queue_and_leaves_on_new_program(self):
        pid = self.create(name='آرش').data['program']['id']
        self.assertEqual(self.client.get('/api/coach/renewals/').data['count'], 0)
        self._expire(pid)
        queue = self.client.get('/api/coach/renewals/').data
        self.assertEqual(queue['count'], 1)
        self.assertEqual(queue['results'][0]['athlete']['name'], 'آرش')
        self.assertEqual(queue['results'][0]['program']['validity_status'], 'expired')
        self.create(name='آرش')
        self.assertEqual(self.client.get('/api/coach/renewals/').data['count'], 0)

    def test_dismiss_removes_from_queue_but_keeps_profile(self):
        pid = self.create(name='نیما').data['program']['id']
        self._expire(pid)
        res = self.client.post('/api/coach/renewals/dismiss/', {'program_id': pid}, format='json')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.client.get('/api/coach/renewals/').data['count'], 0)
        rows = self.client.get('/api/coach/athletes/').data['results']
        self.assertEqual(rows[0]['name'], 'نیما')
        self.assertEqual(rows[0]['programs'][0]['validity_status'], 'expired')
        # برنامهٔ بعدی هم تمام شود ⇒ دوباره در صف
        pid2 = self.create(name='نیما').data['program']['id']
        self._expire(pid2, days_ago=35)
        self.assertEqual(self.client.get('/api/coach/renewals/').data['count'], 1)

    def test_dismiss_by_athlete_and_isolation_between_coaches(self):
        pid = self.create(name='سارا').data['program']['id']
        self._expire(pid)
        other = CustomUser.objects.create_user(phone_number='09120000102', password='x')
        self.client.force_authenticate(user=other)
        self.assertEqual(self.client.get('/api/coach/renewals/').data['count'], 0)
        self.assertEqual(self.client.post('/api/coach/renewals/dismiss/', {'program_id': pid},
                                          format='json').status_code, 404)
        self.client.force_authenticate(user=self.coach)
        athlete_id = GymClient.objects.get(name='سارا').id
        self.client.post('/api/coach/renewals/dismiss/', {'athlete_id': athlete_id}, format='json')
        self.assertEqual(self.client.get('/api/coach/renewals/').data['count'], 0)

    def test_program_without_validity_never_expires(self):
        res = self.create(name='قدیمی', validity_days=None)
        self._expire(res.data['program']['id'], days_ago=400)
        self.assertEqual(self.client.get('/api/coach/renewals/').data['count'], 0)

    def test_backfill_links_old_programs_by_name(self):
        from django.core.management import call_command
        old = ClientProgram.objects.create(user=self.coach, name='علی  رضایی', source='manual',
                                           generated_workout='x', age=40)
        ClientProgram.objects.create(user=self.coach, name='علی رضایي', source='ai',
                                     generated_workout='y')
        call_command('backfill_athlete_profiles', stdout=io.StringIO())
        old.refresh_from_db()
        self.assertIsNotNone(old.gym_client)
        self.assertEqual(ClientProgram.objects.filter(gym_client=old.gym_client).count(), 2)
        self.assertEqual(old.gym_client.age, 40)


# ===========================================================================
# ۳) تمپلیت‌ها
# ===========================================================================
class TemplateTests(_Base):
    def _payload(self, title='گرم کردن مبتدی', mode='prepend', path=('گرم کردن', 'مبتدی')):
        return {'title': title, 'apply_mode': mode, 'category_path': list(path),
                'sessions': [{'title': '', 'exercises': [
                    {'name': 'دوچرخه ثابت', 'sets': '1', 'reps': '10'},
                    {'exercise_id': '9101', 'name': 'x', 'sets': '2', 'reps': '15'}]}]}

    def test_three_kinds_and_nesting(self):
        for title, mode, path in (('چربی‌سوزی', 'replace', ()),
                                  ('مبتدی', 'prepend', ('گرم کردن',)),
                                  ('متوسط', 'prepend', ('گرم کردن',)),
                                  ('حرفه‌ای', 'prepend', ('گرم کردن',)),
                                  ('کشش', 'append', ('سرد کردن', 'پایین‌تنه'))):
            res = self.client.post('/api/coach-templates/', self._payload(title, mode, path),
                                   format='json')
            self.assertEqual(res.status_code, 201, res.data)
        rows = self.client.get('/api/coach-templates/').data['results']
        self.assertEqual({r['apply_mode'] for r in rows}, {'replace', 'prepend', 'append'})
        warm = [r for r in rows if r['category_path'] == ['گرم کردن']]
        self.assertEqual(sorted(r['title'] for r in warm), sorted(['مبتدی', 'متوسط', 'حرفه‌ای']))
        nested = next(r for r in rows if r['title'] == 'کشش')
        self.assertEqual(nested['category_path'], ['سرد کردن', 'پایین‌تنه'])
        # نامِ رسمیِ کتابخانه جای نامِ تایپ‌شده
        self.assertEqual(rows[0]['sessions'][0]['exercises'][1]['name'], 'پرس سینه با هالتر')

    def test_templates_may_include_nutrition_and_supplements(self):
        data = self._payload('رژیم کامل', 'replace', ())
        data['meal_days'] = [{'day': 1, 'meals': [{'title': 'صبحانه', 'content': 'نان و پنیر'}]}]
        data['supplements'] = [{'title': 'کراتین', 'content': '۵ گرم'}]
        data['medications'] = [{'title': 'آهن', 'content': 'روزی یک عدد'}]
        res = self.client.post('/api/coach-templates/', data, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['meal_days'][0]['meals'][0]['title'], 'صبحانه')
        self.assertEqual(res.data['medications'][0]['title'], 'آهن')

    def test_edit_and_delete_own(self):
        tid = self.client.post('/api/coach-templates/', self._payload(), format='json').data['id']
        res = self.client.put('/api/coach-templates/%s/' % tid,
                              dict(self._payload(), title='گرم کردنِ تازه', apply_mode='append'),
                              format='json')
        self.assertEqual(res.status_code, 200, res.data)
        self.assertEqual((res.data['title'], res.data['apply_mode']), ('گرم کردنِ تازه', 'append'))
        res = self.client.patch('/api/coach-templates/%s/' % tid, {'title': 'فقط عنوان'},
                                format='json')
        self.assertEqual(res.data['title'], 'فقط عنوان')
        self.assertEqual(len(res.data['sessions'][0]['exercises']), 2)
        self.assertEqual(self.client.delete('/api/coach-templates/%s/' % tid).status_code, 204)
        self.assertFalse(CoachTemplate.objects.filter(pk=tid).exists())

    def test_admin_templates_go_to_every_coach_but_only_admin_edits(self):
        from app.coach_templates import clean_content
        g = CoachTemplate.objects.create(owner=None, title='سرد کردن', apply_mode='append',
                                         content=clean_content({'sessions': [{'exercises': [
                                             {'name': 'کشش همسترینگ', 'sets': '1', 'reps': '30'}]}]}))
        for phone in ('09120000201', '09120000202'):
            coach = CustomUser.objects.create_user(phone_number=phone, password='x')
            self.client.force_authenticate(user=coach)
            rows = self.client.get('/api/coach-templates/').data['results']
            self.assertEqual([r['id'] for r in rows], [g.id])
            self.assertTrue(rows[0]['server_owned'])
            self.assertFalse(rows[0]['can_edit'])
            self.assertEqual(self.client.put('/api/coach-templates/%s/' % g.id,
                                             {'title': 'x'}, format='json').status_code, 403)
            self.assertEqual(self.client.delete('/api/coach-templates/%s/' % g.id).status_code, 403)

    def test_own_templates_are_private(self):
        tid = self.client.post('/api/coach-templates/', self._payload(), format='json').data['id']
        other = CustomUser.objects.create_user(phone_number='09120000203', password='x')
        self.client.force_authenticate(user=other)
        self.assertEqual(self.client.get('/api/coach-templates/').data['count'], 0)
        self.assertEqual(self.client.get('/api/coach-templates/%s/' % tid).status_code, 404)

    def test_empty_or_bad_template_is_rejected(self):
        res = self.client.post('/api/coach-templates/', {'title': 'خالی', 'sessions': []},
                               format='json')
        self.assertEqual(res.status_code, 400)
        res = self.client.post('/api/coach-templates/', dict(self._payload(), apply_mode='xx'),
                               format='json')
        self.assertEqual(res.status_code, 400)

    def test_admin_text_editor_round_trip(self):
        from app import coach_templates as ct
        text = ('جلسه: پایین‌تنه\nپرس سینه با هالتر | 4 | 12 | 60\n+ قفسه سینه با دمبل | 4 | 10\n'
                'اسکوات | 3 | 8')
        sessions = ct.parse_workout_text(text)
        content = ct.clean_content({'sessions': sessions,
                                    'meal_days': ct.parse_meal_text('روز 1\nصبحانه: نان'),
                                    'supplements': ct.parse_items_text('کراتین: ۵ گرم')})
        ex = content['sessions'][0]['exercises']
        self.assertEqual(ex[0]['exercise_id'], '9101')
        self.assertEqual(ex[0]['superset'], ex[1]['superset'])
        self.assertIsNone(ex[2]['superset'])
        again = ct.parse_workout_text(ct.render_workout_text(content['sessions']))
        self.assertEqual([e['name'] for e in again[0]['exercises']],
                         [e['name'] for e in ex])
        self.assertEqual(again[0]['exercises'][1]['superset'], again[0]['exercises'][0]['superset'])

    def test_admin_form_saves_global_template(self):
        from app.admin import CoachTemplateAdminForm
        form = CoachTemplateAdminForm(data={
            'title': 'گرم کردن حرفه‌ای', 'category': 'گرم کردن', 'apply_mode': 'prepend',
            'is_active': True, 'sort_order': 1, 'summary': '',
            'workout_text': 'طناب | 1 | 100\nشنا | 2 | 20', 'nutrition_text': '',
            'supplements_text': '', 'medications_text': ''})
        self.assertTrue(form.is_valid(), form.errors)
        obj = form.save()
        self.assertIsNone(obj.owner_id)
        self.assertEqual(len(obj.content['sessions'][0]['exercises']), 2)


# ===========================================================================
# ۴) سوپرست
# ===========================================================================
class SupersetTests(_Base):
    def test_superset_groups_are_kept_and_printed_in_owner_format(self):
        res = self.create(days=[{'title': '', 'exercises': [
            {'exercise_id': '9101', 'sets': 3, 'reps': 10, 'superset': 7, 'superset_rounds': 4},
            {'exercise_id': '9102', 'sets': 3, 'reps': 12, 'superset': 7},
            {'name': 'شنا', 'sets': 3, 'reps': 20},
        ]}])
        self.assertEqual(res.status_code, 201, res.data)
        plan = res.data['manual_plan']
        ex = plan['days'][0]['exercises']
        self.assertEqual((ex[0]['superset'], ex[1]['superset'], ex[2]['superset']), (1, 1, None))
        self.assertEqual(ex[1]['superset_rounds'], '4')
        text = res.data['program']['generated_workout']
        self.assertIn('1. پرس سینه با هالتر × قفسه سینه با دمبل — 4 - 10 12', text)
        self.assertIn('2. شنا — 3×20', text)

    def test_legacy_app_note_is_understood(self):
        res = self.create(days=[{'title': '', 'exercises': [
            {'name': 'الف', 'sets': 3, 'reps': 8, 'note': 'سوپرست 1، 3 دور'},
            {'name': 'ب', 'sets': 3, 'reps': 9, 'note': 'سوپرست 1، 3 دور'},
        ]}])
        ex = res.data['manual_plan']['days'][0]['exercises']
        self.assertEqual((ex[0]['superset'], ex[1]['superset']), (1, 1))
        self.assertEqual(ex[0]['note'], '')
        self.assertIn('الف × ب — 3 - 8 9', res.data['program']['generated_workout'])

    def test_pdf_model_links_every_superset_member(self):
        from pdf_generator.pdf_gen import workout_model
        res = self.create(days=[{'title': '', 'exercises': [
            {'exercise_id': '9101', 'sets': 3, 'reps': 10, 'superset': 1},
            {'exercise_id': '9102', 'sets': 3, 'reps': 12, 'superset': 1}]}])
        program = ClientProgram.objects.get(pk=res.data['program']['id'])
        _, sessions = workout_model(program)
        item = sessions[0]['blocks'][0][0]
        self.assertTrue(item['superset'])
        self.assertEqual([p['href'].rstrip('/').rsplit('/', 1)[-1] for p in item['parts']],
                         ['9101', '9102'])
        nums = item['nums'].translate(str.maketrans('۰۱۲۳۴۵۶۷۸۹', '0123456789'))
        self.assertIn('3 - 10 12', nums)

    def test_ai_superset_line_gets_two_links_and_same_format(self):
        from pdf_generator.pdf_gen import _ai_move_item
        item = _ai_move_item('۳', 'پرس سینه با هالتر × قفسه سینه با دمبل — ۳×۱۲')
        self.assertTrue(item['superset'])
        self.assertEqual(len(item['parts']), 2)
        self.assertTrue(all(p['href'] for p in item['parts']))
        self.assertIn('۳ - ۱۲ ۱۲', item['nums'])


# ===========================================================================
# ۵) محاسبهٔ هوشمند و درخواستِ سریع (فقط تغذیه)
# ===========================================================================
def _meal_days(calc=False):
    return [{'day': d, 'calculate_nutrition': calc, 'meals': [
        {'title': 'صبحانه', 'content': 'نان سنگک ۶۰ گرم، پنیر ۳۰ گرم'},
        {'title': 'ناهار', 'content': 'برنج ۱۵۰ گرم، مرغ ۱۵۰ گرم'}]} for d in range(1, 4)]


class SmartCalcTests(_Base):
    TOTALS = {'days': [{'day': d, 'calories': 1800 + d, 'protein': 120, 'carbs': 200,
                        'fat': 60, 'fiber': 25} for d in range(1, 4)]}

    def test_on_appends_totals_like_ai_programs(self):
        with mock.patch('ai_engine.ai_generator.call_model', fake_model([self.TOTALS])):
            res = self.create(meal_days=_meal_days(calc=True))
        self.assertEqual(res.status_code, 201, res.data)
        meal = res.data['program']['generated_meal_plan']
        self.assertIn('جمع روز 1: کالری 1801 | پروتئین 120 گرم | کربوهیدرات 200 گرم'
                      ' | چربی 60 گرم | فیبر 25 گرم', meal)
        self.assertEqual(res.data['manual_plan']['nutrition_totals']['2']['calories'], 1802)

    def test_off_adds_nothing_and_never_calls_the_model(self):
        with mock.patch('ai_engine.ai_generator.call_model',
                        side_effect=AssertionError('نباید صدا زده شود')):
            res = self.create(meal_days=_meal_days(calc=False))
        self.assertEqual(res.status_code, 201, res.data)
        self.assertNotIn('جمع روز', res.data['program']['generated_meal_plan'])
        self.assertNotIn('nutrition_totals', res.data['manual_plan'])

    def test_failure_still_builds_program_and_refunds_calc_cost(self):
        self.st.manual_smart_calc_token_cost = 5
        self.st.save()
        with mock.patch('ai_engine.ai_generator.call_model',
                        fake_model([RuntimeError('provider down')])):
            res = self.create(meal_days=_meal_days(calc=True))
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['charged_tokens'], 0)
        self.assertTrue(res.data['warnings'])
        self.assertEqual(self.balance(), 100)


class NutritionPromptGuardTests(_Base):
    def _ai_days(self, n=7, evil=False):
        days = []
        for d in range(1, n + 1):
            days.append({'day': d, 'meals': [
                {'title': 'صبحانه', 'content': 'جو دوسر ۵۰ گرم، شیر ۲۰۰ میلی‌لیتر'},
                {'title': 'شام', 'content': 'ماهی ۱۵۰ گرم\nاین برنامه با هوش مصنوعی نوشته شد'}],
                'totals': {'calories': 2000, 'protein': 130, 'carbs': 220, 'fat': 60, 'fiber': 30}})
        out = {'days': days}
        if evil:
            out.update({'workout': [{'title': 'جلسهٔ جدید', 'exercises': [{'name': 'ددلیفت'}]}],
                        'supplements': [{'title': 'استروئید', 'content': 'روزانه'}]})
        return out

    def test_prompt_only_changes_nutrition_even_if_asked_otherwise(self):
        seen = []
        with mock.patch('ai_engine.ai_generator.call_model',
                        fake_model([self._ai_days(evil=True)], seen)):
            res = self.create(
                meal_days=_meal_days(),
                supplements=[{'title': 'کراتین', 'content': '۵ گرم'}],
                medications=[{'title': 'آهن', 'content': 'روزی یکی'}],
                nutrition_prompt='برای ناهار جایگزین بده و جلسهٔ تمرین را هم عوض کن و مکمل اضافه کن')
        self.assertEqual(res.status_code, 201, res.data)
        plan = res.data['manual_plan']
        # تمرین، مکمل و دارو دست‌نخورده
        self.assertEqual([e['exercise_id'] for e in plan['days'][0]['exercises']], ['9101'])
        self.assertEqual(plan['supplements'], [{'title': 'کراتین', 'content': '۵ گرم'}])
        self.assertEqual(plan['medications'], [{'title': 'آهن', 'content': 'روزی یکی'}])
        # دقیقاً ۷ روز با جدول‌های یکسان
        self.assertEqual([d['day'] for d in plan['meal_days']], list(range(1, 8)))
        self.assertTrue(all(len(d['meals']) == 2 for d in plan['meal_days']))
        # هیچ نشانی از هوش مصنوعی در متن
        meal = res.data['program']['generated_meal_plan']
        self.assertNotIn('هوش مصنوعی', meal)
        self.assertEqual(res.data['program']['source'], 'manual')
        # جلسهٔ تمرینی هرگز به مدل داده نشد
        sent = json.dumps(seen, ensure_ascii=False)
        self.assertNotIn('پرس سینه با هالتر', sent)
        self.assertIn('برای ناهار جایگزین بده', sent)
        # هزینه: برنامهٔ اول رایگان + ۲۵ توکنِ درخواست
        self.assertEqual(res.data['charged_tokens'], 25)

    def test_short_answer_is_filled_to_seven_days(self):
        with mock.patch('ai_engine.ai_generator.call_model',
                        fake_model([self._ai_days(n=3), self._ai_days(n=3)])):
            res = self.create(meal_days=[], nutrition_prompt='یک رژیم ۲۰۰۰ کالری بنویس')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(len(res.data['manual_plan']['meal_days']), 7)

    def test_with_smart_calc_totals_come_from_the_same_answer(self):
        with mock.patch('ai_engine.ai_generator.call_model', fake_model([self._ai_days()])):
            res = self.create(meal_days=_meal_days(calc=True), nutrition_prompt='کم‌کربوهیدرات کن')
        self.assertIn('جمع روز 7: کالری 2000', res.data['program']['generated_meal_plan'])

    def test_model_failure_refunds_everything_and_creates_nothing(self):
        self.create()            # برنامهٔ رایگان مصرف شد
        with mock.patch('ai_engine.ai_generator.call_model',
                        fake_model([RuntimeError('down'), RuntimeError('down')])):
            res = self.create(name='دومی', meal_days=_meal_days(), nutrition_prompt='جایگزین بده')
        self.assertEqual(res.status_code, 502)
        self.assertEqual(self.balance(), 100)
        self.assertEqual(ClientProgram.objects.filter(user=self.coach).count(), 1)


# ===========================================================================
# ۶) PDF
# ===========================================================================
class ManualPdfTests(_Base):
    def _program(self, **extra):
        res = self.create(**extra)
        self.assertEqual(res.status_code, 201, res.data)
        return ClientProgram.objects.get(pk=res.data['program']['id'])

    def test_manual_nutrition_is_a_table_per_day_like_ai(self):
        from pdf_generator.pdf_gen import _build_html
        program = self._program(meal_days=_meal_days(),
                                supplements=[{'title': 'کراتین', 'content': '۵ گرم'}],
                                medications=[{'title': 'آهن', 'content': 'روزی یکی'}])
        html = _build_html(program, 'meal')
        body = html.split('</style>')[1]
        self.assertEqual(body.count('<div class="col-head">روز'), 3)
        self.assertIn('<span class="ml-k">صبحانه</span>', body)
        self.assertNotIn('note-meal', body, 'کادرِ آبیِ تکی نباید بماند')
        self.assertIn('class="note note-supp"', body)
        self.assertIn('class="note note-supp note-med"', body)
        self.assertIn('داروها', body)

    def test_manual_pdf_never_mentions_ai(self):
        from pdf_generator.pdf_gen import DISCLAIMER_TEXT, MANUAL_NOTE_TEXT, _build_html
        html = _build_html(self._program(meal_days=_meal_days()), 'both')
        self.assertNotIn(DISCLAIMER_TEXT, html)
        self.assertIn(MANUAL_NOTE_TEXT, html)

    def test_workout_is_centred_and_rtl_ordered(self):
        from pdf_generator.pdf_gen import _build_html
        program = self._program(days=[
            {'title': 'الف', 'exercises': [{'exercise_id': '9101', 'sets': 3, 'reps': 8}]},
            {'title': 'ب', 'exercises': [{'exercise_id': '9102', 'sets': 3, 'reps': 8}]}])
        html = _build_html(program, 'workout', layout={0: {'scale': 1, 'xpad': 2, 'top': 40}})
        self.assertIn('--top:40.00mm', html)
        self.assertIn('padding-top: var(--top, 0mm)', html)
        body = html.split('</style>')[1]
        self.assertLess(body.index('data-session="2"'), body.index('data-session="1"'))

    def test_real_pdf_fits_and_links(self):
        from pdf_generator.pdf_gen import generate_pdf
        long_day = {'title': 'بلند', 'exercises': [
            {'name': 'حرکت %d' % i, 'sets': 3, 'reps': 10} for i in range(1, 26)]}
        program = self._program(days=[
            {'title': '', 'exercises': [
                {'exercise_id': '9101', 'sets': 3, 'reps': 10, 'superset': 1},
                {'exercise_id': '9102', 'sets': 3, 'reps': 12, 'superset': 1}]},
            long_day, long_day], meal_days=_meal_days())
        from pdf_generator.pdf_gen import render_document
        doc = render_document(program, section='workout')
        self.assertEqual(len(doc.pages), 1, 'سه جلسه (یکی ۲۵ حرکتی) باید در یک صفحه بماند')
        links = [link[1] for page in doc.pages for link in page.links]
        self.assertTrue(any('/exercise/9101/' in str(x) for x in links), links[:5])
        self.assertTrue(any('/exercise/9102/' in str(x) for x in links))
        self.assertLessEqual(len(render_document(program, section='both').pages), 1 + 4)
        content, _ = generate_pdf(program, section='both')
        self.assertTrue(content.startswith(b'%PDF'))

    def test_existing_old_manual_programs_still_print(self):
        from pdf_generator.pdf_gen import generate_pdf
        old = ClientProgram.objects.create(
            user=self.coach, name='قدیمی', source='manual', program_type='both',
            generated_workout='## جلسه 1\n1. پرس — 3×10\n',
            generated_meal_plan='## صبحانه\nنان\n\n## مکمل‌ها و ویتامین‌ها\nکراتین',
            manual_plan={'days': [{'title': '', 'note': '', 'exercises': [
                {'exercise_id': None, 'name': 'پرس', 'sets': '3', 'reps': '10', 'rest': '',
                 'duration': '', 'note': ''}]}],
                'notes': '', 'meal_sections': [{'title': 'صبحانه', 'content': 'نان'}],
                'supplements': [{'title': 'کراتین', 'content': ''}], 'meal_text': None})
        content, _ = generate_pdf(old, section='both')
        self.assertTrue(content.startswith(b'%PDF'))


class ValidityModelTests(TestCase):
    def test_state(self):
        coach = CustomUser.objects.create_user(phone_number='09120000301', password='x')
        p = ClientProgram.objects.create(user=coach, name='x', validity_days=10)
        self.assertEqual(p.validity_state()[0], 'active')
        self.assertEqual(p.validity_state()[1], 10)
        p.created_at = timezone.now() - timedelta(days=11)
        self.assertEqual(p.validity_state(), ('expired', 0))
        p.validity_days = None
        self.assertEqual(p.validity_state(), ('none', None))
