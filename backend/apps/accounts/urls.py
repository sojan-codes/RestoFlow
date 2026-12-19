from django.urls import path

from . import account_views, views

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
    path("auth/password/", account_views.PasswordChangeView.as_view()),
    path("auth/two-factor/begin/", account_views.TwoFactorBeginView.as_view()),
    path("auth/two-factor/confirm/", account_views.TwoFactorConfirmView.as_view()),
    path("auth/two-factor/off/", account_views.TwoFactorOffView.as_view()),
    path("auth/two-factor/recovery-codes/", account_views.RecoveryCodesView.as_view()),
]
