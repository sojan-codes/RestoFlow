from django.urls import path

from . import views

urlpatterns = [
    path("auth/csrf/", views.CsrfView.as_view()),
    path("auth/login/", views.LoginView.as_view()),
    path("auth/logout/", views.LogoutView.as_view()),
    path("auth/confirm-password/", views.ConfirmPasswordView.as_view()),
    path("auth/me/", views.CurrentUserView.as_view()),
    path("auth/register/", views.RegisterView.as_view()),
    path("auth/register/confirm/", views.RegisterConfirmView.as_view()),
    path("auth/password-reset/", views.PasswordResetView.as_view()),
    path("auth/password-reset/confirm/", views.PasswordResetConfirmView.as_view()),
]
