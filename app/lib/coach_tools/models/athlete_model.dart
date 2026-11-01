class CoachAthlete {
  const CoachAthlete({
    required this.id,
    required this.name,
    this.age,
    this.gender,
    this.height,
    this.weight,
    this.goal = '',
    this.injuries = '',
    this.foodAllergies = '',
    this.clientUserId,
    this.isActivated = false,
    this.autoCreated = false,
    this.createdAt,
  });

  final int id;
  final String name;
  final int? age;
  final String? gender;
  final double? height;
  final double? weight;
  final String goal;
  final String injuries;
  final String foodAllergies;
  final int? clientUserId;
  final bool isActivated;

  /// پروفایلی که سرور هنگامِ ساختِ برنامه برای یک نامِ تازه ساخته است.
  final bool autoCreated;
  final DateTime? createdAt;

  String get displayName => name.trim().isEmpty ? 'ورزشکار بدون نام' : name;

  factory CoachAthlete.fromJson(Map<String, dynamic> json) {
    return CoachAthlete(
      id: _asInt(json['id']) ?? 0,
      name: _asText(json['name']),
      age: _asInt(json['age']),
      gender: _nullableText(json['gender']),
      height: _asDouble(json['height']),
      weight: _asDouble(json['weight']),
      goal: _asText(json['goal']),
      injuries: _asText(json['injuries']),
      foodAllergies: _asText(json['food_allergies']),
      clientUserId: _asInt(json['client_user']),
      isActivated: json['is_used'] == true,
      autoCreated: json['auto_created'] == true,
      createdAt: _asDate(json['created_at']),
    );
  }
}

/// وضعیتِ اعتبارِ یک برنامه — همان عددی که سرور حساب کرده.
enum ProgramValidity { active, expired, none }

class AthleteProgramSummary {
  const AthleteProgramSummary({
    required this.id,
    required this.name,
    required this.programType,
    required this.programDays,
    this.createdAt,
    this.exerciseHistory = '',
    this.validityDays,
    this.serverExpiresAt,
    this.remainingDays,
    this.validity = ProgramValidity.none,
    this.source = '',
  });

  final int id;
  final String name;
  final String programType;
  final int programDays;
  final DateTime? createdAt;
  final String exerciseHistory;

  /// اعتباری که مربی هنگامِ ساخت انتخاب کرده (روز).
  final int? validityDays;
  final DateTime? serverExpiresAt;
  final int? remainingDays;
  final ProgramValidity validity;
  final String source;

  String get typeLabel {
    switch (programType) {
      case 'meal':
        return 'غذایی';
      case 'both':
        return 'ورزشی و غذایی';
      default:
        return 'ورزشی';
    }
  }

  String get dateLabel => formatCoachDate(createdAt);

  /// «۱۲ روز مانده» / «تمام شده» / «بدون اعتبار».
  String get validityLabel {
    switch (validity) {
      case ProgramValidity.active:
        return '${remainingDays ?? 0} روز مانده';
      case ProgramValidity.expired:
        return 'اعتبار تمام شده';
      case ProgramValidity.none:
        return 'بدون تاریخ اعتبار';
    }
  }

  bool get hasWorkout => programType == 'workout' || programType == 'both';
  bool get hasMeal => programType == 'meal' || programType == 'both';

  /// تاریخِ پایان: از سرور؛ برنامه‌ای که اعتبار ندارد پایان ندارد.
  DateTime? get expiresAt => serverExpiresAt;

  factory AthleteProgramSummary.fromJson(Map<String, dynamic> json) {
    final status = _asText(json['validity_status']);
    return AthleteProgramSummary(
      id: _asInt(json['id']) ?? 0,
      name: _asText(json['name'], fallback: 'برنامه بدون نام'),
      programType: _asText(json['program_type'], fallback: 'workout'),
      programDays: _asInt(json['program_days']) ?? 0,
      createdAt: _asDate(json['created_at']),
      exerciseHistory: _asText(json['exercise_history']),
      validityDays: _asInt(json['validity_days']),
      serverExpiresAt: _asDate(json['expires_at']),
      remainingDays: _asInt(json['remaining_days']),
      validity: status == 'active'
          ? ProgramValidity.active
          : status == 'expired'
          ? ProgramValidity.expired
          : ProgramValidity.none,
      source: _asText(json['source']),
    );
  }
}

class AthleteProgramDetail {
  const AthleteProgramDetail({
    required this.summary,
    this.generatedWorkout = '',
    this.generatedMealPlan = '',
    this.source = '',
  });

  final AthleteProgramSummary summary;
  final String generatedWorkout;
  final String generatedMealPlan;
  final String source;

  factory AthleteProgramDetail.fromJson(Map<String, dynamic> json) {
    return AthleteProgramDetail(
      summary: AthleteProgramSummary.fromJson(json),
      generatedWorkout: _asText(json['generated_workout']),
      generatedMealPlan: _asText(json['generated_meal_plan']),
      source: _asText(json['source']),
    );
  }
}

class AthleteWithPrograms {
  const AthleteWithPrograms({
    required this.athlete,
    this.programs = const [],
    this.programsLoading = false,
    this.programsError,
  });

  final CoachAthlete athlete;
  final List<AthleteProgramSummary> programs;
  final bool programsLoading;
  final String? programsError;

  int get programCount => programs.length;
  DateTime? get lastProgramDate =>
      programs.isEmpty ? null : programs.first.createdAt;

  /// وضعیتِ آخرین برنامه — همان که روی کارتِ ورزشکار نشان داده می‌شود.
  AthleteProgramSummary? get latestProgram =>
      programs.isEmpty ? null : programs.first;

  AthleteWithPrograms copyWith({
    CoachAthlete? athlete,
    List<AthleteProgramSummary>? programs,
    bool? programsLoading,
    String? programsError,
    bool clearError = false,
  }) {
    return AthleteWithPrograms(
      athlete: athlete ?? this.athlete,
      programs: programs ?? this.programs,
      programsLoading: programsLoading ?? this.programsLoading,
      programsError: clearError ? null : programsError ?? this.programsError,
    );
  }

  factory AthleteWithPrograms.fromJson(Map<String, dynamic> json) {
    final rawPrograms = json['programs'];
    return AthleteWithPrograms(
      athlete: CoachAthlete.fromJson(json),
      programs: rawPrograms is List
          ? rawPrograms
                .whereType<Map>()
                .map(
                  (item) => AthleteProgramSummary.fromJson(
                    Map<String, dynamic>.from(item),
                  ),
                )
                .toList()
          : const [],
    );
  }
}

/// یک ردیفِ صفِ «برنامه‌های تمام‌شده» در داشبورد.
class RenewalItem {
  const RenewalItem({
    required this.athlete,
    required this.program,
    required this.expiresAt,
  });

  final CoachAthlete athlete;
  final AthleteProgramSummary program;
  final DateTime expiresAt;

  static RenewalItem? fromJson(Map<String, dynamic> json) {
    final rawAthlete = json['athlete'];
    final rawProgram = json['program'];
    if (rawAthlete is! Map || rawProgram is! Map) return null;
    final program = AthleteProgramSummary.fromJson(
      Map<String, dynamic>.from(rawProgram),
    );
    final expires = _asDate(json['expired_at']) ?? program.expiresAt;
    if (expires == null) return null;
    return RenewalItem(
      athlete: CoachAthlete.fromJson(Map<String, dynamic>.from(rawAthlete)),
      program: program,
      expiresAt: expires,
    );
  }
}

String formatCoachDate(DateTime? value) {
  if (value == null) return '—';
  final local = value.toLocal();
  return '${local.year}/${local.month.toString().padLeft(2, '0')}/${local.day.toString().padLeft(2, '0')}';
}

String _asText(dynamic value, {String fallback = ''}) {
  final text = value?.toString().trim() ?? '';
  return text.isEmpty ? fallback : text;
}

String? _nullableText(dynamic value) {
  final text = _asText(value);
  return text.isEmpty ? null : text;
}

int? _asInt(dynamic value) {
  if (value is int) return value;
  return int.tryParse(value?.toString() ?? '');
}

double? _asDouble(dynamic value) {
  if (value is num) return value.toDouble();
  return double.tryParse(value?.toString() ?? '');
}

DateTime? _asDate(dynamic value) {
  if (value is DateTime) return value;
  return DateTime.tryParse(value?.toString() ?? '');
}
