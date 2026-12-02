// پالتِ رنگ‌های چغر (توکن‌های رنگ): پایه، متن، حاشیه، وضعیت‌ها. بقیهٔ فایل‌ها رنگ را از اینجا می‌گیرند و theme/app_theme.dart از همین‌ها ThemeData می‌سازد.

import 'package:flutter/material.dart';

// ---------------------------------------------------------------------------
// پایه
// ---------------------------------------------------------------------------

/// پس‌زمینه‌ی کل صفحه (پشت کارت‌ها).
const Color backgroundColor = Color(0xffDBE6FF);

/// قاب/کارت اصلی.
const Color framsColor = Color(0xffFFFFFF);

/// رنگ اصلی برند.
const Color primeColor = Color(0xff126F85);

const Color sidbar1Color = Color(0xffE3F1FF);

const Color sidbar2Color = Color(0xff153F74);

/// پس‌زمینه‌ی فیلدهای ورودی.
const Color textfildColor = Color(0xffD9D9D9);

const Color secendtextColor = Color(0xffD9D9D9);

const Color logoColor = Color(0xff163F75);

// ---------------------------------------------------------------------------
// سطح‌ها
// ---------------------------------------------------------------------------

/// کارت‌ها و باکس‌ها.
const Color surfaceColor = Color(0xffFFFFFF);

/// پس‌زمینه‌ی خیلی ملایم (معادل grey.shade50).
const Color surfaceAltColor = Color(0xffFAFAFA);

/// پس‌زمینه‌ی ملایم (معادل grey.shade100) — نوار عنوان جدول، چیپ‌ها.
const Color surfaceMutedColor = Color(0xffF4F6F8);

/// پرکننده‌ی پررنگ‌تر (معادل grey.shade200 وقتی پس‌زمینه است).
const Color fillColor = Color(0xffEDEFF2);

/// حاشیه‌ی معمولی.
const Color borderColor = Color(0xffE3E7EC);

/// حاشیه‌ی پررنگ‌تر (فوکوس، جداکننده‌های مهم).
const Color borderStrongColor = Color(0xffCBD3DC);

/// رنگ سایه‌ها.
const Color shadowColor = Color(0x14000000);

// ---------------------------------------------------------------------------
// متن
// ---------------------------------------------------------------------------

/// متن اصلی (معادل black87).
const Color textPrimaryColor = Color(0xDD000000);

/// متن درجه دو (معادل black54 / grey.shade700).
const Color textSecondaryColor = Color(0xff4A5568);

/// متن کم‌اهمیت (معادل grey.shade600).
const Color textMutedColor = Color(0xff718096);

/// متن بسیار کم‌رنگ (معادل grey.shade400/500 — hint و placeholder).
const Color textFaintColor = Color(0xff9AA5B1);

/// متن/آیکون روی رنگ اصلی.
const Color onPrimaryColor = Color(0xffFFFFFF);

// ---------------------------------------------------------------------------
// رنگ‌های وضعیت
// ---------------------------------------------------------------------------

const Color infoBgColor = Color(0xffE8F1FD);
const Color infoFgColor = Color(0xff1D4ED8);

const Color okBgColor = Color(0xffE7F6EC);
const Color okFgColor = Color(0xff15803D);

const Color warnBgColor = Color(0xffFDF1E1);
const Color warnFgColor = Color(0xffB45309);

const Color dangerBgColor = Color(0xffFDECEC);
const Color dangerFgColor = Color(0xffB91C1C);
const Color dangerBorderColor = Color(0xffF3B6B6);

/// قرمز تو‌پُر برای نشان‌های کوچک (badge) که متن سفید رویشان می‌نشیند.
const Color dangerSolidColor = Color(0xffDC2626);

/// پس‌زمینه‌ی نیمه‌شفاف پشت دیالوگ‌ها.
const Color scrimColor = Color(0x8A000000);