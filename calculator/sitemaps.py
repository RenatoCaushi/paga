from django.contrib.sitemaps import Sitemap
from django.urls import reverse


class StaticViewSitemap(Sitemap):
    protocol = "https"
    changefreq = "monthly"

    def items(self):
        return ["index", "payslip", "overtime", "notice", "maternity", "privacy"]

    def location(self, item):
        return reverse(item)

    def priority(self, item):
        return {"index": 1.0, "payslip": 0.8, "overtime": 0.8, "notice": 0.8, "maternity": 0.8}.get(item, 0.3)
