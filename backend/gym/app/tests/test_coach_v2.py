# -*- coding: utf-8 -*-
"""آزمون‌های نسخهٔ ۲ (۱۴۰۵/۰۸/۱۰): قیمت، پروفایلِ ورزشکار و صفِ تمدید، تمپلیت‌ها، سوپرست، «محاسبهٔ هوشمند»، قفلِ «فقط تغذیه» در کمکِ هوش مصنوعی و PDF."""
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
    """تنظیماتِ پلتفرم را پاک و با مقدارهای آزمایشی (و kw) دوباره می‌سازد."""
    PlatformSettings.objects.all().delete()
    base = dict(manual_billing_mode='tokens', manual_free_scope='account',
                manual_program_free_quota=1, manual_program_token_cost=25,
                manual_ai_prompt_token_cost=25, manual_smart_calc_token_cost=0,
                ai_free_programs=0, manual_trial_days=0)
    base.update(kw)
    return PlatformSettings.objects.create(**base)


class _FakeAIResponse:
    """پاسخِ ساختگیِ مدلِ AI."""
    class _M:
        """message ساختگی."""
        def __init__(self, c):
            """متن را نگه می‌دارد."""
            self.content = c

    class _C:
        """choice ساختگی."""
        def __init__(self, c):
            """message و finish_reason=stop را می‌سازد."""
            self.message = _FakeAIResponse._M(c)
            self.finish_reason = 'stop'

    class _U:
        """usage ساختگی (توکن‌های ثابت)."""
        prompt_tokens = 1000
        completion_tokens = 2000

    def __init__(self, text):
        """choices و usage را از متن می‌سازد."""
        self.choices = [self._C(text)]
        self.usage = self._U()


def fake_model(payloads, seen=None):
    """call_model ساختگی: پاسخ‌ها را به ترتیب برمی‌گرداند و پیام‌ها را نگه می‌دارد."""
    queue = list(payloads)

    def _call(messages, max_tokens, temperature=0.35, **kw):
        """جایگزینِ call_model: پیام‌ها را ثبت و پاسخِ بعدیِ صف (یا استثنا) را برمی‌گرداند."""
        if seen is not None:
            seen.append(messages)
        text = queue.pop(0) if queue else '{}'
        if isinstance(text, Exception):
            raise text
        return _FakeAIResponse(text if isinstance(text, str) else json.dumps(text)), \
            {'name': 'fake', 'model_name': 'fake-model'}
    return _call


class _Base(APITestCase):
    """پایهٔ آزمون‌ها: مربی، حرکتِ کتابخانه و تنظیمات."""
    def setUp(self):
        """مربی را وارد می‌کند و تنظیمات/کتابخانهٔ حرکت را می‌سازد."""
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
        """یک برنامهٔ دستی از طریقِ API می‌سازد (نام، اعتبار، یک جلسه)."""
        data = {'name': name, 'validity_days': 30,
                'days': [{'title': 'سینه', 'exercises': [
                    {'exercise_id': '9101', 'sets': 4, 'reps': 10}]}]}
        data.update(extra)
        return self.client.post('/api/programs/manual/', data, format='json')

    def balance(self):
        """موجودیِ مؤثرِ توکنِ مربی (بعد از refresh)."""
        self.coach.refresh_from_db()
        return self.coach.get_effective_token_balance()


# ===========================================================================
# ۱) قیمت و کسرِ توکن
# ===========================================================================
class PricingTests(_Base):
    """آزمونِ قیمت‌گذاریِ برنامهٔ دستی و AI."""
    def test_first_manual_free_then_25_tokens_per_program(self):
        """اولین برنامهٔ دستی رایگان و بعدی ۲۵ توکن است."""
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
        """endpoint سهمیه دامنهٔ «حساب» را گزارش می‌کند."""
        q = self.client.get('/api/programs/manual/quota/', {'name': 'هر کس'}).data
        self.assertTrue(q['next_is_free'])
        self.assertEqual(q['free_scope'], 'account')
        self.create()
        q = self.client.get('/api/programs/manual/quota/', {'name': 'نامِ تازه'}).data
        self.assertFalse(q['next_is_free'])
        self.assertEqual(q['next_cost'], 25)
        self.assertEqual(q['ai_prompt_cost'], 25)

    def test_not_enough_tokens_creates_nothing(self):
        """با توکنِ ناکافی چیزی ساخته نمی‌شود."""
        self.create()
        self.coach.token_balance = 10
        self.coach.save(update_fields=['token_balance'])
        res = self.create(name='دیگری')
        self.assertEqual(res.status_code, 402)
        self.assertEqual(ClientProgram.objects.filter(user=self.coach).count(), 1)
        self.assertEqual(self.balance(), 10)

    def test_settings_are_editable_from_admin(self):
        """قیمت‌ها از ادمین قابلِ تغییرند."""
        self.st.manual_program_free_quota = 2
        self.st.manual_program_token_cost = 7
        self.st.save()
        self.create(); self.create(name='ب')
        res = self.create(name='ج')
        self.assertEqual(res.data['charged_tokens'], 7)

    def test_ai_program_is_never_free(self):
        """برنامهٔ AI هرگز رایگان نیست."""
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
        """migration قیمتِ مالک را روی ردیفِ زنده می‌گذارد."""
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
    """آزمونِ پروفایلِ ورزشکار و صفِ تمدید."""
    def test_new_name_creates_profile_and_same_name_appends(self):
        """نامِ تازه پروفایل می‌سازد و همان نام به آن اضافه می‌شود."""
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
        """کدِ دسترسیِ پروفایلِ خودکار وارد نمی‌کند."""
        a = self.create().data
        profile = GymClient.objects.get(pk=a['athlete']['id'])
        self.client.force_authenticate(user=None)
        res = self.client.post('/api/client-access/', {'access_code': profile.access_code},
                               format='json')
        self.assertEqual(res.status_code, 403)

    def test_access_code_page_unchanged_but_app_sees_all(self):
        """صفحهٔ کدِ دسترسی تغییر نمی‌کند ولی اپ همه را می‌بیند."""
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
        """پروفایلِ انتخاب‌شده در ساختِ برنامه به‌کار می‌رود."""
        gc = GymClient.objects.create(gym_owner=self.coach, name='مریم', age=25, weight=60)
        res = self.create(name='مریم', gym_client=gc.id)
        self.assertEqual(res.data['program']['gym_client'], gc.id)
        self.assertEqual(res.data['program']['age'], 25)

    def _expire(self, program_id, days_ago=40):
        """برنامه را days_ago روز قدیمی می‌کند."""
        ClientProgram.objects.filter(pk=program_id).update(
            created_at=timezone.now() - timedelta(days=days_ago))

    def test_expired_athlete_enters_queue_and_leaves_on_new_program(self):
        """ورزشکارِ منقضی وارد صفِ تمدید و با برنامهٔ تازه از آن خارج می‌شود."""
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
        """رد کردن از صف بدونِ حذفِ پروفایل."""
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
        """رد کردن بر پایهٔ ورزشکار و جداییِ مربی‌ها."""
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
        """برنامهٔ بدونِ مدت هرگز منقضی نمی‌شود."""
        res = self.create(name='قدیمی', validity_days=None)
        self._expire(res.data['program']['id'], days_ago=400)
        self.assertEqual(self.client.get('/api/coach/renewals/').data['count'], 0)

    def test_backfill_links_old_programs_by_name(self):
        """backfill برنامه‌های قدیمی را با نام وصل می‌کند."""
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
    """آزمونِ تمپلیت‌های مربی."""
    def _payload(self, title='گرم کردن مبتدی', mode='prepend', path=('گرم کردن', 'مبتدی')):
        """بدنهٔ نمونهٔ یک تمپلیت (عنوان، حالت، مسیرِ دسته، جلسه)."""
        return {'title': title, 'apply_mode': mode, 'category_path': list(path),
                'sessions': [{'title': '', 'exercises': [
                    {'name': 'دوچرخه ثابت', 'sets': '1', 'reps': '10'},
                    {'exercise_id': '9101', 'name': 'x', 'sets': '2', 'reps': '15'}]}]}

    def test_three_kinds_and_nesting(self):
        """سه نوعِ تمپلیت و دسته‌بندیِ تودرتو."""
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
        """تمپلیت می‌تواند تغذیه و مکمل داشته باشد."""
        data = self._payload('رژیم کامل', 'replace', ())
        data['meal_days'] = [{'day': 1, 'meals': [{'title': 'صبحانه', 'content': 'نان و پنیر'}]}]
        data['supplements'] = [{'title': 'کراتین', 'content': '۵ گرم'}]
        data['medications'] = [{'title': 'آهن', 'content': 'روزی یک عدد'}]
        res = self.client.post('/api/coach-templates/', data, format='json')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual(res.data['meal_days'][0]['meals'][0]['title'], 'صبحانه')
        self.assertEqual(res.data['medications'][0]['title'], 'آهن')

    def test_edit_and_delete_own(self):
        """ویرایش و حذفِ تمپلیتِ خود."""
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
        """تمپلیتِ ادمین به همهٔ مربی‌ها می‌رسد ولی فقط ادمین ویرایشش می‌کند."""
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
        """تمپلیتِ شخصی خصوصی است."""
        tid = self.client.post('/api/coach-templates/', self._payload(), format='json').data['id']
        other = CustomUser.objects.create_user(phone_number='09120000203', password='x')
        self.client.force_authenticate(user=other)
        self.assertEqual(self.client.get('/api/coach-templates/').data['count'], 0)
        self.assertEqual(self.client.get('/api/coach-templates/%s/' % tid).status_code, 404)

    def test_empty_or_bad_template_is_rejected(self):
        """تمپلیتِ خالی/بد رد می‌شود."""
        res = self.client.post('/api/coach-templates/', {'title': 'خالی', 'sessions': []},
                               format='json')
        self.assertEqual(res.status_code, 400)
        res = self.client.post('/api/coach-templates/', dict(self._payload(), apply_mode='xx'),
                               format='json')
        self.assertEqual(res.status_code, 400)

    def test_admin_text_editor_round_trip(self):
        """ویرایشگرِ متنیِ ادمین رفت‌وبرگشت درست است."""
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
        """فرمِ ادمین تمپلیتِ عمومی را ذخیره می‌کند."""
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
    """آزمونِ سوپرست."""
    def test_superset_groups_are_kept_and_printed_in_owner_format(self):
        """گروهِ سوپرست حفظ و با قالبِ مالک چاپ می‌شود."""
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
        """یادداشتِ قدیمیِ اپ فهمیده می‌شود."""
        res = self.create(days=[{'title': '', 'exercises': [
            {'name': 'الف', 'sets': 3, 'reps': 8, 'note': 'سوپرست 1، 3 دور'},
            {'name': 'ب', 'sets': 3, 'reps': 9, 'note': 'سوپرست 1، 3 دور'},
        ]}])
        ex = res.data['manual_plan']['days'][0]['exercises']
        self.assertEqual((ex[0]['superset'], ex[1]['superset']), (1, 1))
        self.assertEqual(ex[0]['note'], '')
        self.assertIn('الف × ب — 3 - 8 9', res.data['program']['generated_workout'])

    def test_pdf_model_links_every_superset_member(self):
        """مدلِ PDF برای هر عضوِ سوپرست لینک دارد."""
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
        """خطِ سوپرستِ AI دو لینک و همان قالب را می‌گیرد."""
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
    """سه روزِ غذاییِ نمونه (با/بدونِ محاسبهٔ تغذیه)."""
    return [{'day': d, 'calculate_nutrition': calc, 'meals': [
        {'title': 'صبحانه', 'content': 'نان سنگک ۶۰ گرم، پنیر ۳۰ گرم'},
        {'title': 'ناهار', 'content': 'برنج ۱۵۰ گرم، مرغ ۱۵۰ گرم'}]} for d in range(1, 4)]


class SmartCalcTests(_Base):
    """آزمونِ «محاسبهٔ هوشمندِ تغذیه»."""
    TOTALS = {'days': [{'day': d, 'calories': 1800 + d, 'protein': 120, 'carbs': 200,
                        'fat': 60, 'fiber': 25} for d in range(1, 4)]}

    def test_on_appends_totals_like_ai_programs(self):
        """روشن، جمعِ روز را مثلِ برنامهٔ AI اضافه می‌کند."""
        with mock.patch('ai_engine.ai_generator.call_model', fake_model([self.TOTALS])):
            res = self.create(meal_days=_meal_days(calc=True))
        self.assertEqual(res.status_code, 201, res.data)
        meal = res.data['program']['generated_meal_plan']
        self.assertIn('جمع روز 1: کالری 1801 | پروتئین 120 گرم | کربوهیدرات 200 گرم'
                      ' | چربی 60 گرم | فیبر 25 گرم', meal)
        self.assertEqual(res.data['manual_plan']['nutrition_totals']['2']['calories'], 1802)

    def test_off_adds_nothing_and_never_calls_the_model(self):
        """خاموش چیزی اضافه نمی‌کند و مدل را صدا نمی‌زند."""
        with mock.patch('ai_engine.ai_generator.call_model',
                        side_effect=AssertionError('نباید صدا زده شود')):
            res = self.create(meal_days=_meal_days(calc=False))
        self.assertEqual(res.status_code, 201, res.data)
        self.assertNotIn('جمع روز', res.data['program']['generated_meal_plan'])
        self.assertNotIn('nutrition_totals', res.data['manual_plan'])

    def test_failure_still_builds_program_and_refunds_calc_cost(self):
        """شکستِ محاسبه برنامه را می‌سازد و هزینهٔ محاسبه را برمی‌گرداند."""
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
    """آزمونِ مهارِ پرامپتِ تغذیه (فقط تغذیه تغییر کند)."""
    def _ai_days(self, n=7, evil=False):
        """پاسخِ ساختگیِ n روزه (با evil: تلاش برای تغییرِ غیرِ تغذیه)."""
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
        """پرامپت فقط تغذیه را عوض می‌کند حتی اگر خلافش خواسته شود."""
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
        # نسخهٔ ۲٫۱: فقط همان ۳ روزی که مربی نوشته (مدل ۷ روز برگرداند؛ روزِ اضافه دور ریخته شد)
        self.assertEqual([d['day'] for d in plan['meal_days']], [1, 2, 3])
        self.assertTrue(all(len(d['meals']) == 2 for d in plan['meal_days']))
        self.assertNotIn('روز 4', res.data['program']['generated_meal_plan'])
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

    def test_empty_table_takes_the_days_the_answer_has(self):
        """جدولِ خالی روزهای پاسخ را می‌گیرد."""
        # مربی روزی ننوشته ⇒ تعدادِ روز را درخواست/پاسخ تعیین می‌کند (۲٫۱: دیگر به ۷ پر نمی‌شود)
        with mock.patch('ai_engine.ai_generator.call_model',
                        fake_model([self._ai_days(n=3)])):
            res = self.create(meal_days=[], nutrition_prompt='یک رژیم ۳ روزهٔ ۲۰۰۰ کالری بنویس')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual([d['day'] for d in res.data['manual_plan']['meal_days']], [1, 2, 3])

    def test_with_smart_calc_totals_come_from_the_same_answer(self):
        """با محاسبهٔ هوشمند جمع‌ها از همان پاسخ می‌آید."""
        with mock.patch('ai_engine.ai_generator.call_model', fake_model([self._ai_days()])):
            res = self.create(meal_days=_meal_days(calc=True), nutrition_prompt='کم‌کربوهیدرات کن')
        meal = res.data['program']['generated_meal_plan']
        self.assertIn('جمع روز 3: کالری 2000', meal)
        self.assertNotIn('جمع روز 4', meal)
        self.assertEqual(sorted(res.data['manual_plan']['nutrition_totals']), ['1', '2', '3'])

    def test_model_failure_refunds_everything_and_creates_nothing(self):
        """شکستِ مدل همه‌چیز را برمی‌گرداند و چیزی نمی‌سازد."""
        self.create()            # برنامهٔ رایگان مصرف شد
        with mock.patch('ai_engine.ai_generator.call_model',
                        fake_model([RuntimeError('down'), RuntimeError('down')])):
            res = self.create(name='دومی', meal_days=_meal_days(), nutrition_prompt='جایگزین بده')
        self.assertEqual(res.status_code, 502)
        self.assertEqual(self.balance(), 100)
        self.assertEqual(ClientProgram.objects.filter(user=self.coach).count(), 1)


class ManualDaysStayTests(_Base):
    """نسخهٔ ۲٫۱ (خواستهٔ مالک): در برنامهٔ دستی هیچ کمکِ هوش مصنوعی روز اضافه نمی‌کند."""

    def _days(self, numbers, calc=False):
        """روزهای غذاییِ نوشته‌شده با شماره‌های numbers."""
        return [{'day': d, 'calculate_nutrition': calc, 'meals': [
            {'title': 'صبحانه', 'content': 'نان سنگک ۶۰ گرم، پنیر ۳۰ گرم'}]} for d in numbers]

    def _answer(self, numbers):
        """پاسخِ ساختگیِ مدل برای روزهای numbers."""
        return {'days': [{'day': d, 'meals': [{'title': 'صبحانه', 'content': 'جو دوسر ۵۰ گرم'}],
                          'totals': {'calories': 1500 + d, 'protein': 100, 'carbs': 150,
                                     'fat': 50, 'fiber': 20}} for d in numbers]}

    def test_two_written_days_stay_two_days_with_prompt(self):
        """دو روزِ نوشته‌شده با پرامپت دو روز می‌ماند."""
        seen = []
        with mock.patch('ai_engine.ai_generator.call_model',
                        fake_model([self._answer(range(1, 8))], seen)):
            res = self.create(meal_days=self._days([1, 2], calc=True),
                              nutrition_prompt='شام سبک‌تر')
        self.assertEqual(res.status_code, 201, res.data)
        plan = res.data['manual_plan']
        self.assertEqual([d['day'] for d in plan['meal_days']], [1, 2])
        self.assertEqual(sorted(plan['nutrition_totals']), ['1', '2'])
        meal = res.data['program']['generated_meal_plan']
        self.assertIn('جمع روز 2', meal)
        self.assertNotIn('روز 3', meal)
        prompt = seen[0][1]['content']
        self.assertIn('همین 2 روزی است که مربی نوشته', prompt)
        self.assertNotIn('۷ روز', prompt)

    def test_day_the_model_skips_keeps_the_coach_text(self):
        """روزی که مدل جا بیندازد متنِ مربی می‌ماند."""
        days = self._days([1, 3])
        days[1]['meals'][0]['content'] = 'متنِ خودِ مربی برای روز سوم'
        with mock.patch('ai_engine.ai_generator.call_model',
                        fake_model([self._answer([1]), self._answer([1])])):
            res = self.create(meal_days=days, nutrition_prompt='کم‌چرب کن')
        self.assertEqual(res.status_code, 201, res.data)
        plan_days = res.data['manual_plan']['meal_days']
        self.assertEqual([d['day'] for d in plan_days], [1, 3])
        self.assertEqual(plan_days[1]['meals'][0]['content'], 'متنِ خودِ مربی برای روز سوم')

    def test_smart_calc_alone_never_adds_days(self):
        """محاسبهٔ هوشمندِ تنها روز اضافه نمی‌کند."""
        with mock.patch('ai_engine.ai_generator.call_model',
                        fake_model([{'days': [{'day': d, 'calories': 1800, 'protein': 120,
                                               'carbs': 200, 'fat': 60, 'fiber': 25}
                                              for d in range(1, 8)]}])):
            res = self.create(meal_days=self._days([1, 2], calc=True))
        self.assertEqual(res.status_code, 201, res.data)
        plan = res.data['manual_plan']
        self.assertEqual([d['day'] for d in plan['meal_days']], [1, 2])
        self.assertEqual(sorted(plan['nutrition_totals']), ['1', '2'])
        self.assertNotIn('روز 3', res.data['program']['generated_meal_plan'])

    def test_global_smart_chip_with_prompt_counts_only_written_days(self):
        """چیپِ سراسریِ هوشمند فقط روزهای نوشته‌شده را می‌شمارد."""
        # تیکِ «محاسبه هوشمند» در حالتِ هوش مصنوعی همهٔ ۷ روز را علامت می‌زند؛ روزهای خالی هم
        # می‌آیند ولی فقط روزهای نوشته‌شده برمی‌گردند
        days = self._days([1, 2], calc=True) + [
            {'day': d, 'calculate_nutrition': True, 'meals': []} for d in range(3, 8)]
        with mock.patch('ai_engine.ai_generator.call_model',
                        fake_model([self._answer(range(1, 8))])):
            res = self.create(meal_days=days, nutrition_prompt='جایگزین بده')
        self.assertEqual(res.status_code, 201, res.data)
        self.assertEqual([d['day'] for d in res.data['manual_plan']['meal_days']], [1, 2])

    def test_nutrition_helpers_ask_for_low_reasoning(self):
        """کمکی‌های تغذیه استدلالِ کم می‌خواهند."""
        efforts = []

        def fake(messages, max_tokens, temperature=0.35, **kw):
            """call_model ساختگی که reasoning_effort را ثبت می‌کند."""
            efforts.append(kw.get('reasoning_effort'))
            return _FakeAIResponse(json.dumps(self._answer([1, 2]))), {'model_name': 'fake'}
        with mock.patch('ai_engine.ai_generator.call_model', fake):
            self.create(meal_days=self._days([1, 2], calc=True))
            self.create(name='دومی', meal_days=self._days([1, 2], calc=True),
                        nutrition_prompt='جایگزین')
        self.assertEqual(efforts, ['low', 'low'])


class AIProgramDefaultTests(TestCase):
    """پیش‌فرضِ ۲٫۱: برنامهٔ کامل همان یک درخواستِ قبلی است (راهِ همزمان خاموش)."""

    def test_both_is_still_one_call_without_reasoning_override(self):
        """«هر دو» هنوز یک فراخوانی است و reasoning را بازنویسی نمی‌کند."""
        from ai_engine import ai_generator as G
        user = CustomUser.objects.create_user(phone_number='09120000303', password='x')
        program = ClientProgram.objects.create(user=user, name='علی', program_type='both',
                                               program_days=3)
        calls = []

        def fake(messages, max_tokens, temperature=0.35, **kw):
            """call_model ساختگی که آرگومان‌ها را ثبت می‌کند."""
            calls.append((max_tokens, kw))
            return _FakeAIResponse('## برنامه ورزشی\nتست\n\n## برنامه غذایی\nروز'), \
                {'name': 'f', 'model_name': 'f'}
        with mock.patch('ai_engine.ai_generator.call_model', fake):
            workout, meal, _usage = G.generate_program(program.id, 'both')
        self.assertEqual(calls, [(10500, {})])
        self.assertIn('تست', workout)
        self.assertTrue(meal.startswith('## برنامه غذایی'))


class AIProgramSpeedTests(TestCase):
    """۲٫۱ (خاموش در پیش‌فرض): برنامهٔ «ورزشی و غذایی» از چند درخواستِ همزمان؛ برنامهٔ هوش
    مصنوعی همان ۷ روزِ تغذیه را نگه می‌دارد."""

    def setUp(self):
        """تنظیمات و ارائه‌دهنده را می‌سازد."""
        patcher = mock.patch.multiple('ai_engine.ai_generator', PARALLEL_BOTH=True,
                                      PROGRAM_REASONING_EFFORT='low')
        patcher.start()
        self.addCleanup(patcher.stop)
        self.user = CustomUser.objects.create_user(phone_number='09120000202', password='x')
        self.program = ClientProgram.objects.create(user=self.user, name='علی', program_type='both',
                                                    program_days=3, age=30, height=180, weight=80)

    WORKOUT_SPEC = 'یک بخش اصلی داشته باشد: `## برنامه ورزشی`'
    MEAL_SPEC = 'یک بخش اصلی داشته باشد: `## برنامه غذایی`'

    @staticmethod
    def _days(numbers):
        """متنِ روزهای غذاییِ n روزه با جمعِ هر روز."""
        fa = str.maketrans('0123456789', '۰۱۲۳۴۵۶۷۸۹')
        return '\n\n'.join(
            '### روز %s\n\n**صبحانه:**\nنان ۶۰ گرم\n\n---------\n\nجمع روز %s: کالری ۲۰۰۰ | '
            'پروتئین ۱۲۰g | کربوهیدرات ۲۰۰g | چربی ۶۰g | فیبر ۲۵g' % (
                str(n).translate(fa), str(n).translate(fa)) for n in numbers)

    def _fake(self, seen, threads=None, second_part_days=(5, 6, 7)):
        """call_model ساختگیِ بخش‌های موازی را می‌سازد (ثبتِ پیام‌ها و ترد‌ها)."""
        import threading

        def fake(messages, max_tokens, temperature=0.35, **kw):
            """بر پایهٔ پرامپت پاسخِ ورزشی یا روزهای غذایی را برمی‌گرداند."""
            if threads is not None:
                threads.add(threading.current_thread().name)
            prompt = messages[1]['content']
            seen.append(prompt)
            if 'وعده‌های همان روز را به دقیق‌ترین شکلِ ممکن حساب کن' in prompt:
                # محاسبهٔ دوبارهٔ جمعِ هر روز
                numbers = sorted({int(n) for n in re.findall(r'روز (\d+):', prompt)})
                return _FakeAIResponse(json.dumps({'days': [
                    {'day': n, 'calories': 2100 + n, 'protein': 150, 'carbs': 220, 'fat': 70,
                     'fiber': 30} for n in numbers]})), {'name': 'fake', 'model_name': 'fake-model'}
            if self.WORKOUT_SPEC in prompt:
                text = '## برنامه ورزشی\n\nاستراتژی کلی: تست\n\n### جلسه ۱\n\n1. اسکوات — 3×10'
            elif 'دقیقاً روزهای ۱ تا ۴ را بنویس' in prompt:
                text = ('## برنامه غذایی\n\nاستراتژی: تست\n\n' + self._days(range(1, 5))
                        + '\n\n### مکمل‌ها\nنباید بماند')
            elif 'دقیقاً روزهای ۵ تا ۷ را بنویس' in prompt:
                text = ('## برنامه غذایی\n\nاستراتژی: تکراری\n\n' + self._days(second_part_days)
                        + '\n\n### مکمل‌ها\nویتامین D')
            else:   # برنامهٔ غذاییِ یک‌جا (راهِ جایگزین)
                text = '## برنامه غذایی\n\nاستراتژی: یک‌جا\n\n' + self._days(range(1, 8))
            return _FakeAIResponse(text), {'name': 'fake', 'model_name': 'fake-model'}
        return fake

    def test_both_is_built_from_three_parallel_parts(self):
        """«هر دو» از سه بخشِ موازی ساخته می‌شود."""
        from ai_engine import ai_generator as G
        seen, threads = [], set()
        with mock.patch('ai_engine.ai_generator.call_model', self._fake(seen, threads)):
            workout, meal, usage = G.generate_program(self.program.id, 'both')
        # ورزشی + دو تکهٔ غذایی (همزمان) + جمعِ هر روز جدا (۷ درخواستِ کوچکِ همزمان)
        self.assertEqual(len(seen), 10)
        self.assertEqual(sum(1 for p in seen if 'روز ' in p and 'به دقیق‌ترین شکلِ ممکن' in p), 7)
        self.assertTrue(any(name.startswith('ai-part') for name in threads), threads)
        self.assertTrue(workout.startswith('## برنامه ورزشی'))
        self.assertNotIn('برنامه غذایی', workout)
        self.assertTrue(meal.startswith('## برنامه غذایی'))
        self.assertEqual(G._day_numbers(meal), [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(meal.count('جمع روز'), 7)
        # عددِ چاپی همان محاسبهٔ جداست، نه عددِ خودِ نویسنده
        self.assertIn('جمع روز ۳: کالری ۲۱۰۳ | پروتئین ۱۵۰g', meal)
        self.assertNotIn('کالری ۲۰۰۰', meal)
        self.assertIn('استراتژی: تست', meal)
        self.assertNotIn('استراتژی: تکراری', meal)
        self.assertIn('ویتامین D', meal)
        self.assertNotIn('نباید بماند', meal)
        self.assertEqual((usage.input_tokens, usage.output_tokens), (10000, 20000))
        first = [p for p in seen if 'دقیقاً روزهای ۱ تا ۴ را بنویس' in p][0]
        second = [p for p in seen if 'دقیقاً روزهای ۵ تا ۷ را بنویس' in p][0]
        # ۳ جلسه ⇒ روزهای ۱، ۳، ۵ روزِ تمرین؛ هر تکه فقط روزهای خودش
        self.assertIn('در این بخش فقط روزهای ۱، ۳ وعده', first)
        self.assertIn('در این بخش فقط روزهای ۵ وعده', second)
        self.assertIn('بخش مکمل‌ها را ننویس', first)
        self.assertIn('خط استراتژی ننویس', second)
        self.assertNotIn('### وعده تمرین', first + second)

    def test_mismatched_part_falls_back_to_one_meal_call(self):
        """بخشِ ناهماهنگ به یک فراخوانیِ کاملِ غذایی برمی‌گردد."""
        from ai_engine import ai_generator as G
        seen = []
        with mock.patch('ai_engine.ai_generator.call_model',
                        self._fake(seen, second_part_days=(1, 2, 3))):
            workout, meal, usage = G.generate_program(self.program.id, 'both')
        # ورزشی + ۲ تکه + ۷ جمعِ روز (۴ + ۳) + برنامهٔ غذاییِ یک‌جا + جمعِ همهٔ روزهایش
        self.assertEqual(len(seen), 12)
        self.assertIn('استراتژی: یک‌جا', meal)
        self.assertEqual(G._day_numbers(meal), [1, 2, 3, 4, 5, 6, 7])
        self.assertIn('جمع روز ۷: کالری ۲۱۰۷', meal)
        self.assertEqual(usage.output_tokens, 24000)

    def test_meal_only_program_is_one_call_plus_totals(self):
        """برنامهٔ فقط‌غذایی یک فراخوانی + جمع‌هاست."""
        from ai_engine import ai_generator as G
        seen = []
        self.program.program_type = 'meal'
        self.program.save()
        with mock.patch('ai_engine.ai_generator.call_model', self._fake(seen)):
            _w, meal, _u = G.generate_program(self.program.id, 'meal')
        self.assertEqual(len(seen), 2)
        self.assertIn('دقیقاً ۷ روز', seen[0])
        self.assertIn('جمع روز ۷: کالری ۲۱۰۷', meal)

    def test_day_totals_are_replaced_only_inside_each_day(self):
        """جمعِ روز فقط داخلِ همان روز جایگزین می‌شود."""
        from ai_engine import ai_generator as G
        text = ('## برنامه غذایی\n\nاستراتژی: x\n\n### روز ۱\n\n**صبحانه:**\nنان ۶۰ گرم\n\n'
                '---------\n\nجمع روز ۱: کالری ۹۹۹ | پروتئین ۱g | کربوهیدرات ۱g | چربی ۱g | فیبر ۱g'
                '\n\n### روز ۲\n\n**ناهار:**\nبرنج ۱۵۰ گرم\n\n---------\n\n### وعده تمرین\n\n'
                '**قبل از تمرین:**\nموز ۱ عدد\n\n### مکمل‌ها\nکراتین')
        days = G._meal_days_from_text(text)
        self.assertEqual([d['day'] for d in days], [1, 2])
        self.assertEqual(days[1]['meals'], [{'title': 'ناهار', 'content': 'برنج ۱۵۰ گرم'}])
        new = G._replace_day_totals(text, {
            '1': {'calories': 1200, 'protein': 50, 'carbs': 100, 'fat': 30, 'fiber': 10},
            '2': {'calories': 800, 'protein': 40, 'carbs': 90, 'fat': 20, 'fiber': 8}})
        self.assertIn('جمع روز ۱: کالری ۱۲۰۰ | پروتئین ۵۰g', new)
        self.assertNotIn('۹۹۹', new)
        # روز ۲ خطِ جمع نداشت ⇒ پیش از «وعده تمرین» اضافه شد
        self.assertLess(new.index('جمع روز ۲'), new.index('### وعده تمرین'))
        self.assertIn('کراتین', new)

    def test_one_failing_half_fails_the_whole_program(self):
        """شکستِ یک نیمه کلِ برنامه را شکست می‌دهد."""
        from ai_engine import ai_generator as G

        def fake(messages, max_tokens, temperature=0.35, **kw):
            """رفتار: بخشِ غذایی خطا می‌دهد، ورزشی پاسخ."""
            if 'یک بخش اصلی داشته باشد: `## برنامه غذایی`' in messages[1]['content']:
                raise RuntimeError('provider down')
            return _FakeAIResponse('## برنامه ورزشی\nتست'), {'name': 'f', 'model_name': 'f'}
        with mock.patch('ai_engine.ai_generator.call_model', fake):
            with self.assertRaises(RuntimeError):
                G.generate_program(self.program.id, 'both')

    def test_rejected_reasoning_effort_is_dropped_and_retried(self):
        """reasoning_effortِ ردشده حذف و دوباره تلاش می‌شود."""
        from unittest.mock import MagicMock
        from ai_engine.ai_generator import call_model
        from app.models import APIConfig
        APIConfig.objects.create(name='تستی', api_key='k', model_name='m', priority=1,
                                 is_active=True)
        client = MagicMock()
        ok = _FakeAIResponse('سلام')
        client.chat.completions.create.side_effect = [
            Exception("Unsupported parameter: 'reasoning_effort' is not supported with this model."),
            ok]
        with mock.patch('ai_engine.ai_generator.build_client', return_value=client):
            response, _ = call_model([{'role': 'user', 'content': 'x'}], 100,
                                     reasoning_effort='low')
        self.assertIs(response, ok)
        first, second = client.chat.completions.create.call_args_list
        self.assertEqual(first.kwargs['reasoning_effort'], 'low')
        self.assertNotIn('reasoning_effort', second.kwargs)


# ===========================================================================
# ۶) PDF
# ===========================================================================
class ManualPdfTests(_Base):
    """آزمونِ PDFِ برنامهٔ دستی."""
    def _program(self, **extra):
        """برنامهٔ دستی می‌سازد (۲۰۱) و ClientProgram را برمی‌گرداند."""
        res = self.create(**extra)
        self.assertEqual(res.status_code, 201, res.data)
        return ClientProgram.objects.get(pk=res.data['program']['id'])

    def test_manual_nutrition_is_a_table_per_day_like_ai(self):
        """تغذیهٔ دستی مثلِ AI جدولِ هر روز است."""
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
        """PDFِ دستی هرگز به AI اشاره نمی‌کند."""
        from pdf_generator.pdf_gen import DISCLAIMER_TEXT, MANUAL_NOTE_TEXT, _build_html
        html = _build_html(self._program(meal_days=_meal_days()), 'both')
        self.assertNotIn(DISCLAIMER_TEXT, html)
        self.assertIn(MANUAL_NOTE_TEXT, html)

    def test_workout_is_centred_and_rtl_ordered(self):
        """برنامهٔ ورزشی وسط‌چین و با ترتیبِ راست‌به‌چپ است."""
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
        """PDFِ واقعی در صفحه جا می‌شود و لینک دارد."""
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
        """برنامه‌های دستیِ قدیمی هنوز چاپ می‌شوند."""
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
    """آزمونِ وضعیتِ اعتبارِ برنامه."""
    def test_state(self):
        """وضعیت‌ها (بدونِ مدت، فعال، رو به پایان، منقضی)."""
        coach = CustomUser.objects.create_user(phone_number='09120000301', password='x')
        p = ClientProgram.objects.create(user=coach, name='x', validity_days=10)
        self.assertEqual(p.validity_state()[0], 'active')
        self.assertEqual(p.validity_state()[1], 10)
        p.created_at = timezone.now() - timedelta(days=11)
        self.assertEqual(p.validity_state(), ('expired', 0))
        p.validity_days = None
        self.assertEqual(p.validity_state(), ('none', None))
