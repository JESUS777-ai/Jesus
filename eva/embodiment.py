"""A self-model made only from clock time, stated places, and the classical state.

Eva has no physical body, no sensors, and no location of her own. A place
appears here only if it was stored from something Megan stated or passed in
with --place. The zone name is the configured clock, not a detected city.
"""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from .memory.place import normalize_place
from .memory.temporal import as_utc, describe_elapsed, describe_memory_age

OWNER_NAME = "Megan"


def time_of_day(now: datetime, zone: str) -> str:
    hour = as_utc(now).astimezone(ZoneInfo(zone)).hour
    if hour < 5:
        return "late night"
    if hour < 8:
        return "early morning"
    if hour < 12:
        return "morning"
    if hour < 17:
        return "afternoon"
    if hour < 21:
        return "evening"
    return "late evening"


def clock_zone_label(zone: str) -> str:
    """The configured zone's own name. Not a lookup of where anyone is."""
    if zone.strip().upper() == "UTC":
        return "UTC"
    return zone.split("/")[-1].replace("_", " ")


def _trajectory(records: list[dict], current_place: str | None) -> list[str]:
    labels: list[str] = []
    norms: list[str] = []
    ordered = sorted(records, key=lambda row: (str(row.get("created_at") or ""), str(row.get("id") or "")))
    for row in ordered:
        place = row.get("place")
        if not place or not str(place).strip():
            continue
        norm = normalize_place(str(place))
        if not norm:
            continue
        if norms and norms[-1] == norm:
            continue
        norms.append(norm)
        labels.append(str(place).strip())
    if current_place and str(current_place).strip():
        norm = normalize_place(str(current_place))
        if not norms or norms[-1] != norm:
            labels.append(str(current_place).strip())
    return labels


def embodied_frame(
    *,
    now: datetime,
    zone: str,
    place: str | None,
    place_kind: str | None,
    records: list[dict],
    last_here: datetime | None,
    previous_conversation: datetime | None,
    psi_abs: float,
    omega: float,
    silence_seconds: float | None = None,
) -> str:
    """One deterministic paragraph. The same inputs always produce the same text."""
    when = time_of_day(now, zone)
    zone_label = clock_zone_label(zone)
    path = _trajectory(records, place if place and str(place).strip() else None)
    prior = [row for row in records if row.get("place") and str(row.get("place")).strip()]
    if place and str(place).strip():
        kind = place_kind or "unspecified kind"
        target = normalize_place(str(place))
        same = [
            row for row in prior
            if normalize_place(str(row.get("place"))) == target
        ]
        same_kind = [
            row for row in prior
            if row.get("place_kind") and place_kind and row.get("place_kind") == place_kind
            and normalize_place(str(row.get("place"))) != target
        ]
        if same and last_here is not None:
            gap = max(0.0, (as_utc(now) - as_utc(last_here)).total_seconds())
            relation = (
                f"{OWNER_NAME}'s stated place is {place} ({kind}), "
                f"the same place as a stored memory from {describe_memory_age(gap)}."
            )
        elif same:
            relation = f"{OWNER_NAME}'s stated place is {place} ({kind}), the same place as a stored memory."
        elif same_kind:
            relation = (
                f"{OWNER_NAME}'s stated place is {place} ({kind}). "
                f"The label is new. A stored memory has the same kind ({place_kind})."
            )
        elif prior:
            relation = (
                f"{OWNER_NAME}'s stated place is {place} ({kind}). "
                "The label is new and does not match a stored place or kind."
            )
        else:
            relation = (
                f"{OWNER_NAME}'s stated place is {place} ({kind}). "
                "No earlier stated place is stored."
            )
    else:
        relation = f"{OWNER_NAME} has not stated a place."
    if len(path) >= 2:
        movement = "Stated-place trajectory: " + ", then ".join(path) + "."
    elif len(path) == 1:
        movement = f"Stated-place trajectory: {path[0]}. No change of stated place is stored."
    else:
        movement = "Stated-place trajectory: none."
    if previous_conversation is None:
        rhythm = "No previous conversation is stored."
    else:
        gap = max(0.0, (as_utc(now) - as_utc(previous_conversation)).total_seconds())
        rhythm = f"Gap since the last stored conversation: {describe_memory_age(gap)}."
    if silence_seconds is None:
        silence = "The length of silence since the last dynamics step is not measured."
    else:
        silence = (
            "Silence since the last dynamics step: "
            f"{describe_elapsed(max(0.0, silence_seconds))}."
        )
    return (
        "Embodied self-model, built only from the clock and from place labels "
        f"{OWNER_NAME} stated or passed in. Eva has no physical body, no sensors, "
        "and no location of her own, and does not see or feel the place. "
        f"It's {when} on the {zone_label} clock. {relation} {movement} {rhythm} {silence} "
        f"Internal arithmetic |Psi|={psi_abs:.4f}, omega={omega:.4f}. "
        "That number is not a bodily feeling."
    )
