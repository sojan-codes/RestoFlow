"""The chatbot. It looks for words and answers from the restaurant's own data.

No outside service and no language model: it never makes anything up, and what it does not
understand it passes on to a person.
"""

import re
from dataclasses import dataclass
from zoneinfo import ZoneInfo

from django.utils import timezone

from apps.menu.services import offers
from apps.tenancy.models import DAYS

from .models import ChatbotRule

Answer = ChatbotRule.Answer

DAY_NAMES = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
TOPICS = {
    Answer.PERSON: ["person", "human", "someone", "staff", "manager", "agent", "real person"],
    Answer.RESERVATION: ["reserve", "reservation", "reservations", "book", "booking", "table"],
    Answer.HOURS: ["open", "opening", "hours", "close", "closed", "closing", "timing", "when"],
    Answer.PLACE: ["where", "address", "location", "directions", "phone", "number", "call"],
    Answer.MENU: ["menu", "food", "dishes", "eat", "serve", "price", "prices", "cost"],
}
GREETINGS = ["hi", "hello", "hey", "namaste", "good morning", "good evening"]
THANKS = ["thanks", "thank you", "dhanyabad"]
# Too common in questions to say that a dish is meant.
ORDINARY = frozenset("a and any are do for have how i in is it much of or the to with you".split())
UNKNOWN = (
    "I did not understand that. I can tell you our opening hours, our address, prices of our "
    "dishes and how to reserve a table. You can also ask for a person."
)
HANDED_OVER = "I have told our team. Someone will answer you here as soon as they can."


@dataclass(frozen=True)
class Reply:
    body: str
    wants_person: bool = False


def words_of(text):
    # Not \w, which would cut words written in Devanagari into pieces.
    return [word for word in re.split(r"[\s.,!?;:()\"'/\\\-–—।]+", text.casefold()) if word]


def says(words, phrase):
    """Whether the words of a phrase appear next to each other."""
    wanted = words_of(phrase)
    if not wanted:
        return False
    return any(words[i : i + len(wanted)] == wanted for i in range(len(words)))


def reply_to(branch, text):
    words = words_of(text)
    for rule in ChatbotRule.objects.order_by("position", "id"):
        if any(says(words, keyword) for keyword in rule.keywords):
            return _about(rule.answer_type, branch, rule.answer)

    menu = list(offers(branch))
    if named := [offer for offer in menu if says(words, offer.item.name)]:
        return _dishes(branch, named)
    for topic, keywords in TOPICS.items():
        if any(says(words, keyword) for keyword in keywords):
            # "How much is the momo" is about momo, not about the whole menu.
            if topic == Answer.MENU and (found := _similar(menu, words)):
                return _dishes(branch, found)
            return _about(topic, branch)
    if found := _similar(menu, words):
        return _dishes(branch, found)
    if any(says(words, phrase) for phrase in THANKS):
        return Reply("You are welcome!")
    if any(says(words, phrase) for phrase in GREETINGS):
        return Reply("Hello! What would you like to know?")
    return Reply(UNKNOWN)


def _similar(menu, words):
    """The dishes that share the most words with the question."""
    asked = set(words) - ORDINARY
    scores = [(len(asked & set(words_of(offer.item.name))), offer) for offer in menu]
    best = max((score for score, _ in scores), default=0)
    return [offer for score, offer in scores if best and score == best]


def _about(topic, branch, text=""):
    match topic:
        case Answer.TEXT:
            return Reply(text)
        case Answer.PERSON:
            return Reply(HANDED_OVER, wants_person=True)
        case Answer.HOURS:
            return Reply(_hours(branch))
        case Answer.PLACE:
            return Reply(_place(branch))
        case Answer.RESERVATION:
            return Reply(
                "You can ask for a table with the “Reserve a table” button on this page. "
                "We confirm every reservation ourselves."
            )
        case Answer.MENU:
            return Reply(_menu(branch))


def _hours(branch):
    if not branch.opening_hours:
        return "Our opening hours are not written down here. Please ask for a person."
    today = timezone.now().astimezone(ZoneInfo(branch.timezone)).weekday()
    lines = ["We are open now." if branch.is_open() else "We are closed at the moment."]
    for ahead in range(7):
        day = (today + ahead) % 7
        times = ", ".join(f"{a} to {b}" for a, b in branch.opening_hours.get(DAYS[day], []))
        lines.append(f"{'Today' if ahead == 0 else DAY_NAMES[day]}: {times or 'closed'}")
    return "\n".join(lines)


def _place(branch):
    known = [branch.address, f"Phone: {branch.phone}" if branch.phone else ""]
    return "\n".join(filter(None, known)) or "Please ask for a person, who can explain the way."


def _menu(branch):
    names = list(dict.fromkeys(o.item.category.name for o in offers(branch)))
    if not names:
        return "Our menu is not online yet."
    return f"We have {', '.join(names)}. The full menu is on this page. Ask me about any dish!"


def _dishes(branch, found):
    symbol = "Rs" if branch.restaurant.currency == "NPR" else branch.restaurant.currency
    lines = []
    for offer in found[:5]:
        price = f"{offer.price:,.2f}".removesuffix(".00")
        sold_out = "" if offer.is_available else " (sold out today)"
        lines.append(f"{offer.item.name}: {symbol} {price}{sold_out}")
    if len(found) > 5:
        lines.append("And more on the menu.")
    return Reply("\n".join(lines))
