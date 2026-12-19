"""The chatbot, handing over to a person, and the team's own chat."""

from datetime import timedelta

import pytest
from django.core.management import call_command
from django.db import DatabaseError, transaction
from django.utils import timezone

from apps.messaging import bot, guest_views
from apps.messaging.models import ChatbotRule, Conversation, ConversationMessage, TeamMessage
from apps.notifications.models import Notification
from apps.tenancy.context import tenant_context
from apps.tenancy.models import Branch

from .conftest import Browser, make_user, sign_in
from .test_orders import ALWAYS, Staff, person, set_up
from .test_restaurant_access import P, code


@pytest.fixture
def shop(a):
    return set_up(a)


@pytest.fixture
def helper(shop):
    return person(shop, "helper", P.CONVERSATION_HANDLE)


@pytest.fixture
def boss(shop):
    return Staff(shop.manager, shop)


class Visitor:
    def __init__(self, tenant, browser=None):
        self.browser = browser or Browser()
        self.path = f"/public/{tenant.restaurant.slug}/chat/"
        self.tenant = tenant

    def say(self, body, **data):
        branch = {"branch_id": str(self.tenant.main.id)}
        return self.browser.post(self.path, {"body": body} | branch | data)

    def ask(self, body):
        """Say something and return the last answer."""
        return self.say(body).json()["messages"][-1]["body"]

    def see(self):
        return self.browser.get(self.path).json()


class TestChatbot:
    @pytest.mark.parametrize(
        ("question", "answer"),
        [
            ("How much is the momo?", "Momo: Rs 200"),
            ("do you have TEA", "Tea: Rs 60.50"),
            ("Show me the menu, please", "We have Food."),
            ("Can I book a table?", "Reserve a table"),
            ("Namaste!", "What would you like to know?"),
            ("thanks", "You are welcome!"),
            ("qwerty", bot.UNKNOWN),
        ],
    )
    def test_answers_from_the_restaurants_data(self, shop, question, answer):
        assert answer in Visitor(shop).ask(question)

    def test_opening_hours_and_address(self, shop):
        visitor = Visitor(shop)
        assert "not written down" in visitor.ask("When do you open?")
        with tenant_context(shop.id):
            Branch.objects.filter(id=shop.main.id).update(
                opening_hours=ALWAYS, address="Thamel 5", phone="01-5550100"
            )
        assert "Today: 00:00 to 23:59" in visitor.ask("When do you open?")
        assert visitor.ask("Where are you?") == "Thamel 5\nPhone: 01-5550100"

    def test_the_restaurants_own_rules_come_first(self, shop):
        owner = Staff(shop.owner, shop)
        rule = {"keywords": ["momo", "मोमो"], "answer_type": "text", "answer": "Our pride!"}
        assert owner.post("chatbot-rules/", rule).status_code == 201
        assert owner.post("chatbot-rules/", {"keywords": ["x"]}).status_code == 400
        visitor = Visitor(shop)
        assert visitor.ask("momo?") == "Our pride!"
        assert visitor.ask("मोमो कति हो?") == "Our pride!"
        assert visitor.ask("momos?") == bot.UNKNOWN  # Whole words only.

    def test_never_about_another_restaurant(self, shop, b):
        with tenant_context(b.id):
            ChatbotRule.objects.create(restaurant=b.restaurant, keywords=["secret"], answer="42")
        assert Visitor(shop).ask("secret") == bot.UNKNOWN

    def test_switched_off(self, shop):
        owner = Staff(shop.owner, shop)
        data = {"is_enabled": False, "welcome": "Hi", "closing_message": "Bye"}
        assert owner.put("chat-settings/", data).status_code == 200
        assert Visitor(shop).say("hello").status_code == 404
        assert Visitor(shop).see()["is_enabled"] is False


class TestHandingOver:
    def test_from_the_chatbot_to_a_person_and_to_the_end(self, shop, helper):
        visitor = Visitor(shop)
        assert visitor.ask("Can I speak to a person?") == bot.HANDED_OVER
        assert visitor.see()["handler"] == "waiting"
        with tenant_context(shop.id):
            told = Notification.objects.filter(type="conversation.waiting")
            names = {n.membership.user.full_name for n in told}
        assert {"helper", "owner-a"} <= names

        # While somebody is on the way, the chatbot keeps quiet.
        assert visitor.ask("How much is the momo?") == "How much is the momo?"
        [row] = helper.see("conversations/")
        assert (row["handler"], row["person"]) == ("waiting", "Guest")
        answer = helper.do(f"conversations/{row['id']}/reply/", {"body": "Hello, 200!"}).json()
        assert answer["conversation"]["is_mine"] is True
        seen = visitor.see()
        assert (seen["handler"], seen["with_person"]) == ("person", "helper")
        assert seen["messages"][-1]["body"] == "Hello, 200!"

        helper.do(f"conversations/{row['id']}/close/")
        seen = visitor.see()
        assert seen["is_closed"] is True
        assert "hope to see you" in seen["messages"][-1]["body"]
        assert len(
            helper.browser.get(f"{helper.base}/{helper.here}/conversations/{row['id']}/").json()[
                "messages"
            ]
        ) == len(seen["messages"])
        again = helper.do(f"conversations/{row['id']}/reply/", {"body": "One more thing"})
        assert code(again) == "conversation_closed"

        visitor.say("hello")  # Begins a new one.
        assert len(visitor.see()["messages"]) == 2
        assert len(helper.see("conversations/")) == 2

    def test_the_button(self, shop):
        visitor = Visitor(shop)
        assert visitor.browser.post(f"{visitor.path}person/").status_code == 404
        visitor.say("hello")
        assert visitor.browser.post(f"{visitor.path}person/").json()["handler"] == "waiting"

    def test_interrupting_needs_one_more_permission(self, shop, helper, boss):
        visitor = Visitor(shop)
        visitor.say("hello")
        [row] = helper.see("conversations/")
        take = f"conversations/{row['id']}/take/"
        assert helper.do(take).status_code == 403  # The chatbot is still talking.
        assert boss.do(take).status_code == 200
        assert helper.do(f"conversations/{row['id']}/reply/", {"body": "Hi"}).status_code == 403
        assert visitor.ask("momo") == "momo"  # A person answers now, not the chatbot.

    def test_not_at_another_branch(self, shop, helper):
        visitor = Visitor(shop)
        visitor.say("person please", branch_id=str(shop.second.id))
        assert helper.see("conversations/") == []
        with tenant_context(shop.id):
            row = Conversation.objects.get()
        assert helper.do(f"conversations/{row.id}/take/").status_code == 404

    def test_history_cannot_be_rewritten(self, shop):
        Visitor(shop).say("hello")
        with tenant_context(shop.id), pytest.raises(DatabaseError), transaction.atomic():
            ConversationMessage.objects.update(body="Something else")

    def test_forgotten_talks_with_the_chatbot_end(self, shop):
        visitor = Visitor(shop)
        visitor.say("hello")
        with tenant_context(shop.id):
            long_ago = timezone.now() - timedelta(days=2)
            Conversation.objects.update(last_message_at=long_ago)
        call_command("housekeeping")
        assert visitor.see()["is_closed"] is True


class TestPrivacy:
    def test_only_the_browser_that_wrote_it(self, shop):
        visitor = Visitor(shop)
        visitor.say("hello")
        assert visitor.browser.client.cookies[guest_views.cookie_name(shop.id)]["httponly"]
        assert Visitor(shop).see()["messages"] == []

    def test_the_next_person_at_a_shared_computer(self, shop):
        visitor = Visitor(shop, sign_in(make_user("asha")))
        visitor.say("I have an allergy")
        assert len(visitor.see()["messages"]) == 2
        visitor.browser.client.cookies.pop("sessionid", None)
        visitor.browser.client.logout()
        assert visitor.see()["messages"] == []

    def test_a_limit_on_writing(self, shop, monkeypatch):
        monkeypatch.setattr(guest_views, "MESSAGES_PER_CONVERSATION", 2)
        visitor = Visitor(shop)
        assert [visitor.say("hello").status_code for _ in range(4)] == [200, 200, 200, 429]


class TestTeamChat:
    def write(self, staff, body, branch=None):
        data = {"body": body, "branch_id": str(branch.id) if branch else None}
        return staff.post("team-chat/", data)

    def read(self, staff, branch=None):
        path = "team-chat/" + (f"?branch_id={branch.id}" if branch else "")
        response = staff.get(path)
        return [m["body"] for m in response.json().get("results", [])]

    def test_rooms(self, shop, boss):
        waiter, owner = Staff(shop.waiter, shop), Staff(shop.owner, shop)
        assert self.write(waiter, "Good morning").status_code == 201
        assert self.write(boss, "Fridge is broken", shop.main).status_code == 201
        assert self.write(owner, "Second only", shop.second).status_code == 201
        assert self.read(waiter) == ["Good morning"]
        assert self.read(waiter, shop.main) == ["Fridge is broken"]
        assert self.read(waiter, shop.second) == []
        assert self.write(waiter, "Hello?", shop.second).status_code == 403

    def test_it_stays_inside(self, shop, b):
        self.write(Staff(shop.owner, shop), "Internal")
        assert Staff(b.owner, b).get("team-chat/").json()["results"] == []
        Visitor(shop).say("hello")
        assert "Internal" not in str(Visitor(shop).see())
        with tenant_context(b.id):
            assert not TeamMessage.objects.exists()
