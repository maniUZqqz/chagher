"""نقشهٔ سایتِ بخشِ تیم: فهرستِ تیم/نمونه‌کار، صفحهٔ هر عضو و هر پروژهٔ منتشرشده (به gym/urls.py وصل است)."""

from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from app.models import TeamMember

from .models import PortfolioProject


class TeamPagesSitemap(Sitemap):
    """/team/ همیشه؛ /portfolio/ فقط وقتی پروژهٔ منتشرشده‌ای هست (صفحهٔ خالی در نقشه نه)."""
    changefreq = 'weekly'
    priority = 0.6

    def items(self):
        """نامِ آدرس‌ها: team-list و (اگر پروژهٔ منتشرشده هست) portfolio-list."""
        names = ['team-list']
        if PortfolioProject.objects.filter(is_published=True).exists():
            names.append('portfolio-list')
        return names

    def location(self, item):
        """آدرسِ هر نام را با reverse می‌سازد."""
        return reverse(item)


class TeamMemberSitemap(Sitemap):
    """صفحهٔ هر عضوِ منتشرشدهٔ تیم."""
    changefreq = 'monthly'
    priority = 0.6

    def items(self):
        """اعضای منتشرشده‌ای که نامکِ (slug) دارند."""
        return TeamMember.objects.filter(is_published=True).exclude(slug='').order_by('order', 'id')

    def lastmod(self, obj):
        """زمانِ آخرین تغییرِ عضو."""
        return obj.updated_at


class PortfolioProjectSitemap(Sitemap):
    """صفحهٔ هر پروژهٔ منتشرشدهٔ نمونه‌کار."""
    changefreq = 'monthly'
    priority = 0.6

    def items(self):
        """پروژه‌های منتشرشده به ترتیبِ تازگی."""
        return PortfolioProject.objects.filter(is_published=True).order_by('-updated_at')

    def lastmod(self, obj):
        """زمانِ آخرین تغییرِ پروژه."""
        return obj.updated_at
