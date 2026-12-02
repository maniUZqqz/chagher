// تشخیصِ نوعِ دستگاه (موبایل/تبلت/دسکتاپ) و نقطه‌های شکستِ عرض؛ صفحه‌ها (dashboard، buy_token، help، history…) برای چیدمانِ واکنش‌گرا از آن استفاده می‌کنند.

import 'package:flutter/widgets.dart';

/// نقطه‌های شکستِ عرضِ صفحه (موبایل/تبلت/دسکتاپ).
class AppBreakpoints {
  static const double mobile = 600;
  static const double tablet = 1100; // کمی فاصله امن از 1024
}

/// نوعِ دستگاه بر پایهٔ کوتاه‌ترین ضلع: موبایل، تبلت یا دسکتاپ.
enum AppDeviceType { mobile, tablet, desktop }

/// کمکی‌های واکنش‌گرا (تشخیصِ نوعِ دستگاه).
class AppResponsive {
  /// نوعِ دستگاه را از اندازهٔ صفحه (مستقل از چرخش) برمی‌گرداند.
  static AppDeviceType deviceType(BuildContext context) {
    // shortestSide مستقل از چرخش صفحه است
    final shortestSide = MediaQuery.sizeOf(context).shortestSide;

    if (shortestSide < AppBreakpoints.mobile) {
      return AppDeviceType.mobile;
    }
    if (shortestSide < AppBreakpoints.tablet) {
      return AppDeviceType.tablet;
    }
    return AppDeviceType.desktop;
  }

// بقیه‌ی متدها همون‌طور که هست می‌مونن
}