from django.urls import path

from apps.payments import views

urlpatterns = [
    path("payments/payhere/notify/", views.notify, name="payhere_notify"),
    path("payments/payhere/<str:order_number>/pay/", views.pay, name="payhere_pay"),
    path("payments/payhere/<str:order_number>/return/", views.payment_return, name="payhere_return"),
    path("payments/payhere/<str:order_number>/cancel/", views.payment_cancel, name="payhere_cancel"),
]
