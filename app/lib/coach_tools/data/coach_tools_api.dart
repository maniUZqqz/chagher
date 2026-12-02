// تماس‌های HTTP ابزارهای مربی (CoachToolsApi): کتابخانهٔ حرکت‌ها، سهمیهٔ برنامهٔ دستی، ورزشکاران، PDF، تمپلیت‌ها و درخواست‌های AI. صفحه‌های coach_tools از آن استفاده می‌کنند.

import 'dart:typed_data';

import '../../core/network/api_config.dart';
import '../../core/network/server_endpoints.dart';
import '../../rigester-login/token_manegment.dart';
import '../models/athlete_model.dart';
import '../models/coach_template.dart';
import '../models/exercise_model.dart';
import '../models/manual_program_models.dart';

/// خطای ابزارهای مربی (پیامِ فارسی برای نمایش).
class CoachToolsException implements Exception {
  const CoachToolsException(this.message, {this.statusCode = 0, this.data});

  final String message;
  final int statusCode;
  final Map<String, dynamic>? data;

  /// پیامِ خطا.
  @override
  String toString() => message;
}

/// نتیجهٔ یک عملیاتِ ساده (موفق؟ پیام).
class FeatureActionResult {
  const FeatureActionResult({
    required this.available,
    required this.success,
    required this.message,
  });

  final bool available;
  final bool success;
  final String message;
}

/// تماس‌های HTTP ابزارهای مربی: کتابخانهٔ حرکت‌ها، سهمیهٔ برنامهٔ دستی، ورزشکاران و برنامه‌هایشان، PDF، تمپلیت‌ها و محاسبه/پیش‌نویسِ AI.
class CoachToolsApi {
  CoachToolsApi({ApiService? apiService})
    : _apiService = apiService ?? ApiService();

  final ApiService _apiService;

  /// صفحه‌ای از کتابخانهٔ حرکت‌ها با جست‌وجو و فیلتر (دستگاه، عضله، دسته).
  Future<ExercisePageResult> fetchExercises({
    String query = '',
    String equipment = '',
    String bodyPart = '',
    String category = '',
    int page = 1,
    int pageSize = 50,
  }) async {
    final parameters = <String, String>{
      if (query.trim().isNotEmpty) 'search': query.trim(),
      if (equipment.trim().isNotEmpty) 'equipment': equipment.trim(),
      if (bodyPart.trim().isNotEmpty) 'body_part': bodyPart.trim(),
      if (category.trim().isNotEmpty) 'category': category.trim(),
      'page': '$page',
      'page_size': '$pageSize',
    };
    final endpoint = _withQuery(ServerEndpoints.exerciseLibrary, parameters);
    final response = await _apiService.get(endpoint: endpoint);
    return ExercisePageResult.fromJson(_requireMap(response));
  }

  /// حرکت‌های ساختهٔ خودِ مربی.
  Future<List<CoachExercise>> fetchMyExercises() async {
    final response = await _apiService.get(
      endpoint: ServerEndpoints.myExercises,
    );
    final data = _requireMap(response);
    final rawResults = data['results'];
    if (rawResults is! List) return const [];
    return rawResults
        .whereType<Map>()
        .map((item) => CoachExercise.fromJson(Map<String, dynamic>.from(item)))
        .toList();
  }

  /// سهمیه و هزینهٔ برنامهٔ دستی برای یک ورزشکار.
  Future<ManualProgramQuota> fetchManualQuota({
    required String athleteName,
    int? athleteId,
  }) async {
    final endpoint = _withQuery(ServerEndpoints.manualProgramQuota, {
      if (athleteName.trim().isNotEmpty) 'name': athleteName.trim(),
      if (athleteId != null) 'gym_client': '$athleteId',
    });
    final response = await _apiService.get(endpoint: endpoint);
    return ManualProgramQuota.fromJson(_requireMap(response));
  }

  /// ساختِ برنامهٔ دستی. «محاسبه هوشمند» و «درخواستِ سریع از هوش مصنوعی»
  /// برای تغذیه هم در همین درخواست انجام می‌شوند، پس مهلتِ طولانی لازم است.
  Future<ManualProgramResult> createManualProgram(
    ManualProgramDraft draft,
  ) async {
    final response = await _apiService.post(
      endpoint: ServerEndpoints.manualPrograms,
      body: draft.toServerPayload(),
      timeout: ApiConfig.programGenerationTimeout,
    );
    return ManualProgramResult.fromJson(_requireMap(response));
  }

  /// همهٔ ورزشکارهای مربی (همراهِ پروفایل‌هایی که سرور از روی نام ساخته).
  Future<List<CoachAthlete>> fetchAthletes() async {
    final response = await _apiService.get(
      endpoint: ServerEndpoints.gymClientsAll,
    );
    if (!response.success) throw _exception(response);
    final rawData = response.data;
    final rawItems = rawData is List
        ? rawData
        : rawData is Map
        ? rawData['results']
        : null;
    if (rawItems is! List) return const [];
    return rawItems
        .whereType<Map>()
        .map((item) => CoachAthlete.fromJson(Map<String, dynamic>.from(item)))
        .where((athlete) => athlete.id > 0)
        .toList();
  }

  /// فهرستِ برنامه‌های یک ورزشکار.
  Future<List<AthleteProgramSummary>> fetchAthletePrograms(
    int athleteId,
  ) async {
    final response = await _apiService.get(
      endpoint: ServerEndpoints.programsHistoryForClient(athleteId),
    );
    if (!response.success) throw _exception(response);
    final rawItems = response.data;
    if (rawItems is! List) return const [];
    return rawItems
        .whereType<Map>()
        .map(
          (item) =>
              AthleteProgramSummary.fromJson(Map<String, dynamic>.from(item)),
        )
        .toList();
  }

  /// پروفایل‌ها با همهٔ برنامه‌ها، تاریخ و وضعیتِ اعتبار — در یک درخواست.
  Future<List<AthleteWithPrograms>> fetchAthletesWithPrograms({
    int? limit,
  }) async {
    final response = await _apiService.get(
      endpoint: ServerEndpoints.coachAthletes,
    );
    final data = _requireMap(response);
    final rawItems = data['results'];
    if (rawItems is! List) return const [];
    final items = rawItems
        .whereType<Map>()
        .map((item) => AthleteWithPrograms.fromJson(Map<String, dynamic>.from(item)))
        .where((item) => item.athlete.id > 0)
        .toList();
    return limit == null || items.length <= limit ? items : items.take(limit).toList();
  }

  /// صفِ «برنامه‌های تمام‌شده» برای داشبورد (سرور حساب می‌کند).
  Future<List<RenewalItem>> fetchRenewals() async {
    final response = await _apiService.get(
      endpoint: ServerEndpoints.coachRenewals,
    );
    final data = _requireMap(response);
    final rawItems = data['results'];
    if (rawItems is! List) return const [];
    return rawItems
        .whereType<Map>()
        .map((item) => RenewalItem.fromJson(Map<String, dynamic>.from(item)))
        .whereType<RenewalItem>()
        .toList();
  }

  /// «فعلاً بی‌خیال»: ورزشکار از صف برداشته می‌شود؛ پروفایلش می‌ماند.
  Future<void> dismissRenewal(int programId) async {
    final response = await _apiService.post(
      endpoint: ServerEndpoints.coachRenewalDismiss,
      body: {'program_id': programId},
    );
    if (!response.success) throw _exception(response);
  }

  /// ویرایشِ جزئیِ مشخصاتِ ورزشکار.
  Future<CoachAthlete> updateAthlete(
    int athleteId,
    Map<String, dynamic> payload,
  ) async {
    final response = await _apiService.patch(
      endpoint: ServerEndpoints.gymClient(athleteId),
      body: payload,
    );
    return CoachAthlete.fromJson(_requireMap(response));
  }

  /// جزئیاتِ یک برنامه.
  Future<AthleteProgramDetail> fetchProgramDetail(int programId) async {
    final response = await _apiService.get(
      endpoint: ServerEndpoints.program(programId),
    );
    return AthleteProgramDetail.fromJson(_requireMap(response));
  }

  /// PDFِ برنامه (ورزشی/غذایی/هر دو) را بایت می‌گیرد.
  Future<Uint8List> downloadProgramPdf({
    required int programId,
    required String programType,
  }) async {
    final endpoint = switch (programType) {
      'workout' => ServerEndpoints.programPdfWorkout(programId),
      'meal' => ServerEndpoints.programPdfMeal(programId),
      _ => ServerEndpoints.programPdf(programId),
    };
    final bytes = await _apiService.getBytes(endpoint: endpoint);
    if (bytes == null || bytes.isEmpty) {
      throw const CoachToolsException('دریافت فایل PDF ناموفق بود.');
    }
    return bytes;
  }

  /// فهرستِ تمپلیت‌ها (عمومی و شخصی).
  Future<TemplateCatalogResult> fetchTemplates() async {
    final response = await _apiService.get(
      endpoint: ServerEndpoints.coachTemplates,
    );
    final data = _requireMap(response);
    final rawTemplates = data['results'] ?? data['templates'];
    final templates = rawTemplates is List
        ? rawTemplates
              .whereType<Map>()
              .map(
                (item) =>
                    CoachTemplate.fromJson(Map<String, dynamic>.from(item)),
              )
              .toList()
        : <CoachTemplate>[];
    return TemplateCatalogResult(available: true, templates: templates);
  }

  /// تمپلیتِ تازه ساخته می‌شود و تمپلیتِ موجود (با شناسه) ویرایش.
  Future<FeatureActionResult> saveTemplate(CoachTemplate template) async {
    final response = template.isNew
        ? await _apiService.post(
            endpoint: ServerEndpoints.coachTemplates,
            body: template.toApiPayload(),
          )
        : await _apiService.put(
            endpoint: ServerEndpoints.coachTemplate(template.id),
            body: template.toApiPayload(),
          );
    return FeatureActionResult(
      available: true,
      success: response.success,
      message: response.success
          ? 'تمپلیت ذخیره شد.'
          : response.error ?? 'ذخیره تمپلیت ناموفق بود.',
    );
  }

  /// یک تمپلیتِ شخصی را حذف می‌کند.
  Future<FeatureActionResult> deleteTemplate(CoachTemplate template) async {
    final response = await _apiService.delete(
      endpoint: ServerEndpoints.coachTemplate(template.id),
    );
    return FeatureActionResult(
      available: true,
      success: response.success,
      message: response.success
          ? 'تمپلیت حذف شد.'
          : response.error ?? 'حذف تمپلیت ناموفق بود.',
    );
  }

  /// درخواستِ محاسبهٔ تغذیه (اگر سرویس وصل نباشد پیامِ مناسب برمی‌گردد).
  Future<FeatureActionResult> requestNutritionAnalysis(
    Map<String, dynamic> payload,
  ) async {
    if (ServerEndpoints.nutritionAnalysis.trim().isEmpty) {
      return const FeatureActionResult(
        available: false,
        success: false,
        message: 'محاسبه محتویات پس از اتصال سرویس فعال می‌شود.',
      );
    }
    final response = await _apiService.post(
      endpoint: ServerEndpoints.nutritionAnalysis,
      body: payload,
    );
    return FeatureActionResult(
      available: true,
      success: response.success,
      message: response.success
          ? 'محاسبه انجام شد.'
          : response.error ?? 'محاسبه ناموفق بود.',
    );
  }

  /// درخواستِ پیش‌نویسِ یک بخش با AI.
  Future<FeatureActionResult> requestSectionDraft({
    required String sectionType,
    required String prompt,
  }) async {
    if (ServerEndpoints.sectionDraftGeneration.trim().isEmpty) {
      return const FeatureActionResult(
        available: false,
        success: false,
        message: 'تهیه پیش‌نویس پس از اتصال سرویس فعال می‌شود.',
      );
    }
    final response = await _apiService.post(
      endpoint: ServerEndpoints.sectionDraftGeneration,
      body: {'type': sectionType, 'prompt': prompt},
    );
    return FeatureActionResult(
      available: true,
      success: response.success,
      message: response.success
          ? 'پیش‌نویس آماده شد.'
          : response.error ?? 'تهیه پیش‌نویس ناموفق بود.',
    );
  }

  /// بدنهٔ پاسخ را Map می‌کند؛ ساختارِ نامعتبر ⇒ خطا.
  Map<String, dynamic> _requireMap(ApiResponse response) {
    if (!response.success) throw _exception(response);
    if (response.data is Map) {
      return Map<String, dynamic>.from(response.data as Map);
    }
    throw const CoachToolsException('ساختار پاسخ سرور قابل خواندن نیست.');
  }

  /// از پاسخِ ناموفق CoachToolsException با پیامِ سرور می‌سازد.
  CoachToolsException _exception(ApiResponse response) {
    return CoachToolsException(
      response.error ?? 'ارتباط با سرور ناموفق بود.',
      statusCode: response.statusCode,
      data: response.data is Map
          ? Map<String, dynamic>.from(response.data as Map)
          : null,
    );
  }

  /// پارامترهای query را به endpoint می‌چسباند.
  String _withQuery(String endpoint, Map<String, String> parameters) {
    if (parameters.isEmpty) return endpoint;
    return '$endpoint?${Uri(queryParameters: parameters).query}';
  }
}
