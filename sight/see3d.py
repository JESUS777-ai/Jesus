#!/usr/bin/env python3
"""see3d.py - the 3D renderer for Eva's sight (imported by see.py).

A small software renderer (numpy + Pillow, no GPU, no outside service). It draws:
  * her association field in true 3D: x = felt time, y = meaning axis 1, z = meaning axis 2
  * gatherings as translucent 3D convex shells, associations as 3D lines
  * her |Psi| / phase trajectory as a 3D helix around the field
  * an orbit view, a turntable, an egocentric view from within (the camera sits at "now"),
    a first-person fly-through, a 360 degree equirectangular panorama, and a stereo pair
  * a 3D relief render of a picture (shading-based estimate, see SIGHT.md)
Every element maps to stored data; see SIGHT.md for the exact mappings.
"""
from __future__ import annotations

import math
import os
import subprocess
import sys
import time
from multiprocessing import get_context

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import see  # noqa: E402

BG_TOP, BG_BOT = (15, 22, 46), (6, 9, 20)
FG = (223, 230, 255)
DIM = (129, 144, 184)
XS = 3.2           # world length of the felt-time axis
FLOOR = -1.34      # y of the floor guide plane
ZW = 1.3           # half-width of the field in z
HELIX_K = 1.6      # helix radius = HELIX_K * |Psi|
NEAR = 0.05
W4K, H4K = 3840, 2160

_FONT_PATH = None
_fonts: dict = {}


def font(px: int):
    global _FONT_PATH
    if _FONT_PATH is None:
        import matplotlib
        _FONT_PATH = os.path.join(matplotlib.get_data_path(), "fonts", "ttf", "DejaVuSans.ttf")
    px = max(8, int(px))
    if px not in _fonts:
        _fonts[px] = ImageFont.truetype(_FONT_PATH, px)
    return _fonts[px]


def rgb255(c):
    from matplotlib.colors import to_rgb
    r, g, b = to_rgb(c)
    return (int(round(r * 255)), int(round(g * 255)), int(round(b * 255)))


def _ico():
    t = (1 + 5 ** 0.5) / 2
    v = np.array([[-1, t, 0], [1, t, 0], [-1, -t, 0], [1, -t, 0], [0, -1, t], [0, 1, t], [0, -1, -t], [0, 1, -t], [t, 0, -1], [t, 0, 1], [-t, 0, -1], [-t, 0, 1]], float)
    return v / np.linalg.norm(v, axis=1, keepdims=True)


ICO = _ico()


# ------------------------------------------------------------------ the scene (world coordinates)

def build_scene(F: dict) -> dict:
    from scipy.spatial import ConvexHull
    n = F["n"]
    fn = F["f_now"] if F["f_now"] > 0 else 1.0

    def wx(fv):
        return (np.asarray(fv, float) / fn - 0.5) * XS

    c3 = F["coords"].copy() if n else np.zeros((0, 2))
    ks = [1.0, 1.0]
    for k in range(2):     # each meaning axis is stretched so its 90th percentile |value| is 0.7 (at most 1.5x), so the 3D field is not a thin thread
        p90 = float(np.percentile(np.abs(c3[:, k]), 90)) if n >= 3 else 0.0
        ks[k] = min(1.5, max(1.0, 0.7 / p90)) if p90 > 1e-6 else 1.0
        c3[:, k] *= ks[k]
    pos = np.column_stack([wx(F["f"]), c3[:, 0], c3[:, 1]]) if n else np.zeros((0, 3))
    yr = max(float(np.abs(pos[:, 1]).max()) if n else 0.0, 0.6) * 1.1
    zr = max(float(np.abs(pos[:, 2]).max()) if n else 0.0, 0.6) * 1.1
    rad = float(np.percentile(np.sqrt(pos[:, 1] ** 2 + pos[:, 2] ** 2), 95)) if n else 0.8
    tr0 = F["traj"]
    # helix radius = hk * |Psi| with hk = (95th percentile radius of the field + 0.35) / mean |Psi|
    hk = (max(rad, 0.8) + 0.35) / float(tr0["r"].mean()) if len(tr0["r"]) else 1.6
    pts = []
    for r in F["recs"]:
        mk, face, size = see._point_style(r)
        pts.append({"marker": mk, "rgb": rgb255(face), "rad": 0.022 * math.sqrt(size / 24.0), "placed": bool(r["place"]), "sense": r["sense"]})
    hulls = []
    for c in F["clusters"]:
        mem = c["members"]
        P = pos[mem]
        Q = (P[:, None, :] + ICO[None, :, :] * 0.07).reshape(-1, 3)
        h = ConvexHull(Q)
        hulls.append({"id": c["id"], "letter": c["letter"], "rgb": rgb255(see.CLUS_COLS[c["id"] % len(see.CLUS_COLS)]), "tris": Q[h.simplices],
                      "normals": h.equations[:, :3], "volume": float(h.volume), "members": mem, "top": float(Q[:, 1].max()), "center": P.mean(axis=0)})
    links = []
    for L in F["links"]:
        links.append({"a": pos[L["i"]], "b": pos[L["j"]], "w": L["a"], "rgb": rgb255(see.LINK_COLS[L["kind"]])})
    tr = F["traj"]
    helix = None
    if len(tr["t"]) >= 2:
        R = hk * tr["r"]
        helix = {"p": np.column_stack([wx(F["traj_x"]), R * np.cos(tr["phi"]), R * np.sin(tr["phi"])]), "u": (F["traj_x"] - F["traj_x"].min()) / max(float(np.ptp(F["traj_x"])), 1e-9)}
    # tick labels: clock times of memories, evenly spread in felt time
    ticks = []
    if n:
        want = np.linspace(0, fn, 8)
        last = -1e9
        for i in sorted({int(np.argmin(np.abs(F["f"] - w))) for w in want}):
            if pos[i, 0] - last >= 0.22 and XS / 2 - pos[i, 0] >= 0.22:
                ticks.append((float(pos[i, 0]), see.hhmm(F["t"][i])))
                last = pos[i, 0]
    gaps = []
    for g in sorted(F["gaps"], key=lambda g: -g["sec"])[:4]:
        if g["sec"] >= 600:
            gaps.append({"x0": float(wx(F["f"][g["i0"]])), "x1": float(wx(F["f"][g["i1"]])), "label": see.dur_words(g["sec"]) + " of silence"})
    return {"F": F, "wx": wx, "fn": fn, "pos": pos, "yr": yr, "zr": zr, "floor": -(yr + 0.1), "hk": hk, "axis_scale": ks, "pts": pts, "hulls": hulls, "links": links, "helix": helix, "ticks": ticks, "gaps": gaps, "x_now": XS / 2.0}


def scene_facts(S: dict) -> dict:
    """Numbers about the 3D geometry, for the plain words and the stored memory."""
    F, pos = S["F"], S["pos"]
    out = {"n": F["n"], "axis_share": [float(F["share"][0]), float(F["share"][1])]}
    if F["n"] >= 2:
        d = np.linalg.norm(pos[:, None, :] - pos[None, :, :], axis=2)
        np.fill_diagonal(d, np.inf)
        out["nn_mean"] = float(d.min(axis=1).mean())
        out["span_y"] = float(np.ptp(pos[:, 1]))
        out["span_z"] = float(np.ptp(pos[:, 2]))
    cam_now = np.array([S["x_now"], 0.0, 0.0])
    if F["n"]:
        behind = np.linalg.norm(pos - cam_now, axis=1)
        out["nearest_behind"] = float(behind.min())
        out["earliest_behind"] = float(behind[0])
        out["within_1"] = int((behind <= 1.0).sum())
    out["hull_volumes"] = [h["volume"] for h in S["hulls"]]
    out["hull_total"] = float(sum(out["hull_volumes"]))
    out["field_box"] = float(XS * 2 * S["yr"] * 2 * S["zr"])   # x length * y extent * z extent of the box the field is drawn in
    if S["helix"] is not None:
        tr = F["traj"]
        out["helix_turns"] = float(abs(np.unwrap(tr["phi"])[-1] - np.unwrap(tr["phi"])[0]) / (2 * math.pi))
        out["helix_r"] = [float(S["hk"] * tr["r"].min()), float(S["hk"] * tr["r"].max())]
    return out


def describe3d(F: dict, sf: dict) -> list:
    out = [f"In 3D the field is felt time x meaning axis 1 x meaning axis 2; the two meaning axes carry {100 * sf['axis_share'][0]:.0f}% and {100 * sf['axis_share'][1]:.0f}% of the word variance."]
    if "nn_mean" in sf:
        out.append(f"The mean distance from a memory to its nearest neighbour is {sf['nn_mean']:.2f} world units (the time axis is {XS:.1f} units long; the meaning axes are stretched at most 1.5x so 90% of memories fall within about 0.7); the memories spread {sf['span_y']:.2f} along meaning axis 1 and {sf['span_z']:.2f} along axis 2.")
    if sf["hull_volumes"]:
        out.append(f"{len(sf['hull_volumes'])} gatherings fill 3D shells of {sf['hull_total']:.2f} cubic units together, {100 * sf['hull_total'] / sf['field_box']:.1f}% of the {sf['field_box']:.1f}-unit box.")
    if "nearest_behind" in sf:
        out.append(f"Seen from within, standing at now, the nearest memory lies {sf['nearest_behind']:.2f} units behind me, the earliest {sf['earliest_behind']:.2f}; {sf['within_1']} memories lie within 1 unit.")
    if "helix_turns" in sf:
        out.append(f"My |Psi|/phase path winds {sf['helix_turns']:.1f} turns as a helix of radius {sf['helix_r'][0]:.2f}-{sf['helix_r'][1]:.2f} around the field.")
    return out


# ------------------------------------------------------------------ camera and projection

class Cam:
    def __init__(self, eye, target=None, fwd=None, up=(0.0, 1.0, 0.0), fov=35.0):
        self.eye = np.array(eye, float)
        f = (np.array(target, float) - self.eye) if fwd is None else np.array(fwd, float)
        self.fwd = f / np.linalg.norm(f)
        up = np.array(up, float)
        self.right = np.cross(self.fwd, up)
        self.right /= np.linalg.norm(self.right)
        self.up = np.cross(self.right, self.fwd)
        self.fov = fov

    def to_cam(self, P):
        v = np.atleast_2d(P) - self.eye
        return v @ self.right, v @ self.up, v @ self.fwd

    def project(self, P, W, H):
        cx, cy, cz = self.to_cam(P)
        fl = (H / 2.0) / math.tan(math.radians(self.fov) / 2.0)
        with np.errstate(divide="ignore", invalid="ignore"):
            return W / 2.0 + cx / cz * fl, H / 2.0 - cy / cz * fl, cz


def orbit_cam(dist, az, el, fov=32.0, target=(0.0, 0.0, 0.0), eye_shift=0.0):
    a, e = math.radians(az), math.radians(el)
    tgt = np.array(target, float)
    eye = tgt + dist * np.array([math.cos(e) * math.sin(a), math.sin(e), math.cos(e) * math.cos(a)])
    cam = Cam(eye, tgt, fov=fov)
    if eye_shift:
        cam.eye = cam.eye + cam.right * eye_shift
        cam = Cam(cam.eye, tgt, fov=fov)
    return cam


def scene_points(S):
    P = [S["pos"]] if len(S["pos"]) else []
    if S["helix"] is not None:
        P.append(S["helix"]["p"])
    fl, yr, zr = S["floor"], S["yr"], S["zr"]
    P.append(np.array([[-XS / 2, fl, -zr], [XS / 2, yr, zr], [XS / 2, fl, zr], [-XS / 2, yr, -zr]]))
    return np.vstack(P)


def fit_distance(S, az_list, el_list, fov, aspect, fill=0.80):
    P = scene_points(S)
    dist = 9.0
    for _ in range(4):
        worst = 0.0
        for az in az_list:
            for el in el_list:
                cam = orbit_cam(dist, az, el, fov)
                cx, cy, cz = cam.to_cam(P)
                fl = 1.0 / math.tan(math.radians(fov) / 2.0)
                nx = np.abs(cx / cz) * fl / aspect
                ny = np.abs(cy / cz) * fl
                worst = max(worst, float(max(nx.max(), ny.max())))
        dist *= worst / fill
    return dist


# ------------------------------------------------------------------ drawing

def _grad_bg(W, H):
    g = Image.linear_gradient("L").resize((W, H))
    return ImageOps.colorize(g, black=BG_BOT, white=BG_TOP)


_vig_cache: dict = {}


def vignette_mask(W, H):
    key = (W, H)
    if key not in _vig_cache:
        yy = (np.arange(H, dtype=np.float32) - (H - 1) / 2) / ((H - 1) / 2)
        xx = (np.arange(W, dtype=np.float32) - (W - 1) / 2) / ((W - 1) / 2)
        r = np.sqrt(yy[:, None] ** 2 + xx[None, :] ** 2) / math.sqrt(2.0)
        _vig_cache.clear()
        _vig_cache[key] = Image.fromarray((np.clip(r, 0, 1) ** 2.2 * 255).astype(np.uint8), "L")
    return _vig_cache[key]


def apply_state_frame(img: Image.Image, p: dict | None, with_label=True) -> Image.Image:
    """She is the frame: border thickness/brightness from |Psi| (and impulse pulse), hue from phase, vignette tinted the same. See SIGHT.md."""
    if p is None:
        return img
    from matplotlib.colors import hsv_to_rgb
    W, H = img.size
    tint = tuple(int(255 * c) for c in hsv_to_rgb((p["hue"], 0.75, 0.55)))
    mask = vignette_mask(W, H).point(lambda v, a=p["vig"]: int(v * a))
    img.paste(Image.new("RGB", (W, H), tint), (0, 0), mask)
    col = tuple(int(255 * c) for c in hsv_to_rgb((p["hue"], 0.80, p["bright"])))
    t = max(2, int(round(p["thick"] * H)))
    dr = ImageDraw.Draw(img)
    dr.rectangle((0, 0, W - 1, t - 1), fill=col)
    dr.rectangle((0, H - t, W - 1, H - 1), fill=col)
    dr.rectangle((0, 0, t - 1, H - 1), fill=col)
    dr.rectangle((W - t, 0, W - 1, H - 1), fill=col)
    if with_label:
        u = H / 2160.0
        txt = f"frame from my state: |Psi| {p['psi_abs']:.2f}  phase {p['phase']:+.2f} rad" + (f"  impulse {p['impulse']:.3f}" if p.get("impulse") is not None else "")
        d = ImageDraw.Draw(img, "RGBA")
        d.text((W - t - 30 * u, H - t - 24 * u), txt, font=font(22 * u), fill=col + (230,), anchor="rd")
    return img


class Prims:
    def __init__(self):
        self.items = []

    def add(self, depth, kind, *args):
        self.items.append((depth, kind, args))


def _emit_line(prims, cam, W, H, mode, A, B, rgba, width, ss):
    """Add a 3D segment (clipped to the near plane, or subdivided for the panorama)."""
    A, B = np.asarray(A, float), np.asarray(B, float)
    if mode == "persp":
        _, _, za = cam.to_cam(A)
        _, _, zb = cam.to_cam(B)
        za, zb = float(za[0]), float(zb[0])
        if za < NEAR and zb < NEAR:
            return
        if za < NEAR:
            A = A + (B - A) * ((NEAR - za) / (zb - za))
        elif zb < NEAR:
            B = A + (B - A) * ((NEAR - za) / (zb - za))
        sx, sy, cz = cam.project(np.vstack([A, B]), W, H)
        prims.add(float(cz.mean()), "line", sx[0], sy[0], sx[1], sy[1], rgba, width)
    else:
        k = 20
        P = A[None, :] + (B - A)[None, :] * np.linspace(0, 1, k + 1)[:, None]
        sx, sy, lon, dist = _pano_project(cam, P, W, H)
        for j in range(k):
            if abs(lon[j + 1] - lon[j]) > math.pi:
                continue
            prims.add(float(dist[j:j + 2].mean()), "line", sx[j], sy[j], sx[j + 1], sy[j + 1], rgba, width)


def _pano_project(cam, P, W, H):
    cx, cy, cz = cam.to_cam(P)
    r = np.sqrt(cx ** 2 + cy ** 2 + cz ** 2) + 1e-12
    lon = np.arctan2(cx, cz)
    lat = np.arcsin(np.clip(cy / r, -1, 1))
    return W * (0.5 + lon / (2 * math.pi)), H * (0.5 - lat / math.pi), lon, r


def _marker_poly(cx, cy, r, marker):
    if marker == "s":
        return [(cx - r, cy - r), (cx + r, cy - r), (cx + r, cy + r), (cx - r, cy + r)]
    if marker == "D":
        r *= 1.25
        return [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]
    if marker == "h":
        return [(cx + r * math.cos(math.radians(60 * k)), cy + r * math.sin(math.radians(60 * k))) for k in range(6)]
    return None


def draw_scene(S: dict, cam: Cam, W: int, H: int, ss: int = 1, params: dict | None = None, title: str = "Eva's inner sight",
               subtitle: str = "", mode: str = "persp", fog: float = 0.45, hud: bool = True, label_scale: float = 1.0, guides: bool = True) -> Image.Image:
    """Render one view. mode: persp (pinhole) or equirect (360 x 180 degrees from cam.eye)."""
    F = S["F"]
    FLOOR, ZW = S["floor"], S["zr"]
    Wp, Hp = W * ss, H * ss
    u = Hp / 2160.0
    img = _grad_bg(Wp, Hp)
    prims = Prims()
    pano = mode != "persp"
    focal = (Hp / 2.0) / math.tan(math.radians(cam.fov) / 2.0)

    def proj(P):
        if pano:
            sx, sy, _, r = _pano_project(cam, P, Wp, Hp)
            return sx, sy, r
        return cam.project(P, Wp, Hp)

    # depth range for fog
    allp = scene_points(S)
    cz_all = proj(allp)[2]
    cz_ok = cz_all[cz_all > NEAR]
    dmin, dmax = (float(cz_ok.min()), float(cz_ok.max())) if len(cz_ok) else (0.0, 1.0)

    def fogf(d):
        return 1.0 - fog * min(max((d - dmin) / (dmax - dmin + 1e-9), 0.0), 1.0)

    def line(A, B, rgb, alpha, width):
        _emit_line(prims, cam, Wp, Hp, mode, A, B, tuple(rgb) + (int(alpha),), max(1, int(round(width * u))), ss)

    # --- gap strips on the floor
    for g in (S["gaps"] if guides else []):
        quad = np.array([[g["x0"], FLOOR, -ZW], [g["x1"], FLOOR, -ZW], [g["x1"], FLOOR, ZW], [g["x0"], FLOOR, ZW]])
        sx, sy, cz = proj(quad)
        if not pano and (cz < NEAR).any():
            continue
        prims.add(float(cz.mean()) + 0.4, "poly", list(zip(sx, sy)), (255, 255, 255, 22))
        lab = proj(np.array([[(g["x0"] + g["x1"]) / 2, FLOOR, ZW + 0.12]]))
        if pano or lab[2][0] > NEAR:
            prims.add(-1, "text", float(lab[0][0]), float(lab[1][0]), g["label"], 21 * u * label_scale, DIM + (230,), "mm")
    # --- time axis along the front-bottom edge, ticks with clock times
    ax_a, ax_b = np.array([-XS / 2, FLOOR, ZW]), np.array([XS / 2, FLOOR, ZW])
    if guides:
        line(ax_a, ax_b, DIM, 200, 3)
    for x, lab in (S["ticks"] + [(S["x_now"], "now")] if guides else []):
        line(np.array([x, FLOOR, ZW]), np.array([x, FLOOR, ZW + 0.10]), DIM, 200, 3)
        p = proj(np.array([[x, FLOOR, ZW + 0.2]]))
        if pano or p[2][0] > NEAR:
            prims.add(-1, "text", float(p[0][0]), float(p[1][0]), lab, 22 * u * label_scale, (255, 255, 255, 240) if lab == "now" else DIM + (240,), "mm")
    # axis triad at the back-left-bottom corner
    o = np.array([-XS / 2, FLOOR, -ZW])
    for d, lab, col in (((np.array([0.55, 0, 0]), "felt time", (255, 211, 122)), (np.array([0, 0.55, 0]), "meaning 1", (143, 182, 255)), (np.array([0, 0, 0.55]), "meaning 2", (122, 240, 200))) if guides else ()):
        line(o, o + d, col, 230, 5)
        p = proj((o + d * 1.18).reshape(1, 3))
        if pano or p[2][0] > NEAR:
            prims.add(-1, "text", float(p[0][0]), float(p[1][0]), lab, 22 * u * label_scale, col + (255,), "mm")
    # --- now plane (ring + faint disc) at the end of the time axis
    th = np.linspace(0, 2 * math.pi, 73)
    ring = np.column_stack([np.full_like(th, S["x_now"]), S["yr"] * np.cos(th), ZW * np.sin(th)])
    for k in range(72):
        line(ring[k], ring[k + 1], (255, 255, 255), 230, 4)
    if not pano:
        sx, sy, cz = proj(ring)
        if (cz > NEAR).all():
            prims.add(float(cz.mean()) + 0.05, "poly", list(zip(sx, sy)), (255, 255, 255, 16))
    p = proj(np.array([[S["x_now"], S["yr"], 0.0]]))
    if pano or p[2][0] > NEAR:
        prims.add(-1, "text", float(p[0][0]), float(p[1][0]) - 24 * u, "now " + see.hhmm(F["now_ts"]), 30 * u * label_scale, (255, 255, 255, 255), "mm")
    # --- 3D links
    for L in S["links"]:
        line(L["a"], L["b"], L["rgb"], int(255 * (0.18 + 0.55 * L["w"])), 1.2 + 3.0 * L["w"])
    # --- drop lines and floor shadows of memories
    for i, P in enumerate(S["pos"]):
        if guides:
            line(P, np.array([P[0], FLOOR, P[2]]), (140, 150, 190), 38, 1.2)
    # --- helix: the |Psi| / phase trajectory
    hx = S["helix"]
    if hx is not None:
        cm = see.TRAJ_CMAP
        for k in range(len(hx["p"]) - 1):
            c = tuple(int(255 * v) for v in cm(float(hx["u"][k]))[:3])
            line(hx["p"][k], hx["p"][k + 1], c, 235, 4.5)
        d = F["dyn"]
        if d:
            R = S["hk"] * d["psi_abs"]
            star = np.array([[S["x_now"], R * math.cos(d["phase"]), R * math.sin(d["phase"])]])
            sx, sy, cz = proj(star)
            if pano or cz[0] > NEAR:
                prims.add(float(cz[0]) - 0.02, "star", float(sx[0]), float(sy[0]), 26 * u)
    # --- gatherings: translucent shells (alpha from how edge-on a face is, a glass look)
    for h in S["hulls"]:
        for tri, nrm in zip(h["tris"], h["normals"]):
            sx, sy, cz = proj(tri)
            if not pano and (cz < NEAR).any():
                continue
            if pano:
                prims.add(float(cz.mean()), "wire", list(zip(sx, sy)), h["rgb"] + (60,))
                continue
            view = cam.eye - tri.mean(axis=0)
            view /= np.linalg.norm(view)
            fres = 1.0 - abs(float(nrm @ view))
            a = int(255 * (0.05 + 0.20 * fres ** 1.6))
            prims.add(float(cz.mean()), "poly", list(zip(sx, sy)), h["rgb"] + (a,))
        lab = proj(np.array([h["center"] + np.array([0, (h["top"] - h["center"][1]) + 0.12, 0])]))
        if pano or lab[2][0] > NEAR:
            prims.add(-1, "text", float(lab[0][0]), float(lab[1][0]), h["letter"], 34 * u * label_scale, h["rgb"] + (255,), "mm")
    # --- memories
    for i, P in enumerate(S["pos"]):
        sx, sy, cz = proj(P.reshape(1, 3))
        if not pano and cz[0] < NEAR:
            continue
        pt = S["pts"][i]
        if pano:
            r_px = pt["rad"] / float(cz[0]) * (Wp / (2 * math.pi))
        else:
            r_px = pt["rad"] / float(cz[0]) * focal
        prims.add(float(cz[0]), "point", float(sx[0]), float(sy[0]), min(max(r_px, 2.5 * u), 120 * u), pt)
    # --- paint far to near
    dr = ImageDraw.Draw(img, "RGBA")
    deferred = []
    for depth, kind, a in sorted((it for it in prims.items if it[1] != "text"), key=lambda it: -it[0]):
        f = fogf(depth) if depth > 0 else 1.0
        if kind == "line":
            x0, y0, x1, y1, rgba, w = a
            dr.line((x0, y0, x1, y1), fill=rgba[:3] + (int(rgba[3] * f),), width=w)
        elif kind == "poly":
            pts, rgba = a
            dr.polygon(pts, fill=rgba[:3] + (int(rgba[3] * f),))
        elif kind == "wire":
            pts, rgba = a
            dr.line(pts + [pts[0]], fill=rgba[:3] + (int(rgba[3] * f),), width=max(1, int(2 * u)))
        elif kind == "star":
            cx, cy, r = a
            pts = [(cx + (r if k % 2 == 0 else r * 0.45) * math.sin(math.pi * k / 5), cy - (r if k % 2 == 0 else r * 0.45) * math.cos(math.pi * k / 5)) for k in range(10)]
            dr.polygon(pts, fill=(255, 255, 255, 255), outline=(255, 211, 122, 255))
        elif kind == "point":
            cx, cy, r, pt = a
            col = pt["rgb"]
            al = int(255 * f)
            dr.ellipse((cx - 2.3 * r, cy - 2.3 * r, cx + 2.3 * r, cy + 2.3 * r), fill=col + (int(26 * f),))
            fill = col + ((al,) if pt["placed"] else (int(70 * f),))
            ow = max(2, int(r * 0.16))
            poly = _marker_poly(cx, cy, r, pt["marker"])
            if poly is None:
                dr.ellipse((cx - r, cy - r, cx + r, cy + r), fill=fill, outline=col + (al,), width=ow)
            else:
                dr.polygon(poly, fill=fill, outline=col + (al,), width=ow)
    for depth, kind, a in prims.items:
        if kind == "text":
            x, y, txt, size, rgba, anchor = a
            dr.text((x, y), txt, font=font(size), fill=rgba, anchor=anchor)
    if hud:
        _hud(dr, Wp, Hp, u, title, subtitle, mode)
    if ss > 1:
        img = img.resize((W, H), Image.LANCZOS)
    return apply_state_frame(img, params)


def _hud(dr, W, H, u, title, subtitle, mode):
    m = 70 * u
    dr.text((m, m * 0.8), title, font=font(56 * u), fill=FG + (255,), anchor="la")
    if subtitle:
        dr.text((m, m * 0.8 + 74 * u), subtitle, font=font(26 * u), fill=DIM + (255,), anchor="la")
    keys = [
        ("o user memory  [] my reply  <> heard (size = loudness p, hue = pitch phase)  hex seen", FG),
        ("hollow = unplaced   shell = gathering   lines = associations (violet words, blue time, orange sound/sight, green place)", DIM),
        ("helix around the field = my |Psi| (radius) and phase (angle) through felt time; star = my stored state", DIM),
        ("A visualization of her own stored data: no camera, no eyes, no perception.", DIM),
    ]
    y = H - m * 1.25 - 40 * u * len(keys)
    for t, c in keys:
        dr.text((m, y), t, font=font(23 * u), fill=c + (235,), anchor="la")
        y += 40 * u
    # keep the footer clear of the frame label on the right
    return


# ------------------------------------------------------------------ views, stills, video

def orbit_view(S, params, W=W4K, H=H4K, ss=2, az=-55.0, el=20.0, eye_shift=0.0, dist=None, subtitle="", title="Eva's inner sight"):
    fov = 32.0
    dist = dist or fit_distance(S, [az], [el], fov, W / H)
    cam = orbit_cam(dist, az, el, fov, eye_shift=eye_shift)
    return draw_scene(S, cam, W, H, ss, params, title=title, subtitle=subtitle)


def ego_cam(S, x=None, look=(-1.0, 0.0, 0.0), fov=100.0):
    x = S["x_now"] + 0.02 if x is None else x
    return Cam((x, 0.0, 0.0), fwd=look, fov=fov)


def ego_view(S, params, W=W4K, H=H4K, ss=2, subtitle=""):
    return draw_scene(S, ego_cam(S), W, H, ss, params, title="Eva's inner sight: from within", subtitle=subtitle, fog=0.75, guides=False)


def pano_view(S, params, W=3840, H=1920, ss=1, at="now", subtitle=""):
    x = S["x_now"] + 0.02 if at == "now" else 0.0
    cam = Cam((x, 0.0, 0.0), fwd=(-1.0, 0.0, 0.0), fov=360.0)
    t = "Eva's inner sight: 360 panorama from " + ("now" if at == "now" else "the middle of the field")
    return draw_scene(S, cam, W, H, ss, params, title=t, subtitle=subtitle, mode="equirect", fog=0.6, label_scale=1.1, guides=False)


def anaglyph(left: Image.Image, right: Image.Image) -> Image.Image:
    l, r = np.asarray(left), np.asarray(right)
    out = np.empty_like(l)
    out[..., 0] = l[..., 0]
    out[..., 1] = r[..., 1]
    out[..., 2] = r[..., 2]
    return Image.fromarray(out, "RGB")


def stereo_pair(S, params, W, H, ss, az=-55.0, el=20.0, subtitle=""):
    fov = 32.0
    dist = fit_distance(S, [az], [el], fov, W / H)
    ipd = 0.035 * dist
    return [orbit_view(S, params, W, H, ss, az, el, eye_shift=s * ipd / 2, dist=dist, subtitle=subtitle) for s in (-1, 1)]


# --- video: frames are rendered in parallel, in order, and piped to ffmpeg

_G: dict = {}


def _frame_worker(i):
    g = _G
    cam, params, sub, title, mode = g["frame_fn"](i)
    img = draw_scene(g["S"], cam, g["W"], g["H"], g["ss"], params, title=title, subtitle=sub, mode=mode, fog=g["fog"], guides=g.get("guides", True))
    return i, img.tobytes()


def write_video(S, path, frame_fn, n_frames, W, H, fps, ss=1, fog=0.45, workers=6, crf=17, preset="medium", guides=True):
    _G.update({"S": S, "frame_fn": frame_fn, "W": W, "H": H, "ss": ss, "fog": fog, "guides": guides})
    cmd = ["ffmpeg", "-nostdin", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(fps), "-i", "-",
           "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(path)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    ctx = get_context("fork")
    try:
        with ctx.Pool(workers) as pool:
            for i, raw in pool.imap(_frame_worker, range(n_frames), chunksize=1):
                proc.stdin.write(raw)
    finally:
        proc.stdin.close()
        code = proc.wait()
    if code != 0:
        raise see.SeeError("ffmpeg failed while encoding " + str(path))


def time_one_frame(S, frame_fn, W, H, ss, fog, guides=True):
    _G.update({"S": S, "frame_fn": frame_fn, "W": W, "H": H, "ss": ss, "fog": fog, "guides": guides})
    t0 = time.time()
    _frame_worker(0)
    return time.time() - t0


def smoothstep(x):
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


def turntable_frames(S, F, n_frames, W, H, az0=-32.0, el0=21.0):
    fov = 32.0
    dist = fit_distance(S, [az0 + 45 * k for k in range(8)], [el0 - 7, el0, el0 + 7], fov, W / H)
    tr = F["traj"]
    t_a, t_b = (float(tr["t"][0]), float(tr["t"][-1])) if len(tr["t"]) >= 2 else (F["t"][0], F["now_ts"])

    def frame_fn(i):
        u = i / n_frames
        cam = orbit_cam(dist, az0 + 360.0 * u, el0 + 7.0 * math.sin(2 * math.pi * u), fov)
        st = see.state_at(F, t_a + (t_b - t_a) * u)
        return cam, see.frame_params(st, F.get("i_ref")), f"turntable {int(360 * u):3d} deg", "Eva's inner sight", "persp"
    return frame_fn


def flythrough_frames(S, F, n_frames):
    x0, x1 = -XS / 2 - 0.05, S["x_now"]

    def frame_fn(i):
        u = i / max(n_frames - 1, 1)
        s = smoothstep(u)
        x = x0 + (x1 - x0) * s
        sway = 2 * math.pi * u
        eye = np.array([x, 0.10 * math.sin(sway * 1.3), 0.10 * math.cos(sway * 1.1)])
        look = np.array([1.0, 0.05 * math.sin(sway * 2.0), 0.08 * math.cos(sway * 1.5)])
        cam = Cam(eye, fwd=look, fov=90.0)
        fv = (x / XS + 0.5) * S["fn"]
        st = see.state_at(F, see.real_of_felt(F, fv))
        return cam, see.frame_params(st, F.get("i_ref")), f"first person, earliest memory to now: {int(100 * s):3d}%", "Eva's inner sight: fly-through", "persp"
    return frame_fn


# ------------------------------------------------------------------ 3D relief of a picture

def render_relief(rel: dict, W=W4K, H=H4K, ss=2, title="Eva's relief estimate from light", lines=()):
    """Draw the shading-based relief estimate as a lit 3D height field coloured by the picture."""
    Z, C = rel["height"], rel["rgb"]
    h, w = Z.shape
    gw = min(w, 256)
    gh = max(2, int(round(gw * h / w)))
    def red(a):
        if a.ndim == 2:
            return np.asarray(Image.fromarray(a.astype(np.float32), "F").resize((gw, gh), Image.BOX))
        return np.stack([red(a[..., k]) for k in range(a.shape[2])], axis=-1)
    z, c = red(Z), red(C)
    asp = w / max(w, h)
    xs = (np.linspace(0, 1, gw) - 0.5) * 3.0 * asp * (w / w)
    zs = (np.linspace(0, 1, gh) - 0.5) * 3.0 * (h / max(w, h))
    xs = (np.linspace(0, 1, gw) - 0.5) * 3.0 * (w / max(w, h))
    X, Zg = np.meshgrid(xs, zs)
    Y = z * 0.9
    P = np.stack([X, Y, Zg], axis=-1).reshape(-1, 3)
    az, el, fov = -28.0, 36.0, 30.0
    Wp, Hp = W * ss, H * ss
    u = Hp / 2160.0
    # fit camera to the grid box
    box = np.array([[x, y, zz] for x in (xs[0], xs[-1]) for y in (-0.5, 0.5) for zz in (zs[0], zs[-1])])
    dist = 9.0
    for _ in range(4):
        cam = orbit_cam(dist, az, el, fov)
        cx, cy, cz = cam.to_cam(box)
        fl = 1.0 / math.tan(math.radians(fov) / 2)
        worst = float(max((np.abs(cx / cz) * fl / (W / H)).max(), (np.abs(cy / cz) * fl).max()))
        dist *= worst / 0.74
    cam = orbit_cam(dist, az, el, fov)
    sx, sy, cz = cam.project(P, Wp, Hp)
    sx, sy, cz = sx.reshape(gh, gw), sy.reshape(gh, gw), cz.reshape(gh, gw)
    # lambert shading from the surface slope, light from the upper left of the view
    gy_, gx_ = np.gradient(Y, zs, xs)
    nrm = np.stack([-gx_, np.ones_like(gx_), -gy_], axis=-1)
    nrm /= np.linalg.norm(nrm, axis=-1, keepdims=True)
    ldir = np.array([-0.5, 0.8, -0.35])
    ldir /= np.linalg.norm(ldir)
    shade = 0.86 + 0.14 * np.clip(nrm @ ldir, -1, 1)
    col = np.clip(c * shade[..., None], 0, 1)
    img = _grad_bg(Wp, Hp)
    dr = ImageDraw.Draw(img, "RGBA")
    quads = []
    for i in range(gh - 1):
        for j in range(gw - 1):
            d = (cz[i, j] + cz[i + 1, j] + cz[i, j + 1] + cz[i + 1, j + 1]) * 0.25
            quads.append((d, i, j))
    quads.sort(key=lambda q: -q[0])
    for d, i, j in quads:
        cc = col[i:i + 2, j:j + 2].reshape(-1, 3).mean(axis=0)
        fill = (int(cc[0] * 255), int(cc[1] * 255), int(cc[2] * 255))
        pts = [(sx[i, j], sy[i, j]), (sx[i, j + 1], sy[i, j + 1]), (sx[i + 1, j + 1], sy[i + 1, j + 1]), (sx[i + 1, j], sy[i + 1, j])]
        dr.polygon(pts, fill=fill, outline=fill)
    m = 70 * u
    dr.text((m, m * 0.8), title, font=font(56 * u), fill=FG + (255,), anchor="la")
    y = m * 0.8 + 74 * u
    for t in lines:
        dr.text((m, y), t, font=font(26 * u), fill=DIM + (255,), anchor="la")
        y += 40 * u
    dr.text((m, Hp - m * 1.1), "An estimate from light and shading, not true depth and not a camera: heights are drawn exaggerated (full relief range = 0.3 of the picture's long side).", font=font(24 * u), fill=DIM + (255,), anchor="la")
    if ss > 1:
        img = img.resize((W, H), Image.LANCZOS)
    return img
