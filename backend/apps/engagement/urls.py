from django.urls import include, path

from . import guest_views, views

branch = [
    path("reservations/", views.ReservationListView.as_view()),
    path("reservations/<uuid:reservation_id>/step/", views.ReservationStepView.as_view()),
    path("reviews/", views.ReviewListView.as_view()),
    path("reviews/<uuid:review_id>/answer/", views.ReviewAnswerView.as_view()),
    path("complaints/", views.ComplaintListView.as_view()),
    path("complaints/<uuid:complaint_id>/", views.ComplaintDetailView.as_view()),
]

guest = [
    path("reservations/", guest_views.ReservationRequestView.as_view()),
    path("reservations/<uuid:reservation_id>/cancel/", guest_views.ReservationCancelView.as_view()),
    path("visits/<uuid:session_id>/review/", guest_views.VisitReviewView.as_view()),
    path("visits/<uuid:session_id>/complaint/", guest_views.VisitComplaintView.as_view()),
    path("reviews/", guest_views.PublicReviewListView.as_view()),
    path("bills/<uuid:bill_id>/points/", guest_views.GuestPointsView.as_view()),
]

urlpatterns = [
    path(
        "restaurants/<uuid:restaurant_id>/reservations/waiting/",
        views.ReservationWaitingView.as_view(),
    ),
    path("restaurants/<uuid:restaurant_id>/reviews/", views.ReviewInboxView.as_view()),
    path("restaurants/<uuid:restaurant_id>/complaints/", views.ComplaintInboxView.as_view()),
    path("restaurants/<uuid:restaurant_id>/loyalty/", views.LoyaltyView.as_view()),
    path(
        "restaurants/<uuid:restaurant_id>/loyalty/<uuid:customer_id>/adjust/",
        views.PointsAdjustView.as_view(),
    ),
    path("restaurants/<uuid:restaurant_id>/branches/<uuid:branch_id>/", include(branch)),
    path("public/<slug:slug>/", include(guest)),
    path("account/places/", guest_views.OwnPlacesView.as_view()),
]
