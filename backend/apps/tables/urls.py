from django.urls import path

from apps.access.permissions import Permission
from apps.access.resources import resource

from . import views

TABLE = "restaurants/<uuid:restaurant_id>/branches/<uuid:branch_id>/tables/<uuid:table_id>/"

urlpatterns = [
    *resource(
        "floors",
        views.FloorSerializer,
        read=Permission.TABLE_VIEW,
        write=Permission.TABLE_MANAGE,
        at_branch=True,
        order=("position", "name"),
    ),
    *resource(
        "tables",
        views.DiningTableSerializer,
        name="table",
        read=Permission.TABLE_VIEW,
        write=Permission.TABLE_MANAGE,
        at_branch=True,
        order=("floor__position", "label"),
        archive=True,
        label=lambda table: table.label,
        limit_to=views.with_occupancy,
        before_remove=views.refuse_occupied,
    ),
    path(f"{TABLE}qr/", views.TableQrView.as_view()),
    path(f"{TABLE}cleaning/", views.TableCleaningView.as_view()),
    path("public/<slug:slug>/tables/<str:token>/", views.PublicTableView.as_view()),
]
