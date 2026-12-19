from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from rest_framework import serializers

from .models import User


class EmailSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)

    def validate_email(self, value):
        return value.lower()


def password_field():
    # The maximum keeps huge inputs away from the deliberately slow password hash.
    return serializers.CharField(max_length=128, trim_whitespace=False, write_only=True)


class LoginSerializer(EmailSerializer):
    password = password_field()
    code = serializers.CharField(
        max_length=20,
        required=False,
        allow_blank=True,
        write_only=True,
        help_text="From the app, or a recovery code. Only for accounts with two-factor sign-in.",
    )


class ConfirmPasswordSerializer(serializers.Serializer):
    password = password_field()


class RegistrationConfirmSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=1000, write_only=True)
    full_name = serializers.CharField(max_length=150)
    password = password_field()


class PasswordResetConfirmSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=1000, write_only=True)
    password = password_field()


def check_new_password(password, user):
    try:
        validate_password(password, user)
    except ValidationError as error:
        raise serializers.ValidationError({"password": error.messages}) from error


class OwnRestaurantSerializer(serializers.Serializer):
    id = serializers.UUIDField(source="restaurant.id")
    name = serializers.CharField(source="restaurant.name")
    slug = serializers.CharField(source="restaurant.slug")
    status = serializers.CharField(source="restaurant.status")
    is_owner = serializers.BooleanField()


class OwnPlatformAccessSerializer(serializers.Serializer):
    role = serializers.CharField()
    permissions = serializers.SerializerMethodField()

    def get_permissions(self, access) -> list[str]:
        return sorted(access.permissions)


class CurrentUserSerializer(serializers.ModelSerializer):
    platform = OwnPlatformAccessSerializer(allow_null=True)
    restaurants = OwnRestaurantSerializer(many=True)
    has_two_factor = serializers.BooleanField()
    needs_two_factor = serializers.BooleanField(
        help_text="Platform staff and owners must set it up before they can work"
    )

    class Meta:
        model = User
        fields = [
            "id",
            "email",
            "full_name",
            "has_two_factor",
            "needs_two_factor",
            "platform",
            "restaurants",
        ]
        read_only_fields = fields


class CsrfTokenSerializer(serializers.Serializer):
    csrf_token = serializers.CharField()


class TwoFactorCodeSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=20, write_only=True)


class TwoFactorSetupSerializer(serializers.Serializer):
    secret = serializers.CharField(help_text="For typing it into the app by hand")
    address = serializers.CharField(help_text="For a QR code")


class RecoveryCodesSerializer(serializers.Serializer):
    recovery_codes = serializers.ListField(child=serializers.CharField())


class NewPasswordSerializer(serializers.Serializer):
    password = password_field()
