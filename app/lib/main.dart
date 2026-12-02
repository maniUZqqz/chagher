// نقطهٔ ورودِ اپِ فلاتر چغر: main() حافظهٔ مرورگر را گرم می‌کند و MyApp (تم، راست‌به‌چپ، SessionBootstrap) را اجرا می‌کند.
// کلاسِ اصلی: MyApp. صفحهٔ شروع: core/session/session_bootstrap.dart.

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

/// ریشهٔ اپ: MaterialApp با تمِ چغر، راست‌به‌چپ و صفحهٔ شروعِ SessionBootstrap.
class MyApp extends StatelessWidget {
  const MyApp({super.key});

  /// MaterialApp را با تم، زبانِ فارسی و رفتارِ اسکرولِ سفارشی می‌سازد.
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
