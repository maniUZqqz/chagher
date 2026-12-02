// آزمونِ مدل‌های ابزارهای مربی: بدنهٔ ارسالیِ برنامهٔ دستی به سرور، اعمالِ تمپلیت روی پیش‌نویس و خواندنِ JSONِ سرور.
// (ManualProgramDraft: اعتبار، تغذیهٔ روزبه‌روز، مکمل/دارو، سوپرست؛ CoachTemplate: افزودن و جایگزینی؛ اعتبارِ برنامه از سرور.)
// اجرا (از پوشهٔ app): flutter test test/coach_tools_models_test.dart

import 'package:chegher_1/coach_tools/models/athlete_model.dart';
import 'package:chegher_1/coach_tools/models/coach_template.dart';
import 'package:chegher_1/coach_tools/models/manual_program_models.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  group('ManualProgramDraft server payload', () {
    test('sends validity, day-by-day nutrition, supplements and medications', () {
      final draft = ManualProgramDraft.fresh()
        ..athleteName = 'رضا احمدی'
        ..validityDays = 60
        ..nutritionEnabled = true;

      draft.sessions.first.exercises.add(
        ProgramExerciseDraft(name: 'اسکوات', sets: '4', reps: '10'),
      );
      draft.mealDays.first
        ..enabled = true
        ..calculateNutrition = true
        ..meals.first.title = 'صبحانه'
        ..meals.first.content = 'تخم‌مرغ و نان';
      draft.supplements.first
        ..title = 'کراتین'
        ..content = 'روزی ۵ گرم';
      draft.medications.first
        ..title = 'آهن'
        ..content = 'روزی یک عدد';

      final payload = draft.toServerPayload();

      expect(payload['name'], 'رضا احمدی');
      expect(payload['validity_days'], 60);
      expect(payload['days'], isA<List<dynamic>>());
      expect(payload['meal_days'], [
        {
          'day': 1,
          'calculate_nutrition': true,
          'meals': [
            {'title': 'صبحانه', 'content': 'تخم‌مرغ و نان'},
          ],
        },
      ]);
      expect(payload['supplements'], [
        {'title': 'کراتین', 'content': 'روزی ۵ گرم'},
      ]);
      expect(payload['medications'], [
        {'title': 'آهن', 'content': 'روزی یک عدد'},
      ]);
      expect(payload.containsKey('nutrition_prompt'), isFalse);
    });

    test('quick AI prompt only travels in AI mode and keeps the workout', () {
      final draft = ManualProgramDraft.fresh()
        ..athleteName = 'سارا'
        ..nutritionAiMode = true
        ..nutritionPrompt = 'برای ناهار جایگزین بده';
      draft.sessions.first.exercises.add(ProgramExerciseDraft(name: 'پرس'));

      final payload = draft.toServerPayload();
      expect(payload['nutrition_prompt'], 'برای ناهار جایگزین بده');
      expect((payload['days'] as List).length, 1);

      draft.nutritionAiMode = false;
      expect(draft.toServerPayload().containsKey('nutrition_prompt'), isFalse);
    });

    test('superset is sent as a group number with its rounds', () {
      final draft = ManualProgramDraft.fresh()..athleteName = 'سارا';
      final first = ProgramExerciseDraft(name: 'پرس سینه', reps: '12');
      final second = ProgramExerciseDraft(name: 'شنا', reps: '10');
      final superset = SupersetDraft(
        rounds: '4',
        exerciseLocalIds: [first.localId, second.localId],
      );
      first.supersetId = superset.id;
      second.supersetId = superset.id;
      draft.sessions.first
        ..exercises.addAll([first, second])
        ..supersets.add(superset);

      final payload = draft.toServerPayload();
      final days = payload['days'] as List<dynamic>;
      final exercises =
          (days.first as Map<String, dynamic>)['exercises'] as List<dynamic>;

      expect((exercises.first as Map<String, dynamic>)['superset'], 1);
      expect((exercises.last as Map<String, dynamic>)['superset'], 1);
      expect((exercises.first as Map<String, dynamic>)['superset_rounds'], '4');
      expect(
        (exercises.first as Map<String, dynamic>).containsKey('note'),
        isFalse,
      );
    });
  });

  group('CoachTemplate application', () {
    CoachTemplate buildTemplate(TemplateApplyMode mode) {
      final session = TrainingSessionDraft();
      session.exercises.add(ProgramExerciseDraft(name: 'گرم‌کردن'));
      return CoachTemplate(
        id: 'template-1',
        title: 'گرم‌کردن',
        applyMode: mode,
        sessions: [session],
      );
    }

    test('prepend keeps manual exercises and avoids duplicate injection', () {
      final draft = ManualProgramDraft.fresh()..athleteName = 'رضا';
      draft.sessions.first.exercises.add(
        ProgramExerciseDraft(name: 'حرکت دستی'),
      );
      final template = buildTemplate(TemplateApplyMode.prepend);

      template.applyTo(draft);
      template.applyTo(draft);

      expect(draft.sessions.first.exercises.map((item) => item.name).toList(), [
        'گرم‌کردن',
        'حرکت دستی',
      ]);
    });

    test('a one-session warm-up goes to the start of every session', () {
      final draft = ManualProgramDraft.fresh()..athleteName = 'رضا';
      draft.sessions.first.exercises.add(ProgramExerciseDraft(name: 'الف'));
      draft.sessions.add(TrainingSessionDraft());
      draft.sessions.last.exercises.add(ProgramExerciseDraft(name: 'ب'));

      buildTemplate(TemplateApplyMode.prepend).applyTo(draft);
      buildTemplate(TemplateApplyMode.append).applyTo(draft);

      expect(draft.sessions.last.exercises.first.name, 'گرم‌کردن');
      expect(draft.sessions.first.exercises.first.name, 'گرم‌کردن');
    });

    test('a session added later still receives the session-start template', () {
      final draft = ManualProgramDraft.fresh()..athleteName = 'رضا';
      final template = buildTemplate(TemplateApplyMode.prepend);
      template.applyTo(draft);
      final added = TrainingSessionDraft();
      draft.sessions.add(added);
      template.applyToSession(added, 1);
      expect(added.exercises.single.name, 'گرم‌کردن');
    });

    test('replace swaps the whole program, nutrition included', () {
      final draft = ManualProgramDraft.fresh()..athleteName = 'رضا';
      draft.sessions.first.exercises.add(
        ProgramExerciseDraft(name: 'حرکت دستی'),
      );
      draft.mealDays.first.meals.first
        ..title = 'شام'
        ..content = 'قدیمی';
      final template = buildTemplate(TemplateApplyMode.replace);
      template.mealDays.add(
        MealDayDraft(
          dayNumber: 1,
          meals: [MealDraft(title: 'صبحانه', content: 'جو دوسر')],
        ),
      );

      template.applyTo(draft);

      expect(draft.sessions, hasLength(1));
      expect(draft.sessions.first.exercises.single.name, 'گرم‌کردن');
      expect(
        draft.sessions.first.exercises.single.sourceTemplateId,
        'template-1',
      );
      // ۲٫۱: تمپلیتِ یک‌روزه همان یک روز است (روزِ تازه ساخته نمی‌شود) و غذای قدیمی پاک می‌شود
      expect(draft.mealDays.first.meals.single.title, 'صبحانه');
      expect(
        draft.mealDays.skip(1).every((day) => !day.hasContent),
        isTrue,
      );
    });

    test('one-day meal template goes only to the days the coach wrote', () {
      final draft = ManualProgramDraft.fresh()..athleteName = 'رضا';
      for (final index in [0, 2]) {
        draft.mealDays[index].meals.first
          ..title = 'ناهار'
          ..content = 'برنج و مرغ';
      }
      final template = buildTemplate(TemplateApplyMode.prepend);
      template.mealDays.add(
        MealDayDraft(
          dayNumber: 1,
          meals: [MealDraft(title: 'قبل از تمرین', content: 'موز')],
        ),
      );

      template.applyTo(draft);

      final written = draft.mealDays
          .where((day) => day.hasContent)
          .map((day) => day.dayNumber)
          .toList();
      expect(written, [1, 3]);
      expect(draft.mealDays[2].meals.first.title, 'قبل از تمرین');
    });

    test('server JSON with supersets, nutrition and nesting is understood', () {
      final template = CoachTemplate.fromJson({
        'id': 7,
        'title': 'مبتدی',
        'category_path': ['گرم کردن'],
        'apply_mode': 'prepend',
        'server_owned': true,
        'can_edit': false,
        'sessions': [
          {
            'title': '',
            'exercises': [
              {'name': 'الف', 'superset': 1, 'superset_rounds': '3'},
              {'name': 'ب', 'superset': 1},
              {'name': 'ج'},
            ],
          },
        ],
        'meal_days': [
          {
            'day': 1,
            'meals': [
              {'title': 'صبحانه', 'content': 'نان'},
            ],
          },
        ],
        'supplements': [
          {'title': 'کراتین', 'content': '۵ گرم'},
        ],
      });
      expect(template.categoryLabel, 'گرم کردن');
      expect(template.canEdit, isFalse);
      expect(template.sessions.single.supersets.single.rounds, '3');
      expect(template.hasNutrition, isTrue);
      final payload = template.toApiPayload();
      final exercises =
          ((payload['sessions'] as List).single as Map)['exercises'] as List;
      expect((exercises[0] as Map)['superset'], 1);
      expect((exercises[2] as Map).containsKey('superset'), isFalse);
    });
  });

  test('program validity comes from the server', () {
    final program = AthleteProgramSummary.fromJson({
      'id': 1,
      'name': 'رضا',
      'program_type': 'both',
      'program_days': 3,
      'created_at': '2026-10-01T10:00:00Z',
      'validity_days': 30,
      'expires_at': '2026-10-31T10:00:00Z',
      'remaining_days': 0,
      'validity_status': 'expired',
    });
    expect(program.validity, ProgramValidity.expired);
    expect(program.expiresAt, DateTime.parse('2026-10-31T10:00:00Z'));
    expect(program.validityLabel, 'اعتبار تمام شده');
  });
}
