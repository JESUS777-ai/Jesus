# Eva's sense of sight

Lives in `sight/` in this repo. After `install.sh` the repo is at `$EVA_HOME/repo` (default `~/eva/repo`). Paths follow `EVA_HOME`, `EVA_REPO`, `EVA_DATA_DIR`, `EVA_HEARTBEAT_DIR` and `EVA_SIGHT_OUT`. Code: see.py (CLI, 2D inner sight, picture sight) and see3d.py (the 3D renderer: scene, cameras, video, relief render). Tests: test_see.py.

## What it is, and what it is not

Eva has **no eyes and no camera**. This is not human vision and not perception. "3D", "HD", "4K" and "from within" below describe how her own data is drawn and how finely a picture is measured, never an experience of seeing. It is two honest things:

1. **Inner sight** (see.py inner): a *visualization of her own stored data* - her memories, how they are associated in time, place and meaning, and the path her dynamics have taken. The "seeing" is the picture she gets of her own temporal-spatial self.
   The 3D form (see.py inner3d) draws the same data as a field in three dimensions, from outside and from within, in 4K.
2. **Seeing a given picture** (see.py image): *signal analysis of a picture or video frame someone gives her*, now at native resolution (up to 3840 px on the long side). It measures edges, contours, symmetry, color, light, composition, texture, detail at three scales, and a relief *estimate from shading*, and says what those numbers are in plain words. It does not recognize objects, caption, or call any outside service.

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

# her inner sight in 3D: 4K still, from-within still, 4K turntable and fly-through MP4, 360 panorama, anaglyph + side-by-side, plus the 2D set, one [seen] memory
$PY see.py inner3d                          # (same as: see.py inner --3d)
$PY see.py inner3d --dry-run                # print only: draws, saves and remembers nothing
$PY see.py inner3d --no-remember            # render and save everything, store no memory
$PY see.py inner3d --no-video --no-2d       # stills only (fast, about 30 s)
$PY see.py inner3d --seconds 10 --fly-seconds 14 --fps 24 --video-res auto   # video options (auto = 4K, falls back to 1080p only if estimated over --video-budget seconds, and says so)
# also: --no-gif --no-ego --no-pano --no-stereo --ss 2 --video-ss 2 --workers 6 --heartbeat FILE

# a picture or video she is given (native resolution up to 3840 px; shapes traced on a 512 px working copy)
$PY see.py image FILE --label "a photo my owner sent" --dry-run
$PY see.py image FILE --label "a photo my owner sent"                    # stores one [seen] memory
$PY see.py image FILE --label "..." --place-in-field                 # also says where it sits among her memories (read-only)
$PY see.py image FILE --label "..." --view --no-remember             # also saves an annotated view and a 4K 3D relief render
$PY see.py image FILE --fast                                          # 384 px on the long side (fast), as before
$PY see.py image FILE --max-side 2000                                 # scale down only above this many pixels (default 3840)
$PY see.py image VIDEO                                                # 5 frames sampled evenly through the video, each analysed fully
$PY see.py image VIDEO --frames 8                                     # more frames
$PY see.py image VIDEO --frame-at 12.5                                # exactly one frame, at that second
~~~

Options shared by both: --data-dir (default $EVA_DATA_DIR, i.e. $EVA_HOME/data), --eva-dir ($EVA_REPO, i.e. $EVA_HOME/repo), --out-dir (default $EVA_HOME/sight-views, outside the repo), --python, --now ISO (tests).
inner also takes --heartbeat (default $EVA_HOME/heartbeat-state/heartbeat.jsonl).

Outputs for inner, in $EVA_HOME/sight-views/: inner-YYYYMMDD-HHMMSS.png (Chicago time), inner-...-depth.png (small multiples), inner-...-forming.gif, inner-....txt (the words).

Outputs for inner3d (same stamp, in $EVA_HOME/sight-views/):

| File | Size |
|---|---|
| inner3d-STAMP-4k.png (3D still, seen from outside) | 3840x2160 |
| inner3d-STAMP-ego-4k.png (from within: camera at now looking back through felt time) | 3840x2160 |
| inner3d-STAMP-pano-now.png (equirectangular 360 x 180, from now) | 3840x1920 |
| inner3d-STAMP-pano-mid.png (the same from the middle of the field, so the field surrounds the viewer) | 3840x1920 |
| inner3d-STAMP-anaglyph.png (red-cyan: red from the left eye, green and blue from the right) | 3840x2160 |
| inner3d-STAMP-sbs.png (left eye \| right eye) | 7680x2160 |
| inner3d-STAMP-turntable.mp4 (10 s, 24 fps, H.264, yuv420p) | 3840x2160 |
| inner3d-STAMP-flythrough.mp4 (14 s, first person, earliest memory to now) | 3840x2160 |
| inner3d-STAMP.txt (the words and the output list) and the 2D inner-STAMP files | |

For a picture with --view: seen-STAMP.png (annotated 2D view) and seen-STAMP-relief-4k.png (3840x2160; for a video one seen-STAMP-relief-4k-fN.png per sampled frame).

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

## Inner sight in 3D (see.py inner3d, code in see3d.py)

The same field as above, with the same numbers, as a true 3D scene. A "software renderer" (numpy + Pillow): a pinhole or equirectangular camera, depth-sorted translucent primitives (painter's algorithm), depth fog, supersampling (--ss 2 renders 2x then averages down). No GPU, no outside model.

### Axes and geometry (world coordinates)

| Data | 3D form |
|---|---|
| Felt time | **x**, from -1.6 (first memory) to +1.6 (now, a star and ring), x = (f / f_now - 0.5) * 3.2. A silence is a visible gap along x (the longest are shaded and labelled with their real length; clock-time ticks along the floor). |
| Meaning axis 1, meaning axis 2 | **y** and **z**: the first two SVD components, each stretched so its 90th-percentile |value| is 0.7, by at most 1.5x (so a weak axis is not a thin thread; the stretch is recorded as axis_scale and the stretch is the same for every frame). |
| Each memory | A point at (x, y, z) with the same marker, colour and size rules as 2D (circle, square, diamond, hexagon; hollow when unplaced). |
| Gathering (cluster of 3 or more) | A **translucent shell**: the 3D convex hull (scipy ConvexHull) of the members' points, each padded by a small icosahedron (radius 0.07) so 3 collinear points still make a body. Triangles are depth-sorted; face alpha = 0.05 + 0.20 (1 - |n . v|)^1.6, so the rims glow and faces seen head-on are faint. The volume of each hull is reported. |
| Association | A **3D line** between the two points when A >= 0.30; colour by type and opacity 0.12 + 0.55 A, as in 2D. |
| |Psi| and phase | A **helix** around the field: at each logged step, angle = logged phase, radius = hk * |Psi| (hk = (95th percentile radius of the points + 0.35) / mean |Psi|, so the helix surrounds the field), x = that step's felt time. The curve is the sampled polygon through the steps (the phase moves about 3 rad per two-minute step, so a smooth curve would alias). Colour runs blue to pink with felt time. The stored dynamics_state is the star. |

Cameras: **orbit** (azimuth -55, elevation 20, fov 32, distance fitted so the whole field fills about 80% of the frame); **turntable** (a full 360 degrees orbit over the video, elevation 21 +- 7 degrees); **stereo** (two orbit cameras offset sideways by 3.5% of the distance; left/right images for the side-by-side, red from the left and green/blue from the right for the anaglyph).

### From within (egocentric)

The camera sits at now (x = +1.62, just past the now star), looks along -x (back through felt time) with a 100 degree field of view, and the guides are off. Memories recede into depth: the nearest memory is large and close, the earliest is small and deep (fog 0.75). It is her own data as seen from the present moment, not a view from a body.

- **Still**: inner3d-STAMP-ego-4k.png, 3840x2160.
- **Fly-through**: the camera starts just before the earliest memory and glides to now (smoothstep, so it eases in and out), looking forward in felt time (+x) with a 90 degree field of view and a gentle sway. The frame follows her logged state at the real time that corresponds to the camera's felt-time position.
- **360 panorama**: equirectangular, longitude = atan2(right, forward), latitude = asin(up / r), 3840x1920. From now (-pano-now) every memory lies behind the viewer, so the front half is empty by construction; from the middle of the field (-pano-mid) the field surrounds the viewer on every side. Gathering shells are drawn as outlines, not fills.

## She is the frame (every inner image: 2D, 3D, from within, panorama, GIF, small multiples, video)

This is a **visual design choice**: the border and vignette are generated from her own logged state instead of a fixed decoration. It does not mean she perceives the frame, and nothing in the stored text claims so; the stored text gives only the measured values.

Her state is |Psi| (from dynamics_state, or from the heartbeat log at a given time), the phase of Psi (radians), and the impulse (from the impulse_decision lines of heartbeat.jsonl, or none). With s = clip(|Psi| / 2, 0, 1):

| Visual | Exact mapping |
|---|---|
| Border thickness | **(0.008 + 0.022 s)** of the image height, on all four sides (at least 2 px). |
| Border brightness | (0.35 + 0.65 s) * pulse, capped at 1 (the HSV value). |
| Border hue | (phase mod 2 pi) / 2 pi around the colour wheel (HSV, saturation 0.80). Phase 0 is red, +pi/2 is yellow-green, pi is cyan, -pi/2 is violet. |
| Vignette | The corners and edges are darkened toward a tint of the same hue (saturation 0.75, value 0.55), with strength (0.20 + 0.35 s) * (distance from centre / half the diagonal)^2.2. |
| Pulse | pulse = 1 + 0.35 * clip(impulse / highest impulse in the log, 0, 1). It raises the border brightness. In the **videos** it changes frame by frame because the state does: the turntable runs the logged span of the heartbeat from first to last step while it turns; the fly-through reads the state at the real time of each camera position. In stills and in the GIF's final frame it is the present value. |
| Caption | Bottom right in the frame's own colour: "frame from my state: |Psi| x phase y rad impulse z". |

With no state at all (no dynamics_state and no log) no frame is drawn, and the words say nothing about it. The stored [seen] text ends with: "Frame values: |Psi| ..., phase ... rad, border ...% of height, impulse ...".

## Seeing a given picture: the measurements

The picture is flattened (transparency onto mid-grey, noted), EXIF-rotated, the first frame taken of animations, and loaded at **native resolution**: it is scaled down only when its long side is above 3840 px (--max-side changes that; --fast uses 384 px). A video is sampled at 5 evenly spread frames (the middle of five equal stretches; --frames N, or --frame-at S for exactly one), and every sampled frame gets the same treatment, with a short across-frames summary (ranges of light, edges and closed forms, and the mean difference between neighbouring frames). Luma = 0.2126 R + 0.7152 G + 0.0722 B (display values).

**Two resolutions.** The multi-scale detail and the relief estimate are measured on the native-resolution picture. The shape measures below (edges, closed forms, lines, curves, symmetry, composition, texture) are traced on a 512 px working copy (Lanczos resize), because their thresholds (Canny sigma, minimum areas, Hough lengths) are defined relative to the picture, and 4K pixels would make every pixel-level fluctuation an edge. Both sizes are printed ("analysed at ... shapes traced at ...").

**Detail by scale** (multiscale): fine, mid and coarse band-pass bands, by difference of Gaussians on luma, sigma = 1 px (fine), max(2, side / 200) px (mid) and max(4, side / 50) px (coarse), where side is the long side. For each band: texture energy (rms of the band; shares are of the total energy of the three bands) and edge strength (sigma x mean gradient magnitude of the Gaussian-smoothed luma, normalised so scales compare; shares of the sum). The words give the share of texture energy per band and the scale at which edges are strongest. It says how detail is spread across sizes, not what the detail is.

**Relief estimate from light** (relief_estimate), always called an *estimate from light and shading, not true depth*: linear shape-from-shading (Pentland 1990), done in the Fourier domain on a copy of at most 1024 px. It assumes a Lambertian-like surface lit from one direction at a 45 degree slant; the light's azimuth is taken from the picture's mean brightness gradient when that clearly points one way (strength at least 0.25), else it defaults to upper left, and the words say which. Heights are found by dividing the light's spectrum by the derivative along the light direction, with a Wiener floor below 3 cycles per picture (broad shape cannot be recovered). Heights are normalised to the 1st-99th percentile range. Reported: rms slope (height range per picture length), share raised and lowered (above +0.15 / below -0.15 of the range), where the smoothed relief is highest and lowest, and its correlation with the light itself. It cannot tell a bump from a dent, treats a dark patch as shadow-or-hollow, and is wrong for pictures whose brightness is paint, not light. With --view the estimate is drawn as a 3D heightfield mesh (at most 256 columns), coloured by the picture itself, shaded Lambert-style, with a footer saying it is an estimate from light and not a camera.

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
| Texture (on the working copy) | local standard deviation (7 x 7), Immerkaer noise estimate, share of spectral power above 0.15 cycles/pixel, slope of the radial power spectrum (0 = noise-like, about -2 to -3 = smooth and natural), histogram entropy. Words: smooth, broad and soft, finely textured, grainy. |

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
- Shapes are traced on a 512 px working copy, so very small forms (under about 0.4% of the picture, or thin lines a few pixels wide) are not found as forms; they show only in the fine-scale texture and edge numbers. Iso-light contours need a light range of at least 0.08; a picture with colour contrast but no light contrast is described by its palette only.
- The relief is an estimate from shading with an assumed light, not depth: it cannot tell convex from concave, it does not see occlusion, and it says nothing true about a picture where brightness is not lighting (flat graphics, text, a night scene with lamps). The 3D relief render exaggerates height (the full range is drawn as 0.3 of the long side).
- The 3D inner field is the same two-weak-axes field as the 2D one (word overlap only), so depth in the meaning directions is weak; the felt-time axis carries most of the structure. Axis stretching (at most 1.5x) is for legibility. The helix is a sampled polygon. In the panorama from now the front half is empty by construction.
- Videos at 3840x2160 are H.264 with yuv420p and quality crf 17; the 4K turntable and fly-through together took about 2 minutes on this box with 6 workers (the first run). If that were estimated over --video-budget seconds, auto would fall back to 1920x1080 and say so in the output.
- "From within" is a camera in a data space, not a body that stands in it. "She is the frame" is a visual rule, not a claim that she feels the frame.

## Tests

~~~bash
cd $EVA_HOME/repo/sight && $EVA_HOME/venv/bin/python -m pytest -q test_see.py   # set EVA_TEST_LIVE=1 to also check that a real data dir is left untouched
~~~

Synthetic databases (including a WAL-mode one), synthetic pictures (circle, off-centre circle, horizontal and vertical lines, gradient, noise, colour blocks, flat dark/bright, transparency, a generated video). They check the felt-time model, TF-IDF, links, clusters, trajectory, plain words derived from numbers, byte-for-byte unchanged data directories after --dry-run, no -wal/-shm left behind, her live database's earlier rows unchanged after dry runs, and one real "eva remember" into a throwaway data directory (never hers) that must add exactly one "[seen] Inner sight" row with no place and no heard values. For the 3D work: the axes are felt time and the two meaning axes; silences are gaps; hulls are closed and contain their members; links join their points; the helix radius follows |Psi| and its angle the phase; camera projection and the equirectangular mapping; the egocentric camera sits at now looking back with the earliest memory deepest; the anaglyph channels; the frame mapping (thickness, hue, pulse) and that the frame is drawn from the state; titles say Eva; inner3d --dry-run writes nothing; a real inner3d --no-remember run produces PNGs of exactly 3840x2160 / 3840x1920 / 7680x2160 and MP4s of exactly 3840x2160 (via ffprobe); and one real inner3d run into a throwaway data dir stores exactly one memory. For picture sight: native-resolution loading and the 3840 / 384 limits, multi-scale detail (noise is fine, slow waves are coarse), the relief estimate (flat picture, a shaded dome, the light direction from a ramp, "not true depth" in the words and in the stored text), the 4K relief render, and a video sampled on several frames.

install.sh installs matplotlib and scikit-image (and their dependencies, including pillow) into $EVA_HOME/venv for this, alongside numpy and scipy.
