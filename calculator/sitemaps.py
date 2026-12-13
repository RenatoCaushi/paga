from django.contrib.sitemaps import Sitemap
from django.urls import reverse

TOOLS = ["payslip", "overtime", "notice", "maternity", "self_employed", "calendar", "news"]


class StaticViewSitemap(Sitemap):
    protocol = "https"
    changefreq = "monthly"

    def items(self):
        return ["index", *TOOLS, "privacy"]

    def location(self, item):
        return reverse(item)

    def priority(self, item):
        if item == "index":
            return 1.0
        return 0.8 if item in TOOLS else 0.3
