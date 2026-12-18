from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.response import Response

from apps.access.api import ANY_MEMBER, TenantAPIView

from .models import Notification

SHOWN = 30


class NotificationSerializer(serializers.ModelSerializer):
    data = serializers.DictField()

    class Meta:
        model = Notification
        fields = ["id", "type", "data", "created_at", "read_at"]
        read_only_fields = fields


class NotificationListSerializer(serializers.Serializer):
    results = NotificationSerializer(many=True)
    unread = serializers.IntegerField()


class NotificationView(TenantAPIView):
    """The newest notices for the signed-in member. Posting marks them all as read."""

    required_permissions = {"GET": ANY_MEMBER, "POST": ANY_MEMBER}

    def own(self):
        return Notification.objects.filter(membership=self.access.membership)

    @extend_schema(operation_id="notifications", responses=NotificationListSerializer)
    def get(self, request, restaurant_id):
        data = {
            "results": self.own().order_by("-id")[:SHOWN],
            "unread": self.own().filter(read_at=None).count(),
        }
        return Response(NotificationListSerializer(data).data)

    @extend_schema(operation_id="notifications_read", request=None, responses={204: None})
    def post(self, request, restaurant_id):
        self.own().filter(read_at=None).update(read_at=timezone.now())
        return Response(status=status.HTTP_204_NO_CONTENT)
