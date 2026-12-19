from datetime import timedelta

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.db import IntegrityError, transaction
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    AuthenticationFailed,
    Throttled,
    ValidationError,
)
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.resolver import own_memberships
from apps.audit.log import Action, record
from apps.core import ratelimit
from apps.core.errors import ErrorSerializer
from apps.platform_admin.access import resolve_platform_access

from . import two_factor
from .login_limits import LoginLimit, forget_account
from .models import User
from .reauth import confirm_password
from .serializers import (
    ConfirmPasswordSerializer,
    CsrfTokenSerializer,
    CurrentUserSerializer,
    EmailSerializer,
    LoginSerializer,
    PasswordResetConfirmSerializer,
    RegistrationConfirmSerializer,
    check_new_password,
)
from .tasks import (
    send_password_changed_email,
    send_password_reset_email,
    send_registration_email,
    send_two_factor_email,
)
from .tokens import read_registration_token, read_reset_token

HOUR = timedelta(hours=1)
EMAILS_PER_RECIPIENT = 3
EMAILS_PER_ADDRESS = 20


class InvalidLink(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "invalid_link"
    default_detail = "This link is not valid or has expired. Please ask for a new one."


@method_decorator(never_cache, name="dispatch")
class AccountView(APIView):
    """Answers here are about one person, so no cache may keep them."""

    def validated(self, serializer_class):
        serializer = serializer_class(data=self.request.data)
        serializer.is_valid(raise_exception=True)
        return serializer.validated_data


def current_user(user):
    user.restaurants = own_memberships(user)
    user.platform = resolve_platform_access(user)
    user.has_two_factor = two_factor.is_on(user)
    user.needs_two_factor = (
        settings.REQUIRE_TWO_FACTOR
        and not user.has_two_factor
        and bool(user.platform or any(member.is_owner for member in user.restaurants))
    )
    return CurrentUserSerializer(user).data


class CsrfView(AccountView):
    """Get the token to send as X-CSRFToken. Ask again after signing in or out."""

    permission_classes = [AllowAny]

    @extend_schema(operation_id="auth_csrf", responses=CsrfTokenSerializer)
    def get(self, request):
        return Response({"csrf_token": get_token(request)})


class LoginView(AccountView):
    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="auth_login",
        request=LoginSerializer,
        responses={
            200: CurrentUserSerializer,
            (401, "application/json"): ErrorSerializer,
            (429, "application/json"): ErrorSerializer,
        },
    )
    def post(self, request):
        data = self.validated(LoginSerializer)
        try:
            limit = LoginLimit(request, data["email"])
        except Throttled as error:
            if error.just_reached:
                self.record_failure(Action.LOGIN_BLOCKED, data["email"], limit=error.limit_name)
            raise
        user = authenticate(request, username=data["email"], password=data["password"])
        if user is None:
            self.record_failure(Action.LOGIN_FAILED, data["email"])
            # One answer for a wrong password, an unknown email and a deactivated account.
            raise AuthenticationFailed(
                "The email or password is not correct.", code="invalid_credentials"
            )
        second = self.second_factor(request, user, data)
        with transaction.atomic():
            login(request, user)  # Also replaces the session ID and CSRF token.
            # A fixed end time: using the session does not extend it.
            request.session.set_expiry(timedelta(seconds=settings.SESSION_COOKIE_AGE))
            record(Action.LOGIN, actor=user, request=request, target=user)
            if second == "recovery":
                record(Action.RECOVERY_CODE_USED, actor=user, request=request, target=user)
                send_two_factor_email.enqueue(email=user.email, what="recovery")
        response = Response(current_user(user))
        limit.succeeded(response)
        return response

    def second_factor(self, request, user, data):
        """Ask for the code, once the password is known to be right. Wrong codes count as well."""
        if not two_factor.is_on(user):
            return None
        if not data.get("code"):
            raise AuthenticationFailed("Enter the code from your app.", code="code_required")
        second = two_factor.check(user, data["code"])
        if second is None:
            self.record_failure(Action.LOGIN_FAILED, data["email"])
            raise AuthenticationFailed("This code is not right, or too old.", code="invalid_code")
        return second

    def record_failure(self, action, email, **details):
        # Nobody is proven to be the actor. The address typed is not stored, because people
        # sometimes type a password there. The same queries run whether or not it exists.
        target = User.objects.filter(email=email).first()
        record(action, actor=None, request=self.request, target=target, **details)


class LogoutView(AccountView):
    @extend_schema(operation_id="auth_logout", request=None, responses={204: None})
    def post(self, request):
        with transaction.atomic():
            record(Action.LOGOUT, actor=request.user, request=request, target=request.user)
            logout(request)  # Deletes the session on the server, not only the cookie.
        return Response(status=status.HTTP_204_NO_CONTENT)


class ConfirmPasswordView(AccountView):
    """Confirm the password before a sensitive action. It counts for five minutes."""

    @extend_schema(
        operation_id="auth_confirm_password",
        request=ConfirmPasswordSerializer,
        responses={
            204: None,
            (400, "application/json"): ErrorSerializer,
            (429, "application/json"): ErrorSerializer,
        },
    )
    def post(self, request):
        if not confirm_password(request, self.validated(ConfirmPasswordSerializer)["password"]):
            record(Action.REAUTH_FAILED, actor=request.user, request=request, target=request.user)
            raise ValidationError({"password": ["This is not your password."]})
        return Response(status=status.HTTP_204_NO_CONTENT)


class CurrentUserView(AccountView):
    @extend_schema(operation_id="auth_me", responses=CurrentUserSerializer)
    def get(self, request):
        return Response(current_user(request.user))


class _EmailRequestView(AccountView):
    """Always answers 202, whether or not the address has an account."""

    permission_classes = [AllowAny]
    task = None
    limit_name = None

    def post(self, request):
        email = self.validated(EmailSerializer)["email"]
        ratelimit.hit(
            f"{self.limit_name}.address",
            ratelimit.client_address(request),
            limit=EMAILS_PER_ADDRESS,
            window=HOUR,
        )
        ratelimit.hit(
            f"{self.limit_name}.recipient", email, limit=EMAILS_PER_RECIPIENT, window=HOUR
        )
        self.task.enqueue(email=email)
        return Response(status=status.HTTP_202_ACCEPTED)


_EMAIL_RESPONSES = {202: None, (429, "application/json"): ErrorSerializer}


class RegisterView(_EmailRequestView):
    """Send a link for creating an account.

    An account only identifies a person. It gives no access to any restaurant.
    """

    task = send_registration_email
    limit_name = "register"

    @extend_schema(
        operation_id="auth_register", request=EmailSerializer, responses=_EMAIL_RESPONSES
    )
    def post(self, request):
        return super().post(request)


class RegisterConfirmView(AccountView):
    """Create the account. The password is chosen only after the email is proven."""

    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="auth_register_confirm",
        request=RegistrationConfirmSerializer,
        responses={201: None, (400, "application/json"): ErrorSerializer},
    )
    def post(self, request):
        data = self.validated(RegistrationConfirmSerializer)
        email = read_registration_token(data["token"])
        if email is None or User.objects.filter(email=email).exists():
            raise InvalidLink()
        check_new_password(data["password"], User(email=email, full_name=data["full_name"]))
        try:
            with transaction.atomic():
                user = User.objects.create_user(
                    email, data["password"], full_name=data["full_name"]
                )
                record(Action.REGISTERED, actor=user, request=request, target=user)
        except IntegrityError as error:  # The same link was used twice at once.
            raise InvalidLink() from error
        return Response(status=status.HTTP_201_CREATED)


class PasswordResetView(_EmailRequestView):
    task = send_password_reset_email
    limit_name = "password_reset"

    @extend_schema(
        operation_id="auth_password_reset", request=EmailSerializer, responses=_EMAIL_RESPONSES
    )
    def post(self, request):
        return super().post(request)


class PasswordResetConfirmView(AccountView):
    """Set a new password. This signs the person out everywhere."""

    permission_classes = [AllowAny]

    @extend_schema(
        operation_id="auth_password_reset_confirm",
        request=PasswordResetConfirmSerializer,
        responses={204: None, (400, "application/json"): ErrorSerializer},
    )
    def post(self, request):
        data = self.validated(PasswordResetConfirmSerializer)
        with transaction.atomic():
            user = read_reset_token(data["token"])
            if user is None:
                raise InvalidLink()
            check_new_password(data["password"], user)
            # Django ties each session to the password hash, so this ends all of them.
            user.set_password(data["password"])
            user.save(update_fields=["password", "updated_at"])
            forget_account(user.email)
            send_password_changed_email.enqueue(email=user.email)
            record(Action.PASSWORD_RESET, actor=user, request=request, target=user)
        return Response(status=status.HTTP_204_NO_CONTENT)
