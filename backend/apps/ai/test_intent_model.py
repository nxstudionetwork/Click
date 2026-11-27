"""Buddy's own intent model: no network, deterministic, and right on phrases (typos, Hinglish) it was not trained on."""

import socket

import pytest

from apps.ai import intent_model
from apps.ai.intent_model import IntentModel, guess, model

HELD_OUT = [
    ("wher is my oder", "track_order"),
    ("order kahan pahucha", "track_order"),
    ("traking my delivry", "track_order"),
    ("need a cab to the railway station", "ride"),
    ("autoo chahiye abhi", "ride"),
    ("bhook lagi hai kuch mangwao", "food"),
    ("hungry, something tasty for dinner", "food"),
    ("doodh aur bread chahiye", "groceries"),
    ("fresh vegetabels", "groceries"),
    ("how much balance in my walet", "wallet"),
    ("refund kab milega", "refund"),
    ("charged two times for one order", "refund"),
    ("how many reward points", "rewards"),
    ("any discount coupons", "offers"),
    ("film dekhna hai aaj", "movies"),
    ("show my upcoming reservation", "bookings"),
    ("courier this package to my sister", "parcel"),
    ("room for tonight in ooty", "hotel"),
    ("bus tickets to chennai", "travel"),
    ("want to raise a complaint", "support"),
    ("namaste buddy", "greeting"),
    ("wireless headphones", "shop"),
]


def test_held_out_accuracy():
    right = [text for text, intent in HELD_OUT if model().classify(text) and model().classify(text).intent == intent]
    wrong = [(t, model().classify(t)) for t, i in HELD_OUT if t not in right]
    assert len(right) / len(HELD_OUT) >= 0.85, wrong


def test_is_deterministic_and_unsure_on_nonsense():
    assert model().classify("where is my order") == model().classify("where is my order")
    assert guess("zxqv") is None  # nothing it has ever seen: no guess, Buddy searches instead
    assert guess("find sushi") is None  # "find" alone is no evidence of any intent


def test_every_canonical_request_is_understood_by_itself():
    m = IntentModel([(p, i) for i, (_, ps) in intent_model.TRAINING.items() for p in ps])
    for intent, (canonical, _) in intent_model.TRAINING.items():
        if canonical:
            assert m.classify(canonical).intent == intent


def test_uses_no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the intent model must not touch the network")
    monkeypatch.setattr(socket, "create_connection", boom)
    monkeypatch.setattr(socket.socket, "connect", boom)
    model.cache_clear()
    assert model().classify("book a cab").intent == "ride"


@pytest.mark.django_db
def test_buddy_understands_a_typo_it_has_no_rule_for(django_user_model):
    from apps.ai.buddy import ClickBasicBuddy
    from apps.ai.providers import AIContext, AIMessage

    r = ClickBasicBuddy().reply([AIMessage("user", "walet balnce")], AIContext("customer", "x", {}, customer=None))
    assert "wallet" in (r.content + str(r.actions)).lower()
