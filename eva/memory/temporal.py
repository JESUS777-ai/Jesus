"""Time-weighted memory scores.

This is ordinary deterministic arithmetic. It is not subjective experience,
and it is not a quantum model. The same inputs always produce the same score.

Retrieval score
---------------
reference time
    last_recalled_at if it is set, otherwise created_at.
    A recall writes last_recalled_at to the process clock and adds 1 to
    recall_count. That is the whole spacing effect: the decay clock restarts,
    and the half-life grows slightly with recall_count.

age_days
    max(0, now - reference) / 86400.
    Clocks in the future do not produce a negative age.

effective_half_life_days
    (half_life_days / (1 - min(0.99, protection * salience)))
    * (1 + spacing_bonus * ln(1 + recall_count))

    Default half_life_days is 30, protection is 0.9, spacing_bonus is 0.25.
    Salience 0 keeps the 30-day half-life.
    Salience 1 divides the decay by 0.1, so the half-life becomes 300 days
    before the spacing term. The 0.99 cap keeps the denominator at least 0.01.

time_weight
    0.5 ** (age_days / effective_half_life_days)
    One effective half-life multiplies the weight by one half.
    This is the same as exp(-ln(2) * age_days / effective_half_life_days).

relevance
    1 when no query is given (recency, salience, and recall only).
    Otherwise the fraction of query words that also appear in the content.

score
    relevance * time_weight * spatial_weight

spatial_weight
    1 when no current place has been stated.
    Otherwise 1, plus place_boost (default 0.5) when the memory's place label
    matches the current place (case-insensitive, extra space collapsed), plus
    place_kind_boost (default 0.2) when both kinds are set and equal.
    See eva/memory/place.py. No location is sensed.

Prompt texture uses a different clock: age since created_at, not since recall.
A line stays whole when it is younger than 7 days or its salience is at least
0.7. Otherwise it is cut to 160 characters and an ellipsis is added. The
stored text is not rewritten.

Salience on write
-----------------
An explicit salience argument in [0, 1] is stored as given.
Otherwise the highest matching whole word below wins, or 0.35 if none match.

    breakthrough                         0.90
    grief, grieving, mourn, mourning     0.90
    prayer, pray, praying                0.85
    joy, joyful, rejoicing               0.80
    anything else                        0.35

Elapsed time shown to the model is the difference between the process clock
and the latest stored message timestamp at or before that clock, formatted in
the configured zone (default America/Chicago). The zone name in the string
comes from the zone database. It is not a fixed label.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .place import spatial_weight as place_spatial_weight

DEFAULT_HALF_LIFE_DAYS = 30.0
DEFAULT_SALIENCE_PROTECTION = 0.9
DEFAULT_SPACING_BONUS = 0.25
DEFAULT_SALIENCE = 0.35
MAX_PROTECTION_PRODUCT = 0.99
TEXTURE_FULL_DAYS = 7.0
TEXTURE_SALIENCE_FLOOR = 0.7
TEXTURE_SHORTEN_TO = 160
DEFAULT_TIMEZONE = "America/Chicago"

# Whole-word, case-insensitive. The first number is the salience used on write.
SALIENCE_KEYWORDS: tuple[tuple[str, float], ...] = (
    ("breakthrough", 0.90),
    ("grief", 0.90),
    ("grieving", 0.90),
    ("mourn", 0.90),
    ("mourning", 0.90),
    ("prayer", 0.85),
    ("pray", 0.85),
    ("praying", 0.85),
    ("joy", 0.80),
    ("joyful", 0.80),
    ("rejoicing", 0.80),
)

_WORD = re.compile(r"[a-z0-9']+")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def format_timestamp(value: datetime) -> str:
    return as_utc(value).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_timestamp(value: str) -> datetime:
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    parsed = datetime.fromisoformat(text)
    return as_utc(parsed)


def format_local(value: datetime, zone: str) -> str:
    local = as_utc(value).astimezone(ZoneInfo(zone))
    return local.strftime("%Y-%m-%d %H:%M %Z")


def salience_for(content: str) -> float:
    """Keyword default. An explicit salience on write bypasses this."""
    lowered = content.lower()
    found = DEFAULT_SALIENCE
    for word, weight in SALIENCE_KEYWORDS:
        if re.search(rf"\b{re.escape(word)}\b", lowered):
            found = max(found, weight)
    return found


def resolve_salience(content: str, salience: float | None) -> float:
    if salience is None:
        return salience_for(content)
    value = float(salience)
    if value < 0.0 or value > 1.0:
        raise ValueError("salience must be between 0 and 1")
    return value


def token_relevance(content: str, query: str | None) -> float:
    if query is None or not query.strip():
        return 1.0
    wanted = set(_WORD.findall(query.lower()))
    if not wanted:
        return 1.0
    have = set(_WORD.findall(content.lower()))
    return len(wanted & have) / len(wanted)


def score_memory(
    *,
    content: str,
    created_at: datetime,
    last_recalled_at: datetime | None,
    recall_count: int,
    salience: float,
    now: datetime,
    query: str | None = None,
    half_life_days: float = DEFAULT_HALF_LIFE_DAYS,
    protection: float = DEFAULT_SALIENCE_PROTECTION,
    spacing_bonus: float = DEFAULT_SPACING_BONUS,
    memory_place: str | None = None,
    memory_place_kind: str | None = None,
    current_place: str | None = None,
    current_place_kind: str | None = None,
    place_boost: float = 0.5,
    place_kind_boost: float = 0.2,
) -> dict:
    """Return the retrieval score and the intermediate values above."""
    if half_life_days <= 0:
        raise ValueError("half_life_days must be positive")
    if protection < 0 or protection >= 1:
        raise ValueError("protection must be in [0, 1)")
    if spacing_bonus < 0:
        raise ValueError("spacing_bonus must be zero or positive")
    bounded = min(1.0, max(0.0, float(salience)))
    reference = as_utc(last_recalled_at or created_at)
    moment = as_utc(now)
    age_days = max(0.0, (moment - reference).total_seconds() / 86400.0)
    product = min(MAX_PROTECTION_PRODUCT, protection * bounded)
    spacing = 1.0 + spacing_bonus * math.log(1.0 + max(0, int(recall_count)))
    effective_half_life_days = (half_life_days / (1.0 - product)) * spacing
    time_weight = 0.5 ** (age_days / effective_half_life_days)
    relevance = token_relevance(content, query)
    weight = place_spatial_weight(
        memory_place=memory_place,
        memory_place_kind=memory_place_kind,
        current_place=current_place,
        current_place_kind=current_place_kind,
        place_boost=place_boost,
        place_kind_boost=place_kind_boost,
    )
    return {
        "age_days": age_days,
        "effective_half_life_days": effective_half_life_days,
        "time_weight": time_weight,
        "relevance": relevance,
        "spatial_weight": weight,
        "score": relevance * time_weight * weight,
        "salience": bounded,
        "recall_count": int(recall_count),
    }


def texture_text(
    content: str,
    *,
    created_at: datetime,
    now: datetime,
    salience: float,
    full_within_days: float = TEXTURE_FULL_DAYS,
    salience_floor: float = TEXTURE_SALIENCE_FLOOR,
    shorten_to: int = TEXTURE_SHORTEN_TO,
) -> str:
    """Shorten old low-salience text for a prompt. Does not change storage."""
    age_days = max(0.0, (as_utc(now) - as_utc(created_at)).total_seconds() / 86400.0)
    if age_days <= full_within_days or salience >= salience_floor:
        return content
    if len(content) <= shorten_to:
        return content
    return content[:shorten_to].rstrip() + "…"


def describe_memory_age(seconds: float) -> str:
    """Like describe_elapsed, except 14 days or more is floored into weeks."""
    if seconds >= 14 * 86400:
        weeks = int(seconds // 86400) // 7
        unit = "week" if weeks == 1 else "weeks"
        return f"{weeks} {unit} ago"
    return describe_elapsed(seconds)


def render_memory_line(
    content: str,
    *,
    created_at: datetime,
    now: datetime,
    place: str | None,
    salience: float,
) -> str:
    """Quote a stored line. A place prefix is added only when one was stored."""
    shown = texture_text(content, created_at=created_at, now=now, salience=salience)
    if not place or not str(place).strip():
        return shown
    age_seconds = max(0.0, (as_utc(now) - as_utc(created_at)).total_seconds())
    return f"{describe_memory_age(age_seconds)}, at {place}: {shown}"


def perspective_line(
    now: datetime,
    zone: str,
    *,
    place: str | None,
    source: str | None,
    last_here: datetime | None,
) -> str:
    """Factual now/place line. Unknown place is said, not filled in."""
    current = format_local(now, zone)
    if not place or not str(place).strip():
        where = "place: not stated"
        here = "Last time here: none stored."
    else:
        if source == "explicit":
            how = "set explicitly"
        else:
            how = "stated by the user"
        where = f"place: {place} ({how})"
        if last_here is None:
            here = "Last time here: none stored."
        else:
            delta = (as_utc(now) - as_utc(last_here)).total_seconds()
            here = f"Last time here: {describe_elapsed(delta)}."
    return f"Now: {current}, {where}. {here}"


def describe_elapsed(seconds: float) -> str:
    """Floor the elapsed time. The phrase never claims a longer gap than the clock."""
    if seconds < 0:
        raise ValueError("elapsed seconds cannot be negative")
    if seconds < 60:
        count = int(seconds)
        unit = "second" if count == 1 else "seconds"
        return f"{count} {unit} ago"
    if seconds < 3600:
        count = int(seconds // 60)
        unit = "minute" if count == 1 else "minutes"
        return f"{count} {unit} ago"
    if seconds < 48 * 3600:
        count = int(seconds // 3600)
        unit = "hour" if count == 1 else "hours"
        return f"{count} {unit} ago"
    count = int(seconds // 86400)
    unit = "day" if count == 1 else "days"
    return f"{count} {unit} ago"


def elapsed_line(
    previous: datetime | None,
    now: datetime,
    zone: str,
    *,
    future: datetime | None = None,
) -> str:
    current = format_local(now, zone)
    if previous is None and future is None:
        return f"No previous conversation is stored. Current time: {current}."
    if previous is None and future is not None:
        return (
            f"The latest stored conversation is timestamped {format_local(future, zone)}, "
            f"which is after the current clock {current}. No earlier conversation is stored."
        )
    if previous is None:
        return f"No previous conversation is stored. Current time: {current}."
    delta = (as_utc(now) - as_utc(previous)).total_seconds()
    return (
        f"Last conversation: {describe_elapsed(delta)} ({format_local(previous, zone)}). "
        f"Current time: {current}."
    )
