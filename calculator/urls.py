from django.urls import path
from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("a-eshte-e-sakte-paga-ime/", views.payslip, name="payslip"),
    path("abonohu/", views.subscribe, name="subscribe"),
    path("abonohu/konfirmo/<str:token>/", views.confirm, name="confirm"),
    path("abonohu/cregjistrohu/<str:token>/", views.unsubscribe, name="unsubscribe"),
    path("ore-shtese-dhe-festa/", views.overtime, name="overtime"),
    path("njoftimi-dhe-demshperblimi/", views.notice, name="notice"),
    path("leja-e-lindjes/", views.maternity, name="maternity"),
    path("i-vetepunesuar/", views.self_employed, name="self_employed"),
    path("kalendari/", views.calendar_view, name="calendar"),
    path("lajme-per-pagat/", views.news, name="news"),
    path("privatesia/", views.privacy, name="privacy"),
    path("cron/send-emails/", views.cron_send_emails, name="cron_send_emails"),
    path("cron/refresh-news/", views.cron_refresh_news, name="cron_refresh_news"),
]
