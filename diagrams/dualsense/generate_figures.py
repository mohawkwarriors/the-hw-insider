#!/usr/bin/env python3
"""
Generate the 6 PS5 DualSense Micro-Grip figures on the Blueprint Kit v4 Figure System.

Every plate is built with scripts/iso_draw.py v4 grammar:
  * canvas tier (S / M / L) + fixed heading lane (scene.heading)
  * every annotation is a margin-rail callout (scene.callout) or a dimension (scene.dimension)
  * stroke widths come from iso_draw.STROKE, colours from iso_draw.INK / PALETTES (zero warm greys)
  * single 11px label size, no font-size overrides

Figure / tier / projection mode
  FIG_001  M  orthographic elevation (handle) + plan loupe
  FIG_002  L  object mode — exploded 30° isometric wafer stack
  FIG_003  S  measurement mode — orthographic section vs. hair (true 1:1 proportion)
  FIG_004  S  object mode — isometric compound-curved mold saddles
  FIG_005  S  object mode — isometric steel cutaway blocks (mirrored pair)
  FIG_006  M  2.5D oblique section — interactive molding / release (geometry handed to JS via data-*)

The script exits non-zero on ANY layout issue (bounds, label overlap, rail spacing, centering warning).
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Callable, List, Sequence, Tuple

KIT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(KIT_ROOT / "scripts"))

from iso_draw import (  # noqa: E402
    INK,
    PALETTES,
    STROKE,
    IsoCamera,
    SvgScene,
    draw_baseline,
    draw_compound_saddle,
    draw_hair_section,
    draw_iso_box,
    draw_iso_symbol_relief,
    exploded_z_levels,
    fmt,
    oblique_extrude_path,
    project_glyph_on_surface,
    pts_str,
)

OUT_DIR = Path(__file__).resolve().parent
Pt = Tuple[float, float]

SIL, EDGE, DETAIL, ACCENT = STROKE["sil"], STROKE["edge"], STROKE["detail"], STROKE["accent"]
NEU, STEEL, BLUE, DEF = PALETTES["neutral"], PALETTES["steel"], PALETTES["blueprint"], PALETTES["defect"]


# --------------------------------------------------------------------------- small svg helpers
def _line(s: SvgScene, layer: str, a: Pt, b: Pt, stroke: str, width: float, extra: str = "") -> None:
    s.add(layer, f'<line x1="{fmt(a[0])}" y1="{fmt(a[1])}" x2="{fmt(b[0])}" y2="{fmt(b[1])}" '
                 f'stroke="{stroke}" stroke-width="{fmt(width)}"{extra} />')


def _poly(s: SvgScene, layer: str, pts: Sequence[Pt], fill: str, stroke: str = "none",
          width: float | None = None, extra: str = "") -> None:
    sw = f' stroke-width="{fmt(width)}"' if width is not None and stroke != "none" else ""
    s.add(layer, f'<polygon points="{pts_str(pts)}" fill="{fill}" stroke="{stroke}"{sw} stroke-linejoin="round"{extra} />')


def _face(s: SvgScene, layer: str, pts: Sequence[Pt], fill: str) -> None:
    """Strokeless shaded face with a 0.3 same-colour seam bleed (allowed by the lint)."""
    s.add(layer, f'<polygon points="{pts_str(pts)}" fill="{fill}" stroke="{fill}" stroke-width="0.3" />')


def _pline(s: SvgScene, layer: str, pts: Sequence[Pt], stroke: str, width: float, extra: str = "") -> None:
    s.add(layer, f'<polyline points="{pts_str(pts)}" fill="none" stroke="{stroke}" stroke-width="{fmt(width)}" '
                 f'stroke-linejoin="round" stroke-linecap="round"{extra} />')


def _rot(x: float, y: float, deg: float) -> Pt:
    a = math.radians(deg)
    return (x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a))


def glyph2d(s: SvgScene, layer: str, kind: str, cx: float, cy: float, size: float, rot: float,
            stroke: str, fill: str, width: float = EDGE) -> Pt:
    """Flat PlayStation glyph (points computed directly, no rotate() transforms). Returns its rightmost point."""
    if kind == "circle":
        r = size * 0.46
        s.add(layer, f'<circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(r)}" fill="{fill}" stroke="{stroke}" stroke-width="{fmt(width)}" />')
        return (cx + r, cy)
    if kind == "triangle":
        r = size * 0.56
        pts = [(cx + _rot(0, -r, rot + 120 * k)[0], cy + _rot(0, -r, rot + 120 * k)[1]) for k in range(3)]
    elif kind == "square":
        h = size * 0.42
        pts = [(cx + _rot(px, py, rot)[0], cy + _rot(px, py, rot)[1]) for px, py in ((-h, -h), (h, -h), (h, h), (-h, h))]
    elif kind == "cross":
        h = size * 0.42
        a = [(cx + _rot(px, py, rot)[0], cy + _rot(px, py, rot)[1]) for px, py in ((-h, -h), (h, h), (h, -h), (-h, h))]
        s.add(layer, f'<path d="M {fmt(a[0][0])},{fmt(a[0][1])} L {fmt(a[1][0])},{fmt(a[1][1])} '
                     f'M {fmt(a[2][0])},{fmt(a[2][1])} L {fmt(a[3][0])},{fmt(a[3][1])}" fill="none" '
                     f'stroke="{stroke}" stroke-width="{fmt(width)}" stroke-linecap="round" />')
        return max(a, key=lambda p: p[0])
    else:
        raise ValueError(kind)
    _poly(s, layer, pts, fill, stroke, width)
    return max(pts, key=lambda p: p[0])


def outer_tangents(c1: Pt, r1: float, c2: Pt, r2: float) -> List[Tuple[Pt, Pt]]:
    """Exact external tangent segments between two circles (tangent point on c1, tangent point on c2)."""
    dx, dy = c2[0] - c1[0], c2[1] - c1[1]
    d = math.hypot(dx, dy)
    vx, vy = dx / d, dy / d
    c = (r1 - r2) / d
    h = math.sqrt(max(0.0, 1.0 - c * c))
    out = []
    for sgn in (1.0, -1.0):
        nx = vx * c - sgn * h * vy
        ny = vy * c + sgn * h * vx
        out.append(((c1[0] + r1 * nx, c1[1] + r1 * ny), (c2[0] + r2 * nx, c2[1] + r2 * ny)))
    return out


# ==========================================================================
# FIG_001 — DualSense rear handle + circular loupe (tier M, orthographic)
# ==========================================================================
def build_fig_01() -> SvgScene:
    s = SvgScene(0, 0, "f1", "Elevation of the PlayStation 5 DualSense rear handle; a loupe magnifies the molded "
                 "carpet of about 40,000 PlayStation symbols in two height tiers.", tier="M")
    s.add_def(
        f'<pattern id="f1-grip-stipple" width="5" height="5" patternUnits="userSpaceOnUse">'
        f'<rect width="5" height="5" fill="{INK["blue_pale"]}" />'
        f'<circle cx="1.4" cy="1.4" r="0.55" fill="{INK["blue"]}" opacity="0.38" />'
        f'<circle cx="3.9" cy="3.9" r="0.5" fill="{INK["blue"]}" opacity="0.26" /></pattern>'
    )

    k = 0.9
    hx, hy = 150.0, 52.0

    def T(x: float, y: float) -> Pt:
        return (hx + (x - 76.0) * k, hy + (y - 28.0) * k)

    def path(cmds: Sequence[Tuple[str, Sequence[Pt]]]) -> str:
        out = []
        for c, pts in cmds:
            out.append(c + (" " + " ".join(f"{fmt(T(*p)[0])},{fmt(T(*p)[1])}" for p in pts) if pts else ""))
        return " ".join(out)

    shell_d = path([
        ("M", [(94, 54)]), ("C", [(116, 42), (162, 40), (218, 46)]), ("L", [(266, 52)]), ("L", [(266, 118)]),
        ("C", [(236, 120), (212, 134), (196, 164)]), ("L", [(164, 238)]),
        ("C", [(154, 262), (132, 272), (110, 267)]), ("C", [(87, 262), (76, 240), (82, 210)]),
        ("L", [(92, 102)]), ("C", [(94, 76), (86, 60), (94, 54)]), ("Z", []),
    ])
    trigger_d = path([("M", [(104, 49)]), ("C", [(110, 34), (136, 29), (164, 35)]), ("L", [(166, 45)])])
    A, B = (90.333, 120.0), (186.06, 187.0)
    patch_d = path([
        ("M", [A]), ("C", [(104, 98), (170, 96), B]), ("L", [(164, 238)]),
        ("C", [(154, 262), (132, 272), (110, 267)]), ("C", [(87, 262), (76, 240), (82, 210)]), ("Z", []),
    ])
    edge_d = path([("M", [A]), ("C", [(104, 98), (170, 96), B])])

    s.add("substrate", f'<path d="{trigger_d}" fill="{INK["surface"]}" stroke="{INK["secondary"]}" stroke-width="{fmt(EDGE)}" stroke-linejoin="round" />')
    s.add("substrate", f'<path d="{shell_d}" fill="{INK["paper"]}" stroke="none" />')
    s.add("substrate", f'<path d="{patch_d}" fill="url(#f1-grip-stipple)" stroke="none" />')
    s.add("substrate", f'<path d="{edge_d}" fill="none" stroke="{INK["blue"]}" stroke-width="{fmt(DETAIL)}" stroke-dasharray="2.5 2" />')
    s.add("contours", f'<path d="{shell_d}" fill="none" stroke="{INK["ink"]}" stroke-width="{fmt(SIL)}" stroke-linejoin="round" />')

    # Loupe target on the handle + exact tangent cone to the loupe
    c1, r1 = T(126, 184), 11.0
    R = 90.0
    Lx, Ly = hx + 171.0 + 46.0 + R, hy + 110.0
    for t1, t2 in outer_tangents(c1, r1, (Lx, Ly), R):
        _line(s, "contours", t1, t2, INK["blue"], DETAIL, ' stroke-dasharray="3 2.5"')
    s.add("contours", f'<circle cx="{fmt(c1[0])}" cy="{fmt(c1[1])}" r="{fmt(r1)}" fill="{INK["paper"]}" fill-opacity="0.55" '
                      f'stroke="{INK["blue"]}" stroke-width="{fmt(EDGE)}" />')
    s.add("contours", f'<circle cx="{fmt(c1[0])}" cy="{fmt(c1[1])}" r="1.5" fill="{INK["blue"]}" />')

    # Loupe disc
    s.add("cavity_interior", f'<circle cx="{fmt(Lx)}" cy="{fmt(Ly)}" r="{fmt(R + 4)}" fill="none" stroke="{INK["blue_shade"]}" stroke-width="{fmt(DETAIL)}" />')
    s.add("cavity_interior", f'<circle cx="{fmt(Lx)}" cy="{fmt(Ly)}" r="{fmt(R)}" fill="{INK["paper"]}" stroke="none" />')
    base = [
        ("triangle", -28, -62, -12), ("cross", 34, -60, 17), ("square", -58, -32, 14), ("triangle", 6, -34, 20),
        ("circle", -40, -4, 0), ("square", 20, -4, -16), ("cross", -58, 26, 11), ("circle", 4, 26, 0),
        ("circle", 64, 30, 0), ("cross", -4, 56, -9), ("triangle", 46, 54, 8),
    ]
    upper = [
        ("square", 4, -64, -10), ("circle", -26, -34, 0), ("triangle", 36, -32, -14), ("circle", 62, -30, 0),
        ("triangle", -70, -4, 18), ("cross", -10, -4, 14), ("cross", 50, -2, -12), ("square", -26, 26, 9),
        ("circle", 34, 26, 0), ("triangle", -34, 56, -18), ("square", 20, 58, 12),
    ]
    anchors = {}
    for kind, x, y, rot in base:
        p = glyph2d(s, "mid_relief", kind, Lx + x, Ly + y, 14.5, rot, INK["guide"], INK["surface"])
        anchors[("b", x, y)] = p
    for kind, x, y, rot in upper:
        p = glyph2d(s, "upper_relief", kind, Lx + x, Ly + y, 14.5, rot, INK["blue"], INK["blue_pale"])
        anchors[("u", x, y)] = p
    s.add("contours", f'<circle cx="{fmt(Lx)}" cy="{fmt(Ly)}" r="{fmt(R)}" fill="none" stroke="{INK["blue"]}" stroke-width="{fmt(SIL)}" />')

    # Headings + rail callouts
    s.heading(T(171, 0)[0], "rear ABS handle", tone="ink")
    s.heading(Lx, "under the loupe", tone="blue")
    s.set_rails(left=T(80, 0)[0] - 30.0, right=Lx + R + 30.0)
    s.callout(T(122, 80), "rear ABS shell", side="left", y=T(0, 80)[1], tone="ink")
    s.callout(T(106, 230), "~40,000 icons", side="left", y=T(0, 230)[1], tone="blue")
    s.callout(anchors[("u", 62, -30)], "30 µm tier", side="right", y=anchors[("u", 62, -30)][1], tone="blue")
    s.callout(anchors[("b", 64, 30)], "15 µm tier", side="right", y=anchors[("b", 64, 30)][1], tone="muted")

    s.auto_center()
    return s


# ==========================================================================
# FIG_002 — Exploded dual-tier wafer (tier L, object mode 30° isometric)
# ==========================================================================
def build_fig_02() -> SvgScene:
    s = SvgScene(0, 0, "f2", "Exploded 30-degree isometric slice of the DualSense grip: two stacked tiers of extruded "
                 "PlayStation symbols at 15 and 30 micrometres above the molded ABS shell.", tier="L")
    cam = IsoCamera(ox=340.0, oy=262.0, scale=31.0)
    W = 4.6
    slab_h = 0.42
    mid_z, top_z = exploded_z_levels(2, W, base_z=slab_h, clearance=0.73)

    # Explosion guides at the four corners (detail tier, behind everything)
    for cx, cy in [(0.0, 0.0), (W, 0.0), (0.0, W), (W, W)]:
        _line(s, "guides_back", cam.p(cx, cy, slab_h), cam.p(cx, cy, top_z), INK["guide"], DETAIL, ' stroke-dasharray="2.5 2.5"')

    # ABS shell substrate slab
    draw_iso_box(s, cam, 0.0, 0.0, 0.0, W, W, slab_h, palette="neutral", layer="substrate",
                 top_fill_override=f"url(#{s.prefix}-stipple-abs)")

    # 15 µm base tier (neutral)
    m_pts = [cam.p(0, 0, mid_z), cam.p(W, 0, mid_z), cam.p(W, W, mid_z), cam.p(0, W, mid_z)]
    _poly(s, "mid_relief", m_pts, INK["paper"], INK["guide"], EDGE, ' fill-opacity="0.86" stroke-dasharray="3 2.5"')
    tier1 = [
        ("circle", 1.05, 1.10, 0.86, 0), ("square", 2.85, 0.80, 0.88, 12), ("cross", 1.15, 2.55, 0.88, -10),
        ("triangle", 2.45, 2.20, 0.90, -16), ("square", 3.70, 2.35, 0.86, 18), ("circle", 2.20, 3.70, 0.86, 0),
        ("triangle", 3.65, 3.75, 0.88, -8),
    ]
    tier1.sort(key=lambda it: it[1] + it[2])
    for kind, x, y, sz, rot in tier1:
        draw_iso_symbol_relief(s, cam, kind, x, y, mid_z, 0.20, sz, rot, palette="neutral", layer="mid_relief")

    # 30 µm upper tier (cobalt)
    t_pts = [cam.p(0, 0, top_z), cam.p(W, 0, top_z), cam.p(W, W, top_z), cam.p(0, W, top_z)]
    _poly(s, "upper_relief", t_pts, INK["blue_pale"], INK["blue"], EDGE, ' fill-opacity="0.72" stroke-dasharray="3 2.5"')
    ov_kind, ov_x, ov_y, ov_sz = "circle", 3.0, 0.62, 0.86
    tier2 = [
        (ov_kind, ov_x, ov_y, ov_sz, 0), ("triangle", 1.30, 0.95, 0.88, 14), ("cross", 2.00, 1.95, 0.88, -12),
        ("square", 0.95, 3.05, 0.86, 10), ("cross", 2.75, 3.35, 0.86, 8), ("circle", 3.90, 3.40, 0.84, 0),
        ("triangle", 3.75, 1.95, 0.88, 20),
    ]
    tier2.sort(key=lambda it: it[1] + it[2])
    for kind, x, y, sz, rot in tier2:
        draw_iso_symbol_relief(s, cam, kind, x, y, top_z, 0.24, sz, rot, palette="blueprint", layer="upper_relief")

    # Stacking drop line: the top icon projects straight down onto the base-tier icon it overlaps
    _line(s, "contours", cam.p(ov_x, ov_y, top_z), cam.p(ov_x, ov_y, mid_z + 0.20), INK["blue"], DETAIL,
          f' stroke-dasharray="2 2" marker-end="url(#{s.prefix}-dot-blue)"')

    # Rails: tiers named at the wafer corners, overlap at the icon itself
    s.set_rails(left=cam.p(0, W, 0)[0] - 28.0, right=cam.p(W, 0, 0)[0] + 28.0)
    r_out = ov_sz * 0.5
    p_ov = cam.p(ov_x + r_out / math.sqrt(2), ov_y - r_out / math.sqrt(2), top_z + 0.24)
    p_top = cam.p(W, 0, top_z)
    s.callout(p_ov, "stacked overlap", side="right", y=p_ov[1], tone="blue")
    s.callout(p_top, "30 µm upper tier", side="right", y=p_top[1], tone="blue")
    p_mid = cam.p(0, W, mid_z)
    s.callout(p_mid, "15 µm base tier", side="left", y=p_mid[1], tone="ink")
    p_sub = cam.p(0, W, slab_h * 0.5)
    s.callout(p_sub, "ABS shell substrate", side="left", y=p_sub[1], tone="muted")

    s.auto_center()
    return s


# ==========================================================================
# FIG_003 — True-proportion section vs. human hair (tier S, measurement mode)
# ==========================================================================
def build_fig_03() -> SvgScene:
    s = SvgScene(0, 0, "f3", "True-scale orthographic section: 15 and 30 micrometre DualSense icons next to a "
                 "70 micrometre human hair resting on the same datum.", tier="S")
    k = 2.0                       # px per µm (x and y identical: true 1:1 proportion)
    y0 = 180.0
    y15, y30 = y0 - 15 * k, y0 - 30 * k
    taper = 1.6                   # programmed draft on the icon walls

    draw_baseline(s, 128.0, 578.0, y0)
    s.add("substrate", f'<rect x="128" y="{fmt(y0)}" width="450" height="12" fill="url(#{s.prefix}-stipple-abs)" stroke="none" />')

    # 15 µm single base-tier icon
    bx0, bx1 = 150.0, 206.0
    _poly(s, "mid_relief", [(bx0, y0), (bx0 + taper, y15), (bx1 - taper, y15), (bx1, y0)], NEU["left"], INK["ink"], SIL)
    # 15 µm + 30 µm stacked icon
    sx0, sx1 = 266.0, 346.0
    cx0, cx1 = 286.0, 326.0
    _poly(s, "mid_relief", [(sx0, y0), (sx0 + taper, y15), (sx1 - taper, y15), (sx1, y0)], NEU["left"], INK["ink"], SIL)
    _poly(s, "upper_relief", [(cx0, y15), (cx0 + taper, y30), (cx1 - taper, y30), (cx1, y15)], BLUE["left"], INK["blue"], SIL)

    # Ø 70 µm hair (shared canonical component)
    hcx = 492.0
    _, hcy, hr = draw_hair_section(s, hcx, y0, 70 * k)

    # Dimensions (measurement grammar)
    s.dimension((bx0, y0), (bx0, y15), "15 µm", offset=12, tone="muted")
    s.dimension((cx0 + taper, y0), (cx0 + taper, y30), "30 µm", offset=(cx0 + taper - sx0) + 12, tone="blue")
    s.dimension((hcx, y0), (hcx, y0 - 70 * k), "Ø 70 µm", offset=hr + 14, tone="muted")

    # Rail callouts — identical grammar for both icons and the hair
    s.set_rails(left=120.0, right=hcx + hr + 26.0)
    s.callout(((bx0 + bx1) / 2 + 6, y15), "base tier", side="left", y=y15 - 22, tone="muted")
    s.callout((cx1 - taper - 3, y30), "stacked icon", side="left", y=y30 - 50, tone="blue")
    s.callout((hcx + hr, hcy), "human hair", side="right", y=hcy, tone="ink")

    s.auto_center()
    return s


# ==========================================================================
# FIG_004 — Planar resist film vs. 5-axis conformal UV (tier S, object mode)
# ==========================================================================
def _saddle_z(u: float, v: float) -> float:
    du, dv = (u - 2.0) / 2.0, (v - 2.0) / 2.0
    return 1.5 - 0.8 * du * du - 0.45 * dv * dv


def _surface_normal(fn: Callable[[float, float], float], u: float, v: float) -> Tuple[float, float, float]:
    e = 0.01
    du = (fn(u + e, v) - fn(u - e, v)) / (2 * e)
    dv = (fn(u, v + e) - fn(u, v - e)) / (2 * e)
    n = (-du, -dv, 1.0)
    ln = math.sqrt(sum(c * c for c in n))
    return (n[0] / ln, n[1] / ln, n[2] / ln)


def _glyph_extreme(s: SvgScene, start: int, side: str) -> Pt:
    """Left- or right-most point among the polygons/lines added to a layer since `start` (used for anchors)."""
    import re
    best: Pt | None = None
    for markup in s.layers["mid_relief"][start:]:
        nums = [float(n) for n in re.findall(r'(?:points|x1|y1|x2|y2)="([^"]*)"', markup) for n in re.findall(r"[-\d.]+", n)]
        pts = list(zip(nums[0::2], nums[1::2]))
        for p in pts:
            if best is None or (p[0] < best[0] if side == "left" else p[0] > best[0]):
                best = p
    assert best is not None
    return best


def build_fig_04() -> SvgScene:
    s = SvgScene(0, 0, "f4", "Two isometric compound-curved steel mold saddles: a flat 2D resist film projected straight down "
                 "stretches icons on the flanks and leaves a seam, while 5-axis conformal UV mapping keeps the laser "
                 "perpendicular to the surface and every icon 1:1.", tier="S")
    sc = 26.0
    gap = 210.0
    xl, xr = 340.0 - gap / 2, 340.0 + gap / 2
    oy = 112.0
    fz = _saddle_z

    # ----- LEFT: flat film projected straight down (planar) -----
    cam_l = IsoCamera(ox=xl, oy=oy, scale=sc)
    draw_compound_saddle(s, cam_l, fz, (0.0, 4.0), (0.0, 4.0), u_steps=16, v_steps=14, thickness=0.5, halftone_shadow=True)
    z_film = 3.0
    film = [cam_l.p(0.4, 0.5, z_film), cam_l.p(3.6, 0.5, z_film), cam_l.p(3.6, 3.5, z_film), cam_l.p(0.4, 3.5, z_film)]
    _poly(s, "upper_relief", film, INK["paper"], INK["secondary"], EDGE, ' fill-opacity="0.78"')
    planar_set = [("circle", 2.0, 2.0, "ok"), ("square", 0.78, 2.3, "bad"), ("circle", 3.4, 1.45, "bad"), ("triangle", 2.35, 3.4, "bad")]
    stretched_anchor: Pt | None = None
    for kind, gu, gv, q in planar_set:
        # projection ray from the flat film down to the curved steel
        _line(s, "beam_or_flow", cam_l.p(gu, gv, z_film), cam_l.p(gu, gv, fz(gu, gv)), INK["guide"], DETAIL, ' stroke-dasharray="2 2"')
        project_glyph_on_surface(s, cam_l, lambda _u, _v: z_film, kind, gu, gv, 0.22, mode="conformal",
                                 stroke=INK["secondary"], stroke_width=EDGE, layer="upper_relief")
        start = len(s.layers["mid_relief"])
        col, fill = (INK["blue"], INK["blue_pale"]) if q == "ok" else (INK["defect"], INK["defect_wash"])
        project_glyph_on_surface(s, cam_l, fz, kind, gu, gv, 0.23, mode="planar", stroke=col, stroke_width=EDGE,
                                 fill=fill, layer="mid_relief")
        if kind == "square":
            stretched_anchor = _glyph_extreme(s, start, "left")
    # film seam discontinuity (on the surface, clear of every glyph)
    seam_u = 1.3
    seam = [cam_l.p(seam_u, v, fz(seam_u, v) + 0.02) for v in [0.3 + 0.2 * i for i in range(18)]]
    _pline(s, "contours", seam, INK["defect"], EDGE, ' stroke-dasharray="3 2"')

    # ----- RIGHT: 5-axis conformal UV + tilted laser head -----
    cam_r = IsoCamera(ox=xr, oy=oy, scale=sc)
    draw_compound_saddle(s, cam_r, fz, (0.0, 4.0), (0.0, 4.0), u_steps=16, v_steps=14, thickness=0.5,
                         show_uv_grid=True, uv_tint=INK["rule_strong"], halftone_shadow=True)
    conformal = [("triangle", 1.0, 1.25), ("square", 1.55, 0.55), ("circle", 2.0, 2.0), ("cross", 0.9, 2.7),
                 ("circle", 3.1, 2.6), ("triangle", 2.25, 3.4), ("square", 3.35, 0.95)]
    icon_anchor: Pt | None = None
    for kind, gu, gv in conformal:
        start = len(s.layers["mid_relief"])
        project_glyph_on_surface(s, cam_r, fz, kind, gu, gv, 0.22, mode="conformal", stroke=INK["blue"],
                                 stroke_width=EDGE, fill=INK["blue_pale"], layer="mid_relief")
        if (gu, gv) == (3.35, 0.95):
            icon_anchor = _glyph_extreme(s, start, "right")

    # Laser head along the exact surface normal at the target glyph (u, v) = (3.1, 2.6)
    ut, vt = 3.1, 2.6
    n = _surface_normal(fz, ut, vt)
    zt = fz(ut, vt) + 0.02
    p_hit = cam_r.p(ut, vt, zt)
    p_noz = cam_r.p(ut + n[0] * 1.35, vt + n[1] * 1.35, zt + n[2] * 1.35)
    p_head = cam_r.p(ut + n[0] * 1.95, vt + n[1] * 1.95, zt + n[2] * 1.95)
    _line(s, "beam_or_flow", p_noz, p_hit, INK["blue"], EDGE)
    s.add("beam_or_flow", f'<circle cx="{fmt(p_hit[0])}" cy="{fmt(p_hit[1])}" r="2" fill="{INK["blue"]}" />')
    ang = math.atan2(p_hit[1] - p_noz[1], p_hit[0] - p_noz[0])
    ax, ay = math.cos(ang), math.sin(ang)      # beam axis (towards the surface)
    px_, py_ = -ay, ax                         # perpendicular

    def hp(along: float, across: float) -> Pt:
        return (p_head[0] + ax * along + px_ * across, p_head[1] + ay * along + py_ * across)

    body = [hp(-11, -9), hp(-11, 9), hp(8, 9), hp(8, -9)]
    nozzle = [hp(8, -4.5), hp(8, 4.5), hp(p_noz_dist := math.hypot(p_noz[0] - p_head[0], p_noz[1] - p_head[1]), 1.6),
              hp(p_noz_dist, -1.6)]
    _poly(s, "upper_relief", nozzle, BLUE["left"], INK["blue"], EDGE)
    _poly(s, "upper_relief", body, BLUE["top"], INK["blue"], SIL)
    head_anchor = max(body, key=lambda p: p[0])

    # Ghost normals elsewhere: the beam stays at 90° to the steel everywhere
    for gu, gv in [(2.0, 2.0), (0.9, 2.7)]:
        g = _surface_normal(fz, gu, gv)
        a = cam_r.p(gu, gv, fz(gu, gv) + 0.02)
        b = cam_r.p(gu + g[0] * 0.75, gv + g[1] * 0.75, fz(gu, gv) + g[2] * 0.75)
        _line(s, "beam_or_flow", a, b, INK["blue"], DETAIL, f' stroke-dasharray="2 1.6" marker-end="url(#{s.prefix}-arr-blue)"')

    # Headings + rails
    s.heading(xl, "2D planar resist film", tone="ink")
    s.heading(xr, "5-axis conformal UV", tone="blue")
    half = 4 * 0.866 * sc
    s.set_rails(left=xl - half - 26.0, right=xr + half + 26.0)
    p_film = film[3]
    s.callout(p_film, "flat film", side="left", y=p_film[1], tone="muted")
    assert stretched_anchor is not None
    s.callout(stretched_anchor, "stretched icons", side="left", y=stretched_anchor[1], tone="defect")
    p_seam = cam_l.p(seam_u, 3.35, fz(seam_u, 3.35) + 0.02)
    s.callout(p_seam, "film seam", side="left", y=max(p_seam[1], stretched_anchor[1] + 22), tone="defect")
    s.callout(head_anchor, "5-axis head", side="right", y=head_anchor[1], tone="blue")
    assert icon_anchor is not None
    s.callout(icon_anchor, "1:1 icons", side="right", y=max(icon_anchor[1], head_anchor[1] + 22), tone="blue")

    s.auto_center(pad_y=14.0)
    return s


# ==========================================================================
# FIG_005 — Acid undercut vs. pulsed laser ablation (tier S, object mode, mirrored cutaways)
# ==========================================================================
def _cut_block(
    s: SvgScene,
    cam: IsoCamera,
    *,
    mirror: bool,
    W: float,
    D: float,
    H: float,
    profile: Sequence[Tuple[float, float]],
    recess: float,
    tone: str,
    open_top: Tuple[float, float],
    hatch: str,
) -> Callable[[float, float, float], Pt]:
    """Steel block with its cavity cut by the section plane y = D (local frame).

    `mirror=True` swaps world x/y so the section face appears on the right-front side (screen mirror image).
    Single silhouette + creases + one section profile — no duplicated outline on any edge.
    """

    def P(x: float, y: float, z: float) -> Pt:
        return cam.p(y, x, z) if mirror else cam.p(x, y, z)

    side_fill = STEEL["left"] if mirror else STEEL["right"]
    xa, xb = open_top
    yb = D - recess
    # top face with the cavity opening notched out
    top = [P(0, 0, H), P(W, 0, H), P(W, D, H), P(xb, D, H), P(xb, yb, H), P(xa, yb, H), P(xa, D, H), P(0, D, H)]
    _face(s, "substrate", top, STEEL["top"])
    # solid side face (x = W local)
    _face(s, "substrate", [P(W, 0, H), P(W, D, H), P(W, D, 0), P(W, 0, 0)], side_fill)

    # cavity interior: back wall, floors and the visible (+x facing) walls
    wall_fill = BLUE["right"] if tone == "blue" else DEF["left"]
    floor_fill = BLUE["top"] if tone == "blue" else DEF["top"]
    back = [P(x, yb, z) for x, z in profile]
    _face(s, "cavity_interior", back, wall_fill)
    for (xa_, za), (xb_, zb) in zip(profile, profile[1:]):
        quad = [P(xa_, D, za), P(xb_, D, zb), P(xb_, yb, zb), P(xa_, yb, za)]
        if abs(za - zb) < 1e-6:
            _face(s, "cavity_interior", quad, floor_fill)
        elif (zb - za) * (xb_ - xa_) < 0 or xb_ < xa_:
            _face(s, "cavity_interior", quad, wall_fill)
    crease_col = INK["blue"] if tone == "blue" else INK["defect"]
    _pline(s, "cavity_interior", back, crease_col, DETAIL, ' stroke-opacity="0.6"')
    for x, z in profile:
        _line(s, "cavity_interior", P(x, D, z), P(x, yb, z), crease_col, DETAIL, ' stroke-opacity="0.45"')

    # front section face with the profile carved out (hatch, strokeless)
    sec = [P(0, D, H)] + [P(x, D, z) for x, z in profile] + [P(W, D, H), P(W, D, 0), P(0, D, 0)]
    s.add("front_cut", f'<polygon points="{pts_str(sec)}" fill="url(#{hatch})" stroke="none" />')

    # creases (edge tier) and one continuous silhouette (sil tier)
    ink2 = INK["secondary"]
    _line(s, "contours", P(W, D, H), P(W, D, 0), ink2, EDGE)
    _line(s, "contours", P(W, D, H), P(W, 0, H), ink2, EDGE)
    _line(s, "contours", P(0, D, H), P(profile[0][0], D, H), ink2, EDGE)
    _line(s, "contours", P(profile[-1][0], D, H), P(W, D, H), ink2, EDGE)
    _pline(s, "contours", [P(xa, D, H), P(xa, yb, H), P(xb, yb, H), P(xb, D, H)], ink2, DETAIL)
    sil = [P(0, 0, H), P(W, 0, H), P(W, 0, 0), P(W, D, 0), P(0, D, 0), P(0, D, H)]
    _poly(s, "contours", sil, "none", INK["ink"], SIL)
    return P


def build_fig_05() -> SvgScene:
    s = SvgScene(0, 0, "f5", "Mirrored isometric cutaways through hardened tool steel: acid etching undercuts sideways beneath "
                 "the resist mask, while maskless pulsed laser ablation sculpts a crisp 15 µm shelf and 30 µm pocket.",
                 tier="S")
    sc = 31.0
    W, D, H = 3.4, 2.4, 1.5
    gap = 218.0
    xl, xr = 340.0 - gap / 2, 340.0 + gap / 2
    oy = 92.0
    hatch = f"{s.prefix}-hatch-steel"

    # ----- LEFT: chemical etch (isotropic quarter-circle undercut under the mask edges) -----
    cam_l = IsoCamera(ox=xl, oy=oy, scale=sc)
    xa, xb, d = 1.25, 2.15, 0.62
    bowl: List[Tuple[float, float]] = []
    for i in range(9):
        a = math.radians(180 + 90 * i / 8)
        bowl.append((xa + d * math.cos(a), H + d * math.sin(a)))
    for i in range(9):
        a = math.radians(270 + 90 * i / 8)
        bowl.append((xb + d * math.cos(a), H + d * math.sin(a)))
    Pl = _cut_block(s, cam_l, mirror=False, W=W, D=D, H=H, profile=bowl, recess=D, tone="defect",
                    open_top=(xa - d, xb + d), hatch=hatch)
    _pline(s, "contours", [Pl(xa, D, H), Pl(xa, D, H - d), Pl(xb, D, H - d), Pl(xb, D, H)], INK["blue"], DETAIL, ' stroke-dasharray="2.5 2"')
    _pline(s, "contours", [Pl(x, D, z) for x, z in bowl], INK["defect"], SIL)
    mask_t = 0.12
    draw_iso_box(s, cam_l, 0.0, 0.0, H, xa, D, mask_t, palette="resist", layer="upper_relief")
    draw_iso_box(s, cam_l, xb, 0.0, H, W - xb, D, mask_t, palette="resist", layer="upper_relief")

    # ----- RIGHT: pulsed laser ablation (mirrored block, stepped 15 µm shelf + 30 µm pocket) -----
    cam_r = IsoCamera(ox=xr, oy=oy, scale=sc)
    d1, d2, tp = 0.4, 0.8, 0.04
    steps = [(1.0, H), (1.0 + tp, H - d1), (1.45, H - d1), (1.45 + tp, H - d2), (1.95 - tp, H - d2),
             (1.95, H - d1), (2.4 - tp, H - d1), (2.4, H)]
    recess = 1.2
    Pr = _cut_block(s, cam_r, mirror=True, W=W, D=D, H=H, profile=steps, recess=recess, tone="blue",
                    open_top=(1.0, 2.4), hatch=hatch)
    # 3–5 µm pass strata on the back wall
    for dz, x0_, x1_ in [(0.13, 1.0, 2.4), (0.27, 1.02, 2.38), (0.53, 1.46, 1.94), (0.67, 1.47, 1.93)]:
        _line(s, "cavity_interior", Pr(x0_ + 0.03, D - recess, H - dz), Pr(x1_ - 0.03, D - recess, H - dz), INK["blue"], DETAIL, ' stroke-dasharray="2 1.6"')
    _pline(s, "contours", [Pr(x, D, z) for x, z in steps], INK["blue"], SIL)
    # focusing lens + beam into the 30 µm pocket floor
    lc = Pr(1.7, D - recess / 2, H + 1.45)
    hit = Pr(1.7, D - recess / 2, H - d2)
    s.add("beam_or_flow", f'<polygon points="{fmt(lc[0] - 16)},{fmt(lc[1] + 3)} {fmt(lc[0] + 16)},{fmt(lc[1] + 3)} '
                          f'{fmt(hit[0] + 2)},{fmt(hit[1])} {fmt(hit[0] - 2)},{fmt(hit[1])}" fill="{INK["blue"]}" fill-opacity="0.08" stroke="none" />')
    _line(s, "beam_or_flow", (lc[0], lc[1] + 3), hit, INK["blue"], EDGE)
    s.add("beam_or_flow", f'<circle cx="{fmt(hit[0])}" cy="{fmt(hit[1])}" r="2" fill="{INK["blue"]}" />')
    lw = 24.0
    s.add("upper_relief", f'<path d="M {fmt(lc[0] - lw)},{fmt(lc[1])} Q {fmt(lc[0])},{fmt(lc[1] - 8)} {fmt(lc[0] + lw)},{fmt(lc[1])} '
                          f'Q {fmt(lc[0])},{fmt(lc[1] + 8)} {fmt(lc[0] - lw)},{fmt(lc[1])} Z" fill="{INK["blue_pale"]}" '
                          f'stroke="{INK["blue"]}" stroke-width="{fmt(EDGE)}" />')

    # Headings + rails (mirror-symmetric)
    s.heading(xl + (W - D) * 0.866 * sc / 2, "chemical etching", tone="ink")
    s.heading(xr - (W - D) * 0.866 * sc / 2, "pulsed laser ablation", tone="blue")
    s.set_rails(left=xl - D * 0.866 * sc - 26.0, right=xr + D * 0.866 * sc + 26.0)
    p_mask = cam_l.p(0.0, D, H + mask_t / 2)
    s.callout(p_mask, "resist mask", side="left", y=p_mask[1], tone="ink")
    a = math.radians(215)
    p_uc = Pl(xa + d * math.cos(a), D, H + d * math.sin(a))
    s.callout(p_uc, "sideways undercut", side="left", y=max(p_uc[1], p_mask[1] + 22), tone="defect")
    p_lens = (lc[0] + lw, lc[1])
    s.callout(p_lens, "pulsed laser", side="right", y=p_lens[1], tone="blue", note="3–5 µm / pass")
    p_pk = Pr(1.45 + tp / 2, D, H - (d1 + d2) / 2)
    s.callout(p_pk, "15 + 30 µm steps", side="right", y=max(p_pk[1], p_lens[1] + 38), tone="blue")

    s.auto_center(pad_y=14.0)
    return s


# ==========================================================================
# FIG_006 — Interactive 2.5D oblique molding & release (tier M)
# Geometry for every state is written into data-* attributes; fig-06-molding-sim.js only swaps them.
# ==========================================================================
F6_X0 = 150.0
F6_SX = 0.88
F6_DX, F6_DY = 14.0, -11.0
F6_MAX_LIFT = 44
F6_DEFAULT_T = 0.88


def _f6x(xo: float) -> float:
    return F6_X0 + (xo - 54.0) * F6_SX


def _f6_profile(raw: Sequence[Tuple[float, float]]) -> List[Pt]:
    return [(_f6x(x), y) for x, y in raw]


F6_ENG = _f6_profile([(54, 184), (134, 184), (139, 160), (204, 160), (209, 184), (278, 184), (283, 160), (312, 160),
                      (317, 136), (369, 136), (374, 160), (403, 160), (408, 184), (476, 184), (481, 160), (546, 160),
                      (551, 184), (606, 184)])
F6_ZERO = _f6_profile([(54, 184), (136.5, 184), (136.5, 160), (206.5, 160), (206.5, 184), (280.5, 184), (280.5, 160),
                       (314.5, 160), (314.5, 136), (371.5, 136), (371.5, 160), (405.5, 160), (405.5, 184), (478.5, 184),
                       (478.5, 160), (548.5, 160), (548.5, 184), (606, 184)])
F6_DRAG = _f6_profile([(54, 184), (136.5, 184), (134.5, 166), (141, 162), (200, 162), (208.5, 167), (206.5, 184),
                       (280.5, 184), (278.5, 166), (285, 162), (312, 161), (316.5, 139), (368, 137), (373.5, 142),
                       (371.5, 160), (407.5, 165), (405.5, 184), (478.5, 184), (476.5, 166), (483, 162), (543, 162),
                       (550.5, 167), (548.5, 184), (606, 184)])


def _d(pts: Sequence[Pt], close: bool = True) -> str:
    return "M " + " L ".join(f"{fmt(x)},{fmt(y)}" for x, y in pts) + (" Z" if close else "")


def _cavity_runs(profile: Sequence[Pt]) -> str:
    """Accent path over the three relief features only (skips the flat deck between them)."""
    runs, cur = [], []
    for a, b in zip(profile, profile[1:]):
        if abs(a[1] - 184) < 0.01 and abs(b[1] - 184) < 0.01:
            if cur:
                runs.append(cur)
                cur = []
            continue
        if not cur:
            cur = [a]
        cur.append(b)
    if cur:
        runs.append(cur)
    return " ".join(_d(r, close=False) for r in runs)


def _f6_rim(profile: Sequence[Pt]) -> str:
    polys = oblique_extrude_path(profile, F6_DX, F6_DY, top_fill=BLUE["top"], side_fill=BLUE["left"],
                                 crease=BLUE["crease"], crease_w=EDGE)
    out = []
    for p in polys:
        face = "top" if f'fill="{BLUE["top"]}"' in p else "side"
        out.append(p.replace("<polygon ", f'<polygon data-face="{face}" ', 1))
    return "".join(out)


def build_fig_06() -> SvgScene:
    s = SvgScene(0, 0, "f6", "Interactive 2.5D oblique cutaway of injection molding: molten ABS fills the laser-carved 15 and "
                 "30 micrometre steel relief, solidifies, and releases cleanly with a 3 degree draft — or drags with 0 degrees.",
                 tier="M")
    X0, X1 = _f6x(54), _f6x(606)
    dx, dy = F6_DX, F6_DY
    s.add_def(
        f'<pattern id="{s.prefix}-molten" width="7" height="7" patternUnits="userSpaceOnUse">'
        f'<rect width="7" height="7" fill="{DEF["top"]}" />'
        f'<circle cx="2" cy="2" r="0.6" fill="{INK["defect"]}" opacity="0.35" />'
        f'<circle cx="5.2" cy="5.2" r="0.55" fill="{INK["defect"]}" opacity="0.28" /></pattern>'
    )
    full_w = X1 + dx - X0 + 2
    s.add_def(f'<clipPath id="{s.prefix}-flow-clip"><rect id="f6-flow-rect" x="{fmt(X0 - 1)}" y="118" width="{fmt(full_w)}" '
              f'height="108" data-full-width="{fmt(full_w)}" data-min-width="18" /></clipPath>')

    # Lower core plate (static)
    _poly(s, "substrate", [(X1, 224), (X1 + dx, 224 + dy), (X1 + dx, 242 + dy), (X1, 242)], NEU["right"], INK["secondary"], EDGE)
    s.add("substrate", f'<rect x="{fmt(X0)}" y="224" width="{fmt(X1 - X0)}" height="18" fill="{NEU["left"]}" '
                       f'stroke="{INK["ink"]}" stroke-width="{fmt(SIL)}" />')

    # Molded ABS (clipped by the flow front)
    eng_front = [(X0, 224)] + F6_ENG + [(X1, 224)]
    zero_front = [(X0, 224)] + F6_ZERO + [(X1, 224)]
    drag_front = [(X0, 224)] + F6_DRAG + [(X1, 224)]
    s.add(
        "mid_relief",
        f'<g id="f6-polymer-group" clip-path="url(#{s.prefix}-flow-clip)">'
        f'<g id="f6-rim-eng">{_f6_rim(F6_ENG)}</g>'
        f'<g id="f6-rim-zero" display="none">{_f6_rim(F6_ZERO)}</g>'
        f'<polygon id="f6-polymer-right" points="{pts_str([(X1, 184), (X1 + dx, 184 + dy), (X1 + dx, 224 + dy), (X1, 224)])}" '
        f'fill="{BLUE["right"]}" stroke="{INK["blue"]}" stroke-width="{fmt(EDGE)}" stroke-linejoin="round" />'
        f'<path id="f6-polymer-front" d="{_d(eng_front)}" data-d-eng="{_d(eng_front)}" data-d-zero="{_d(zero_front)}" '
        f'data-d-drag="{_d(drag_front)}" fill="url(#{s.prefix}-stipple-abs)" stroke="{INK["blue"]}" '
        f'stroke-width="{fmt(SIL)}" stroke-linejoin="round" />'
        "</g>",
    )

    # Upper laser-carved steel die (moves with the lift)
    def mold_front(profile: Sequence[Pt]) -> str:
        return _d([(X0, 82), (X1, 82), (X1, 184)] + list(reversed(profile)))

    lift0 = round((F6_DEFAULT_T - 0.65) / 0.35 * F6_MAX_LIFT)
    s.add(
        "upper_relief",
        f'<g id="f6-upper-mold" transform="translate(0, -{lift0})" data-max-lift="{F6_MAX_LIFT}">'
        f'<polygon points="{pts_str([(X0, 82), (X0 + dx, 82 + dy), (X1 + dx, 82 + dy), (X1, 82)])}" fill="{STEEL["top"]}" '
        f'stroke="{INK["secondary"]}" stroke-width="{fmt(EDGE)}" stroke-linejoin="round" />'
        f'<polygon points="{pts_str([(X1, 82), (X1 + dx, 82 + dy), (X1 + dx, 184 + dy), (X1, 184)])}" fill="{STEEL["right"]}" '
        f'stroke="{INK["secondary"]}" stroke-width="{fmt(EDGE)}" stroke-linejoin="round" />'
        f'<path id="f6-mold-front" d="{mold_front(F6_ENG)}" data-d-eng="{mold_front(F6_ENG)}" data-d-zero="{mold_front(F6_ZERO)}" '
        f'fill="url(#{s.prefix}-hatch-steel)" stroke="{INK["ink"]}" stroke-width="{fmt(SIL)}" stroke-linejoin="round" />'
        f'<path id="f6-mold-accent" d="{_cavity_runs(F6_ENG)}" data-d-eng="{_cavity_runs(F6_ENG)}" '
        f'data-d-zero="{_cavity_runs(F6_ZERO)}" fill="none" stroke="{INK["blue"]}" stroke-width="{fmt(SIL)}" stroke-linejoin="round" />'
        "</g>",
    )

    # State overlays (shown/hidden by the JS; never contain text)
    sprue_x = _f6x(96)
    release_x = [_f6x(94), _f6x(244), _f6x(442), _f6x(580)]
    drag_x = [p[0] for p in F6_ZERO if True]
    walls = sorted({x for (x, y), (x2, y2) in zip(F6_ZERO, F6_ZERO[1:]) if abs(x - x2) < 0.01})
    del drag_x
    s.add(
        "beam_or_flow",
        f'<g id="f6-inject-overlay" display="none">'
        f'<line x1="{fmt(sprue_x)}" y1="44" x2="{fmt(sprue_x)}" y2="66" stroke="{INK["defect"]}" stroke-width="{fmt(EDGE)}" '
        f'marker-end="url(#{s.prefix}-arr-defect)" />'
        f'<line x1="{fmt(sprue_x + 14)}" y1="44" x2="{fmt(sprue_x + 14)}" y2="66" stroke="{INK["defect"]}" stroke-width="{fmt(EDGE)}" '
        f'marker-end="url(#{s.prefix}-arr-defect)" /></g>'
        f'<g id="f6-release-overlay">'
        + "".join(f'<line x1="{fmt(x)}" y1="181" x2="{fmt(x)}" y2="163" stroke="{INK["blue"]}" stroke-width="{fmt(EDGE)}" '
                  f'marker-end="url(#{s.prefix}-arr-blue)" />' for x in release_x)
        + "</g>"
        f'<g id="f6-drag-overlay" display="none">'
        + "".join(f'<line x1="{fmt(x)}" y1="{fmt(y_top)}" x2="{fmt(x)}" y2="{fmt(y_bot)}" stroke="{INK["defect"]}" '
                  f'stroke-width="{fmt(EDGE)}" stroke-dasharray="2.5 2" />'
                  for x, y_top, y_bot in _f6_wall_spans(F6_ZERO))
        + "</g>",
    )
    del walls

    # Rail callouts (static anchors that stay on their part in every state)
    s.set_rails(left=X0 - 20.0)
    s.callout((X0, 112), "steel die", side="left", y=112, tone="ink")
    s.callout((X0, 204), "ABS shell", side="left", y=204, tone="blue")
    s.callout((X0, 233), "core plate", side="left", y=233, tone="muted")

    # Heading lane: static title (left) + live phase readout (right)
    x_left = X0 - 20.0 - len("core plate") * 11 * 0.62
    x_right = X1 + F6_DX
    s.heading(x_left, "injection molding · section", anchor="start")
    s.headings.append(
        f'<text id="f6-state-lbl" x="{fmt(x_right)}" y="22" text-anchor="end" class="ms-lbl-blue" '
        f'data-role="heading">3° draft · clean release</text>'
    )
    s.heading_boxes.append(s._text_box(x_right, 22, "phase 01 · molten ABS injection", "end"))

    s.auto_center(pad_y=14.0)
    return s


def _f6_wall_spans(profile: Sequence[Pt]) -> List[Tuple[float, float, float]]:
    out = []
    for (x, y), (x2, y2) in zip(profile, profile[1:]):
        if abs(x - x2) < 0.01:
            out.append((x, min(y, y2), max(y, y2)))
    return out


# --------------------------------------------------------------------------- main
def main() -> int:
    builders = [
        ("fig-01-handle-loupe.svg", build_fig_01),
        ("fig-02-exploded-wafer.svg", build_fig_02),
        ("fig-03-hair-scale.svg", build_fig_03),
        ("fig-04-curved-saddle.svg", build_fig_04),
        ("fig-05-etch-vs-laser.svg", build_fig_05),
        ("fig-06-molding-sim.svg", build_fig_06),
    ]
    all_issues: List[str] = []
    for fname, fn in builders:
        try:
            scene = fn()
        except ValueError as exc:  # tier-fit / rail-corridor errors raised by the engine
            print(f"FAILED {fname}: {exc}")
            all_issues.append(f"{fname}: {exc}")
            continue
        issues = scene.check_label_overlaps()
        bound_errs, bound_warns = scene.check_bounds()
        issues.extend(bound_errs)
        issues.extend(f"[warning] {w}" for w in bound_warns)
        min_x, min_y, max_x, max_y = scene.compute_bounds()
        margins = f"L={min_x:.0f} R={scene.width - max_x:.0f} T={min_y:.0f} B={scene.height - max_y:.0f}"
        extra = 'id="fig-06-svg"' if fname == "fig-06-molding-sim.svg" else ""
        (OUT_DIR / fname).write_text(scene.render(extra_svg_attrs=extra), encoding="utf-8")
        status = "OK" if not issues else f"FAIL ({len(issues)})"
        print(f"Generated {fname} (tier {scene.tier} {scene.width}x{scene.height}, {len(scene.label_boxes)} labels, "
              f"{len(scene.callouts)} callouts, {margins}) -> {status}")
        for iss in issues:
            print("  [ERROR]", iss)
            all_issues.append(f"{fname}: {iss}")

    if all_issues:
        print(f"Found {len(all_issues)} layout/bounds issue(s).", file=sys.stderr)
        return 1
    print("All figures generated — 0 layout issues.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
