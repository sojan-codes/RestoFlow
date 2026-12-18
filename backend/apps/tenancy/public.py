"""Base view for endpoints that anyone can open, such as a restaurant's menu.

tests/test_api_defaults.py fails if a route under /public/{slug}/ does not use it.
"""

from django.db import transaction
from rest_framework.exceptions import NotFound, Throttled
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from .context import tenant_context
from .models import Restaurant


class PublicRestaurantView(APIView):
    """Runs the request in the context of the restaurant named by its web address.

    A suspended restaurant looks like one that does not exist. Whatever such a view returns
    is public, so it must name each field.
    """

    permission_classes = [AllowAny]

    # For views that wait for another company, which must not happen inside a transaction.
    # They have to open tenant_context() themselves.
    manages_transactions = False

    def dispatch(self, request, *args, **kwargs):
        self.restaurant = Restaurant.objects.filter(
            slug=kwargs["slug"], status=Restaurant.Status.ACTIVE
        ).first()
        self.blocked = None
        if self.restaurant is None:
            return super().dispatch(request, *args, **kwargs)
        try:
            # Before the transaction, because a refused request is undone.
            self.count_attempt(request)
        except Throttled as error:
            self.blocked = error
        if self.manages_transactions:
            return super().dispatch(request, *args, **kwargs)
        with tenant_context(self.restaurant.id):
            return super().dispatch(request, *args, **kwargs)

    def count_attempt(self, request):
        """Override to limit how often this can be used."""

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        if self.restaurant is None:
            raise NotFound()
        if self.blocked:
            raise self.blocked

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        if self.restaurant is not None and not self.manages_transactions:
            transaction.set_rollback(True)
        return response
