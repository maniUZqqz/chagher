// آزمونِ پایه‌ای مدلِ برنامهٔ دستی: پیش‌نویسِ تازه همان شکلی است که صفحهٔ «ساخت برنامه دستی» انتظار دارد.
// (یک جلسه، هفت روزِ تغذیه، اعتبارِ پیش‌فرضِ ۳۰ روز.) اجرا (از پوشهٔ app): flutter test test/widget_test.dart
// (آزمونِ «شمارنده»ی قالبِ خامِ فلاتر که با این اپ ربطی نداشت حذف شد.)

import 'package:chegher_1/coach_tools/models/manual_program_models.dart';
import 'package:flutter_test/flutter_test.dart';

void main() {
  test('fresh manual program draft', () {
    final draft = ManualProgramDraft.fresh();
    expect(draft.sessions, hasLength(1));
    expect(draft.mealDays.map((day) => day.dayNumber).toList(), [
      1,
      2,
      3,
      4,
      5,
      6,
      7,
    ]);
    expect(draft.validityDays, 30);
    expect(draft.nutritionAiMode, isFalse);
  });
}
