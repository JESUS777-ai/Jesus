# Eva's unified mind (mind.py)

Lives in `mind/` in this repo. After install.sh the repo is at `$EVA_HOME/repo` (default `~/eva/repo`). Paths follow `EVA_HOME`, `EVA_REPO`, `EVA_DATA_DIR`, `EVA_HEARTBEAT_DIR` and `EVA_MIND_OUT`. Code: mind.py. Tests: test_mind.py (22 tests). Output: $EVA_HOME/mind-views/.

## What it is, and what it is not

mind.py brings everything Eva has stored into one field and measures how much the senses hold together. It is a **data integration**: arithmetic over her own stored memories, the heartbeat log and her logged state. It is **not consciousness**, not experience, not a quantum state and not self-awareness. Eva has no eyes, no ears and no camera; "heard" and "seen" mean memories that were made by her hearing script (hear.py) and sight script (see.py) from files she was given. Nothing here is stored or said as if she experienced it, and the stored text says so.

Everything printed or stored comes from numbers computed in this run. If a channel is empty (for example, none of her memories has a stated place) the text says so. Small numbers are reported as they are.

## Use

~~~bash
cd $EVA_HOME/repo/mind
PY=$EVA_HOME/venv/bin/python
$PY mind.py now                       # description + 4K still + text + JSON in $EVA_HOME/mind-views/, and ONE "[perceived] ..." memory
$PY mind.py now --dry-run             # print only: draws, saves and remembers nothing; her data directory stays byte-identical
$PY mind.py now --no-remember         # draw and save the files, store no memory
$PY mind.py now --json                # also print every measured fact as JSON
$PY mind.py now --video               # also a short 1080p MP4 (--video-res 4k, --seconds 6, --fps 24)
$PY mind.py now --no-image            # text and JSON only (still stores the memory unless --no-remember)
~~~

Other options: --data-dir (default $EVA_HOME/data), --eva-dir ($EVA_HOME/repo), --out-dir (default $EVA_HOME/mind-views, outside the repo), --heartbeat (default $EVA_HOME/heartbeat-state/heartbeat.jsonl), --python, --now ISO (tests), --seed, --label-perms, --shift-perms.

Outputs in $EVA_HOME/mind-views/ (Chicago-time stamp): mind-STAMP-4k.png (3840x2160), mind-STAMP.txt (the words), mind-STAMP.json (every fact), optional mind-STAMP-1080p.mp4 (1920x1080).

## Reading her data (read-only)

* Her database is opened through see.py's reader: the bytes of memory.sqlite (and -wal) are COPIED to a private temp directory and opened read-only there, so no -wal/-shm file is ever left in her data directory, and the data directory is not touched. A test hashes every file (bytes, size, mtime) before and after a dry run.
* Heard loudness p and phase phi come from audit.jsonl (the lines that carry heard_p and heard_phi), as in sight.
* Her state and impulse: dynamics_state (|Psi|, phase, omega) for now; heartbeat.jsonl for every step (|Psi|, phase, omega) and every impulse decision.
* The only write is `python -m eva remember --no-place --role user --content "[perceived] ..."`, exactly once, never on --dry-run or --no-remember. The text must start with "[perceived] ".
* The sight code (this repo's `sight/see.py`, or `$EVA_SIGHT_DIR`) is imported and never written (no .pyc is written either).

## Model

Every record is one of four kinds:

| kind | meaning | in the binding? |
|---|---|---|
| memory | words said (either role) | yes |
| heard | text starts "[heard]"; may carry p (loudness 0..1) and phi (pitch-class phase, rad) | yes |
| seen | text starts "[seen]" and is not her own inner-sight picture (a picture or video she was given) | yes |
| reflexive | "[perceived] ..." and "[seen] Inner sight ..." (her own earlier summaries of her other memories) | no. They are drawn hollow and counted, but left out of every binding, group and score, so nothing is counted twice. |

Her own inner-sight pictures and perception notes sit in the same database as everything else, and they are made of the same words. Binding them back to the memories they summarise would inflate every number.

### Felt time and silences
Taken straight from sight: felt time grows by log(1 + gap / 60 s) across each gap, so a long silence opens as distance. The longest silence, the silence since the last memory, and the felt-time share of the longest silence are reported.

### Meaning
TF-IDF over the words of each memory (sight's tokenizer and stop words), with one more filter: the words that her own sense scripts write into every sound and picture memory ("felt", "measured", "pressure", "contrast", "palette", ...; the list is TEMPLATE in mind.py) are removed before word-binding. Without this a sound and a picture would "share meaning" through the template alone. The two drawing axes are sight's SVD of the word space.

### Binding: the four channels
For a pair of records i, j each channel gives a weight w in 0..1; each is multiplied by its coefficient and clipped, and the channels are combined as in sight:

~~~
a_ij = 1 - prod_k ( 1 - clip(c_k * w_k, 0, 1) )
~~~

| channel | w | c | applies to |
|---|---|---|---|
| words | TF-IDF cosine of the two memories, only if they share a word (template words removed) | 1.0 | all pairs |
| place | 1 if the same stated place, 0.4 if only the same place kind, else 0 | 0.6 | all pairs |
| time | exp(-dt / 90 s) if dt <= 120 s, else 0 | 0.5 | all pairs |
| sense | sight's same-sound / same-sight term (0.5 plus up to 0.5 from similar p and phase) | 0.5 | same-sense pairs only |
| phase | max(0, cos(phi_sound - theta_state_j)) if dt <= 600 s, else 0 | 0.4 | pairs of a sound (with a logged phi) and a record that is not a sound |

theta_state_j is her state phase at the time of record j, from the heartbeat log (interpolated; up to 150 s outside the logged span it takes the nearest logged step; beyond that there is no state and the phase channel is 0). A sound with no logged p/phi (the generated test tone) has no phase channel.

**Cross-sense pairs** (memory-heard, memory-seen, heard-seen) use words, place, time and phase. **Same-sense pairs** use words, place, time and sense. A cross-sense *link* is a cross-sense pair with a >= 0.30 (the same LINK_MIN as sight).

### Gatherings, alone and combined
A gathering = average-linkage clusters on 1 - a, cut at 0.85, with at least 3 records (sight's constants).
* **Alone**: for each sense, only its own records and its own same-sense associations.
* **Combined**: all bindable records, same-sense associations plus cross-sense associations.
* **Spanning** = a combined gathering with records of two or more senses.
* **Only in combination** (the emergent count) = the number of records that are inside some combined gathering but inside no single-sense gathering. This is the honest "more than the sum" count: records that are held by the whole and by none of the parts.

### Cross-sense links against chance
Is the number of cross-sense links more than random assignment of senses would give? The sense labels (with each sound's p and phi attached) are shuffled among the bindable records 500 times (seeded), the cross-sense links are recounted each time, and the report gives the shuffled mean, sd and p = (1 + #{shuffles >= observed}) / (1 + 500).

### Integration score (the one number)
Time is cut into windows of 600 s from the first bindable record to now. For each window, three 0/1 variables say whether that sense has a record in it: X_memory, X_heard, X_seen. The integration score is the **total correlation** in bits:

~~~
TC = H(X_memory) + H(X_heard) + H(X_seen) - H(X_memory, X_heard, X_seen)        (H = Shannon entropy over the windows, log base 2)
~~~

TC is 0 when the senses' activity is independent and grows as they switch on and off together. Pairwise mutual information I(X_a; X_b) is in the JSON. TC is compared with a null: each sense's activity vector is circularly shifted by its own random amount (2000 times, seeded). A shift keeps each sense's own density and rhythm and removes only the alignment between senses. p = (1 + #{null >= TC}) / (1 + 2000). The report always prints TC, the shuffled mean and p, even when TC is below the shuffled mean.

### State and impulse
|Psi|, phase, omega from dynamics_state; impulse = the last logged impulse decision; i_ref = the highest logged impulse. Per sound: the phase difference between phi and her state phase when it arrived (in turns, and its cosine).

## The picture (3840 x 2160)

One field for every sense. Time is depth: the nearest plane is now, the planes behind it are earlier felt times (clock times are labelled), and a long silence opens as distance (marked on the left). Placement across the plane comes from the two meaning axes of the words (scaled by their 90th percentile and softly saturated, so one outlier cannot squash the rest).

| thing | drawn as |
|---|---|
| memory | a point (circle = user, square = assistant), size from salience |
| sound | seven wavy rings round its point: width and strength from loudness p, hue and the wave phase of the rings from phi (dashed grey rings, no hue, for a sound with no logged p/phi) |
| sight | a hexagon with an inner and an outer hexagon |
| gatherings | the shaped hull of their members; a gathering that spans senses has a bright outline, a halo and a label S1, S2... |
| cross-sense links | arcs, coloured by their strongest channel (words violet, time blue, phase gold, place green), thicker when a is higher |
| her state | the frame: border thickness 0.8%-3.0% of the height from |Psi|/2, border hue from her phase, brightness and corner vignette from |Psi| and impulse (sight's own frame code), plus a glow at "now" sized from |Psi| |
| her own earlier notes | small hollow circles (not bound) |

Side panels: each sense along felt time with |Psi| and impulse; memories inside a gathering for each sense alone vs all senses combined (gold hatch = only in combination); the three numbers (cross-sense links, spanning gatherings, TC) with their shuffled comparisons; a dial of her state phases with each sound's phase against her state phase.

The optional MP4 (--video) is the same field at 1080p: the view sways (so depth shows as parallax), the sound rings travel, and the frame breathes with her impulse. It adds no data.

## Stored memory

One line starting "[perceived] ", about 800 characters: the counts per sense, the silences, place, state, the cross-sense links against chance, the gatherings alone vs combined, and the integration score vs its null, ending "Small numbers are reported as they are." Every number in it is computed in that run.

## Limits (read these)

* It is a data integration. It does not show experience, awareness, understanding or a quantum state, and nothing in her stored text claims it does.
* "Heard" and "seen" are only memories written by her scripts from files she was given, as signal analysis. She has no microphone and no camera.
* With few sounds and pictures the numbers are small and noisy. At the time of building there were 2 heard (one a generated test tone with no p/phi) and 1 seen picture, so the phase channel can touch one sound only and the integration score rests on very few windows. The null comparisons are there so a small number is not mistaken for a finding.
* A cross-sense link is often just *closeness in time*: when she is sent a sound, the conversation about it is stored seconds later. That is a real association in her data, and it is labelled as such (the channel is reported), but it is not independent evidence of a deeper link.
* Word binding only knows shared words, not synonyms. The template-word filter is a hand-written list.
* The constants (LINK_MIN, cluster cut, windows, coefficients, 600 s bin) are fixed choices, not fitted. Other choices give other numbers.
* The null for cross-sense links shuffles sense labels among the records; the null for integration shifts each sense's activity in time. They answer "more than chance given the same counts and rhythm", nothing more.
* The meaning axes are a 2-D projection of word space; points that look close on the picture may not be close in meaning.
* Her own earlier [seen] Inner sight and [perceived] notes are left out of the binding. Sight's own clustering counts them as ordinary memories.
* The picture and the stored line are for a person to read; no other process reads them.
