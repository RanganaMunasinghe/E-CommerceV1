from django.urls import path

from apps.cart import views

urlpatterns = [
    path("cart/", views.cart_page, name="cart_page"),
]
