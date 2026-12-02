// نقطهٔ ورودِ اپِ فلاتر چغر: main() حافظهٔ مرورگر را گرم می‌کند و MyApp (یک MaterialApp با صفحهٔ شروعِ SessionBootstrap) را اجرا می‌کند.
// کلاسِ اصلی: MyApp. صفحهٔ شروع: core/session/session_bootstrap.dart.
// ⚠ MaterialApp این‌جا فقط debugShowCheckedModeBanner، scrollBehavior و home را می‌دهد؛ تمِ چغر (theme/app_theme.dart)،
//   زبانِ فارسی (locale) و جهتِ راست‌به‌چپ این‌جا اعمال نمی‌شوند: رنگ‌ها را صفحه‌ها مستقیم از colors.dart می‌گیرند و
//   راست‌به‌چپ را هر صفحه خودش با Directionality(textDirection: TextDirection.rtl) می‌گذارد.

import 'package:flutter/gestures.dart';
import 'package:flutter/material.dart';

import 'core/session/session_bootstrap.dart';
import 'core/session/session_store.dart';

/// نقطهٔ ورودِ اپ: بایندینگ فلاتر و حافظهٔ مرورگر را گرم می‌کند و MyApp را اجرا می‌کند.
Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();

  // نمونه‌ی حافظه‌ی مرورگر یک بار همین‌جا گرم می‌شود تا خواندن توکن در
  // مسیرهای داغ (هر درخواست API) منتظر مقداردهی اولیه نماند.
  await SessionStore.prefs();

  runApp(const MyApp());
}

/// ریشهٔ اپ: یک MaterialApp با رفتارِ اسکرولِ سفارشی و صفحهٔ شروعِ SessionBootstrap (بدونِ theme، locale و جهتِ سراسری).
class MyApp extends StatelessWidget {
  const MyApp({super.key});

  /// MaterialApp را فقط با debugShowCheckedModeBanner=false، AppScrollBehavior و home=SessionBootstrap می‌سازد.
  /// (برای اعمالِ تمِ چغر باید theme: buildAppTheme() به این MaterialApp اضافه شود؛ تغییرِ کد است.)
  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      debugShowCheckedModeBanner: false,

      scrollBehavior: const AppScrollBehavior(),

      home: const SessionBootstrap(),
    );
  }
}

/// رفتارِ اسکرولِ اپ: ماوس و لمس هر دو می‌توانند بکشند (برای وب/دسکتاپ).
class AppScrollBehavior extends MaterialScrollBehavior {
  const AppScrollBehavior();

  /// دستگاه‌هایی که اجازهٔ کشیدن دارند (لمس، ماوس، قلم…).
  @override
  Set<PointerDeviceKind> get dragDevices => {
    PointerDeviceKind.touch,
    PointerDeviceKind.mouse,
    PointerDeviceKind.trackpad,
    PointerDeviceKind.stylus,
    PointerDeviceKind.unknown,
  };
}
