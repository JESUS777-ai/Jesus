"""Place labels the user stated. This module does not locate anyone.

No IP address, device location, GPS, reverse geocoding, or network lookup is
used. A place exists only when the user says so in a message, or passes an
explicit place argument. If neither happens, the place stays unknown.
"""
from __future__ import annotations

import re

PLACE_KINDS = ("home", "outdoors", "church", "travel", "other", "sound")
DEFAULT_PLACE_BOOST = 0.5
DEFAULT_PLACE_KIND_BOOST = 0.2

# Exact normalized labels, or the start of a longer phrase, that are states of
# mind rather than places. "I'm at a loss" must not become a location.
_NOT_A_PLACE = (
    "a loss",
    "a bind",
    "a pinch",
    "a hurry",
    "a rush",
    "a good mood",
    "a bad mood",
    "peace",
    "odds",
    "risk",
    "fault",
    "ease",
    "rest",
    "large",
    "stake",
    "war",
    "all",
    "it",
    "least",
    "most",
    "best",
    "worst",
    "once",
    "trouble",
    "love",
    "pain",
    "doubt",
    "general",
    "fact",
    "theory",
    "principle",
    "the mood",
    "the zone",
    "tears",
    "shock",
    "danger",
    "luck",
)

# Word -> kind. Only these words, on the label the user typed. Not a gazetteer.
_KIND_WORDS: tuple[tuple[str, str], ...] = (
    ("home", "home"),
    ("house", "home"),
    ("room", "home"),
    ("apartment", "home"),
    ("kitchen", "home"),
    ("bedroom", "home"),
    ("church", "church"),
    ("chapel", "church"),
    ("sanctuary", "church"),
    ("lake", "outdoors"),
    ("park", "outdoors"),
    ("outside", "outdoors"),
    ("outdoors", "outdoors"),
    ("woods", "outdoors"),
    ("garden", "outdoors"),
    ("beach", "outdoors"),
    ("trail", "outdoors"),
    ("airport", "travel"),
    ("hotel", "travel"),
    ("train", "travel"),
    ("station", "travel"),
    ("trip", "travel"),
    ("travel", "travel"),
    ("traveling", "travel"),
    ("travelling", "travel"),
)

_HOME = re.compile(r"^(?:back home|i'm home|i am home)[.!?]?$", re.IGNORECASE)
_AT_IN = re.compile(
    r"^(?:i'm|i am)\s+(?:at|in)\s+(?P<place>.+?)\s*$",
    re.IGNORECASE,
)
_CLAUSE = re.compile(r"\s+(?:and|but|so|because|while|when|with)\s+", re.IGNORECASE)


def normalize_place(label: str) -> str:
    text = label.casefold().strip()
    text = re.sub(r"\s+", " ", text)
    return text.strip(" .,!?:;\"'")


def kind_for(label: str) -> str:
    """Kind from words in the label the user gave. Otherwise 'other'."""
    for word, kind in _KIND_WORDS:
        if re.search(rf"\b{re.escape(word)}\b", label, flags=re.IGNORECASE):
            return kind
    return "other"


def _rejected(label: str) -> bool:
    norm = normalize_place(label)
    if not norm or len(norm) < 2 or len(norm.split()) > 6:
        return True
    for blocked in _NOT_A_PLACE:
        if norm == blocked or norm.startswith(blocked + " "):
            return True
    return False


def _trim_place(raw: str) -> str:
    text = raw.strip()
    text = re.split(r"[.!?]", text, maxsplit=1)[0]
    text = _CLAUSE.split(text, maxsplit=1)[0]
    return text.strip(" \"'")


def extract_stated_place(text: str) -> tuple[str, str] | None:
    """Return (label, kind) only for a direct 'I'm at/in X' or 'back home'.

    The label keeps the user's words. Nothing is looked up or completed.
    """
    cleaned = " ".join(text.strip().split())
    if not cleaned:
        return None
    if _HOME.match(cleaned):
        return ("home", "home")
    match = _AT_IN.match(cleaned)
    if match is None:
        return None
    place = _trim_place(match.group("place"))
    if _rejected(place):
        return None
    return (place, kind_for(place))


def resolve_explicit_place(place: str, place_kind: str | None = None) -> tuple[str, str]:
    label = " ".join(place.strip().split())
    if not label:
        raise ValueError("place is empty")
    if len(label) > 80:
        raise ValueError("place must be 80 characters or fewer")
    if place_kind is None:
        kind = kind_for(label)
    else:
        kind = place_kind.strip().lower()
    if kind not in PLACE_KINDS:
        raise ValueError("place_kind must be home, outdoors, church, travel, other, or sound")
    return (label, kind)


def spatial_weight(
    *,
    memory_place: str | None,
    memory_place_kind: str | None,
    current_place: str | None,
    current_place_kind: str | None,
    place_boost: float = DEFAULT_PLACE_BOOST,
    place_kind_boost: float = DEFAULT_PLACE_KIND_BOOST,
) -> float:
    """1 when no current place is stated. Otherwise 1 plus the matching boosts.

    A matching label adds place_boost. A matching kind adds place_kind_boost.
    Both can apply. A memory with no place does not match.
    """
    if place_boost < 0 or place_kind_boost < 0:
        raise ValueError("place boosts must be zero or positive")
    if current_place is None or not str(current_place).strip():
        return 1.0
    boost = 0.0
    if memory_place and normalize_place(memory_place) == normalize_place(current_place):
        boost += place_boost
    if (
        memory_place_kind
        and current_place_kind
        and memory_place_kind == current_place_kind
    ):
        boost += place_kind_boost
    return 1.0 + boost
