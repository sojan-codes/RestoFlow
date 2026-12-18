from .base import *  # noqa: F403

ALLOWED_HOSTS = ["testserver", "localhost"]
# Never depend on an external Redis in tests.
CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
