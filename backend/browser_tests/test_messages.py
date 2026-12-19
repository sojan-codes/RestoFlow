"""A guest with a phone and the restaurant write to each other."""

import re

import pytest
from playwright.sync_api import expect


@pytest.fixture
def guest(visitor):
    """Looks at one branch, while an owner begins at the other: both lists start differently."""
    page = visitor(phone=True)
    page.goto("/r/himal-kitchen")
    page.get_by_role("button", name="Thamel", exact=True).click()
    page.get_by_role("button", name="Ask us").click()
    expect(chat(page)).to_be_visible()
    return page


def chat(page):
    return page.get_by_role("region", name=re.compile("^Chat with"))


def say(place, label, words):
    place.get_by_label(label).fill(words)
    place.get_by_role("button", name="Send").click()
    expect(place.get_by_text(words, exact=True)).to_be_visible()


def ask_for_person(page):
    chat(page).get_by_role("button", name="Talk to a person").click()
    expect(chat(page).get_by_text("I have told our team.")).to_be_visible()


def test_a_guest_gets_an_answer_from_a_person(visitor, guest, home):
    owner = visitor("owner@demo.test")
    owner.goto(f"{home}/messages")
    expect(owner.get_by_label("Branch")).to_have_value(re.compile("."))
    assert owner.get_by_label("Branch").locator("option:checked").inner_text() == "Patan"

    # The inbox is open all the time, at the other branch, and nobody reloads it.
    say(chat(guest), "Write a message", "Do you have a ramp for a wheelchair?")
    ask_for_person(guest)
    say(chat(guest), "Write a message", "We come at seven.")
    row = owner.get_by_role("button", name=re.compile("We come at seven."))
    expect(row).to_contain_text("Wants a person")
    expect(row).to_contain_text("Thamel")

    # The notice leads to this very conversation.
    owner.get_by_role("button", name=re.compile("^Notices")).click()
    owner.get_by_role("link", name="A guest wants to talk to a person").first.click()
    talk = owner.get_by_role("region", name=re.compile("^Conversation with"))
    expect(talk.get_by_text("Do you have a ramp for a wheelchair?")).to_be_visible()
    assert owner.get_by_label("Branch").locator("option:checked").inner_text() == "Thamel"

    say(talk, "Write to the guest", "Yes, at the side door.")
    expect(chat(guest).get_by_text("Yes, at the side door.")).to_be_visible()
    expect(chat(guest).get_by_text("You are talking to")).to_be_visible()
    say(chat(guest), "Write a message", "Wonderful, thank you!")
    expect(talk.get_by_text("Wonderful, thank you!")).to_be_visible()

    # Both find everything again after a reload, the owner even the open conversation.
    everything = [
        "Do you have a ramp for a wheelchair?",
        "We come at seven.",
        "Yes, at the side door.",
        "Wonderful, thank you!",
    ]
    owner.reload()
    guest.reload()
    guest.get_by_role("button", name=re.compile("Your conversation|New answer")).click()
    for words in everything:
        expect(talk.get_by_text(words, exact=True)).to_be_visible()
        expect(chat(guest).get_by_text(words, exact=True)).to_be_visible()

    # A guest who closed the window still notices an answer.
    chat(guest).get_by_role("button", name="Close the chat").click()
    say(talk, "Write to the guest", "See you at seven.")
    guest.get_by_role("button", name="New answer").click()
    expect(chat(guest).get_by_text("See you at seven.")).to_be_visible()

    talk.get_by_role("button", name="End the conversation").click()
    expect(chat(guest).get_by_text("This conversation has ended")).to_be_visible()


def test_someone_takes_over_from_the_chatbot(visitor, guest, home):
    """Also when the guest never asked for a person and writes nothing more."""
    say(chat(guest), "Write a message", "qwerty asdf")
    manager = visitor("manager@demo.test")
    manager.goto(f"{home}/messages")
    manager.get_by_role("button", name=re.compile("Guest.*Chatbot")).first.click()
    talk = manager.get_by_role("region", name=re.compile("^Conversation with"))
    expect(talk.get_by_text("qwerty asdf")).to_be_visible()
    talk.get_by_role("button", name="Take over").click()
    expect(chat(guest).get_by_text("You are talking to")).to_be_visible()
    say(talk, "Write to the guest", "Can I help you?")
    expect(chat(guest).get_by_text("Can I help you?")).to_be_visible()
