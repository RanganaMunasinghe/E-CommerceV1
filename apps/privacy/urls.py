from django.urls import path

from apps.privacy import views

urlpatterns = [
    path("privacy/", views.privacy_policy, name="privacy_policy"),
    path("terms/", views.terms, name="terms"),
    path("privacy/consent/", views.banner_consent, name="banner_consent"),
    path("account/privacy/download/", views.download_my_data, name="download_my_data"),
    path("account/privacy/delete/", views.delete_my_account, name="delete_my_account"),
]
