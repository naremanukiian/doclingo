from django.conf import settings
from django.contrib.auth import views as auth_views
from django.urls import path

from . import views

urlpatterns = [
    path("", views.index, name="index"),
    path("new/", views.new_translation, name="new_translation"),
    path("login/", auth_views.LoginView.as_view(template_name="documents/login.html",
                                              extra_context={"demo_admin": settings.DEBUG}), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("signup/", views.signup, name="signup"),
    path("jobs/<uuid:pk>/", views.job_detail, name="job_detail"),
    path("jobs/<uuid:pk>/pages/<int:number>.png", views.page_image, name="page_image"),
    path("jobs/<uuid:pk>/status/", views.job_status, name="job_status"),
    path("jobs/<uuid:pk>/stream/", views.job_stream, name="job_stream"),
    path("jobs/<uuid:pk>/edit/", views.job_edit, name="job_edit"),
    path("jobs/<uuid:pk>/transition/", views.job_transition, name="job_transition"),
    path("jobs/<uuid:pk>/retranslate/", views.job_retranslate, name="job_retranslate"),
    path("jobs/<uuid:pk>/download/<str:fmt>/", views.download, name="job_download"),
    path("review/", views.review_queue, name="review_queue"),
    path("verify/", views.verify, name="verify"),
    path("verify/<str:number>/", views.verify, name="verify_number"),
    path("metrics", views.metrics, name="metrics"),
    path("healthz", views.healthz, name="healthz"),
    path("api/jobs/", views.api_jobs, name="api_jobs"),
    path("api/jobs/<uuid:pk>/", views.api_job, name="api_job"),
    path("api/jobs/<uuid:pk>/actions/", views.api_job_action, name="api_job_action"),
    path("api/verify/<str:number>/", views.api_verify, name="api_verify"),
    path("api/taxonomy/", views.api_taxonomy, name="api_taxonomy"),
]
