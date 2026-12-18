from rest_framework import serializers


class PageQuerySerializer(serializers.Serializer):
    cursor = serializers.UUIDField(required=False)
    limit = serializers.IntegerField(required=False, default=50, min_value=1, max_value=100)


def newest_first(queryset, request):
    """Return one page and the cursor of the next one, or None after the last.

    IDs are UUIDv7, so their order is the order of creation.
    """
    query = PageQuerySerializer(data=request.query_params)
    query.is_valid(raise_exception=True)
    limit = query.validated_data["limit"]
    if cursor := query.validated_data.get("cursor"):
        queryset = queryset.filter(id__lt=cursor)
    rows = list(queryset.order_by("-id")[: limit + 1])
    page = rows[:limit]
    return page, page[-1].id if len(rows) > limit else None
