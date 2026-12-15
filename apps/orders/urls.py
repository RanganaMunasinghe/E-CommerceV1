from django.urls import path

from apps.orders import views

urlpatterns = [
    path("checkout/", views.checkout, name="checkout"),
    path("checkout/<str:order_number>/confirmation/", views.order_confirmation, name="order_confirmation"),
    path("orders/track/", views.guest_order_lookup, name="guest_order_lookup"),
    path("account/orders/", views.order_history, name="order_history"),
    path("account/orders/<str:order_number>/", views.order_detail, name="order_detail"),
    path("account/orders/<str:order_number>/cancel/", views.cancel_order, name="cancel_order"),
    path("account/addresses/", views.address_list, name="address_list"),
    path("account/addresses/add/", views.address_create, name="address_create"),
    path("account/addresses/<int:pk>/edit/", views.address_edit, name="address_edit"),
    path("account/addresses/<int:pk>/delete/", views.address_delete, name="address_delete"),
]
