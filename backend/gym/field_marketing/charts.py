"""نمودارِ میله‌ایِ SVG ِ سمتِ سرور برای گزارش‌های بازاریاب (بی‌جاوااسکریپت و بی‌CDN؛ در PDF هم همین کار می‌کند).

قاعده‌ها: هر نمودار یک سری و یک محور (دو اندازهٔ ناهم‌مقیاس ⇒ دو نمودار)، رنگِ برندِ چغر، میله‌های باریک با سرِ گردِ ۴px و فاصلهٔ ۲px،
خطوطِ راهنمای کم‌رنگ، برچسبِ فقط بیشینه، و برای هر ستون یک ناحیهٔ نامرئیِ تمام‌قد با <title> (راهنمای شناور هنگامِ اشاره).
جدولِ همان داده همیشه کنارِ نمودار هست (دسترس‌پذیری).
"""
from django.utils.html import escape
from django.utils.safestring import mark_safe

from . import fmt

BAR = '#126F85'
GRID = '#E3E8F0'
INK = '#4A5566'


def bar_chart(points, value_key, title, money=False, width=640, height=200):
    """points: فهرستِ dict با 'short' (برچسبِ محور) و value_key؛ خروجی: SVG ِ امن (mark_safe). داده‌ی خالی ⇒ پیامِ «داده‌ای نیست»."""
    vals = [max(0, int(p.get(value_key) or 0)) for p in points]
    if not points:
        return mark_safe('<p class="muted">داده‌ای نیست.</p>')
    top = max(vals) or 1
    left, right, tpad, bpad = 8, 8, 22, 26
    plot_w, plot_h = width - left - right, height - tpad - bpad
    n = len(points)
    slot = plot_w / n
    bar_w = max(4.0, min(28.0, slot - 2))
    show = fmt.money if money else fmt.fa
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="100%%" role="img" aria-label="%s" '
             'style="max-width:%dpx;direction:ltr;font-family:Vazirmatn,Tahoma,sans-serif">' % (width, height, escape(title), width),
             '<title>%s</title>' % escape(title)]
    for frac in (0.5, 1.0):
        y = tpad + plot_h * (1 - frac)
        parts.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="%s" stroke-width="1"/>' % (left, width - right, y, y, GRID))
    base_y = tpad + plot_h
    parts.append('<line x1="%d" x2="%d" y1="%.1f" y2="%.1f" stroke="#C9D2DF" stroke-width="1"/>' % (left, width - right, base_y, base_y))
    peak = vals.index(top) if any(vals) else -1
    for i, (p, v) in enumerate(zip(points, vals)):
        cx = left + slot * i + slot / 2
        h = (plot_h * v / top) if v else 0
        tip = '%s: %s' % (p.get('label') or p.get('short'), show(v))
        parts.append('<g class="fm-bar"><title>%s</title>' % escape(tip))
        parts.append('<rect x="%.1f" y="%d" width="%.1f" height="%d" fill="transparent"/>' % (left + slot * i, tpad, slot, plot_h + bpad))
        if h > 0:
            r = min(4.0, bar_w / 2, h)
            x0, y0 = cx - bar_w / 2, base_y - h
            parts.append('<path d="M%.1f,%.1f V%.1f Q%.1f,%.1f %.1f,%.1f H%.1f Q%.1f,%.1f %.1f,%.1f V%.1f Z" fill="%s"/>' % (
                x0, base_y, y0 + r, x0, y0, x0 + r, y0, x0 + bar_w - r, x0 + bar_w, y0, x0 + bar_w, y0 + r, base_y, BAR))
        parts.append('</g>')
        if n <= 14 or i % 2 == (n - 1) % 2:
            parts.append('<text x="%.1f" y="%d" font-size="10" fill="%s" text-anchor="middle">%s</text>' % (
                cx, height - 8, INK, escape(p.get('short') or '')))
        if i == peak and v:
            parts.append('<text x="%.1f" y="%.1f" font-size="11" font-weight="700" fill="#1F2733" text-anchor="middle">%s</text>' % (
                cx, base_y - h - 5, escape(show(v))))
    parts.append('</svg>')
    return mark_safe(''.join(parts))
