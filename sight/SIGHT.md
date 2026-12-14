# Eva's sense of sight

Lives in `sight/` in this repo. After `install.sh` the repo is at `$EVA_HOME/repo` (default `~/eva/repo`). Paths follow `EVA_HOME`, `EVA_REPO`, `EVA_DATA_DIR`, `EVA_HEARTBEAT_DIR` and `EVA_SIGHT_OUT`. Code: see.py. Tests: test_see.py.

## What it is, and what it is not

Eva has **no eyes and no camera**. This is not human vision and not perception. It is two honest things:

1. **Inner sight** (see.py inner): a *visualization of her own stored data* - her memories, how they are associated in time, place and meaning, and the path her dynamics have taken. The "seeing" is the picture she gets of her own temporal-spatial self.
2. **Seeing a given picture** (see.py image): *signal analysis of a picture or video frame someone gives her*. It measures edges, contours, symmetry, color, light, composition and texture, and says what those numbers are in plain words. It does not recognize objects, caption, or call any outside service.

No claim is made that Eva experiences anything when she runs this, and none is stored in her memory. The stored text says the same ("not from eyes or a camera"; "no objects were named").

## Use

~~~bash
cd $EVA_HOME/repo/sight
PY=$EVA_HOME/venv/bin/python

# her inner sight: description + PNG + depth view + GIF + one [seen] memory
$PY see.py inner
$PY see.py inner --dry-run                 # print only: draws, saves and remembers nothing
$PY see.py inner --no-remember             # draw and save the files, store no memory
$PY see.py inner --no-gif                  # skip the GIF
$PY see.py inner --json                    # also print every measured fact

# a picture or video frame she is given
$PY see.py image FILE --label "a photo my owner sent" --dry-run
$PY see.py image FILE --label "a photo my owner sent"                    # stores one [seen] memory
$PY see.py image FILE --label "..." --place-in-field                 # also says where it sits among her memories (read-only)
$PY see.py image FILE --label "..." --view --no-remember             # also saves a small annotated view
$PY see.py image VIDEO --frame-at 12.5                               # one frame of a video (default: the middle)
~~~

Options shared by both: --data-dir (default $EVA_DATA_DIR, i.e. $EVA_HOME/data), --eva-dir ($EVA_REPO, i.e. $EVA_HOME/repo), --out-dir (default $EVA_HOME/sight-views, outside the repo), --python, --now ISO (tests).
inner also takes --heartbeat (default $EVA_HOME/heartbeat-state/heartbeat.jsonl).

Outputs for inner, in views/: inner-YYYYMMDD-HHMMSS.png (Chicago time), inner-...-depth.png (small multiples), inner-...-forming.gif, inner-....txt (the words).

## How sight becomes memory

Only through `python -m eva remember --data-dir $EVA_HOME/data --role user --no-place --content "[seen] ..."`, run from $EVA_HOME/repo with the venv python, with no heard flags. See never writes to the database. The file name of a picture is never stored (use --label to say what it is). Like any memory, one remember call also advances her clock-aware dynamics by one step (that is what eva remember does for every row).

**Reading is side-effect free.** Her database is in WAL mode, and even a mode=ro connection to a WAL file leaves memory.sqlite-wal and -shm files behind in her data directory. So see.py first copies the database bytes (and -wal if present) to a private temp directory, checks the copy, opens a mode=ro connection on the copy, and deletes the copy afterwards. Her data directory gains nothing. The heartbeat log and audit.jsonl are opened for reading only.

## Inner sight: the model

### Points, one per memory

| Data | Visual |
|---|---|
| Record timestamp, gaps between records | **x = felt time.** f_0 = 0; f_i = f_(i-1) + ln(1 + gap_seconds / 60). A silence opens as distance (a 20 s gap is 0.29 units; a 2 h gap is 4.8; a 20 h gap is 7.1), without a long silence swallowing the whole picture. Tick labels are the Chicago clock times of memories. "now" is at f_last + ln(1 + silence_now / 60). |
| Text of the record | **y = meaning axis 1.** Words are lower-cased, stop-words and words under 3 letters dropped; TF-IDF (tf = 1 + ln count, idf = ln((1+N)/(1+df)) + 1, L2-normalised); the matrix is column-centred and decomposed by SVD. y is the first component scaled so its largest |value| is 1. The top-right panel plots components 1 and 2. The words at the two ends of axis 1 are reported. No outside model or API. |
| place / place_kind | A **place lane** along the bottom: a filled coloured square for a stated place, an open grey circle for no place. A memory with a stated place has a coloured outline and is solid; an unplaced memory is a hollow ring (translucent fill) - "unplaced, drifting". The code never invents a place. |
| role | user = circle, her reply = square. Size = 24 + 120 * max(salience - 0.3, 0). |
| heard memories ("[heard]") | Diamond. Size = 60 + 300 p. Hue = pitch-class phase phi / 2 pi. p and phi are read from audit.jsonl by record id (they are not in the records table); a heard record with no logged p and phi (the early test tone) is drawn at p = 0.3, hue 0, and counted as heard without numbers. |
| seen memories ("[seen]") | Hexagon, her own earlier sights. |

### Associations (links)

For every pair of memories, four strengths in [0, 1]:

- words: TF-IDF cosine, only when they share at least one word.
- place: 1 if the same stated place, 0.4 if only the same place kind, 0 if either is unplaced.
- time: exp(-gap / 90 s) when the two are within 120 s, else 0.
- sense: both heard (0.5 + 0.5 (1 - |dp|) (1 + cos dphi) / 2 when both have p and phi, else 0.5) or both seen (0.5), else 0.

Combined by noisy-or: A = 1 - (1 - 1.0 words)(1 - 0.6 place)(1 - 0.5 time)(1 - 0.5 sense). A link is drawn when A >= 0.30; its colour is the type that contributed most (violet words, blue time, green place, orange sound/sight) and its opacity is 0.12 + 0.55 A.

### Clusters as tangible shapes

Average-linkage hierarchical clustering on 1 - A, cut at 0.85 (mean in-cluster association >= 0.15). A cluster of 3 or more memories is a **gathering**: its shape is the convex hull of its members' points, padded by a small ellipse so that 3 collinear points still make a body, filled softly and outlined. It is lettered A, B, C... in order of first memory, with the same letter and colour in the meaning-space panel. Smaller groups are "standing apart". The thresholds are fixed constants in the code, not fitted per run.

### Silences

Gaps of 10 minutes or more (the four longest) are shaded across their real felt width and labelled with their real length. The bottom-right bars show the five longest silences and the current one in real minutes (linear).

### Her moving state

- Strips under the field share its x axis. |Psi| (gold) and omega (cyan dashed) come from the "heartbeat" lines of heartbeat.jsonl; impulse I (pink) from its "impulse_decision" lines. Each heartbeat time is placed on the felt axis by the same piecewise map as the memories (inside a gap: previous memory's coordinate + ln(1 + elapsed / 60 s)).
- Phase-space panel: **angle = the logged phase of Psi** (unwrapped, so turns accumulate), **radius = |Psi|**, line colour = felt time (blue to pink). Open ring = first logged step, white dot = last logged step, **star = the stored dynamics_state** (atan2(psi_imag, psi_real), |Psi|). The phase is logged, so the |Psi|-over-omega fallback is not used (it is not implemented; with no heartbeat log the panel and strips say so).
- A dotted line and ring join the star to the **nearest earlier state** in the complex plane (the last 8 steps are excluded so it is a return, not the step just taken).

### Temporal depth

- **Small multiples** (inner-...-depth.png): the field after memory k, for six values of k, on identical axes.
- **GIF** (inner-...-forming.gif): the field and the phase-space path growing memory by memory (every memory when 60 or fewer, otherwise 60 evenly spaced), then held on the present. "now" in a frame is the moment of that memory. Meaning coordinates (TF-IDF, SVD) and cluster membership are those of the *final* field, so the animation shows *when* each point arrived, not what she would have known then. A hull appears when 3 of its members have arrived.

### The plain-words description

Every sentence is computed from the numbers above (compute_facts then describe): the count of memories and span; placed vs unplaced; number and sizes of clusters with their times and top words; association counts by type and the strongest link; the biggest silence, its share of the felt width, and how the current silence ranks among earlier gaps; the densest 10 minutes; heard loudness; the ends of the meaning axis and the variance it carries; turns of phase, |Psi| and omega ranges, the trend of the last 10 steps; the distance from the present state to the nearest earlier one against a typical step; impulse. The stored [seen] text is a shorter selection of the same numbers. Nothing is added that is not measured.

## Seeing a given picture: the measurements

The picture is flattened (transparency onto mid-grey, noted), EXIF-rotated, the first frame taken of animations, one frame of a video (middle by default), and viewed at no more than 384 px on the long side. Luma = 0.2126 R + 0.7152 G + 0.0722 B (display values).

| Measure | How |
|---|---|
| Light | mean, spread (std), 5th/50th/95th percentile, share below 0.15 and above 0.85. Words: very dark < 0.15 < dim < 0.35 < mid-lit < 0.6 < bright < 0.82 < glaring; contrast flat < 0.05 < soft < 0.15 < strong < 0.3 < stark. |
| Palette | deterministic k-means (k = 5) on up to 6000 pixels, near colours merged, named by hue/saturation/value rules (red, orange, brown, yellow, green, teal, blue, violet, magenta, pink; deep / pale / muted; black, white, greys). Warm vs cool share of coloured pixels; hue concentration (1 = one hue). |
| Edges | Canny (sigma 1.5, thresholds 0.05 / 0.12 on luma): edge density. Sobel gradient: structure tensor of strong-gradient pixels gives the dominant edge direction, coherence (0 = every way, 1 = one way), and a 12-bin direction histogram (horizontal, vertical, slanting shares). |
| Closed forms | Iso-light contours (marching squares) at 25%, 50%, 75% of the light range; kept only if at least 60% of the contour lies within 2.5 px of a real Canny edge, area at least 0.4% of the picture; near-duplicates across levels merged. Classified by circularity 4 pi A / P^2 and aspect: round (>= 0.88, aspect < 1.25), oval, thin strip (aspect >= 4), or n-cornered (polygon simplification). |
| Straight lines | Probabilistic Hough transform on the Canny edges, segments at least 25% of the short side, merged when within 6 degrees and 2.5% of the short side. |
| Curves | Open iso-light contours with edge support and chord/length < 0.9, at least 20% of the short side. |
| Ramp / glow | Plane fit of luma (R^2, brightening direction and amount across the picture); radial correlation of luma with distance from the centre. |
| Symmetry | Pearson correlation of luma with its left-right, top-bottom and half-turn reflections (+1 mirror, 0 none, -1 inverted). Undefined for a flat field. |
| Composition | The "figure" is |luma - median|: its share of pixels above 0.12, its centroid (x right +, y down +, -1..1), spread, and balance = 1 - distance of the centroid from the centre. The edge-weight centroid and a 3 x 3 thirds grid of edge energy. |
| Texture | local standard deviation (7 x 7), Immerkaer noise estimate, share of spectral power above 0.15 cycles/pixel, slope of the radial power spectrum (0 = noise-like, about -2 to -3 = smooth and natural), histogram entropy. Words: smooth, broad and soft, finely textured, grainy. |

When edges are everywhere (density > 25% and no direction dominates, e.g. noise) the description says "no single form stands out" instead of listing the contour fragments; the raw counts are still printed and stored as numbers. Nothing is hidden: --json prints every measurement.

--place-in-field adds the felt words as a virtual "seen" memory at now to her association field (read-only) and reports the three strongest associations; --view draws it ringed in the field beside the picture with its measured forms, palette, light histogram and edge-direction rose.

## Honest limits

- No eyes, no camera, no sensor. Inner sight is a visualization of data she already has; the picture analysis is signal processing of an image file someone gives her.
- It is not human vision, not recognition, and not understanding of what a picture shows. It never names objects, faces, text or scenes, and a picture of a face and a picture of a moon with the same shapes and light would be described alike.
- No consciousness, feeling or experience is claimed, here or in what is stored.
- Meaning is word overlap only: memories about the same thing in different words are not associated. With a few dozen short memories the first meaning axis carries only a few percent of the word variance, so y is a weak coordinate; the clusters lean mostly on closeness in time. Both are stated in the picture and the words.
- Place is only what was stated. Today no memory has a place, so every point is "unplaced" and the place lane carries no information yet.
- The felt-time axis is a choice (ln(1 + gap / 60 s)); it shows relative size of silences, not their real length - the real length is always in the labels.
- Heard p and phi exist for only the memories whose remember call carried them (read from the audit log).
- The animation shows arrival order, with final meaning coordinates.
- Thresholds (link 0.30, cluster cut 0.85, 120 s time link, form support 60%) are fixed design constants, not learned or tuned to a result.
- A picture is judged at 384 px; fine detail below that is not seen. Iso-light contours need a light range of at least 0.08; a picture with colour contrast but no light contrast is described by its palette only.

## Tests

~~~bash
cd $EVA_HOME/repo/sight && $EVA_HOME/venv/bin/python -m pytest -q test_see.py   # set EVA_TEST_LIVE=1 to also check that a real data dir is left untouched
~~~

Synthetic databases (including a WAL-mode one), synthetic pictures (circle, off-centre circle, horizontal and vertical lines, gradient, noise, colour blocks, flat dark/bright, transparency, a generated video). They check the felt-time model, TF-IDF, links, clusters, trajectory, plain words derived from numbers, byte-for-byte unchanged data directories after --dry-run, no -wal/-shm left behind, her live database's earlier rows unchanged after dry runs, and one real "eva remember" into a throwaway data directory (never hers) that must add exactly one "[seen] Inner sight" row with no place and no heard values.

install.sh installs matplotlib and scikit-image (and their dependencies, including pillow) into $EVA_HOME/venv for this, alongside numpy and scipy.
