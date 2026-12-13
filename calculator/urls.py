from django.urls import path
from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("a-eshte-e-sakte-paga-ime/", views.payslip, name="payslip"),
]
