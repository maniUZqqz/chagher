// مدل‌های پیش‌نویسِ برنامهٔ دستی (حرکت، سوپرست، جلسه، وعده، روز، آیتم، ManualProgramDraft) و سهمیه/نتیجهٔ ساخت.

import 'exercise_model.dart';

/// شناسهٔ محلیِ یکتا برای ردیف‌های پیش‌نویس (پیشوند + زمان).
String _draftId(String prefix) {
  _draftSequence += 1;
  return '$prefix-${DateTime.now().microsecondsSinceEpoch}-$_draftSequence';
}

int _draftSequence = 0;

/// یک حرکت در پیش‌نویسِ جلسه (ست، تکرار، استراحت، یادداشت).
class ProgramExerciseDraft {
  ProgramExerciseDraft({
    String? localId,
    this.exerciseId,
    this.name = '',
    this.sets = '',
    this.reps = '',
    this.rest = '',
    this.duration = '',
    this.note = '',
    this.supersetId,
    this.sourceTemplateId,
    this.sourceTemplateSession,
  }) : localId = localId ?? _draftId('exercise');

  /// از یک حرکتِ کتابخانه پیش‌نویس می‌سازد.
  factory ProgramExerciseDraft.fromExercise(CoachExercise exercise) {
    return ProgramExerciseDraft(
      exerciseId: exercise.externalId,
      name: exercise.name,
    );
  }

  final String localId;
  String? exerciseId;
  String name;
  String sets;
  String reps;
  String rest;
  String duration;
  String note;
  String? supersetId;
  String? sourceTemplateId;
  int? sourceTemplateSession;

  /// آیا چیزی نوشته شده؟
  bool get hasContent => name.trim().isNotEmpty;

  /// رونوشت (با/بدونِ حفظِ شناسهٔ محلی).
  ProgramExerciseDraft copy({bool keepLocalId = false}) {
    return ProgramExerciseDraft(
      localId: keepLocalId ? localId : null,
      exerciseId: exerciseId,
      name: name,
      sets: sets,
      reps: reps,
      rest: rest,
      duration: duration,
      note: note,
      supersetId: supersetId,
      sourceTemplateId: sourceTemplateId,
      sourceTemplateSession: sourceTemplateSession,
    );
  }

  /// شکلِ حرکت برای سرور. سوپرست با شمارهٔ گروه و «تعداد دور» فرستاده
  /// می‌شود تا PDF آن را به سبکِ «حرکت اول × حرکت دوم   ست - تکرار تکرار» بکشد.
  Map<String, dynamic> toServerJson({int? supersetNumber, String? supersetRounds}) {
    return {
      if (exerciseId?.trim().isNotEmpty == true) 'exercise_id': exerciseId,
      'name': name.trim(),
      if (sets.trim().isNotEmpty) 'sets': sets.trim(),
      if (reps.trim().isNotEmpty) 'reps': reps.trim(),
      if (rest.trim().isNotEmpty) 'rest': rest.trim(),
      if (duration.trim().isNotEmpty) 'duration': duration.trim(),
      if (note.trim().isNotEmpty) 'note': note.trim(),
      if (supersetNumber != null) 'superset': supersetNumber,
      if (supersetNumber != null && (supersetRounds?.trim().isNotEmpty ?? false))
        'superset_rounds': supersetRounds!.trim(),
    };
  }
}

/// گروهِ سوپرست (چند حرکتِ پشتِ‌هم با دور و استراحت).
class SupersetDraft {
  SupersetDraft({String? id, this.rounds = '', List<String>? exerciseLocalIds})
    : id = id ?? _draftId('superset'),
      exerciseLocalIds = exerciseLocalIds ?? <String>[];

  final String id;
  String rounds;
  final List<String> exerciseLocalIds;
}

/// یک جلسهٔ تمرینِ پیش‌نویس (حرکت‌ها و سوپرست‌ها).
class TrainingSessionDraft {
  TrainingSessionDraft({
    String? id,
    this.title = '',
    this.note = '',
    List<ProgramExerciseDraft>? exercises,
    List<SupersetDraft>? supersets,
  }) : id = id ?? _draftId('session'),
       exercises = exercises ?? <ProgramExerciseDraft>[],
       supersets = supersets ?? <SupersetDraft>[];

  final String id;
  String title;
  String note;
  final List<ProgramExerciseDraft> exercises;
  final List<SupersetDraft> supersets;

  /// آیا حرکتی دارد؟
  bool get hasContent => exercises.any((exercise) => exercise.hasContent);

  /// رونوشتِ عمیقِ جلسه با سوپرست‌ها.
  TrainingSessionDraft copy() {
    final copiedExercises = exercises
        .map((exercise) => exercise.copy())
        .toList();
    final localIdMap = <String, String>{};
    for (var index = 0; index < exercises.length; index += 1) {
      localIdMap[exercises[index].localId] = copiedExercises[index].localId;
    }
    final copiedSupersets = supersets
        .map(
          (superset) => SupersetDraft(
            rounds: superset.rounds,
            exerciseLocalIds: superset.exerciseLocalIds
                .map((localId) => localIdMap[localId])
                .whereType<String>()
                .toList(),
          ),
        )
        .toList();
    for (final exercise in copiedExercises) {
      if (exercise.supersetId == null) continue;
      final originalIndex = exercises.indexWhere(
        (source) =>
            source.localId ==
            localIdMap.entries
                .firstWhere(
                  (entry) => entry.value == exercise.localId,
                  orElse: () => const MapEntry('', ''),
                )
                .key,
      );
      if (originalIndex < 0) continue;
      final originalSupersetId = exercises[originalIndex].supersetId;
      final supersetIndex = supersets.indexWhere(
        (superset) => superset.id == originalSupersetId,
      );
      exercise.supersetId = supersetIndex < 0
          ? null
          : copiedSupersets[supersetIndex].id;
    }
    return TrainingSessionDraft(
      title: title,
      note: note,
      exercises: copiedExercises,
      supersets: copiedSupersets,
    );
  }

  /// سوپرستِ با شناسهٔ id (یا null).
  SupersetDraft? supersetFor(String? id) {
    if (id == null) return null;
    for (final superset in supersets) {
      if (superset.id == id) return superset;
    }
    return null;
  }

  /// حرکتِ index را حذف و سوپرست‌های خالی/تک‌عضوی را مرتب می‌کند.
  void removeExerciseAt(int index) {
    final removed = exercises.removeAt(index);
    final superset = supersetFor(removed.supersetId);
    if (superset == null) return;
    superset.exerciseLocalIds.remove(removed.localId);
    if (superset.exerciseLocalIds.length < 2) {
      for (final exercise in exercises) {
        if (exercise.supersetId == superset.id) exercise.supersetId = null;
      }
      supersets.removeWhere((item) => item.id == superset.id);
    }
  }

  /// جلسه را به JSONِ سرور تبدیل می‌کند.
  Map<String, dynamic> toServerJson({int fallbackNumber = 1}) {
    final supersetNumbers = <String, int>{};
    for (var index = 0; index < supersets.length; index += 1) {
      supersetNumbers[supersets[index].id] = index + 1;
    }
    final usableExercises = exercises.where((exercise) => exercise.hasContent);
    return {
      'title': title.trim(),
      if (note.trim().isNotEmpty) 'note': note.trim(),
      'exercises': usableExercises.map((exercise) {
        final superset = supersetFor(exercise.supersetId);
        return exercise.toServerJson(
          supersetNumber: superset == null ? null : supersetNumbers[superset.id],
          supersetRounds: superset?.rounds,
        );
      }).toList(),
    };
  }
}

/// یک وعدهٔ غذاییِ پیش‌نویس (عنوان و محتوا).
class MealDraft {
  MealDraft({String? id, this.title = '', this.content = ''})
    : id = id ?? _draftId('meal');

  final String id;
  String title;
  String content;
}

/// یک روزِ غذاییِ پیش‌نویس (وعده‌ها + پرچمِ محاسبهٔ تغذیه).
class MealDayDraft {
  MealDayDraft({
    required this.dayNumber,
    this.enabled = false,
    this.calculateNutrition = false,
    List<MealDraft>? meals,
  }) : meals = meals ?? <MealDraft>[MealDraft()];

  final int dayNumber;
  bool enabled;
  bool calculateNutrition;
  final List<MealDraft> meals;

  /// آیا وعدهٔ دارای محتوا دارد؟
  bool get hasContent => meals.any(
    (meal) => meal.title.trim().isNotEmpty || meal.content.trim().isNotEmpty,
  );

  /// روز را به JSONِ سرور تبدیل می‌کند.
  Map<String, dynamic> toServerJson() => {
    'day': dayNumber,
    'calculate_nutrition': calculateNutrition,
    'meals': meals
        .where(
          (meal) =>
              meal.title.trim().isNotEmpty || meal.content.trim().isNotEmpty,
        )
        .map((meal) => {'title': meal.title.trim(), 'content': meal.content.trim()})
        .toList(),
  };
}

/// آیتمِ اختیاری (مکمل/دارو/نکته) با عنوان و توضیح.
class OptionalPlanItemDraft {
  OptionalPlanItemDraft({String? id, this.title = '', this.content = ''})
    : id = id ?? _draftId('optional-item');

  final String id;
  String title;
  String content;
}

/// پیش‌نویسِ کاملِ برنامهٔ دستی (ورزشکار، جلسه‌ها، تغذیه، مکمل، دارو، اعتبار).
class ManualProgramDraft {
  ManualProgramDraft.fresh()
    : workoutEnabled = true,
      nutritionEnabled = false,
      supplementsEnabled = false,
      medicationsEnabled = false,
      nutritionAiMode = false,
      validityDays = 30,
      sessions = <TrainingSessionDraft>[TrainingSessionDraft()],
      mealDays = List<MealDayDraft>.generate(
        7,
        (index) => MealDayDraft(dayNumber: index + 1),
      ),
      supplements = <OptionalPlanItemDraft>[OptionalPlanItemDraft()],
      medications = <OptionalPlanItemDraft>[OptionalPlanItemDraft()];

  int? athleteId;
  String athleteName = '';
  String notes = '';
  bool workoutEnabled;
  bool nutritionEnabled;
  bool supplementsEnabled;
  bool medicationsEnabled;
  bool nutritionAiMode;
  int validityDays;
  String nutritionPrompt = '';
  String supplementsPrompt = '';
  String medicationsPrompt = '';
  final List<TrainingSessionDraft> sessions;
  final List<MealDayDraft> mealDays;
  final List<OptionalPlanItemDraft> supplements;
  final List<OptionalPlanItemDraft> medications;

  /// حرکت را به اولین جلسه می‌افزاید (ساختِ جلسه اگر نبود).
  void addExerciseToFirstSession(CoachExercise exercise) {
    if (sessions.isEmpty) sessions.add(TrainingSessionDraft());
    final duplicate = sessions.first.exercises.any(
      (item) => item.exerciseId == exercise.externalId,
    );
    if (!duplicate) {
      sessions.first.exercises.add(ProgramExerciseDraft.fromExercise(exercise));
    }
  }

  /// آیا تغذیه‌ای نوشته شده؟
  bool get hasNutrition => mealDays.any((day) => day.hasContent);

  /// همهٔ برنامه برای `POST /programs/manual/`.
  ///
  /// * تغذیه روز به روز (`meal_days`) با تیکِ «محاسبه هوشمند» هر روز؛
  /// * «درخواستِ سریع» (`nutrition_prompt`) فقط روی برنامهٔ غذایی اثر دارد؛
  /// * مکمل و دارو هر کدام کادرِ جدای خودشان را در PDF می‌گیرند؛
  /// * اعتبار (روز) پایه‌ی صفِ «برنامه‌های تمام‌شده» در داشبورد است.
  Map<String, dynamic> toServerPayload() {
    final usableSessions = workoutEnabled
        ? sessions.where((session) => session.hasContent)
        : const Iterable<TrainingSessionDraft>.empty();

    /// آیتم‌های مکمل/دارو را برای سرور به {title, content} تبدیل می‌کند و ردیف‌های کاملاً خالی را کنار می‌گذارد.
    List<Map<String, String>> items(List<OptionalPlanItemDraft> source) => source
        .where(
          (item) =>
              item.title.trim().isNotEmpty || item.content.trim().isNotEmpty,
        )
        .map(
          (item) => {'title': item.title.trim(), 'content': item.content.trim()},
        )
        .toList();

    final prompt = nutritionAiMode ? nutritionPrompt.trim() : '';
    final mealPayload = mealDays
        .where(
          (day) =>
              day.hasContent || (prompt.isNotEmpty && day.calculateNutrition),
        )
        .map((day) => day.toServerJson())
        .toList();
    final supplementPayload = items(supplements);
    final medicationPayload = items(medications);

    return {
      'name': athleteName.trim(),
      if (athleteId != null) 'gym_client': athleteId,
      'validity_days': validityDays,
      'days': usableSessions.indexed
          .map(
            (entry) => entry.$2.toServerJson(fallbackNumber: entry.$1 + 1),
          )
          .toList(),
      if (mealPayload.isNotEmpty) 'meal_days': mealPayload,
      if (prompt.isNotEmpty) 'nutrition_prompt': prompt,
      if (supplementPayload.isNotEmpty) 'supplements': supplementPayload,
      if (medicationPayload.isNotEmpty) 'medications': medicationPayload,
      if (notes.trim().isNotEmpty) 'notes': notes.trim(),
    };
  }
}

/// سهمیهٔ برنامهٔ دستی: بعدی رایگان است؟ هزینه و باقی‌مانده.
class ManualProgramQuota {
  const ManualProgramQuota({
    required this.nextIsFree,
    required this.nextCost,
    required this.freeRemaining,
    required this.balance,
    this.blocked = false,
    this.blockedMessage = '',
    this.access = '',
    this.aiPromptCost = 0,
    this.smartCalcCost = 0,
  });

  final bool nextIsFree;
  final int nextCost;
  final int freeRemaining;
  final int balance;
  final bool blocked;
  final String blockedMessage;
  final String access;

  /// هزینهٔ «درخواستِ سریع از هوش مصنوعی» برای تغذیه (جدا از خودِ برنامه).
  final int aiPromptCost;

  /// هزینهٔ «محاسبه هوشمند» (۰ = رایگان).
  final int smartCalcCost;

  /// از JSON می‌سازد.
  factory ManualProgramQuota.fromJson(Map<String, dynamic> json) {
    /// مقدارِ JSON را به عددِ صحیح تبدیل می‌کند؛ ناموفق یا null ⇒ ۰.
    int number(dynamic value) => int.tryParse(value?.toString() ?? '') ?? 0;
    return ManualProgramQuota(
      nextIsFree: json['next_is_free'] == true,
      nextCost: number(json['next_cost']),
      freeRemaining: number(json['free_remaining']),
      balance: number(json['balance']),
      blocked: json['blocked'] == true,
      blockedMessage: json['blocked_message']?.toString() ?? '',
      access: json['access']?.toString() ?? '',
      aiPromptCost: number(json['ai_prompt_cost']),
      smartCalcCost: number(json['smart_calc_cost']),
    );
  }
}

/// نتیجهٔ ساختِ برنامهٔ دستی (شناسه، متن‌ها، توکنِ مانده).
class ManualProgramResult {
  const ManualProgramResult({
    required this.programId,
    required this.programType,
    required this.athleteName,
    required this.wasFree,
    required this.chargedTokens,
    this.message = '',
    this.athleteId,
    this.warnings = const [],
  });

  final int programId;
  final String programType;
  final String athleteName;
  final bool wasFree;
  final int chargedTokens;
  final String message;

  /// پروفایلی که برنامه به سوابقش اضافه شد (اگر تازه بود، سرور ساخته است).
  final int? athleteId;
  final List<String> warnings;

  /// از JSON می‌سازد.
  factory ManualProgramResult.fromJson(Map<String, dynamic> json) {
    final rawProgram = json['program'];
    final program = rawProgram is Map
        ? Map<String, dynamic>.from(rawProgram)
        : <String, dynamic>{};
    return ManualProgramResult(
      programId: int.tryParse(program['id']?.toString() ?? '') ?? 0,
      programType: program['program_type']?.toString() ?? 'workout',
      athleteName: program['name']?.toString() ?? '',
      wasFree: json['was_free'] == true,
      chargedTokens:
          int.tryParse(json['charged_tokens']?.toString() ?? '') ?? 0,
      message: json['message']?.toString() ?? '',
      athleteId: json['athlete'] is Map
          ? int.tryParse((json['athlete'] as Map)['id']?.toString() ?? '')
          : null,
      warnings: json['warnings'] is List
          ? (json['warnings'] as List).map((item) => item.toString()).toList()
          : const [],
    );
  }
}
