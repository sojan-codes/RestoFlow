from django.db import models


class RateLimit(models.Model):
    """One counter. The key is a keyed hash, so no email or IP address is stored."""

    key = models.CharField(primary_key=True, max_length=64)
    count = models.PositiveIntegerField()
    resets_at = models.DateTimeField(db_index=True)

    def __str__(self):
        return self.key
