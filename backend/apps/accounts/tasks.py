"""Account emails.

The API queues the same job whether or not an account exists, and only the job looks. So
neither the answer nor its timing tells a visitor which addresses are registered.

Emails never contain text typed by a visitor, such as a name, because anyone can enter
someone else's address and would otherwise choose what we send them.
"""

from django.conf import settings
from django_tasks import task

from apps.core.mail import send_or_retry

from .models import User
from .tokens import make_registration_token, make_reset_token


def _link(page, token):
    # Built from settings, never from the request's Host header, which a visitor controls.
    # The part after # is not sent to servers, so the token stays out of access logs.
    return f"{settings.FRONTEND_URL}/{page}#token={token}"


@task()
def send_registration_email(email, attempt=0):
    user = User.objects.filter(email=email).first()
    if user is None:
        subject = "Confirm your email address"
        body = (
            "Use this link to finish creating your account. It works for 24 hours.\n\n"
            f"{_link('register/confirm', make_registration_token(email))}\n\n"
            "If you did not ask for this, ignore this email. No account is created."
        )
    elif user.is_active:
        subject = "You already have an account"
        body = (
            "Someone, probably you, tried to create an account with this email address, but "
            "you already have one.\n\n"
            f"If you forgot your password, reset it here:\n{settings.FRONTEND_URL}/forgot-password"
        )
    else:
        return
    send_or_retry(
        send_registration_email, attempt=attempt, to=email, subject=subject, body=body, email=email
    )


@task()
def send_password_reset_email(email, attempt=0):
    user = User.objects.filter(email=email, is_active=True).first()
    if user is None:
        return
    send_or_retry(
        send_password_reset_email,
        attempt=attempt,
        to=user.email,
        subject="Reset your password",
        body=(
            "Use this link to choose a new password. It works once, for one hour.\n\n"
            f"{_link('reset-password', make_reset_token(user))}\n\n"
            "If you did not ask for this, ignore this email. Your password stays the same."
        ),
        email=email,
    )


@task()
def send_password_changed_email(email, attempt=0):
    send_or_retry(
        send_password_changed_email,
        attempt=attempt,
        to=email,
        subject="Your password was changed",
        body=(
            "The password of your account was just changed, and all devices were signed out.\n\n"
            "If this was not you, reset your password now:\n"
            f"{settings.FRONTEND_URL}/forgot-password"
        ),
        email=email,
    )


TWO_FACTOR_TEXT = {
    "on": ("Two-factor sign-in is on", "From now on, signing in also needs a code."),
    "off": ("Two-factor sign-in is off", "Signing in now needs only your password."),
    "recovery": (
        "A recovery code was used",
        "Someone just signed in with your password and one of your recovery codes.",
    ),
    "reset": (
        "Two-factor sign-in was reset",
        "The operators of the platform switched it off for you. Please set it up again.",
    ),
}


@task()
def send_two_factor_email(email, what, attempt=0):
    subject, text = TWO_FACTOR_TEXT[what]
    send_or_retry(
        send_two_factor_email,
        attempt=attempt,
        to=email,
        subject=subject,
        body=(
            f"{text}\n\nIf this was not you, reset your password now:\n"
            f"{settings.FRONTEND_URL}/forgot-password"
        ),
        email=email,
        what=what,
    )
