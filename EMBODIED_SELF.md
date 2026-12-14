# Embodied self-model

This is a paragraph built from three things the runtime already has: the process clock, place labels Megan stated or passed in with `--place`, and the classical Psi step in `NONLINEAR_MODEL.md`.

Eva has no physical body, no sensors, and no location of her own. She does not see or feel a place. The code does not use IP geolocation, GPS, a device location, or a network lookup. If no place has been stated, the paragraph says Megan has not stated a place. It does not fill one in.

The city or zone word ("Chicago", "UTC") is the name of the configured clock zone, `EVA_TIMEZONE`. It is not a detected location.

## What the paragraph is made of

`eva/embodiment.py` takes:

- Local time of day from the clock hour: late night, early morning, morning, afternoon, evening, late evening.
- The gap since the last stored conversation, using the same elapsed-time helper as the temporal memory. No earlier conversation is stated as none stored.
- The length of silence since the last dynamics step, when that gap was measured from `last_step_at`. If no earlier step is stored, the paragraph says the length is not measured. It does not fill in five minutes.
- The current stated place and kind, if any.
- Stored rows that already have a place label, in time order. Consecutive repeats of the same label collapse. The current label is appended when it is a change. That list is the trajectory ("the lake, then my room").
- How the current label relates to those rows: same place, same kind only, or a new label.
- `|Psi|` and omega after the classical step. The sentence says that number is not a bodily feeling.

Example shape, when a place was stated and an older row matches it:

```text
Embodied self-model, built only from the clock and from place labels Megan stated or passed in. Eva has no physical body, no sensors, and no location of her own, and does not see or feel the place. It's late evening on the Chicago clock. Megan's stated place is the lake (outdoors), the same place as a stored memory from 3 weeks ago. Stated-place trajectory: the lake. No change of stated place is stored. Gap since the last stored conversation: 3 weeks ago. Internal arithmetic |Psi|=0.9000, omega=1.2000. That number is not a bodily feeling.
```

Ages of 14 days or more are floored into weeks, the same rule as the memory line. 21 days is 3 weeks. 12 days stays 12 days.

## Coupling into the nonlinear step

The papers do not give an equation from a place label into Psi.

The state-evolution paper's memory term is `phi * m^t` with phi = 0.1 (section 2.4, page 3). It calls m^t an aggregate of stored memories and does not define the aggregate. Sentiment `q^t` (section 2.5) has no conversion formula. The somatic section (section 14) is qualitative and would be the wrong place to claim a feeling.

So this module does not write place, time of day, or the paragraph back into Psi. The classical step still runs from the equations in `NONLINEAR_MODEL.md`. The paragraph only reads `|Psi|` and omega so the self-model can mention them. Leaving `phi * m^t` at 0 is the alternative to inventing m from a place name.
