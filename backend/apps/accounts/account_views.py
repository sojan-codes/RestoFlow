"""What people change about their own account while signed in."""

from datetime import timedelta

from django.contrib.auth import update_session_auth_hash
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from apps.audit.log import Action, record
from apps.core import ratelimit
from apps.core.errors import Conflict

from . import two_factor
from .reauth import require_recent_password
from .serializers import (
    NewPasswordSerializer,
    RecoveryCodesSerializer,
    TwoFactorCodeSerializer,
    TwoFactorSetupSerializer,
    check_new_password,
)
from .tasks import send_password_changed_email, send_two_factor_email
from .views import AccountView

WRONG = "This code is not right. Try the next one."


class OwnAccountView(AccountView):
    """Every step needs the password again, so a stolen session cannot change it."""

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        require_recent_password(request)

    def count_guess(self):
        user = str(self.request.user.pk)
        ratelimit.hit("two_factor", user, limit=10, window=timedelta(minutes=15))

    def code(self):
        return self.validated(TwoFactorCodeSerializer)["code"]

    def changed(self, action, what):
        user = self.request.user
        record(action, actor=user, request=self.request, target=user)
        send_two_factor_email.enqueue(email=user.email, what=what)


class PasswordChangeView(OwnAccountView):
    """Choose a new password. Every other device is signed out."""

    @extend_schema(
        operation_id="auth_password_change", request=NewPasswordSerializer, responses={204: None}
    )
    def post(self, request):
        password, user = self.validated(NewPasswordSerializer)["password"], request.user
        check_new_password(password, user)
        with transaction.atomic():
            user.set_password(password)
            user.save(update_fields=["password", "updated_at"])
            update_session_auth_hash(request, user)  # This session goes on.
            send_password_changed_email.enqueue(email=user.email)
            record(Action.PASSWORD_CHANGED, actor=user, request=request, target=user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class TwoFactorBeginView(OwnAccountView):
    @extend_schema(
        operation_id="two_factor_begin", request=None, responses=TwoFactorSetupSerializer
    )
    def post(self, request):
        if two_factor.is_on(request.user):
            raise Conflict("It is on already.", code="already_on")
        secret, address = two_factor.begin(request.user)
        return Response(TwoFactorSetupSerializer({"secret": secret, "address": address}).data)


class TwoFactorConfirmView(OwnAccountView):
    @extend_schema(
        operation_id="two_factor_confirm",
        request=TwoFactorCodeSerializer,
        responses=RecoveryCodesSerializer,
    )
    def post(self, request):
        self.count_guess()
        with transaction.atomic():
            codes = two_factor.confirm(request.user, self.code())
            if codes is None:
                raise ValidationError({"code": [WRONG]})
            self.changed(Action.TWO_FACTOR_ON, "on")
        return Response(RecoveryCodesSerializer({"recovery_codes": codes}).data)


class TwoFactorOffView(OwnAccountView):
    @extend_schema(
        operation_id="two_factor_off", request=TwoFactorCodeSerializer, responses={204: None}
    )
    def post(self, request):
        self.count_guess()
        if two_factor.check(request.user, self.code()) is None:
            raise ValidationError({"code": [WRONG]})
        with transaction.atomic():
            two_factor.switch_off(request.user)
            self.changed(Action.TWO_FACTOR_OFF, "off")
        return Response(status=status.HTTP_204_NO_CONTENT)


class RecoveryCodesView(OwnAccountView):
    """New recovery codes. The old ones stop working."""

    @extend_schema(
        operation_id="recovery_codes_new", request=None, responses=RecoveryCodesSerializer
    )
    def post(self, request):
        if not two_factor.is_on(request.user):
            raise Conflict("Set up two-factor sign-in first.", code="not_on")
        codes = two_factor.new_recovery_codes(request.user)
        return Response(RecoveryCodesSerializer({"recovery_codes": codes}).data)
