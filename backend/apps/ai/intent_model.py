"""
Buddy's own intent model: a small multinomial Naive Bayes classifier trained in this repo on the example phrases below.

No external AI, no network, no third-party model: it is plain Python, deterministic, trained in milliseconds the first
time it is used, and it never sees customer data beyond the message being classified. Buddy's rules handle what they
recognise; when they don't (typos like "oder staus", Hinglish like "mera order kahan hai", unusual wording), this model
guesses the intent and Buddy answers the canonical request for it — still only from real Click data.

Features are the message's words plus each word's character 3-grams, so misspelt words still share most features
with the correct spelling. Add phrases to TRAINING to teach it; `tests.py` checks accuracy on held-out phrases.
"""

import math
import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

# intent: (canonical request Buddy's rules understand, example phrases)
TRAINING: dict[str, tuple[str, list[str]]] = {
    "track_order": ("where is my order", [
        "where is my order", "track my order", "order status", "my food is late", "when will my order arrive",
        "is my order coming", "delivery status", "my parcel from the store hasnt come", "mera order kahan hai",
        "order kab aayega", "khana kab aayega", "how long for my delivery", "has my order been dispatched",
        "check my last order", "status of my delivery", "order late ho gaya", "where is my food",
    ]),
    "ride": ("book a ride", [
        "book a ride", "i need a cab", "get me a taxi", "book an auto", "bike taxi please", "take me to the airport",
        "drop me at the station", "cab chahiye", "auto bulao", "gaadi chahiye", "ride to office", "need a ride home",
        "book cab to mg road", "i want to travel across town now", "get a driver", "rickshaw chahiye",
    ]),
    "food": ("find restaurants", [
        "i am hungry", "something to eat", "order food", "find restaurants nearby", "biryani near me", "pizza place",
        "good dinner place", "lunch options", "khana order karna hai", "bhook lagi hai", "veg restaurant",
        "best dosa around", "burger delivery", "something tasty", "kuch khana hai", "what can i eat",
    ]),
    "groceries": ("order groceries", [
        "order groceries", "buy milk and bread", "vegetables delivery", "fruits", "daily essentials", "atta and rice",
        "sabzi chahiye", "doodh mangwao", "grocery shopping", "kirana saman", "eggs and butter", "need onions and tomatoes",
        "restock my kitchen", "household supplies", "fresh vegetables",
    ]),
    "wallet": ("wallet balance", [
        "wallet balance", "how much money in my wallet", "add money", "top up wallet", "paise kitne hai",
        "my balance", "click wallet", "check balance", "how much do i have", "wallet history",
    ]),
    "refund": ("where is my refund", [
        "where is my refund", "refund status", "money not returned", "paise wapas kab aayenge", "i was charged twice",
        "refund for cancelled order", "when will i get my money back", "payment deducted but order failed",
        "return my money", "refund nahi aaya",
    ]),
    "rewards": ("my points", [
        "my points", "reward points", "how many points do i have", "rewards", "loyalty points", "points balance",
        "coins kitne hai", "redeem points", "cashback points",
    ]),
    "offers": ("show offers", [
        "show offers", "any deals", "discounts today", "coupon codes", "best offers", "promo code", "sale", "koi offer hai",
        "cheap deals", "free delivery offers", "discount chahiye",
    ]),
    "movies": ("movies tonight", [
        "movies tonight", "what is playing", "book movie tickets", "film showtimes", "cinema near me", "new releases",
        "picture dekhni hai", "movie dekhna hai", "imax shows", "something to watch tonight", "concert tickets",
        "events this weekend", "standup comedy show",
    ]),
    "bookings": ("my bookings", [
        "my bookings", "my tickets", "show my reservations", "booking details", "upcoming bookings", "meri booking",
        "my hotel booking", "my bus ticket", "cancel my booking",
    ]),
    "parcel": ("send a parcel", [
        "send a parcel", "courier a package", "deliver this to my friend", "pick up and drop", "send documents",
        "parcel bhejna hai", "package delivery", "send keys to home", "courier service",
    ]),
    "hotel": ("find a hotel", [
        "find a hotel", "book a room", "stay for tonight", "hotels in goa", "homestay", "cheap lodge", "room chahiye",
        "resort for weekend", "place to stay",
    ]),
    "travel": ("book a bus", [
        "book a bus", "train tickets", "flight to delhi", "bus to bangalore", "travel to hyderabad tomorrow",
        "overnight bus", "plane ticket", "train kab hai", "journey tickets",
    ]),
    "support": ("contact support", [
        "contact support", "talk to customer care", "i have a complaint", "help me with a problem", "raise a ticket",
        "customer service", "something went wrong with my order", "report an issue", "shikayat karni hai", "call support",
    ]),
    "account": ("open my profile", [
        "my account", "edit my profile", "change my name", "update my details", "my click id", "profile settings",
        "change language", "account details",
    ]),
    "greeting": ("what can you do", [
        "hi", "hello", "hey buddy", "what can you do", "help", "namaste", "good morning", "who are you", "how does this work",
        "kya kar sakte ho",
    ]),
    "shop": ("", [  # product search: Buddy's own search answers these, so no canonical rewrite
        "red saree", "wireless earbuds", "running shoes under 2000", "phone cover", "gift for my mother", "smart watch",
        "kurta for men", "laptop bag", "bluetooth speaker", "school bag", "lipstick", "jeans", "toys for kids",
    ]),
}

_WORD = re.compile(r"[a-z0-9']+")
# Words that say nothing about the intent ("find sushi" is about sushi, not about finding).
FILLER = set("a an the i me my mine we us our you your to for of in on at and or is are am be it this that please pls plz want need "
             "get find show give some any can could would will do does just now".split())


def _grams(word: str) -> set[str]:
    padded = f"<{word}>"
    return {padded[i:i + 3] for i in range(len(padded) - 2)}


def content_words(text: str) -> list[str]:
    return [w for w in _WORD.findall(text.lower()) if w not in FILLER]


def features(text: str) -> list[str]:
    words = content_words(text)
    out = [f"w:{w}" for w in words]
    for w in words:
        padded = f"<{w}>"
        out += [f"c:{padded[i:i + 3]}" for i in range(len(padded) - 2)] if len(w) > 2 else []
    return out


@dataclass(frozen=True)
class Guess:
    intent: str
    confidence: float
    canonical: str


class IntentModel:
    """Multinomial Naive Bayes with Laplace smoothing, trained on (phrase, intent) pairs."""

    def __init__(self, examples: list[tuple[str, str]], alpha: float = 0.5):
        self.alpha = alpha
        self.counts: dict[str, Counter] = {}
        docs = Counter()
        for text, intent in examples:
            self.counts.setdefault(intent, Counter()).update(features(text))
            docs[intent] += 1
        total = sum(docs.values())
        self.prior = {i: math.log(n / total) for i, n in docs.items()}
        self.vocab = set().union(*self.counts.values())
        self.totals = {i: sum(c.values()) for i, c in self.counts.items()}
        self.words = {f[2:]: _grams(f[2:]) for f in self.vocab if f.startswith("w:")}

    def familiar(self, word: str) -> bool:
        """Seen in training, or a likely typo of a word that was (shares most of its letter triples)."""
        if word in self.words:
            return True
        g = _grams(word)
        return len(word) > 3 and any(len(g & k) / len(g | k) >= 0.4 for k in self.words.values())

    def scores(self, text: str) -> dict[str, float]:
        feats = [f for f in features(text) if f in self.vocab]  # unseen features carry no evidence
        v = len(self.vocab)
        logp = {i: self.prior[i] + sum(math.log((c[f] + self.alpha) / (self.totals[i] + self.alpha * v)) for f in feats)
                for i, c in self.counts.items()}
        top = max(logp.values())
        exp = {i: math.exp(s - top) for i, s in logp.items()}
        z = sum(exp.values())
        return {i: e / z for i, e in exp.items()}

    def classify(self, text: str) -> Guess | None:
        words = content_words(text)
        # Naive Bayes is confident even about words it never saw; only guess when most of the message is familiar.
        if not words or sum(self.familiar(w) for w in words) * 2 < len(words):
            return None
        s = self.scores(text)
        intent = max(s, key=s.get)
        return Guess(intent, s[intent], TRAINING[intent][0] if intent in TRAINING else "")


@lru_cache(maxsize=1)
def model() -> IntentModel:
    return IntentModel([(p, intent) for intent, (_, phrases) in TRAINING.items() for p in phrases])


def guess(text: str, threshold: float = 0.6) -> Guess | None:
    """The model's confident guess, or None when it isn't sure (Buddy then searches Click for the words instead)."""
    g = model().classify(text)
    return g if g and g.confidence >= threshold else None
