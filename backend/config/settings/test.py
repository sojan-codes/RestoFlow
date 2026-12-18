from .base import *  # noqa: F403

ALLOWED_HOSTS = ["testserver", "localhost"]
# Never depend on an external Redis in tests.
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
ALLOW_SIMULATED_PAYMENTS = True
STORAGES = {  # Nothing written by a test reaches the disk.
    **STORAGES,  # noqa: F405
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "private": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
}
