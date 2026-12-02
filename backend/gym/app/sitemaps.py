"""نقشهٔ سایتِ صفحه‌های ثابت و پست‌های وبلاگ (به gym/urls.py وصل است)."""

from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from .models import BlogPost


class StaticViewSitemap(Sitemap):
    """صفحه‌های ثابتِ سایتِ معرفی."""
    changefreq = 'weekly'
    priority = 0.8

    def items(self):
        """نامِ آدرسِ صفحه‌های ثابت (home، features، blog_list، about، contact)."""
        return ['home', 'features', 'blog_list', 'about', 'contact']

    def location(self, item):
        """آدرسِ هر نام (reverse)."""
        return reverse(item)

    def priority(self, item):
        """اولویتِ هر صفحه در sitemap (صفحهٔ اصلی ۱٫۰)."""
        priorities = {
            'home': 1.0,
            'features': 0.9,
            'blog_list': 0.9,
            'about': 0.6,
            'contact': 0.7,
        }
        return priorities.get(item, 0.5)


class BlogPostSitemap(Sitemap):
    """پست‌های منتشرشدهٔ وبلاگ."""
    changefreq = 'weekly'
    priority = 0.7

    def items(self):
        """پست‌های منتشرشده به ترتیبِ تازگی."""
        return BlogPost.objects.filter(is_published=True).order_by('-updated_at')

    def lastmod(self, obj):
        """زمانِ آخرین تغییرِ پست."""
        return obj.updated_at
