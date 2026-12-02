// پیاده‌سازیِ غیرِوبِ بازکردنِ آدرس (در این پروژه هیچ‌کار؛ فقط برای کامپایلِ بیلدهای غیرِوب). انتخاب در url_opener.dart با conditional export.

/// نسخه غیروب — این پروژه به‌صورت وب‌سایت اجرا می‌شود و این مسیر فقط برای
/// کامپایل‌شدن بیلدهای غیروب وجود دارد.
///
/// اگر روزی نسخه موبایل لازم شد، اینجا باید `url_launcher` صدا زده شود.
void openExternalUrl(String url) {
  // ignore: avoid_print
  print('openExternalUrl is not supported on this platform: $url');
}
