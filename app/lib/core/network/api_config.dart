// آدرسِ پایهٔ سرور (production یا محلی) و تبدیلِ endpoint/مسیرِ رسانه به آدرسِ کامل. تنها جایی که آدرسِ سرور در آن نوشته می‌شود؛ مسیرها در server_endpoints.dart.

import 'package:flutter/foundation.dart' show kIsWeb;

/// آدرسِ پایهٔ سرور (production یا محلی) و ساختِ Uri برای هر endpoint و آدرسِ رسانه.
class ApiConfig {
  ApiConfig._();

  /// سرورِ اصلی (production). اپِ موبایل و دسکتاپ همیشه به همین وصل می‌شوند.
  static const String productionApiBaseUrl = 'https://chagher.ir/api/';

  /// اگر هنگام بیلد `--dart-define=API_BASE_URL=...` داده شود، همان برنده است.
  static const String _compiledApiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: '',
  );

  /// آدرسِ پایهٔ API.
  ///
  /// نسخهٔ وب وقتی روی یکی از دامنه‌های چغر باز شده (مثلاً panel.chagher.ir)
  /// API را از **همان دامنه** صدا می‌زند (هر دامنهٔ چغر `/api/` و `/media/`
  /// را به همان سرور می‌رساند). این‌طوری عکسِ پروفایل و عکسِ حرکت‌ها
  /// هم‌مبدأ می‌مانند و مرورگر به خاطرِ CORS جلویشان را نمی‌گیرد.
  static String get apiBaseUrl {
    if (_compiledApiBaseUrl.isNotEmpty) return _compiledApiBaseUrl;
    if (kIsWeb) {
      final page = Uri.base;
      final host = page.host.toLowerCase();
      if (host == 'chagher.ir' || host.endsWith('.chagher.ir')) {
        return '${page.origin}/api/';
      }
    }
    return productionApiBaseUrl;
  }

  static const Duration requestTimeout = Duration(seconds: 15);
  static const Duration shortRequestTimeout = Duration(seconds: 10);
  static const Duration longRequestTimeout = Duration(seconds: 30);

  /// تولید برنامه با هوش مصنوعی — از بقیه‌ی مسیرها بسیار کندتر است و با
  /// تایم‌اوت معمولی، درخواستی که روی سرور موفق می‌شود روی کلاینت
  /// «ناموفق» گزارش می‌شد و مربی توکنش را سوخته می‌دید.
  static const Duration programGenerationTimeout = Duration(minutes: 3);

  /// آدرسِ کاملِ endpoint (اسلش و https را مرتب می‌کند) به‌صورتِ Uri.
  static Uri uri(String endpoint) {
    if (endpoint.startsWith('http://') || endpoint.startsWith('https://')) {
      return Uri.parse(endpoint);
    }

    final apiBase = apiBaseUrl;
    final base = apiBase.endsWith('/')
        ? apiBase.substring(0, apiBase.length - 1)
        : apiBase;
    final path = endpoint.startsWith('/') ? endpoint : '/$endpoint';

    return Uri.parse('$base$path');
  }

  /// مسیرِ نسبیِ فایلِ رسانه (عکس/GIF) را به آدرسِ کاملِ سرور تبدیل می‌کند.
  static String resolveMediaUrl(String path) {
    if (path.isEmpty) return path;
    final apiUri = Uri.parse(apiBaseUrl);
    if (path.startsWith('http://') || path.startsWith('https://')) {
      final mediaUri = Uri.tryParse(path);
      if (mediaUri != null &&
          mediaUri.scheme == 'http' &&
          apiUri.scheme == 'https' &&
          mediaUri.host == apiUri.host) {
        return mediaUri.replace(scheme: 'https').toString();
      }
      return path;
    }

    final origin =
        '${apiUri.scheme}://${apiUri.host}${apiUri.hasPort ? ':${apiUri.port}' : ''}';

    return path.startsWith('/') ? '$origin$path' : '$origin/$path';
  }
}
