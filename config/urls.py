from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.templatetags.static import static
from django.urls import include, path
from django.views.generic import RedirectView

from calculator.sitemaps import StaticViewSitemap
from calculator.views import robots_txt

urlpatterns = [
    path("admin/", admin.site.urls),
    path("robots.txt", robots_txt, name="robots_txt"),
    path("sitemap.xml", sitemap, {"sitemaps": {"static": StaticViewSitemap}},
         name="django.contrib.sitemaps.views.sitemap"),
    path("favicon.ico", RedirectView.as_view(url=static("calculator/favicon.ico"), permanent=True)),
    path("", include("calculator.urls")),
]
