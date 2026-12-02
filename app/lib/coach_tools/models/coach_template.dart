// مدلِ تمپلیتِ مربی (CoachTemplate) و شیوهٔ اعمال (TemplateApplyMode) روی پیش‌نویسِ برنامه؛ از/به JSONِ سرور تبدیل می‌شود.

import 'manual_program_models.dart';

/// شیوهٔ اعمالِ تمپلیت: ابتدای هر جلسه، انتها یا جایگزینیِ برنامه.
enum TemplateApplyMode { replace, prepend, append }

/// مقدارِ API و برچسبِ فارسیِ هر حالتِ اعمال.
extension TemplateApplyModeLabel on TemplateApplyMode {
  /// مقدارِ ارسالی به سرور.
  String get apiValue {
    switch (this) {
      case TemplateApplyMode.prepend:
        return 'prepend';
      case TemplateApplyMode.append:
        return 'append';
      case TemplateApplyMode.replace:
        return 'replace';
    }
  }

  /// برچسبِ فارسی برای نمایش.
  String get label {
    switch (this) {
      case TemplateApplyMode.prepend:
        return 'افزودن به ابتدای هر جلسه';
      case TemplateApplyMode.append:
        return 'افزودن به انتهای هر جلسه';
      case TemplateApplyMode.replace:
        return 'جایگزینی برنامه';
    }
  }

  /// مقدارِ سرور را به TemplateApplyMode تبدیل می‌کند.
  static TemplateApplyMode parse(dynamic value) {
    switch (value?.toString().toLowerCase()) {
      case 'prepend':
        return TemplateApplyMode.prepend;
      case 'append':
        return TemplateApplyMode.append;
      default:
        return TemplateApplyMode.replace;
    }
  }
}

/// تمپلیتِ برنامه (جلسه‌ها، تغذیه، مکمل، دارو) با دسته‌بندی و شیوهٔ اعمال.
class CoachTemplate {
  CoachTemplate({
    required this.id,
    required this.title,
    this.categoryPath = const [],
    this.summary = '',
    this.applyMode = TemplateApplyMode.replace,
    this.serverOwned = false,
    this.canEdit = true,
    List<TrainingSessionDraft>? sessions,
    List<MealDayDraft>? mealDays,
    List<OptionalPlanItemDraft>? supplements,
    List<OptionalPlanItemDraft>? medications,
  }) : sessions = sessions ?? <TrainingSessionDraft>[],
       mealDays = mealDays ?? <MealDayDraft>[],
       supplements = supplements ?? <OptionalPlanItemDraft>[],
       medications = medications ?? <OptionalPlanItemDraft>[];

  final String id;
  String title;
  List<String> categoryPath;
  String summary;
  TemplateApplyMode applyMode;

  /// تمپلیتِ عمومی که مدیر از پنلِ مدیریت ساخته؛ برای همهٔ مربی‌ها.
  bool serverOwned;

  /// فقط تمپلیتِ خودِ مربی ویرایش و حذف می‌شود.
  bool canEdit;
  final List<TrainingSessionDraft> sessions;
  final List<MealDayDraft> mealDays;
  final List<OptionalPlanItemDraft> supplements;
  final List<OptionalPlanItemDraft> medications;

  /// مسیرِ دسته «الف / ب».
  String get categoryLabel =>
      categoryPath.isEmpty ? 'بدون دسته‌بندی' : categoryPath.join(' / ');

  /// آیا هنوز ذخیره نشده؟
  bool get isNew => id.trim().isEmpty;

  /// آیا بخشِ تغذیه دارد؟
  bool get hasNutrition => mealDays.any((day) => day.hasContent);

  /// از JSONِ سرور (جلسه‌ها، سوپرست‌ها، وعده‌ها…) تمپلیت می‌سازد.
  factory CoachTemplate.fromJson(Map<String, dynamic> json) {
    final rawSessions = json['sessions'] ?? json['days'];
    final sessions = <TrainingSessionDraft>[];
    if (rawSessions is List) {
      for (final rawSession in rawSessions.whereType<Map>()) {
        final sessionJson = Map<String, dynamic>.from(rawSession);
        final session = TrainingSessionDraft(
          title: sessionJson['title']?.toString() ?? '',
          note: sessionJson['note']?.toString() ?? '',
        );
        // سوپرست‌ها: هر شمارهٔ گروه یک SupersetDraft
        final groups = <String, SupersetDraft>{};
        final rawExercises = sessionJson['exercises'];
        if (rawExercises is List) {
          for (final rawExercise in rawExercises.whereType<Map>()) {
            final exerciseJson = Map<String, dynamic>.from(rawExercise);
            final exercise = ProgramExerciseDraft(
              exerciseId: exerciseJson['exercise_id']?.toString(),
              name: exerciseJson['name']?.toString() ?? '',
              sets: exerciseJson['sets']?.toString() ?? '',
              reps: exerciseJson['reps']?.toString() ?? '',
              rest: exerciseJson['rest']?.toString() ?? '',
              duration: exerciseJson['duration']?.toString() ?? '',
              note: exerciseJson['note']?.toString() ?? '',
            );
            final group = exerciseJson['superset']?.toString() ?? '';
            if (group.isNotEmpty && group != 'null' && group != '0') {
              final superset = groups.putIfAbsent(group, () {
                final created = SupersetDraft(
                  rounds: exerciseJson['superset_rounds']?.toString() ?? '',
                );
                session.supersets.add(created);
                return created;
              });
              superset.exerciseLocalIds.add(exercise.localId);
              exercise.supersetId = superset.id;
            }
            session.exercises.add(exercise);
          }
        }
        // گروهِ یک‌عضوی سوپرست نیست
        for (final superset in session.supersets.toList()) {
          if (superset.exerciseLocalIds.length < 2) {
            for (final exercise in session.exercises) {
              if (exercise.supersetId == superset.id) exercise.supersetId = null;
            }
            session.supersets.remove(superset);
          }
        }
        sessions.add(session);
      }
    }

    final mealDays = <MealDayDraft>[];
    final rawDays = json['meal_days'];
    if (rawDays is List) {
      for (final rawDay in rawDays.whereType<Map>()) {
        final dayJson = Map<String, dynamic>.from(rawDay);
        final number = int.tryParse(dayJson['day']?.toString() ?? '') ?? 0;
        if (number < 1 || number > 7) continue;
        final meals = <MealDraft>[];
        final rawMeals = dayJson['meals'];
        if (rawMeals is List) {
          for (final rawMeal in rawMeals.whereType<Map>()) {
            meals.add(
              MealDraft(
                title: rawMeal['title']?.toString() ?? '',
                content: rawMeal['content']?.toString() ?? '',
              ),
            );
          }
        }
        if (meals.isEmpty) continue;
        mealDays.add(
          MealDayDraft(dayNumber: number, enabled: true, meals: meals),
        );
      }
    }

    /// فهرستِ خامِ JSON (title/content) را به آیتم‌های پیش‌نویسِ مکمل/دارو تبدیل می‌کند؛ اگر لیست نبود، لیستِ خالی.
    List<OptionalPlanItemDraft> items(dynamic raw) => raw is List
        ? raw
              .whereType<Map>()
              .map(
                (item) => OptionalPlanItemDraft(
                  title: item['title']?.toString() ?? '',
                  content: item['content']?.toString() ?? '',
                ),
              )
              .toList()
        : <OptionalPlanItemDraft>[];

    final category = json['category'];
    final rawPath = json['category_path'];
    final categoryPath = rawPath is List
        ? rawPath
              .map((item) => item.toString().trim())
              .where((item) => item.isNotEmpty)
              .toList()
        : category == null || category.toString().trim().isEmpty
        ? <String>[]
        : category
              .toString()
              .split(RegExp(r'[/،>]'))
              .map((part) => part.trim())
              .where((part) => part.isNotEmpty)
              .toList();

    final serverOwned =
        json['server_owned'] == true ||
        json['owner_type']?.toString() == 'server';
    return CoachTemplate(
      id: json['id']?.toString() ?? '',
      title: json['title']?.toString() ?? 'تمپلیت بدون عنوان',
      categoryPath: categoryPath,
      summary: json['summary']?.toString() ?? '',
      applyMode: TemplateApplyModeLabel.parse(
        json['apply_mode'] ?? json['mode'],
      ),
      serverOwned: serverOwned,
      canEdit: json.containsKey('can_edit')
          ? json['can_edit'] == true
          : !serverOwned,
      sessions: sessions,
      mealDays: mealDays,
      supplements: items(json['supplements']),
      medications: items(json['medications']),
    );
  }

  /// بدنهٔ ذخیرهٔ تمپلیت برای سرور.
  Map<String, dynamic> toApiPayload() {
    final usableSessions = sessions.where((session) => session.hasContent);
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
    return {
      'title': title.trim(),
      'category_path': categoryPath,
      'apply_mode': applyMode.apiValue,
      if (summary.trim().isNotEmpty) 'summary': summary.trim(),
      'sessions': usableSessions.indexed
          .map(
            (entry) => entry.$2.toServerJson(fallbackNumber: entry.$1 + 1),
          )
          .toList(),
      'meal_days': mealDays
          .where((day) => day.hasContent)
          .map((day) {
            final json = day.toServerJson();
            json.remove('calculate_nutrition');
            return json;
          })
          .toList(),
      'supplements': items(supplements),
      'medications': items(medications),
    };
  }

  /// جلسهٔ متناظرِ این تمپلیت برای جلسهٔ شمارهٔ [sessionIndex] برنامه.
  ///
  /// تمپلیتِ یک‌جلسه‌ای (مثلاً «گرم کردن») به **همهٔ** جلسه‌ها می‌رود؛ تمپلیتِ
  /// چندجلسه‌ای جلسه‌به‌جلسه و اگر برنامه جلسهٔ بیشتری داشت، از اول تکرار می‌شود.
  TrainingSessionDraft? _sessionFor(int sessionIndex) {
    final usable = sessions.where((session) => session.hasContent).toList();
    if (usable.isEmpty || sessionIndex < 0) return null;
    return usable[sessionIndex % usable.length];
  }

  /// حرکت‌های قابلِ افزودن به جلسهٔ [sessionIndex]، با سوپرست‌های خودشان.
  ({List<ProgramExerciseDraft> exercises, List<SupersetDraft> supersets})
  exercisesForSessionWithSupersets(int sessionIndex) {
    final source = _sessionFor(sessionIndex);
    if (source == null) return (exercises: const [], supersets: const []);
    final copy = source.copy();
    for (final exercise in copy.exercises) {
      exercise.sourceTemplateId = id;
      exercise.sourceTemplateSession = sessionIndex;
    }
    return (exercises: copy.exercises, supersets: copy.supersets);
  }

  /// حرکت‌های یک جلسه (با درنظرگرفتنِ سوپرست‌ها).
  List<ProgramExerciseDraft> exercisesForSession(int sessionIndex) =>
      exercisesForSessionWithSupersets(sessionIndex).exercises;

  /// همین تمپلیت را به یک جلسهٔ تازه‌اضافه‌شده هم می‌زند (ابتدا/انتهای جلسه).
  void applyToSession(TrainingSessionDraft target, int sessionIndex) {
    if (applyMode == TemplateApplyMode.replace) return;
    final alreadyApplied = target.exercises.any(
      (exercise) => exercise.sourceTemplateId == id,
    );
    if (alreadyApplied) return;
    final additions = exercisesForSessionWithSupersets(sessionIndex);
    if (additions.exercises.isEmpty) return;
    if (applyMode == TemplateApplyMode.prepend) {
      target.exercises.insertAll(0, additions.exercises);
    } else {
      target.exercises.addAll(additions.exercises);
    }
    target.supersets.addAll(additions.supersets);
  }

  /// تمپلیت را طبقِ applyMode روی پیش‌نویسِ برنامه اعمال می‌کند.
  void applyTo(ManualProgramDraft draft) {
    if (applyMode == TemplateApplyMode.replace) {
      // «جایگزینی» یک برنامهٔ کامل است: هر چه مربی داشت می‌نوشت کنار می‌رود.
      draft.sessions
        ..clear()
        ..addAll(
          sessions.where((session) => session.hasContent).map((session) {
            final copy = session.copy();
            for (final exercise in copy.exercises) {
              exercise.sourceTemplateId = id;
            }
            return copy;
          }),
        );
      if (draft.sessions.isEmpty) draft.sessions.add(TrainingSessionDraft());
      draft.workoutEnabled = true;

      for (final day in draft.mealDays) {
        day.meals
          ..clear()
          ..add(MealDraft());
        day.enabled = false;
      }
      _mergeMeals(draft, prepend: false);
      draft.supplements
        ..clear()
        ..addAll(_copyItems(supplements));
      if (draft.supplements.isEmpty) draft.supplements.add(OptionalPlanItemDraft());
      draft.medications
        ..clear()
        ..addAll(_copyItems(medications));
      if (draft.medications.isEmpty) draft.medications.add(OptionalPlanItemDraft());
      return;
    }

    // «ابتدای جلسه» / «انتهای جلسه»: حرکت‌ها به هر جلسه اضافه می‌شوند و به
    // برنامه‌ای که مربی دارد می‌نویسد کاری ندارند.
    for (
      var sessionIndex = 0;
      sessionIndex < draft.sessions.length;
      sessionIndex += 1
    ) {
      applyToSession(draft.sessions[sessionIndex], sessionIndex);
    }
    _mergeMeals(draft, prepend: applyMode == TemplateApplyMode.prepend);
    _mergeItems(draft.supplements, supplements);
    _mergeItems(draft.medications, medications);
  }

  /// وعده‌های تمپلیت را به روزهای غذاییِ پیش‌نویس (ابتدا یا انتها) می‌افزاید.
  void _mergeMeals(ManualProgramDraft draft, {required bool prepend}) {
    final usable = mealDays.where((day) => day.hasContent).toList();
    if (usable.isEmpty) return;
    draft.nutritionEnabled = true;
    // ۲٫۱ (خواستهٔ مالک): در برنامهٔ دستی روزِ تازه ساخته نمی‌شود. تمپلیتِ یک‌روزه فقط به
    // روزهایی می‌رود که مربی نوشته (اگر هیچ روزی ننوشته، روز ۱)؛ تمپلیتِ چندروزه روز به روز.
    final written = draft.mealDays
        .where((day) => day.hasContent)
        .map((day) => day.dayNumber)
        .toSet();
    for (final target in draft.mealDays) {
      if (usable.length == 1 &&
          !(written.isEmpty
              ? target.dayNumber == 1
              : written.contains(target.dayNumber))) {
        continue;
      }
      final source = usable.length == 1
          ? usable.first
          : usable.firstWhere(
              (day) => day.dayNumber == target.dayNumber,
              orElse: () => MealDayDraft(dayNumber: 0, meals: <MealDraft>[]),
            );
      final additions = source.meals
          .where(
            (meal) =>
                meal.title.trim().isNotEmpty || meal.content.trim().isNotEmpty,
          )
          .map((meal) => MealDraft(title: meal.title, content: meal.content))
          .toList();
      if (additions.isEmpty) continue;
      target.meals.removeWhere(
        (meal) => meal.title.trim().isEmpty && meal.content.trim().isEmpty,
      );
      if (prepend) {
        target.meals.insertAll(0, additions);
      } else {
        target.meals.addAll(additions);
      }
      target.enabled = true;
    }
  }

  /// رونوشتِ عمیقِ آیتم‌های مکمل/دارو.
  static List<OptionalPlanItemDraft> _copyItems(
    List<OptionalPlanItemDraft> source,
  ) => source
      .where(
        (item) => item.title.trim().isNotEmpty || item.content.trim().isNotEmpty,
      )
      .map((item) => OptionalPlanItemDraft(title: item.title, content: item.content))
      .toList();

  /// آیتم‌های تمپلیت را بدونِ تکرار به فهرستِ مقصد می‌افزاید.
  static void _mergeItems(
    List<OptionalPlanItemDraft> target,
    List<OptionalPlanItemDraft> source,
  ) {
    final additions = _copyItems(source)
        .where(
          (item) => !target.any(
            (existing) =>
                existing.title.trim() == item.title.trim() &&
                existing.content.trim() == item.content.trim(),
          ),
        )
        .toList();
    if (additions.isEmpty) return;
    target.removeWhere(
      (item) => item.title.trim().isEmpty && item.content.trim().isEmpty,
    );
    target.addAll(additions);
  }
}

/// فهرستِ تمپلیت‌ها + دسته‌ها از سرور.
class TemplateCatalogResult {
  const TemplateCatalogResult({
    required this.available,
    this.templates = const [],
    this.message,
  });

  final bool available;
  final List<CoachTemplate> templates;
  final String? message;
}
