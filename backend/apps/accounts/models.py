import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models.functions import Lower


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra_fields):
        if not email:
            raise ValueError("An email address is required.")
        user = self.model(email=email, **extra_fields)
        user.set_password(password)  # None stores an unusable password.
        user.save(using=self._db)
        return user

    def get_by_natural_key(self, username):
        # Django's login backend looks users up here, so login ignores case too.
        return self.get(email=username.strip().lower())


class User(AbstractBaseUser):
    """A person who can sign in. Holds identity only.

    It has no role or superuser flag: what someone may do comes from platform staff
    records and restaurant memberships (docs/PERMISSIONS.md), so one person can work at
    several restaurants with different access in each.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid7, editable=False)
    email = models.EmailField(unique=True)
    full_name = models.CharField(max_length=150)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = ["full_name"]

    class Meta:
        constraints = [
            # Keeps "A@x.com" and "a@x.com" from becoming two accounts, even through
            # bulk or raw writes that skip save().
            models.CheckConstraint(
                condition=models.Q(email=Lower("email")), name="user_email_lowercase"
            ),
        ]

    def __str__(self):
        return self.email

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)
