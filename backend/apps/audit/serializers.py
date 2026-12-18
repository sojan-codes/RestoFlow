from rest_framework import serializers


class AuditFilterSerializer(serializers.Serializer):
    action = serializers.CharField(required=False)
    actor_id = serializers.UUIDField(required=False)
    target_id = serializers.UUIDField(required=False)
