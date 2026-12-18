from django.urls import path

from apps.core.dashboard import (
    views_apikeys,
    views_customers,
    views_home,
    views_orders,
    views_payments,
    views_products,
)

urlpatterns = [
    path("", views_home.home, name="dashboard_home"),
    path("products/", views_products.product_list, name="dashboard_product_list"),
    path("products/add/", views_products.product_create, name="dashboard_product_create"),
    path("products/<slug:slug>/", views_products.product_detail, name="dashboard_product_detail"),
    path("products/<slug:slug>/edit/", views_products.product_edit, name="dashboard_product_edit"),
    path(
        "products/<slug:slug>/toggle-active/",
        views_products.product_toggle_active,
        name="dashboard_product_toggle_active",
    ),
    path("categories/", views_products.category_list, name="dashboard_category_list"),
    path("categories/add/", views_products.category_create, name="dashboard_category_create"),
    path("categories/<slug:slug>/edit/", views_products.category_edit, name="dashboard_category_edit"),
    path(
        "categories/<slug:slug>/toggle-active/",
        views_products.category_toggle_active,
        name="dashboard_category_toggle_active",
    ),
    path("orders/", views_orders.order_list, name="dashboard_order_list"),
    path("orders/<str:order_number>/", views_orders.order_detail, name="dashboard_order_detail"),
    path(
        "orders/<str:order_number>/status/", views_orders.order_update_status, name="dashboard_order_update_status"
    ),
    path("payments/", views_payments.payment_list, name="dashboard_payment_list"),
    path("payments/<int:pk>/", views_payments.payment_detail, name="dashboard_payment_detail"),
    path("payments/<int:pk>/decide/", views_payments.payment_decide, name="dashboard_payment_decide"),
    path("payments/<int:pk>/restore/", views_payments.payment_restore, name="dashboard_payment_restore"),
    path("customers/", views_customers.customer_list, name="dashboard_customer_list"),
    path("api-keys/", views_apikeys.apikey_list, name="dashboard_apikey_list"),
    path("api-keys/add/", views_apikeys.apikey_create, name="dashboard_apikey_create"),
    path("api-keys/<int:pk>/revoke/", views_apikeys.apikey_revoke, name="dashboard_apikey_revoke"),
]
