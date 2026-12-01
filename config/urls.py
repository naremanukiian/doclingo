from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "DocLingo administration"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("i18n/", include("django.conf.urls.i18n")),     # language switcher (set_language)
    path("", include("documents.urls")),
]
