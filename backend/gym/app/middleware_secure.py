"""میان‌افزارِ ForceHttpsMiddleware: درخواستِ مرورگر که nginx آن را «http» علامت زده (X-Forwarded-Proto: http) به https هدایت می‌کند.

چرا لازم است: کوکیِ نشست/CSRF روی سرور «Secure» شد (settings_server.py)؛ مرورگر چنین کوکی‌ای را از http قبول نمی‌کند. در بلوک‌های :80ِ nginx
دامنه‌های chagher.ir و panel. از قبل ریدایرکت هست، ولی app.chagher.ir و my.chagher.ir جنگو را روی http هم بدونِ ریدایرکت سرو می‌کردند؛ این میان‌افزار آن دو را
بی‌دست‌زدن به nginx به https می‌برد. تا همان خط (X-Forwarded-Proto) نباشد یا Host از میزبان‌های چغر نباشد، هیچ کاری نمی‌کند: پروبِ نگهبان/آزمون‌ها
(http://127.0.0.1:8001 بدونِ آن هدر) و گوشیِ پیامک (بلوکِ nginx برایش https علامت می‌زند) دست‌نخورده می‌مانند.
"""
from django.core.exceptions import DisallowedHost
from django.http import HttpResponse, HttpResponsePermanentRedirect

# میزبان‌های چغر که https دارند (گواهیِ Let's Encrypt)
HTTPS_HOSTS = {'chagher.ir', 'www.chagher.ir', 'app.chagher.ir', 'my.chagher.ir', 'panel.chagher.ir'}

# مسیرهایی که هیچ‌وقت ریدایرکت نمی‌شوند (گوشیِ پیامک نمی‌تواند ریدایرکت را پیگیری کند؛ سلامت‌سنج‌ها)
EXEMPT_PREFIXES = ('/api/next-otp', '/api/mark-sent', '/chagher/api/next-otp', '/chagher/api/mark-sent', '/healthz', '/.well-known/')


class ForceHttpsMiddleware:
    """درخواستِ http (به‌گفتهٔ nginx) به یکی از میزبان‌های چغر را با ریدایرکتِ ۳۰۱ به همان آدرس روی https می‌فرستد."""

    def __init__(self, get_response):
        """get_response زنجیرهٔ بعدیِ میان‌افزارها/ویو است (قراردادِ جنگو)."""
        self.get_response = get_response

    def __call__(self, request):
        """اگر شرط‌ها برقرار بود ریدایرکت می‌دهد، وگرنه درخواست را بی‌تغییر ادامه می‌دهد."""
        proto = (request.META.get('HTTP_X_FORWARDED_PROTO') or '').strip().lower()
        if proto == 'http':
            try:
                host = request.get_host().split(':')[0].lower()
            except DisallowedHost:
                return self.get_response(request)
            path = request.path
            if host in HTTPS_HOSTS and not path.startswith(EXEMPT_PREFIXES):
                url = 'https://%s%s' % (host, request.get_full_path())
                if request.method in ('GET', 'HEAD'):
                    return HttpResponsePermanentRedirect(url)
                response = HttpResponse(status=308)   # فرم/POST با همان روش دوباره فرستاده شود
                response['Location'] = url
                return response
        return self.get_response(request)
