#!/usr/bin/env python3
"""
Generate the 6 v4 figures for Case Study 02 — the LEGO 2x4 brick.

v4 Figure System: canvas tiers, heading lane, margin-rail callouts, dimension(),
STROKE / INK / PALETTES tokens only. Exits non-zero on ANY layout issue or warning.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import List, Sequence, Tuple

KIT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(KIT_ROOT / "scripts"))

from iso_draw import (  # noqa: E402
    INK,
    PALETTES,
    STROKE,
    IsoCamera,
    SvgScene,
    draw_baseline,
    draw_hair_section,
    fmt,
    pts_str,
)

OUT_DIR = Path(__file__).resolve().parent
Pt = Tuple[float, float]

SIL, EDGE, DETAIL, ACCENT = STROKE["sil"], STROKE["edge"], STROKE["detail"], STROKE["accent"]
NEU, STEEL, BLUE, DEF = PALETTES["neutral"], PALETTES["steel"], PALETTES["blueprint"], PALETTES["defect"]


# --------------------------------------------------------------------------- tiny SVG helpers
def rect(s: SvgScene, layer: str, x: float, y: float, w: float, h: float, *, fill: str = "none",
         stroke: str = "none", sw: float | None = None, extra: str = "") -> None:
    st = f' stroke="{stroke}" stroke-width="{fmt(sw)}"' if sw else ' stroke="none"'
    s.add(layer, f'<rect x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" fill="{fill}"{st} {extra}/>')


def path(s: SvgScene, layer: str, d: str, *, fill: str = "none", stroke: str = "none",
         sw: float | None = None, extra: str = "") -> None:
    st = f' stroke="{stroke}" stroke-width="{fmt(sw)}" stroke-linejoin="round"' if sw else ' stroke="none"'
    s.add(layer, f'<path d="{d}" fill="{fill}"{st} {extra}/>')


def poly_d(pts: Sequence[Pt], close: bool = True) -> str:
    return "M " + " L ".join(f"{fmt(x)},{fmt(y)}" for x, y in pts) + (" Z" if close else "")


def line(s: SvgScene, layer: str, a: Pt, b: Pt, *, stroke: str, sw: float, extra: str = "") -> None:
    s.add(layer, f'<line x1="{fmt(a[0])}" y1="{fmt(a[1])}" x2="{fmt(b[0])}" y2="{fmt(b[1])}" '
                 f'stroke="{stroke}" stroke-width="{fmt(sw)}" {extra}/>')


def iso_cylinder(s: SvgScene, cam: IsoCamera, cx: float, cy: float, z0: float, dz: float, r: float, *,
                 pal: dict, layer: str, bore: float = 0.0, steps: int = 36, extra_g: str = "") -> None:
    """30° iso cylinder: strokeless 2-tone wall, edge-weight rim + tangents, top face (optional bore)."""
    ang = [2 * math.pi * k / steps for k in range(steps)]
    top = [cam.p(cx + r * math.cos(a), cy + r * math.sin(a), z0 + dz) for a in ang]
    bot = [cam.p(cx + r * math.cos(a), cy + r * math.sin(a), z0) for a in ang]
    # visible skirt: angles -45°..135° (view direction +x,+y)
    k0, k1 = int(steps * 7 / 8), int(steps * 3 / 8)  # -45° and 135°
    idx = [(k0 + i) % steps for i in range((k1 - k0) % steps + 1)]
    mid = len(idx) // 2
    parts = []
    for ids, fill in ((idx[: mid + 1], pal["right"]), (idx[mid:], pal["left"])):
        wall = [top[k] for k in ids] + [bot[k] for k in reversed(ids)]
        parts.append(f'<polygon points="{pts_str(wall)}" fill="{fill}" stroke="{fill}" stroke-width="0.3" />')
    rim = [bot[k] for k in idx]
    parts.append(f'<polyline points="{pts_str(rim)}" fill="none" stroke="{pal["stroke"]}" stroke-width="{fmt(EDGE)}" stroke-linejoin="round" />')
    for k in (k0, k1):
        parts.append(f'<line x1="{fmt(top[k][0])}" y1="{fmt(top[k][1])}" x2="{fmt(bot[k][0])}" y2="{fmt(bot[k][1])}" '
                     f'stroke="{pal["stroke"]}" stroke-width="{fmt(EDGE)}" />')
    parts.append(f'<polygon points="{pts_str(top)}" fill="{pal["top"]}" stroke="{pal["stroke"]}" stroke-width="{fmt(EDGE)}" stroke-linejoin="round" />')
    if bore > 0:
        inner = [cam.p(cx + bore * math.cos(a), cy + bore * math.sin(a), z0 + dz) for a in ang]
        parts.append(f'<polygon points="{pts_str(inner)}" fill="{pal["right"]}" stroke="{pal["stroke"]}" stroke-width="{fmt(DETAIL)}" />')
    s.add(layer, f"<g{extra_g}>" + "".join(parts) + "</g>")


# ==========================================================================
# FIG_001 — 2x4 brick, 30° iso half-section (object mode, tier M)
#   1 unit = 8.0 mm: L 4.0 (31.8) · W 2.0 (15.8) · H 1.2 (9.6) · wall 0.15 (1.2)
#   stud r 0.30 (Ø 4.8) h 0.21 (1.7) · tube R 0.407 (Ø 6.51) bore 0.30
# ==========================================================================
def build_fig_01() -> SvgScene:
    s = SvgScene(680, 0, "l1", "30-degree isometric half-section of a 2x4 LEGO brick: 4.8 mm studs on an 8.0 mm pitch, "
                 "1.2 mm ABS walls and a hollow 6.51 mm coupling tube seen through the cut face.", tier="M")
    cam = IsoCamera(0.0, 0.0, scale=48.0)
    L, W, H, t = 4.0, 2.0, 1.2, 0.15
    xc = 2.45  # section plane (x = const, faces the viewer)
    P = cam.p

    # quiet hidden-line hint: the removed half of the brick (one dashed outline)
    ghost = (poly_d([P(xc, 0, H), P(L, 0, H), P(L, W, H), P(xc, W, H)], close=False) + " "
             + poly_d([P(L, 0, H), P(L, 0, 0), P(L, W, 0), P(xc, W, 0)], close=False) + " "
             + poly_d([P(L, W, H), P(L, W, 0)], close=False))
    path(s, "guides_back", ghost, stroke=INK["guide"], sw=DETAIL, extra='stroke-dasharray="3 3"')

    # solid body faces (strokeless)
    path(s, "substrate", poly_d([P(0, 0, H), P(xc, 0, H), P(xc, W, H), P(0, W, H)]), fill=NEU["top"])
    path(s, "substrate", poly_d([P(0, W, H), P(xc, W, H), P(xc, W, 0), P(0, W, 0)]), fill=NEU["left"])
    hole = [P(xc, t, 0), P(xc, t, H - t), P(xc, W - t, H - t), P(xc, W - t, 0)]
    section = [P(xc, 0, H), P(xc, W, H), P(xc, W, 0), P(xc, W - t, 0), P(xc, W - t, H - t),
               P(xc, t, H - t), P(xc, t, 0), P(xc, 0, 0)]
    path(s, "substrate", poly_d(section), fill=f"url(#{s.prefix}-stipple-abs)")
    path(s, "cavity_interior", poly_d(hole), fill=NEU["right"])
    # cobalt coupling tube seen through the open underside (clipped to the opening)
    s.add_def(f'<clipPath id="{s.prefix}-hole"><path d="{poly_d(hole)}" /></clipPath>')
    iso_cylinder(s, cam, 2.0, 1.0, 0.0, H - t, 0.407, pal=BLUE, layer="mid_relief", bore=0.30,
                 extra_g=f' clip-path="url(#{s.prefix}-hole)"')

    # creases + one continuous silhouette (open at the hollow underside)
    for a, b in ((P(0, W, H), P(xc, W, H)), (P(xc, 0, H), P(xc, W, H)), (P(xc, W, H), P(xc, W, 0))):
        line(s, "contours", a, b, stroke=NEU["crease"], sw=EDGE, extra='stroke-linecap="round"')
    sil = [P(0, 0, H), P(xc, 0, H), P(xc, 0, 0), P(xc, t, 0), P(xc, t, H - t), P(xc, W - t, H - t),
           P(xc, W - t, 0), P(xc, W, 0), P(0, W, 0), P(0, W, H)]
    path(s, "contours", poly_d(sil), stroke=INK["ink"], sw=SIL)

    # studs (back to front); focal stud in cobalt
    studs = sorted([(0.5, 0.5), (1.5, 0.5), (0.5, 1.5), (1.5, 1.5)], key=lambda q: q[0] + q[1])
    for sx, sy in studs:
        iso_cylinder(s, cam, sx, sy, H, 0.21, 0.30, pal=BLUE if (sx, sy) == (1.5, 0.5) else NEU, layer="upper_relief")

    # dimensions
    s.dimension(P(0, W, 0), P(0, W, H), "9.6 mm", offset=14, tone="muted")
    zt = H + 0.21  # top face of studs
    x_dim, x_ext = -0.36, -0.46
    for sy in (0.5, 1.5):
        line(s, "annotations", P(0.5, sy - 0.11, zt), P(0.5, sy + 0.11, zt),
             stroke=INK["muted"], sw=DETAIL, extra='data-role="dim-ext"')
        line(s, "annotations", P(0.5 + 0.11, sy, zt), P(x_ext, sy, zt),
             stroke=INK["muted"], sw=DETAIL, extra='data-role="dim-ext"')
    a_dim, b_dim = P(x_dim, 0.5, zt), P(x_dim, 1.5, zt)
    line(s, "annotations", a_dim, b_dim, stroke=INK["muted"], sw=EDGE, extra='data-role="dim"')
    for sy in (0.5, 1.5):
        line(s, "annotations", P(x_dim - 0.08, sy, zt), P(x_dim + 0.08, sy, zt),
             stroke=INK["muted"], sw=EDGE, extra='data-role="dim"')
    pitch_mid = ((a_dim[0] + b_dim[0]) / 2, (a_dim[1] + b_dim[1]) / 2)
    s.label(pitch_mid[0] - 14, pitch_mid[1] - 4, "8.0 mm stud pitch", cls="ms-lbl", anchor="end", role="dim-text")

    right = P(L, 0, 0)[0] + 28
    s.set_rails(right=right)
    a_rim = math.radians(-45)
    stud_top = P(1.5 + 0.30 * math.cos(a_rim), 0.5 + 0.30 * math.sin(a_rim), H + 0.21)
    s.callout(stud_top, "Ø 4.8 mm stud", side="right", y=stud_top[1] - 20, tone="blue")
    tube_pt = P(2.25, 1.3, 0.35)
    y_tube = tube_pt[1] + 0.29 * (right - 20 - tube_pt[0])
    s.callout(tube_pt, "Ø 6.51 mm tube", side="right", y=y_tube, tone="blue")
    wall_pt = P(xc, W - t / 2, 0.2)
    y_wall = wall_pt[1] + 0.36 * (right - 20 - wall_pt[0])
    s.callout(wall_pt, "1.2 mm ABS wall", side="right", y=max(y_wall, y_tube + 26), tone="ink")

    s.heading(P(1.6, 1.0, 0)[0], "half section · 31.8 × 15.8 × 9.6 mm")
    s.auto_center(pad_y=14)
    return s


# ==========================================================================
# FIG_002 — top-down 2x2 underside (measurement mode, tier S)
#   9 px/mm · box 15.8 · wall 1.2 · stud Ø 4.8 on 8.0 pitch · tube Ø 6.51 (tangent: 4√2 = 2.4 + 3.255)
# ==========================================================================
def build_fig_02() -> SvgScene:
    s = SvgScene(680, 0, "l2", "Top-down underside of a pre-1958 hollow brick, where studs slip in an open void, versus the "
                 "1958 stud-and-tube brick whose 6.51 mm tube and 0.3 mm wall ribs clamp each stud at three points.", tier="S")
    sc = 9.0
    bw, wall = 15.8 * sc, 1.2 * sc
    rs, rto, rti, hp, rib = 2.4 * sc, 3.255 * sc, 2.4 * sc, 4.0 * sc, 0.3 * sc
    cy = 120.0
    cxl, cxr = 150.0, 404.0
    half, inh = bw / 2, bw / 2 - wall

    def shell(cx: float) -> None:
        rect(s, "substrate", cx - half, cy - half, bw, bw, fill=NEU["left"], stroke=INK["ink"], sw=SIL)
        rect(s, "substrate", cx - inh, cy - inh, 2 * inh, 2 * inh, fill=INK["paper"], stroke=INK["secondary"], sw=DETAIL)

    # left: hollow shell, studs drift into the void
    shell(cxl)
    for sx in (-1, 1):
        for sy in (-1, 1):
            px, py = cxl + sx * hp, cy + sy * hp
            s.add("mid_relief", f'<circle cx="{fmt(px - sx * 5)}" cy="{fmt(py - sy * 5)}" r="{fmt(rs)}" fill="none" '
                                f'stroke="{INK["defect"]}" stroke-width="{fmt(DETAIL)}" stroke-dasharray="2.5 2" />')
            s.add("mid_relief", f'<circle cx="{fmt(px)}" cy="{fmt(py)}" r="{fmt(rs)}" fill="{NEU["top"]}" '
                                f'stroke="{INK["ink"]}" stroke-width="{fmt(EDGE)}" />')

    # right: stud-and-tube
    shell(cxr)
    for off in (-hp, hp):
        for x, y, w, h in ((cxr + off - 3, cy - inh, 6, rib), (cxr + off - 3, cy + inh - rib, 6, rib),
                           (cxr - inh, cy + off - 3, rib, 6), (cxr + inh - rib, cy + off - 3, rib, 6)):
            rect(s, "mid_relief", x, y, w, h, fill=BLUE["left"], stroke=INK["blue"], sw=DETAIL)
    for sx in (-1, 1):
        for sy in (-1, 1):
            s.add("mid_relief", f'<circle cx="{fmt(cxr + sx * hp)}" cy="{fmt(cy + sy * hp)}" r="{fmt(rs)}" '
                                f'fill="{NEU["top"]}" stroke="{INK["ink"]}" stroke-width="{fmt(EDGE)}" />')
    s.add("upper_relief", f'<path d="M {fmt(cxr - rto)},{fmt(cy)} a {fmt(rto)},{fmt(rto)} 0 1,0 {fmt(2 * rto)},0 '
                          f'a {fmt(rto)},{fmt(rto)} 0 1,0 {fmt(-2 * rto)},0 Z M {fmt(cxr - rti)},{fmt(cy)} '
                          f'a {fmt(rti)},{fmt(rti)} 0 1,1 {fmt(2 * rti)},0 a {fmt(rti)},{fmt(rti)} 0 1,1 {fmt(-2 * rti)},0 Z" '
                          f'fill="{BLUE["left"]}" fill-rule="evenodd" stroke="{INK["blue"]}" stroke-width="{fmt(EDGE)}" />')
    # three tangent contacts on the top-right stud
    trx, try_ = cxr + hp, cy - hp
    c45 = math.cos(math.radians(45))
    contacts = [(trx, cy - inh + rib), (cxr + inh - rib, try_), (cxr + rto * c45, cy - rto * c45)]
    for px, py in contacts:
        s.add("contours", f'<circle cx="{fmt(px)}" cy="{fmt(py)}" r="3" fill="{INK["blue"]}" stroke="none" />')

    s.set_rails(left=cxl - half - 22, right=cxr + half + 22)
    s.callout((cxl - hp - rs, cy - hp), "Ø 4.8 mm stud", side="left", y=cy - hp, tone="ink")
    s.callout((cxl - 12, cy), "open void", side="left", y=cy, tone="defect")
    s.callout(contacts[1], "3-point clamp", side="right", y=try_, tone="blue")
    s.callout((cxr + rto, cy), "Ø 6.51 mm tube", side="right", y=cy, tone="blue")
    s.callout((cxr + inh - rib, cy + hp), "0.3 mm rib", side="right", y=cy + hp, tone="muted")

    s.label(cxl, cy + half + 24, "2-edge contact · slips", cls="ms-lbl-defect", anchor="middle")
    s.label(cxr, cy + half + 24, "8√2 − 4.80 = 6.51 mm", cls="ms-lbl-blue", anchor="middle")
    s.heading(cxl, "pre-1958 hollow shell")
    s.heading(cxr, "1958 stud-and-tube", tone="blue")
    s.auto_center(pad_y=14)
    return s


# ==========================================================================
# FIG_003 — 0.2 mm play gap + 5:6 grid (measurement mode, elevation, tier S)
# ==========================================================================
def build_fig_03() -> SvgScene:
    s = SvgScene(680, 0, "l3", "Elevation: two bricks separated by the deliberate 0.2 mm play gap (0.1 mm per side), and a "
                 "48 mm square grid where five 9.6 mm bricks equal six 8.0 mm studs and three 3.2 mm plates equal one brick.", tier="S")
    # left panel — exaggerated gap
    bw, bh, g, yt = 78.0, 84.0, 22.0, 110.0
    xl, xr = 40.0, 40.0 + bw + g
    yb = yt + bh
    gc = xl + bw + g / 2
    rect(s, "guides_back", xl + bw, yt, g, bh, fill=INK["blue"], extra='fill-opacity="0.08"')
    line(s, "guides_back", (gc, yt - 20), (gc, yb + 8), stroke=INK["guide"], sw=DETAIL, extra='stroke-dasharray="3 3"')
    for x0 in (xl, xr):
        rect(s, "substrate", x0 + (bw - 34) / 2, yt - 16, 34, 16, fill=NEU["top"], stroke=INK["ink"], sw=EDGE)
        rect(s, "substrate", x0, yt, bw, bh, fill=NEU["left"], stroke=INK["ink"], sw=SIL)
    s.dimension((xl + bw, yt), (xr, yt), "0.2 mm (0.1 / side)", offset=30, tone="blue")
    s.label(gc, yb + 27, "no bind on long walls", cls="ms-lbl-muted", anchor="middle")
    s.heading(gc, "0.2 mm play gap")

    # right panel — 48 mm square at 3 px/mm
    side, gy0 = 144.0, yb - 144.0
    gx0 = xr + bw + 122
    brick_h, plate_h, pitch = side / 5, side / 15, side / 6
    for k in range(6):
        rect(s, "substrate", gx0 + k * pitch + (pitch - 14.4) / 2, gy0 - 5, 14.4, 5, fill=BLUE["top"], stroke=INK["blue"], sw=EDGE)
    rect(s, "substrate", gx0, gy0, side, 3 * plate_h, fill=BLUE["left"])
    rect(s, "substrate", gx0, gy0 + brick_h, side, 4 * brick_h, fill=NEU["top"])
    for k in (1, 2):
        line(s, "mid_relief", (gx0, gy0 + k * plate_h), (gx0 + side, gy0 + k * plate_h), stroke=INK["blue"], sw=EDGE)
    for k in (1, 2, 3, 4):
        line(s, "mid_relief", (gx0, gy0 + k * brick_h), (gx0 + side, gy0 + k * brick_h), stroke=INK["secondary"], sw=EDGE)
    rect(s, "contours", gx0, gy0, side, side, stroke=INK["ink"], sw=SIL)
    s.dimension((gx0 + side, gy0), (gx0 + side, gy0 + side), "5 × 9.6 = 48.0 mm", offset=14, tone="blue")
    s.dimension((gx0, gy0 + side), (gx0 + side, gy0 + side), "6 × 8.0 = 48.0 mm", offset=12, tone="blue", flip=True)
    s.set_rails(left=gx0 - 24)
    s.callout((gx0, gy0 + brick_h / 2), "3 × 3.2 mm", side="left", y=gy0 + brick_h / 2, tone="blue")
    s.heading(gx0 + side / 2, "5 bricks = 6 studs", tone="blue")
    s.auto_center(pad_y=14)
    return s


# ==========================================================================
# FIG_004 — 1:1 scale: ±2 µm mold vs ±10 µm brick vs Ø 70 µm hair (measurement, tier S)
#   2 px per µm on a shared datum
# ==========================================================================
def build_fig_04() -> SvgScene:
    s = SvgScene(680, 0, "l4", "True-scale comparison on one datum: the 2 micrometre steel-mold tolerance and 10 micrometre "
                 "brick tolerance next to the cross-section of a 70 micrometre human hair.", tier="S")
    y0, k = 180.0, 2.0
    draw_baseline(s, 60, 600, y0)
    rect(s, "mid_relief", 120, y0 - 2 * k, 56, 2 * k, fill=INK["blue"])
    rect(s, "mid_relief", 250, y0 - 10 * k, 56, 10 * k, fill=BLUE["left"], stroke=INK["blue"], sw=EDGE)
    hx = 450.0
    draw_hair_section(s, hx, y0, 70 * k)
    s.dimension((hx + 70, y0), (hx + 70, y0 - 140), "Ø 70 µm", offset=18, tone="muted", flip=True)
    ly = y0 + 26
    s.label(148, ly, "±2 µm mold", cls="ms-lbl-blue", anchor="middle")
    s.label(278, ly, "±10 µm brick", cls="ms-lbl-ink", anchor="middle")
    s.label(hx, ly, "human hair · 35× the mold spec", cls="ms-lbl-muted", anchor="middle")
    s.auto_center(pad_y=14)
    return s


# ==========================================================================
# FIG_005 — oversized steel cavity -> ejected part (measurement mode, sections, tier S)
# ==========================================================================
BRICK_PROFILE = [(26, 170), (26, 96), (52, 96), (52, 78), (86, 78), (86, 96), (142, 96), (142, 78), (176, 78),
                 (176, 96), (202, 96), (202, 170), (184, 170), (184, 114), (124, 114), (124, 170), (104, 170),
                 (104, 114), (44, 114), (44, 170)]


def build_fig_05() -> SvgScene:
    s = SvgScene(680, 0, "l5", "Section of a water-cooled hardened-steel mold whose cavity is machined about 0.5 percent "
                 "oversize, filled with 232 degree ABS, and the ejected brick after uniform shrinkage into the 10 micrometre window.", tier="S")
    k = 0.85
    ox, oy = 100.0, 40.0

    def T(pts, dx=0.0, c=None, f=1.0):
        out = []
        for x, y in pts:
            if c:
                x, y = c[0] + (x - c[0]) * f, c[1] + (y - c[1]) * f
            out.append((ox + dx + k * x, oy + k * y))
        return out

    # left: steel block + molten ABS cavity
    rect(s, "substrate", ox, oy + 54 * k, 228 * k, 170 * k, fill=f"url(#{s.prefix}-hatch-steel)")
    path(s, "mid_relief", poly_d(T(BRICK_PROFILE)), fill=DEF["top"], stroke=INK["defect"], sw=SIL)
    for a, b in (((0, 170), (26, 170)), ((202, 170), (228, 170))):
        line(s, "mid_relief", T([a])[0], T([b])[0], stroke=INK["ink"], sw=EDGE)
    rect(s, "contours", ox, oy + 54 * k, 228 * k, 170 * k, stroke=INK["ink"], sw=SIL)
    rc = 6.0
    for cx, cy in ((20, 72), (208, 72), (52, 202), (176, 202)):
        p = T([(cx, cy)])[0]
        s.add("contours", f'<circle cx="{fmt(p[0])}" cy="{fmt(p[1])}" r="{fmt(rc)}" fill="{BLUE["left"]}" '
                          f'stroke="{INK["blue"]}" stroke-width="{fmt(EDGE)}" />')
    s.set_rails(left=ox - 22, right=None)
    ch = T([(20, 72)])[0]
    s.callout((ch[0] - rc, ch[1]), "cooling ×4", side="left", y=ch[1], tone="blue")
    mw = T([(26, 140)])[0]
    s.callout(mw, "232°C melt", side="left", y=mw[1], tone="defect")
    lc = ox + 114 * k
    s.label(lc, oy + 224 * k + 24, "cavity +0.5% oversize", cls="ms-lbl-defect", anchor="middle")
    s.heading(lc, "steel mold · fill")

    # process arrow
    ay = oy + 133 * k
    ax0 = ox + 228 * k + 16
    line(s, "annotations", (ax0, ay), (ax0 + 38, ay), stroke=INK["blue"], sw=EDGE,
         extra=f'marker-end="url(#{s.prefix}-arr-blue)"')

    # right: ejected part (dashed = cavity size, solid = shrunk part; shrink exaggerated ×10)
    dx = ax0 + 38 + 16 - ox - 26 * k
    cen = (114, 124)
    path(s, "guides_back", poly_d(T(BRICK_PROFILE, dx)), stroke=INK["guide"], sw=DETAIL, extra='stroke-dasharray="3 3"')
    path(s, "mid_relief", poly_d(T(BRICK_PROFILE, dx, cen, 0.95)), fill=f"url(#{s.prefix}-stipple-abs)",
         stroke=INK["blue"], sw=SIL)
    rr = ox + dx + 202 * k + 22
    s.rail_right = rr
    cav = T([(202, 108)], dx)[0]
    s.callout(cav, "mold cavity", side="right", y=cav[1], tone="muted")
    fin = T([(202, 150)], dx, cen, 0.95)[0]
    s.callout(fin, "±10 µm part", side="right", y=fin[1], tone="blue")
    rc_x = ox + dx + 114 * k
    s.label(rc_x, oy + 224 * k + 24, "−0.5% isotropic shrink", cls="ms-lbl-muted", anchor="middle")
    s.heading(rc_x, "ejected after ~7 s", tone="blue")
    s.auto_center(pad_y=14)
    return s


# ==========================================================================
# FIG_006 — interactive clutch fit (measurement mode, true-proportion section, tier M)
#   45 px/mm: stud Ø 4.80 = 218 px, wall 1.2 = 54 px, tube wall 0.85 = 38 px, stud height 1.7 = 77 px
#   ids animated by fig-06-clutch-sim.js: lc-stud, lc-left-wall, lc-right-tube, lc-band-l/r,
#   lc-contact, lc-arrows-ok, lc-arrows-jam, lc-gauge-dot, lc-state-lbl
# ==========================================================================
STATE_MSGS = ["loose · ~0.1 N · falls apart", "±10 µm spec · ~2.1 N snap", "jammed · ~4.9 N · stress whitening"]


def build_fig_06() -> SvgScene:
    s = SvgScene(680, 0, "l6", "Interactive true-proportion section of one 4.8 mm stud between the 1.2 mm outer wall and the "
                 "coupling-tube wall; scrub the deviation from minus 40 to plus 40 micrometres to go from loose to snap to jammed.", tier="M")
    wt, sb, st = 88.0, 182.0, 105.0
    lw0, lw1, tw0, tw1 = 156.0, 210.0, 428.0, 466.0
    rect(s, "substrate", 140, sb, 342, 22, fill=f"url(#{s.prefix}-stipple-abs)", stroke=INK["blue"], sw=SIL)
    s.add("substrate", f'<path id="lc-stud" d="M {fmt(lw1)},{fmt(sb + 1)} L {fmt(lw1)},{fmt(st)} L {fmt(tw0)},{fmt(st)} '
                       f'L {fmt(tw0)},{fmt(sb + 1)}" fill="url(#{s.prefix}-stipple-abs)" stroke="{INK["blue"]}" '
                       f'stroke-width="{fmt(SIL)}" stroke-linejoin="round" />')
    s.add("mid_relief", f'<path id="lc-left-wall" d="M {fmt(lw0)},{fmt(wt)} L {fmt(lw1)},{fmt(wt)} L {fmt(lw1)},{fmt(sb)} '
                        f'L {fmt(lw0)},{fmt(sb)} Z" fill="{NEU["left"]}" stroke="{INK["ink"]}" stroke-width="{fmt(SIL)}" stroke-linejoin="round" />')
    s.add("mid_relief", f'<path id="lc-right-tube" d="M {fmt(tw0)},{fmt(wt)} L {fmt(tw1)},{fmt(wt)} L {fmt(tw1)},{fmt(sb)} '
                        f'L {fmt(tw0)},{fmt(sb)} Z" fill="{NEU["left"]}" stroke="{INK["ink"]}" stroke-width="{fmt(SIL)}" stroke-linejoin="round" />')
    # contact bands on the two interfaces (moved/recoloured by JS)
    s.add("beam_or_flow",
          f'<g id="lc-contact">'
          f'<line id="lc-band-l" x1="{fmt(lw1)}" y1="{fmt(st + 6)}" x2="{fmt(lw1)}" y2="{fmt(sb - 4)}" stroke="{INK["blue"]}" stroke-width="{fmt(ACCENT)}" />'
          f'<line id="lc-band-r" x1="{fmt(tw0)}" y1="{fmt(st + 6)}" x2="{fmt(tw0)}" y2="{fmt(sb - 4)}" stroke="{INK["blue"]}" stroke-width="{fmt(ACCENT)}" />'
          f'</g>')
    ay = 150.0
    s.add("annotations",
          f'<g id="lc-arrows-ok">'
          f'<line x1="{fmt(lw0 - 28)}" y1="{fmt(ay)}" x2="{fmt(lw0 - 6)}" y2="{fmt(ay)}" stroke="{INK["blue"]}" stroke-width="{fmt(EDGE)}" marker-end="url(#{s.prefix}-arr-blue)" />'
          f'<line x1="{fmt(tw1 + 28)}" y1="{fmt(ay)}" x2="{fmt(tw1 + 6)}" y2="{fmt(ay)}" stroke="{INK["blue"]}" stroke-width="{fmt(EDGE)}" marker-end="url(#{s.prefix}-arr-blue)" />'
          f'</g>'
          f'<g id="lc-arrows-jam" opacity="0">'
          f'<line x1="{fmt(lw0 - 6)}" y1="{fmt(ay)}" x2="{fmt(lw0 - 28)}" y2="{fmt(ay)}" stroke="{INK["defect"]}" stroke-width="{fmt(EDGE)}" marker-end="url(#{s.prefix}-arr-defect)" />'
          f'<line x1="{fmt(tw1 + 6)}" y1="{fmt(ay)}" x2="{fmt(tw1 + 28)}" y2="{fmt(ay)}" stroke="{INK["defect"]}" stroke-width="{fmt(EDGE)}" marker-end="url(#{s.prefix}-arr-defect)" />'
          f'</g>')
    # tolerance gauge (static readout for the exported plate; dot moves with the scrub bar)
    gy, g0, g1 = 238.0, 160.0, 480.0
    gm, win = (g0 + g1) / 2, (g1 - g0) / 8
    line(s, "annotations", (g0, gy), (g1, gy), stroke=INK["rule_strong"], sw=ACCENT, extra='stroke-linecap="round"')
    rect(s, "annotations", gm - win, gy - 5, 2 * win, 10, fill=BLUE["left"], stroke=INK["blue"], sw=EDGE, extra='rx="3"')
    s.add("annotations", f'<circle id="lc-gauge-dot" cx="{fmt(gm)}" cy="{fmt(gy)}" r="5" fill="{INK["blue"]}" stroke="none" />')
    s.label(g0, gy + 22, "−40 µm", cls="ms-lbl-muted", anchor="start")
    s.label(gm, gy + 22, "±10 µm window", cls="ms-lbl-blue", anchor="middle")
    s.label(g1, gy + 22, "+40 µm", cls="ms-lbl-muted", anchor="end")

    s.set_rails(left=lw0 - 24, right=tw1 + 24)
    s.callout((lw0, 112), "outer wall · 1.2 mm", side="left", y=112, tone="ink")
    s.callout(((lw1 + tw0) / 2, st), "Ø 4.80 mm stud", side="right", y=64, tone="blue")
    s.callout((tw1, 112), "tube wall", side="right", y=112, tone="ink")

    # heading lane: static title (left) + live state (right)
    x_left = lw0 - 24 - len("outer wall · 1.2 mm") * 11 * 0.62
    x_right = tw1 + 24 + len("Ø 4.80 mm stud") * 11 * 0.62
    s.heading(x_left, "interference fit · section", anchor="start")
    s.headings.append(f'<text id="lc-state-lbl" x="{fmt(x_right)}" y="22" text-anchor="end" class="ms-lbl-blue" '
                      f'data-role="heading">{STATE_MSGS[1]}</text>')
    s.heading_boxes.append(s._text_box(x_right, 22, max(STATE_MSGS, key=len), "end"))
    s.auto_center(pad_y=14)
    return s


def main() -> int:
    builders = [
        ("fig-01-brick-anatomy.svg", build_fig_01),
        ("fig-02-hollow-vs-tube.svg", build_fig_02),
        ("fig-03-modular-grid.svg", build_fig_03),
        ("fig-04-tolerance-scale.svg", build_fig_04),
        ("fig-05-molding-shrinkage.svg", build_fig_05),
        ("fig-06-clutch-sim.svg", build_fig_06),
    ]
    all_issues: List[str] = []
    for fname, fn in builders:
        try:
            scene = fn()
        except ValueError as exc:
            print(f"FAILED {fname}: {exc}")
            all_issues.append(f"{fname}: {exc}")
            continue
        issues = scene.check_label_overlaps()
        errs, warns = scene.check_bounds()
        issues += errs + warns
        x0, y0, x1, y1 = scene.compute_bounds()
        extra = 'id="fig-06-clutch-svg"' if fname == "fig-06-clutch-sim.svg" else ""
        (OUT_DIR / fname).write_text(scene.render(extra_svg_attrs=extra), encoding="utf-8")
        print(f"Generated {fname} (tier {scene.tier} {scene.width}x{scene.height}, L={x0:.0f} R={scene.width - x1:.0f} "
              f"T={y0:.0f} B={scene.height - y1:.0f}) -> {'OK' if not issues else f'FAIL ({len(issues)})'}")
        for iss in issues:
            print("  [ERROR]", iss)
            all_issues.append(f"{fname}: {iss}")
    if all_issues:
        print(f"Found {len(all_issues)} layout issue(s).", file=sys.stderr)
        return 1
    print("All 6 figures generated with 0 issues.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
