from django.urls import include, path

from apps.access.permissions import Permission
from apps.access.resources import resource

from . import guest_views, views

conversation = [
    path("", views.ConversationDetailView.as_view()),
    path("reply/", views.ConversationReplyView.as_view()),
    path("take/", views.ConversationTakeView.as_view()),
    path("close/", views.ConversationCloseView.as_view()),
]

branch = [
    path("conversations/", views.ConversationListView.as_view()),
    path("conversations/<uuid:conversation_id>/", include(conversation)),
]

urlpatterns = [
    path("restaurants/<uuid:restaurant_id>/branches/<uuid:branch_id>/", include(branch)),
    path("restaurants/<uuid:restaurant_id>/conversations/", views.InboxView.as_view()),
    path("restaurants/<uuid:restaurant_id>/chat-settings/", views.ChatSettingsView.as_view()),
    path("restaurants/<uuid:restaurant_id>/team-chat/", views.TeamChatView.as_view()),
    *resource(
        "chatbot-rules",
        views.ChatbotRuleSerializer,
        read=Permission.CONVERSATION_TAKEOVER,
        write=Permission.CONVERSATION_TAKEOVER,
        order=("position", "id"),
    ),
    path("public/<slug:slug>/chat/", guest_views.ChatView.as_view()),
    path("public/<slug:slug>/chat/person/", guest_views.ChatPersonView.as_view()),
]
