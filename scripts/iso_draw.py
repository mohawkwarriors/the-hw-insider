#!/usr/bin/env python3
"""
Blueprint Explainer Kit (v4) — Layer-Safe 3D Isometric & 2.5D Oblique SVG Engine
Designed for Making Software-grade technical illustrations:
  - Explicit semantic z-layers (zero painter's-algorithm Z-fighting on concave/intersecting parts)
  - Separated strokeless 3-plane face shading + Tier-2 internal creases + Tier-1 outer silhouette
  - Analytic convex decomposition for extruded 3D PlayStation micro-symbols (△ ○ × □)
  - True 3D compound-curvature surface projection (planar distortion vs. conformal tangent UV)
  - 2.5D front-orthographic oblique architectural cutaways
  - Built-in label bounding-box overlap linter
"""

from __future__ import annotations

import html
import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Dict, List, Sequence, Tuple

COS30 = math.cos(math.radians(30.0))  # 0.8660254037844387
SIN30 = 0.5

# ==========================================================================
# v4 Figure System Tokens — single source of truth, enforced by scripts/figure_lint.py
# ==========================================================================
# Stroke tiers (viewBox units). Raw stroke-width literals outside these values fail the lint,
# except same-colour "seam" bleeds (stroke == fill) used to hide anti-alias gaps between faces.
STROKE: Dict[str, float] = {
    "sil": 1.25,     # Tier 1: primary object silhouettes / section outlines
    "edge": 0.75,    # Tier 2: creases, secondary objects, small glyphs, dimension lines
    "detail": 0.5,   # Tier 3: hatch, UV grids, hidden/dashed construction lines
    "leader": 0.6,   # Callout leaders (always with a 2px anchor dot)
    "accent": 2.5,   # Contact-zone / highlight bars only
}
SEAM_WIDTH = 0.3

# Cool-neutral ink palette (mirrors styles/tokens.css). No warm greys anywhere.
INK: Dict[str, str] = {
    "ink": "#11141a",
    "body": "#272c36",
    "secondary": "#565e6d",
    "muted": "#687080",
    "guide": "#94a3b8",
    "rule_strong": "#cfd5e2",
    "rule": "#e5e8ef",
    "surface": "#f4f6f9",
    "surface_lo": "#eef1f5",
    "paper": "#ffffff",
    "blue": "#2563eb",
    "blue_deep": "#1d4ed8",
    "blue_pale": "#f2f7ff",
    "blue_wash": "#ddebfd",
    "blue_shade": "#c2dbfd",
    "defect": "#b93815",
    "defect_wash": "#fff4ed",
}

# Canvas tiers: every figure is 680 wide and one of three fixed heights.
CANVAS_W = 680
CANVAS_TIERS: Dict[str, int] = {"S": 240, "M": 300, "L": 420}

# Lanes: panel headings sit on one fixed baseline; art is centred in the lane below.
HEADER_Y = 22.0
HEADER_LANE = 44.0
LABEL_SIZE = 11.0

# Margin-rail callouts (option A1)
CALLOUT_GAP = 6.0       # leader end -> text
CALLOUT_STUB = 14.0     # horizontal stub length before the rail
CALLOUT_MIN_DY = 20.0   # min vertical spacing between callouts on the same rail
TONE_CLASS = {"muted": "ms-lbl", "ink": "ms-lbl-ink", "blue": "ms-lbl-blue", "defect": "ms-lbl-defect"}
TONE_STROKE = {"muted": INK["muted"], "ink": INK["secondary"], "blue": INK["blue"], "defect": INK["defect"]}


def exploded_z_levels(
    n_layers: int,
    footprint_w: float,
    *,
    base_z: float = 0.42,
    clearance: float = 0.76,
    allow_compact: bool = False,
) -> List[float]:
    """Compute glare-free z-heights for stacked 30-degree isometric wafer layers.

    In a 30-degree isometric projection, a W x W square diamond spans W * scale
    vertically. Enforcing dz >= 0.65 * W (default 0.76 * W) prevents icons on
    adjacent exploded tiers from colliding visually.
    """
    if n_layers < 1:
        raise ValueError("n_layers must be >= 1")
    if footprint_w <= 0:
        raise ValueError("footprint_w must be > 0")
    if clearance < 0.65 and not allow_compact:
        raise ValueError(
            f"Exploded isometric clearance={clearance:.2f} is below the 0.65 minimum "
            f"(icons on adjacent layers will overlap visually). Pass clearance>=0.65 "
            f"or allow_compact=True if overlap is intentional."
        )
    step = footprint_w * clearance
    return [round(base_z + step * (i + 1), 3) for i in range(n_layers)]


_NUM_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_PATH_TOK_RE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
_TRANS_RE = re.compile(r"translate\(\s*([-+]?\d*\.?\d+)(?:[\s,]+([-+]?\d*\.?\d+))?\s*\)")


def _path_points(d: str) -> List[Tuple[float, float]]:
    """Extract conservative control/endpoint (x, y) coordinates from an SVG path d string."""
    tokens = _PATH_TOK_RE.findall(d)
    pts: List[Tuple[float, float]] = []
    cmd = ""
    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0
    i = 0

    def is_cmd(tok: str) -> bool:
        return len(tok) == 1 and tok.isalpha()

    while i < len(tokens):
        if is_cmd(tokens[i]):
            cmd = tokens[i]
            i += 1
            if cmd in ("Z", "z"):
                cx, cy = sx, sy
                continue
        if not cmd:
            break
        try:
            if cmd in ("M", "L", "T"):
                x, y = float(tokens[i]), float(tokens[i + 1])
                i += 2
                cx, cy = x, y
                if cmd == "M":
                    sx, sy = cx, cy
                    cmd = "L"
                pts.append((cx, cy))
            elif cmd in ("m", "l", "t"):
                x, y = float(tokens[i]), float(tokens[i + 1])
                i += 2
                cx, cy = cx + x, cy + y
                if cmd == "m":
                    sx, sy = cx, cy
                    cmd = "l"
                pts.append((cx, cy))
            elif cmd == "H":
                cx = float(tokens[i])
                i += 1
                pts.append((cx, cy))
            elif cmd == "h":
                cx += float(tokens[i])
                i += 1
                pts.append((cx, cy))
            elif cmd == "V":
                cy = float(tokens[i])
                i += 1
                pts.append((cx, cy))
            elif cmd == "v":
                cy += float(tokens[i])
                i += 1
                pts.append((cx, cy))
            elif cmd == "Q":
                x1, y1, x, y = map(float, tokens[i : i + 4])
                i += 4
                pts.extend([(x1, y1), (x, y)])
                cx, cy = x, y
            elif cmd == "q":
                x1, y1, x, y = map(float, tokens[i : i + 4])
                i += 4
                pts.extend([(cx + x1, cy + y1), (cx + x, cy + y)])
                cx, cy = cx + x, cy + y
            elif cmd == "S":
                x2, y2, x, y = map(float, tokens[i : i + 4])
                i += 4
                pts.extend([(x2, y2), (x, y)])
                cx, cy = x, y
            elif cmd == "s":
                x2, y2, x, y = map(float, tokens[i : i + 4])
                i += 4
                pts.extend([(cx + x2, cy + y2), (cx + x, cy + y)])
                cx, cy = cx + x, cy + y
            elif cmd == "C":
                x1, y1, x2, y2, x, y = map(float, tokens[i : i + 6])
                i += 6
                pts.extend([(x1, y1), (x2, y2), (x, y)])
                cx, cy = x, y
            elif cmd == "c":
                x1, y1, x2, y2, x, y = map(float, tokens[i : i + 6])
                i += 6
                pts.extend([(cx + x1, cy + y1), (cx + x2, cy + y2), (cx + x, cy + y)])
                cx, cy = cx + x, cy + y
            elif cmd in ("A", "a"):
                rx, ry = abs(float(tokens[i])), abs(float(tokens[i + 1]))
                x, y = float(tokens[i + 5]), float(tokens[i + 6])
                i += 7
                nx, ny = (x, y) if cmd == "A" else (cx + x, cy + y)
                pts.extend([(cx, cy), (nx, ny)])
                cx, cy = nx, ny
            else:
                i += 1
        except (IndexError, ValueError):
            break
    return pts

# v4 Palette Presets (cool-neutral monochrome + surgical blueprint cobalt; zero warm greys)
PALETTES: Dict[str, Dict[str, str]] = {
    "neutral": {
        "top": "#ffffff",
        "left": "#f4f6f9",
        "right": "#e5e8ef",
        "stroke": "#11141a",
        "crease": "#565e6d",
    },
    "steel": {
        "top": "#fbfcfd",
        "left": "#eef1f5",
        "right": "#dfe4ec",
        "stroke": "#11141a",
        "crease": "#565e6d",
    },
    "blueprint": {
        "top": "#f2f7ff",
        "left": "#ddebfd",
        "right": "#c2dbfd",
        "stroke": "#2563eb",
        "crease": "#3b82f6",
    },
    "blueprint_vivid": {
        "top": "#dbeafe",
        "left": "#bfdbfe",
        "right": "#93c5fd",
        "stroke": "#1d4ed8",
        "crease": "#2563eb",
    },
    "resist": {
        "top": "#2a2f38",
        "left": "#1f232b",
        "right": "#161a20",
        "stroke": "#11141a",
        "crease": "#3a404b",
    },
    "defect": {
        "top": "#fff4ed",
        "left": "#ffe6d5",
        "right": "#fed7aa",
        "stroke": "#b93815",
        "crease": "#c2410c",
    },
}


def fmt(val: float) -> str:
    return f"{val:.2f}".rstrip("0").rstrip(".")


def pts_str(pts: Sequence[Tuple[float, float]]) -> str:
    return " ".join(f"{fmt(x)},{fmt(y)}" for x, y in pts)


@dataclass
class IsoCamera:
    """Exact 30-degree isometric projection looking from (+1, +1, +1) toward origin."""

    ox: float
    oy: float
    scale: float = 1.0

    def p(self, x: float, y: float, z: float = 0.0) -> Tuple[float, float]:
        sx = self.ox + (x - y) * COS30 * self.scale
        sy = self.oy + ((x + y) * SIN30 - z) * self.scale
        return (sx, sy)


@dataclass
class LabelBox:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float


def _validate_tone(tone: str) -> None:
    if tone not in TONE_CLASS:
        raise ValueError(f"Unknown tone '{tone}' (allowed: {sorted(TONE_CLASS)})")


def _seg_dist_to_box(p: Tuple[float, float], q: Tuple[float, float], box: LabelBox, steps: int = 40) -> float:
    """Minimum Euclidean distance between line segment p->q and axis-aligned box."""
    md = float("inf")
    for k in range(steps + 1):
        t = k / steps
        x = p[0] + (q[0] - p[0]) * t
        y = p[1] + (q[1] - p[1]) * t
        dx = max(box.x0 - x, 0.0, x - box.x1)
        dy = max(box.y0 - y, 0.0, y - box.y1)
        d = math.hypot(dx, dy)
        if d < md:
            md = d
    return md


class SvgScene:
    """Layered SVG composer with canvas tiers, heading lane, margin-rail callouts, bounds checks and auto-centering.

    v4 usage (preferred):
        s = SvgScene(CANVAS_W, 0, "l1", aria, tier="M")
        s.set_rails(left=150, right=520)            # x of the left (text end) / right (text start) rails
        s.heading(180, "pre-1958 hollow shell")      # fixed header lane baseline
        s.callout((x, y), "Ø 4.8 mm stud", side="right", y=96, tone="blue")
        s.dimension((x1, y1), (x2, y2), "8.0 mm", offset=12)
        s.auto_center()                              # centres art in the lane; height fixed by tier
    """

    DEFAULT_LAYERS = [
        "guides_back",
        "substrate",
        "cavity_interior",
        "mid_relief",
        "beam_or_flow",
        "upper_relief",
        "front_cut",
        "contours",
        "annotations",
    ]

    def __init__(self, width: int, height: int, fig_prefix: str, aria_label: str, *, tier: str | None = None):
        if tier is not None:
            if tier not in CANVAS_TIERS:
                raise ValueError(f"Unknown canvas tier '{tier}' (use one of {sorted(CANVAS_TIERS)})")
            width, height = CANVAS_W, CANVAS_TIERS[tier]
        self.tier = tier
        self.width = width
        self.height = height
        self.prefix = fig_prefix
        self.aria_label = aria_label
        self.defs: List[str] = []
        self.layers: Dict[str, List[str]] = {name: [] for name in self.DEFAULT_LAYERS}
        self.label_boxes: List[LabelBox] = []
        self.heading_boxes: List[LabelBox] = []
        self.headings: List[str] = []
        self.callouts: List[Tuple[str, float, str]] = []  # (side, y, text)
        self.rail_left: float | None = None
        self.rail_right: float | None = None
        self._offset: Tuple[float, float] = (0.0, 0.0)

        muted, blue, defect = INK["muted"], INK["blue"], INK["defect"]
        # Standard auto-namespaced dot & arrow markers
        self.add_def(
            f'<marker id="{fig_prefix}-dot" viewBox="0 0 8 8" refX="4" refY="4" markerWidth="4.2" markerHeight="4.2">'
            f'<circle cx="4" cy="4" r="2.2" fill="{muted}" /></marker>'
        )
        self.add_def(
            f'<marker id="{fig_prefix}-dot-ink" viewBox="0 0 8 8" refX="4" refY="4" markerWidth="4.2" markerHeight="4.2">'
            f'<circle cx="4" cy="4" r="2.2" fill="{INK["secondary"]}" /></marker>'
        )
        self.add_def(
            f'<marker id="{fig_prefix}-dot-blue" viewBox="0 0 8 8" refX="4" refY="4" markerWidth="4.4" markerHeight="4.4">'
            f'<circle cx="4" cy="4" r="2.3" fill="{blue}" /></marker>'
        )
        self.add_def(
            f'<marker id="{fig_prefix}-dot-defect" viewBox="0 0 8 8" refX="4" refY="4" markerWidth="4.4" markerHeight="4.4">'
            f'<circle cx="4" cy="4" r="2.3" fill="{defect}" /></marker>'
        )
        self.add_def(
            f'<marker id="{fig_prefix}-arr-blue" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5.2" markerHeight="5.2" orient="auto-start-reverse">'
            f'<path d="M 1.5 2 L 8.5 5 L 1.5 8 z" fill="{blue}" /></marker>'
        )
        self.add_def(
            f'<marker id="{fig_prefix}-arr-muted" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">'
            f'<path d="M 1.5 2 L 8.5 5 L 1.5 8 z" fill="{muted}" /></marker>'
        )
        self.add_def(
            f'<marker id="{fig_prefix}-arr-defect" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5.2" markerHeight="5.2" orient="auto-start-reverse">'
            f'<path d="M 1.5 2 L 8.5 5 L 1.5 8 z" fill="{defect}" /></marker>'
        )
        for tone, col in (("blue", blue), ("muted", muted), ("defect", defect)):
            self.add_def(
                f'<marker id="{fig_prefix}-tick-{tone}" viewBox="0 0 8 10" refX="4" refY="5" markerWidth="5.5" markerHeight="7.5" orient="auto">'
                f'<line x1="4" y1="1.2" x2="4" y2="8.8" stroke="{col}" stroke-width="1" /></marker>'
            )
        self.add_def(
            f'<pattern id="{fig_prefix}-hatch-steel" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">'
            f'<rect width="6" height="6" fill="#fbfcfd" />'
            f'<line x1="0" y1="0" x2="0" y2="6" stroke="#cfd5e2" stroke-width="0.5" /></pattern>'
        )
        self.add_def(
            f'<pattern id="{fig_prefix}-stipple-abs" width="7" height="7" patternUnits="userSpaceOnUse">'
            f'<rect width="7" height="7" fill="#f5f8ff" />'
            f'<circle cx="1.8" cy="1.8" r="0.55" fill="#93b4e8" opacity="0.55" />'
            f'<circle cx="5.2" cy="5.2" r="0.55" fill="#93b4e8" opacity="0.45" /></pattern>'
        )

    # ------------------------------------------------------------------ basics
    def add_def(self, markup: str) -> None:
        self.defs.append(markup)

    def add(self, layer: str, markup: str) -> None:
        if layer not in self.layers:
            self.layers[layer] = []
        self.layers[layer].append(markup)

    @staticmethod
    def _text_box(x: float, y: float, text: str, anchor: str, size: float = LABEL_SIZE) -> LabelBox:
        w = len(text) * size * 0.62
        h = size * 1.15
        if anchor == "middle":
            x0, x1 = x - w / 2, x + w / 2
        elif anchor == "end":
            x0, x1 = x - w, x
        else:
            x0, x1 = x, x + w
        return LabelBox(text=text, x0=x0, y0=y - h * 0.8, x1=x1, y1=y + h * 0.22)

    def label(
        self,
        x: float,
        y: float,
        text: str,
        *,
        cls: str = "ms-lbl",
        anchor: str = "start",
        size: float = LABEL_SIZE,
        fill: str | None = None,
        layer: str = "annotations",
        track: bool = True,
        role: str = "label",
    ) -> None:
        """Free label. Prefer callout()/heading()/dimension(); free labels must sit in clear space."""
        if abs(size - LABEL_SIZE) > 0.01:
            raise ValueError(f"Label '{text}': font size {size} != {LABEL_SIZE} (single label size rule)")
        fill_attr = f' fill="{fill}"' if fill else ""
        self.add(
            layer,
            f'<text x="{fmt(x)}" y="{fmt(y)}" text-anchor="{anchor}" class="{cls}" data-role="{role}"{fill_attr}>'
            f"{html.escape(text)}</text>",
        )
        if track:
            self.label_boxes.append(self._text_box(x, y, text, anchor))

    def leader(
        self,
        target: Tuple[float, float],
        elbow: Tuple[float, float] | None,
        end: Tuple[float, float],
        *,
        tone: str = "muted",
        layer: str = "annotations",
    ) -> None:
        stroke = TONE_STROKE.get(tone, INK["muted"])
        marker = {
            "blue": f"{self.prefix}-dot-blue",
            "defect": f"{self.prefix}-dot-defect",
            "ink": f"{self.prefix}-dot-ink",
        }.get(tone, f"{self.prefix}-dot")
        pts = [target, elbow, end] if elbow else [target, end]
        d = "M " + " L ".join(f"{fmt(px)},{fmt(py)}" for px, py in pts)
        self.add(
            layer,
            f'<path d="{d}" fill="none" stroke="{stroke}" stroke-width="{fmt(STROKE["leader"])}" data-role="leader" '
            f'stroke-linecap="round" stroke-linejoin="round" marker-start="url(#{marker})" />',
        )

    # ------------------------------------------------------------- v4 grammar
    def set_rails(self, *, left: float | None = None, right: float | None = None) -> None:
        """Define the label rails. Right-rail text starts at `right`; left-rail text ends at `left`."""
        self.rail_left = left
        self.rail_right = right

    def heading(self, x: float, text: str, *, tone: str = "ink", anchor: str = "middle") -> None:
        """Panel heading on the fixed header-lane baseline (identical y on every figure)."""
        _validate_tone(tone)
        cls = TONE_CLASS[tone]
        self.headings.append(
            f'<text x="{fmt(x)}" y="{fmt(HEADER_Y)}" text-anchor="{anchor}" class="{cls}" data-role="heading">'
            f"{html.escape(text)}</text>"
        )
        self.heading_boxes.append(self._text_box(x, HEADER_Y, text, anchor))

    def callout(
        self,
        target: Tuple[float, float],
        text: str,
        *,
        side: str,
        y: float,
        tone: str = "muted",
        note: str | None = None,
        layer: str = "annotations",
    ) -> None:
        """Margin-rail callout: anchor dot on target -> one straight run -> horizontal stub -> rail text."""
        _validate_tone(tone)
        if side not in ("left", "right"):
            raise ValueError("callout side must be 'left' or 'right'")
        rail = self.rail_right if side == "right" else self.rail_left
        if rail is None:
            raise ValueError(f"callout '{text}': call scene.set_rails({side}=...) first")
        sgn = 1.0 if side == "right" else -1.0
        end = (rail - sgn * CALLOUT_GAP, y)
        elbow = (end[0] - sgn * CALLOUT_STUB, y)
        if sgn * (target[0] - elbow[0]) > 0:
            raise ValueError(
                f"callout '{text}': target x={target[0]:.1f} lies inside the {side} rail corridor "
                f"(elbow x={elbow[0]:.1f}); move the rail outward"
            )
        if abs(target[1] - y) < 0.5:
            self.leader(target, None, end, tone=tone, layer=layer)
        else:
            self.leader(target, elbow, end, tone=tone, layer=layer)
        anchor = "start" if side == "right" else "end"
        self.label(rail, y + 3.9, text, cls=TONE_CLASS[tone], anchor=anchor, layer=layer, role="callout")
        if note:
            self.label(rail, y + 3.9 + 15, note, cls="ms-lbl-muted", anchor=anchor, layer=layer, role="note")
        self.callouts.append((side, y, text))

    def dimension(
        self,
        p1: Tuple[float, float],
        p2: Tuple[float, float],
        text: str,
        *,
        offset: float = 12.0,
        tone: str = "blue",
        flip: bool = False,
        layer: str = "annotations",
    ) -> None:
        """Orthographic (horizontal or vertical) dimension line with extension lines, end ticks, and clear label.

        The dimension is offset along the left-hand normal of p1->p2 (upwards for a left-to-right
        horizontal span). `flip=True` places it on the other side. For 30-degree isometric spans,
        use `scene.iso_dimension(...)` instead.
        """
        _validate_tone(tone)
        if not text or not text.strip():
            raise ValueError("dimension(): text must be non-empty (do not bolt a callout leader onto a blank dimension bar)")
        dx, dy = p2[0] - p1[0], p2[1] - p1[1]
        if abs(dx) > 0.5 and abs(dy) > 0.5:
            raise ValueError(
                f"dimension('{text}'): sloped 2D span dx={dx:.1f}, dy={dy:.1f}; use scene.iso_dimension(cam, p1_3d, p2_3d, text, ext_axis=...) "
                "for 3D isometric edges so extension lines follow true isometric axes"
            )
        col = TONE_STROKE[tone]
        ln = math.hypot(dx, dy) or 1.0
        ux, uy = dx / ln, dy / ln
        nx, ny = uy, -ux
        if flip:
            nx, ny = -nx, -ny
        a = (p1[0] + nx * offset, p1[1] + ny * offset)
        b = (p2[0] + nx * offset, p2[1] + ny * offset)
        for p, q in ((p1, a), (p2, b)):
            s0 = (p[0] + nx * 2.5, p[1] + ny * 2.5)
            s1 = (q[0] + nx * 3.5, q[1] + ny * 3.5)
            self.add(layer, f'<line x1="{fmt(s0[0])}" y1="{fmt(s0[1])}" x2="{fmt(s1[0])}" y2="{fmt(s1[1])}" '
                            f'stroke="{col}" stroke-width="{fmt(STROKE["detail"])}" data-role="dim-ext" />')
        tone_key = tone if tone in ("blue", "muted", "defect") else "muted"
        self.add(layer, f'<line x1="{fmt(a[0])}" y1="{fmt(a[1])}" x2="{fmt(b[0])}" y2="{fmt(b[1])}" stroke="{col}" '
                        f'stroke-width="{fmt(STROKE["edge"])}" marker-start="url(#{self.prefix}-tick-{tone_key})" '
                        f'marker-end="url(#{self.prefix}-tick-{tone_key})" data-role="dim" />')
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if abs(nx) < 0.4:  # horizontal dimension -> clear extension overshoot + ascenders/descenders
            gap = 10.0
            anchor = "middle"
            ty = my - gap if ny < 0 else my + gap + 8.0
            tx = mx
        else:              # vertical dimension -> text beside the line
            gap = 7.0
            anchor = "start" if nx > 0 else "end"
            tx = mx + (gap if nx > 0 else -gap)
            ty = my + 3.9
        self.label(tx, ty, text, cls=TONE_CLASS[tone], anchor=anchor, layer=layer, role="dim-text")

    def iso_dimension(
        self,
        cam: IsoCamera,
        p1_3d: Tuple[float, float, float],
        p2_3d: Tuple[float, float, float],
        text: str,
        *,
        ext_axis: Tuple[float, float, float],
        offset: float = 0.86,
        overshoot: float = 0.10,
        tone: str = "muted",
        center_marks: bool = False,
        mark_size: float = 0.11,
        label_side: str = "auto",
        label_gap: float = 9.0,
        layer: str = "annotations",
    ) -> Tuple[float, float]:
        """True 30-degree isometric dimension projected along a principal 3D axis with collinear ticks."""
        _validate_tone(tone)
        if not text or not text.strip():
            raise ValueError("iso_dimension(): text must be non-empty")
        if offset <= 0:
            raise ValueError("iso_dimension(): offset must be > 0")
        if overshoot < 0:
            raise ValueError("iso_dimension(): overshoot must be >= 0")

        dv = (p2_3d[0] - p1_3d[0], p2_3d[1] - p1_3d[1], p2_3d[2] - p1_3d[2])
        if len([c for c in dv if abs(c) > 1e-6]) != 1:
            raise ValueError(f"iso_dimension('{text}'): p1_3d -> p2_3d must align with one principal axis (dv={dv})")
        span_len = math.hypot(*dv)
        u = (dv[0] / span_len, dv[1] / span_len, dv[2] / span_len)

        nz_ext = [i for i, c in enumerate(ext_axis) if abs(c) > 1e-6]
        if len(nz_ext) != 1:
            raise ValueError(f"iso_dimension('{text}'): ext_axis must have exactly one non-zero component (got {ext_axis})")
        elen = abs(ext_axis[nz_ext[0]])
        e = (ext_axis[0] / elen, ext_axis[1] / elen, ext_axis[2] / elen)
        if abs(u[0] * e[0] + u[1] * e[1] + u[2] * e[2]) > 1e-6:
            raise ValueError(f"iso_dimension('{text}'): ext_axis {ext_axis} must be orthogonal to span {dv}")

        def add3(pt: Tuple[float, float, float], k: float, vec: Tuple[float, float, float]) -> Tuple[float, float, float]:
            return (pt[0] + k * vec[0], pt[1] + k * vec[1], pt[2] + k * vec[2])

        col = TONE_STROKE[tone]
        ext_segs: List[Tuple[Tuple[float, float], Tuple[float, float]]] = []
        for pt in (p1_3d, p2_3d):
            if center_marks:
                ca = cam.p(*add3(pt, -mark_size, u))
                cb = cam.p(*add3(pt, mark_size, u))
                self.add(layer, f'<line x1="{fmt(ca[0])}" y1="{fmt(ca[1])}" x2="{fmt(cb[0])}" y2="{fmt(cb[1])}" '
                                f'stroke="{col}" stroke-width="{fmt(STROKE["detail"])}" data-role="dim-ext" />')
                ea = cam.p(*add3(pt, -mark_size, e))
            else:
                ea = cam.p(*add3(pt, 2.5 / cam.scale, e))
            eb = cam.p(*add3(pt, offset + overshoot, e))
            self.add(layer, f'<line x1="{fmt(ea[0])}" y1="{fmt(ea[1])}" x2="{fmt(eb[0])}" y2="{fmt(eb[1])}" '
                            f'stroke="{col}" stroke-width="{fmt(STROKE["detail"])}" data-role="dim-ext" />')
            ext_segs.append((ea, eb))

        a = cam.p(*add3(p1_3d, offset, e))
        b = cam.p(*add3(p2_3d, offset, e))
        self.add(layer, f'<line x1="{fmt(a[0])}" y1="{fmt(a[1])}" x2="{fmt(b[0])}" y2="{fmt(b[1])}" '
                        f'stroke="{col}" stroke-width="{fmt(STROKE["edge"])}" data-role="dim" />')

        tick_3d = 3.8 / cam.scale
        for pt in (p1_3d, p2_3d):
            dim_pt = add3(pt, offset, e)
            ta = cam.p(*add3(dim_pt, -tick_3d, e))
            tb = cam.p(*add3(dim_pt, tick_3d, e))
            self.add(layer, f'<line x1="{fmt(ta[0])}" y1="{fmt(ta[1])}" x2="{fmt(tb[0])}" y2="{fmt(tb[1])}" '
                            f'stroke="{col}" stroke-width="{fmt(STROKE["edge"])}" data-role="dim" />')

        mx, my = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0
        p0s = cam.p(0.0, 0.0, 0.0)
        pes = cam.p(*e)
        vx, vy = pes[0] - p0s[0], pes[1] - p0s[1]
        vlen = math.hypot(vx, vy) or 1.0
        edx, edy = vx / vlen, vy / vlen

        if label_side == "left":
            anchor = "end"
        elif label_side == "right":
            anchor = "start"
        elif edx < -0.25:
            anchor = "end"
        elif edx > 0.25:
            anchor = "start"
        else:
            anchor = "middle"

        y_bias = 3.9 if abs(edy) < 0.25 else (0.0 if edy < 0 else 8.0)
        tx, ty = mx + edx * label_gap, my + edy * label_gap + y_bias
        push = label_gap
        while push <= 48.0:
            cand_x = mx + edx * push
            cand_y = my + edy * push + y_bias
            cand_box = self._text_box(cand_x, cand_y, text, anchor)
            clear = all(
                _seg_dist_to_box(seg_a, seg_b, cand_box) >= label_gap
                for seg_a, seg_b in ((a, b), ext_segs[0], ext_segs[1])
            )
            tx, ty = cand_x, cand_y
            if clear:
                break
            push += 2.0

        self.label(tx, ty, text, cls=TONE_CLASS[tone], anchor=anchor, layer=layer, role="dim-text")
        return (mx, my)

    # ------------------------------------------------------------ geometry qa
    def compute_bounds(self, *, include_headings: bool = True) -> Tuple[float, float, float, float]:
        """Compute conservative visible (min_x, min_y, max_x, max_y) across all layers & labels."""
        min_x, min_y = float("inf"), float("inf")
        max_x, max_y = float("-inf"), float("-inf")
        ox_off, oy_off = self._offset

        def include(x: float, y: float) -> None:
            nonlocal min_x, min_y, max_x, max_y
            min_x, max_x = min(min_x, x), max(max_x, x)
            min_y, max_y = min(min_y, y), max(max_y, y)

        def walk(el: ET.Element, tx: float, ty: float) -> None:
            op = el.attrib.get("opacity")
            if op is not None:
                try:
                    if float(op) <= 0.01:
                        return
                except ValueError:
                    pass
            if el.attrib.get("display") == "none" or el.attrib.get("visibility") == "hidden":
                return

            tr = el.attrib.get("transform", "")
            if tr:
                m = _TRANS_RE.search(tr)
                if m:
                    tx += float(m.group(1))
                    ty += float(m.group(2) or 0.0)

            tag = el.tag.rsplit("}", 1)[-1]
            if tag in ("defs", "clipPath", "mask", "marker", "pattern"):
                return
            if tag in ("polygon", "polyline"):
                nums = [float(n) for n in _NUM_RE.findall(el.attrib.get("points", ""))]
                for k in range(0, len(nums) - 1, 2):
                    include(nums[k] + tx, nums[k + 1] + ty)
            elif tag == "line":
                try:
                    include(float(el.attrib["x1"]) + tx, float(el.attrib["y1"]) + ty)
                    include(float(el.attrib["x2"]) + tx, float(el.attrib["y2"]) + ty)
                except (KeyError, ValueError):
                    pass
            elif tag == "rect":
                try:
                    rx = float(el.attrib.get("x", 0))
                    ry = float(el.attrib.get("y", 0))
                    rw = float(el.attrib.get("width", 0))
                    rh = float(el.attrib.get("height", 0))
                    if rw > 0 and rh > 0:
                        include(rx + tx, ry + ty)
                        include(rx + rw + tx, ry + rh + ty)
                except ValueError:
                    pass
            elif tag == "circle":
                try:
                    cx = float(el.attrib.get("cx", 0))
                    cy = float(el.attrib.get("cy", 0))
                    r = float(el.attrib.get("r", 0))
                    include(cx - r + tx, cy - r + ty)
                    include(cx + r + tx, cy + r + ty)
                except ValueError:
                    pass
            elif tag == "ellipse":
                try:
                    cx = float(el.attrib.get("cx", 0))
                    cy = float(el.attrib.get("cy", 0))
                    rx = float(el.attrib.get("rx", 0))
                    ry = float(el.attrib.get("ry", 0))
                    include(cx - rx + tx, cy - ry + ty)
                    include(cx + rx + tx, cy + ry + ty)
                except ValueError:
                    pass
            elif tag == "path":
                for px, py in _path_points(el.attrib.get("d", "")):
                    include(px + tx, py + ty)
            elif tag == "text":
                txt = "".join(el.itertext()).strip()
                if txt:
                    try:
                        x = float(el.attrib.get("x", 0)) + tx
                        y = float(el.attrib.get("y", 0)) + ty
                        b = self._text_box(x, y, txt, el.attrib.get("text-anchor", "start"))
                        include(b.x0, b.y0)
                        include(b.x1, b.y1)
                    except ValueError:
                        pass

            for child in el:
                walk(child, tx, ty)

        for items in self.layers.values():
            if not items:
                continue
            xml_chunk = "<root>" + "\n".join(items) + "</root>"
            try:
                root = ET.fromstring(xml_chunk)
                walk(root, ox_off, oy_off)
            except ET.ParseError:
                pass

        for box in self.label_boxes:
            include(box.x0, box.y0)
            include(box.x1, box.y1)
        if include_headings:
            for box in self.heading_boxes:
                include(box.x0 + ox_off, box.y0)
                include(box.x1 + ox_off, box.y1)

        if min_x == float("inf"):
            return (0.0, 0.0, float(self.width), float(self.height))
        return (min_x, min_y, max_x, max_y)

    def auto_center(
        self,
        *,
        pad_x: float = 24.0,
        pad_y: float = 20.0,
        adjust_height: bool = True,
    ) -> Tuple[float, float]:
        """Shift geometry so it is centred.

        Tier mode: height is fixed by the tier; art (everything except headings) is centred
        vertically in the lane below the heading lane, and everything is centred horizontally.
        Raises if the art does not fit the tier — pick a taller tier or tighten the drawing.
        """
        if self.tier is not None:
            ax0, ay0, ax1, ay1 = self.compute_bounds(include_headings=False)
            fx0, _, fx1, _ = self.compute_bounds(include_headings=True)
            top = HEADER_LANE if self.heading_boxes else pad_y
            avail = self.height - top - pad_y
            art_h = ay1 - ay0
            if art_h > avail + 0.5:
                raise ValueError(
                    f"[{self.prefix}] art height {art_h:.0f} exceeds tier '{self.tier}' lane {avail:.0f} "
                    f"(canvas {self.height}); use a taller tier or tighten the drawing"
                )
            dy = round(top + (avail - art_h) / 2 - ay0, 2)
            dx = round(self.width / 2 - (fx0 + fx1) / 2, 2)
            if fx1 - fx0 > self.width - 2 * pad_x + 0.5:
                raise ValueError(f"[{self.prefix}] content width {fx1 - fx0:.0f} exceeds canvas {self.width} - 2*{pad_x}")
        else:
            min_x, min_y, max_x, max_y = self.compute_bounds()
            content_w = max_x - min_x
            content_h = max_y - min_y
            if adjust_height:
                self.height = max(int(math.ceil(content_h + 2 * pad_y)), 120)
            dx = round(self.width * 0.5 - (min_x + content_w * 0.5), 2)
            dy = round(self.height * 0.5 - (min_y + content_h * 0.5), 2)
            if min_x + dx < pad_x and max_x + dx <= self.width - pad_x:
                dx = round(pad_x - min_x, 2)

        self._offset = (round(self._offset[0] + dx, 2), round(self._offset[1] + dy, 2))
        for box in self.label_boxes:
            box.x0 += dx
            box.x1 += dx
            box.y0 += dy
            box.y1 += dy
        return (dx, dy)

    def check_bounds(
        self,
        *,
        min_margin: float = 8.0,
        max_h_asymmetry: float = 40.0,
        max_v_asymmetry: float = 30.0,
    ) -> Tuple[List[str], List[str]]:
        """Check visible geometry + labels for clipping and centering imbalance -> (errors, warnings)."""
        min_x, min_y, max_x, max_y = self.compute_bounds()
        left_gap = min_x
        right_gap = self.width - max_x
        top_gap = min_y
        bot_gap = self.height - max_y

        errors: List[str] = []
        warnings: List[str] = []
        for side, gap in [("left", left_gap), ("right", right_gap), ("top", top_gap), ("bottom", bot_gap)]:
            if gap < 0:
                errors.append(f"Geometry clipped past {side} edge by {-gap:.1f}px (margins L={left_gap:.0f} R={right_gap:.0f} T={top_gap:.0f} B={bot_gap:.0f})")
            elif gap < min_margin:
                errors.append(f"Geometry too close to {side} edge ({gap:.1f}px < {min_margin:.0f}px min)")

        if abs(left_gap - right_gap) > max_h_asymmetry:
            warnings.append(
                f"Horizontally off-center: leftGap={left_gap:.0f}px vs rightGap={right_gap:.0f}px "
                f"(delta {abs(left_gap - right_gap):.0f}px > {max_h_asymmetry:.0f}px — call scene.auto_center())"
            )
        if self.tier is None and abs(top_gap - bot_gap) > max_v_asymmetry:
            warnings.append(
                f"Vertically off-center: topGap={top_gap:.0f}px vs botGap={bot_gap:.0f}px "
                f"(delta {abs(top_gap - bot_gap):.0f}px > {max_v_asymmetry:.0f}px — call scene.auto_center())"
            )
        if self.tier is None:
            warnings.append("Scene has no canvas tier (pass tier='S'|'M'|'L') — v4 figures must use a tier")
        return errors, warnings

    def check_label_overlaps(self) -> List[str]:
        issues: List[str] = []
        ox = self._offset[0]
        boxes = list(self.label_boxes) + [
            LabelBox(b.text, b.x0 + ox, b.y0, b.x1 + ox, b.y1) for b in self.heading_boxes
        ]
        for i in range(len(boxes)):
            a = boxes[i]
            if a.x0 < 2 or a.x1 > self.width - 2 or a.y0 < 2 or a.y1 > self.height - 2:
                issues.append(f"Label '{a.text}' near/outside canvas edge ({a.x0:.1f},{a.y0:.1f})..({a.x1:.1f},{a.y1:.1f})")
            for j in range(i + 1, len(boxes)):
                b = boxes[j]
                if a.x0 < b.x1 + 3 and a.x1 + 3 > b.x0 and a.y0 < b.y1 + 2 and a.y1 + 2 > b.y0:
                    issues.append(f"Overlap between '{a.text}' and '{b.text}'")
        for side in ("left", "right"):
            ys = sorted((y, t) for s, y, t in self.callouts if s == side)
            for (y0, t0), (y1, t1) in zip(ys, ys[1:]):
                if y1 - y0 < CALLOUT_MIN_DY:
                    issues.append(f"Callouts '{t0}' and '{t1}' on {side} rail only {y1 - y0:.0f} apart (< {CALLOUT_MIN_DY:.0f})")
        return issues

    def validate(self) -> List[str]:
        """Run all construction-time overlap and bounds gates -> combined issue list."""
        errs, warns = self.check_bounds()
        return self.check_label_overlaps() + errs + warns

    def render(self, extra_svg_attrs: str = "") -> str:
        defs_block = "\n    ".join(self.defs)
        body_parts = []
        for lname, items in self.layers.items():
            if not items:
                continue
            inner = "\n    ".join(items)
            body_parts.append(f'  <g data-layer="{lname}">\n    {inner}\n  </g>')
        body = "\n".join(body_parts)
        dx, dy = self._offset
        if abs(dx) > 0.01 or abs(dy) > 0.01:
            body = f'  <g data-auto-center="true" transform="translate({fmt(dx)}, {fmt(dy)})">\n{body}\n  </g>'
        if self.headings:
            inner = "\n    ".join(self.headings)
            body = f'  <g data-layer="headings" transform="translate({fmt(dx)}, 0)">\n    {inner}\n  </g>\n' + body
        attrs = f" {extra_svg_attrs.strip()}" if extra_svg_attrs else ""
        tier_attr = f' data-tier="{self.tier}"' if self.tier else ""
        return (
            f'<svg class="ms-svg" viewBox="0 0 {self.width} {self.height}"{tier_attr} '
            f'xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{html.escape(self.aria_label)}"{attrs}>\n'
            f"  <defs>\n    {defs_block}\n  </defs>\n"
            f"{body}\n"
            f"</svg>\n"
        )


def run_figure_builders(
    out_dir: Path,
    builders: Sequence[Tuple[str, Callable[[], SvgScene]]],
    *,
    extra_attrs: Dict[str, str] | None = None,
) -> int:
    """Execute figure builders, validate geometry/labels/bounds, write SVGs, and return exit code."""
    out_dir.mkdir(parents=True, exist_ok=True)
    all_issues: List[str] = []
    for fname, fn in builders:
        try:
            scene = fn()
        except ValueError as exc:
            print(f"FAILED {fname}: {exc}")
            all_issues.append(f"{fname}: {exc}")
            continue
        issues = scene.validate()
        x0, y0, x1, y1 = scene.compute_bounds()
        attr = (extra_attrs or {}).get(fname, "")
        (out_dir / fname).write_text(scene.render(extra_svg_attrs=attr), encoding="utf-8")
        print(
            f"Generated {fname} (tier {scene.tier or '-'} {scene.width}x{scene.height}, "
            f"L={x0:.0f} R={scene.width - x1:.0f} T={y0:.0f} B={scene.height - y1:.0f}) -> "
            f"{'OK' if not issues else f'FAIL ({len(issues)})'}"
        )
        for iss in issues:
            print(f"  [ERROR] {iss}")
            all_issues.append(f"{fname}: {iss}")
    if all_issues:
        print(f"Found {len(all_issues)} layout issue(s).")
        return 1
    return 0


# ==========================================================================
# Shared v4 components (same concept -> same drawing in every article)
# ==========================================================================

def draw_baseline(scene: SvgScene, x0: float, x1: float, y: float, *, layer: str = "substrate") -> None:
    """Datum / baseline used by all scale-comparison plates."""
    scene.add(layer, f'<line x1="{fmt(x0)}" y1="{fmt(y)}" x2="{fmt(x1)}" y2="{fmt(y)}" stroke="{INK["ink"]}" '
                     f'stroke-width="{fmt(STROKE["sil"])}" stroke-linecap="round" />')


def draw_hair_section(scene: SvgScene, cx: float, baseline_y: float, diameter: float, *, layer: str = "mid_relief") -> Tuple[float, float, float]:
    """Canonical human-hair cross-section resting on a baseline. Returns (cx, cy, r).

    One solid silhouette (no double outlines), cool surface fill and a halftone shade in the
    lower-right quadrant. Keep labels OUTSIDE the circle (use callouts / dimension()).
    """
    r = diameter / 2.0
    cy = baseline_y - r
    scene.add(layer, f'<circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(r)}" fill="{INK["surface"]}" stroke="none" />')
    step = max(5.0, r / 7.0)
    n = int(r // step) + 1
    for i in range(-n, n + 1):
        for j in range(-n, n + 1):
            px, py = cx + i * step, cy + j * step
            d = math.hypot(px - cx, py - cy)
            if d > r - 3.0:
                continue
            t = ((px - cx) + (py - cy)) / (2 * r)  # 0 at centre, ->0.7 toward lower-right
            if t < 0.05:
                continue
            rad = 0.35 + t * 1.25
            scene.add(layer, f'<circle cx="{fmt(px)}" cy="{fmt(py)}" r="{fmt(rad)}" fill="{INK["guide"]}" opacity="0.55" />')
    scene.add(layer, f'<circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(r)}" fill="none" stroke="{INK["ink"]}" '
                     f'stroke-width="{fmt(STROKE["sil"])}" />')
    return (cx, cy, r)


# ==========================================================================
# Isometric 3D Primitives (Separated Shading vs. Crease vs. Outer Silhouette)
# ==========================================================================

def draw_iso_box(
    scene: SvgScene,
    cam: IsoCamera,
    x0: float,
    y0: float,
    z0: float,
    dx: float,
    dy: float,
    dz: float,
    *,
    palette: str = "neutral",
    layer: str = "substrate",
    sil_width: float = STROKE["sil"],
    crease_width: float = STROKE["edge"],
    top_fill_override: str | None = None,
    right_fill_override: str | None = None,
    left_fill_override: str | None = None,
    hidden_edges: bool = False,
    ao_shadow: bool = False,
) -> None:
    """Draw a depth-exact 3D isometric box with separated strokeless shading, creases, and outer silhouette."""
    pal = PALETTES[palette]
    x1, y1, z1 = x0 + dx, y0 + dy, z0 + dz

    # 8 projected vertices
    p000 = cam.p(x0, y0, z0)
    p100 = cam.p(x1, y0, z0)
    p110 = cam.p(x1, y1, z0)
    p010 = cam.p(x0, y1, z0)
    p001 = cam.p(x0, y0, z1)
    p101 = cam.p(x1, y0, z1)
    p111 = cam.p(x1, y1, z1)
    p011 = cam.p(x0, y1, z1)

    if ao_shadow:
        ao_pts = [cam.p(x0 + 0.08, y0 + 0.08, z0), cam.p(x1 + 0.14, y0 + 0.08, z0), cam.p(x1 + 0.14, y1 + 0.14, z0), cam.p(x0 + 0.08, y1 + 0.14, z0)]
        scene.add(layer, f'<polygon points="{pts_str(ao_pts)}" fill="#11141a" fill-opacity="0.06" stroke="none" />')

    # Strokeless shaded faces (0.3px same-color bleed avoids hairline anti-alias gaps)
    f_top = top_fill_override or pal["top"]
    f_left = left_fill_override or pal["left"]
    f_right = right_fill_override or pal["right"]

    scene.add(layer, f'<polygon points="{pts_str([p001, p101, p111, p011])}" fill="{f_top}" stroke="{f_top}" stroke-width="0.3" />')
    scene.add(layer, f'<polygon points="{pts_str([p011, p111, p110, p010])}" fill="{f_left}" stroke="{f_left}" stroke-width="0.3" />')
    scene.add(layer, f'<polygon points="{pts_str([p101, p111, p110, p100])}" fill="{f_right}" stroke="{f_right}" stroke-width="0.3" />')

    if hidden_edges:
        for a, b in [(p000, p100), (p000, p010), (p000, p001)]:
            scene.add(layer, f'<line x1="{fmt(a[0])}" y1="{fmt(a[1])}" x2="{fmt(b[0])}" y2="{fmt(b[1])}" stroke="#94a3b8" stroke-width="0.5" stroke-dasharray="2.5 2.5" />')

    # Tier 2: Internal visible creases meeting at front-top corner p111
    cr = pal["crease"]
    for a, b in [(p011, p111), (p101, p111), (p111, p110)]:
        scene.add(layer, f'<line x1="{fmt(a[0])}" y1="{fmt(a[1])}" x2="{fmt(b[0])}" y2="{fmt(b[1])}" stroke="{cr}" stroke-width="{fmt(crease_width)}" stroke-linecap="round" />')

    # Tier 1: Outer hexagonal silhouette perimeter
    sil_pts = [p001, p101, p100, p110, p010, p011]
    scene.add(
        layer,
        f'<polygon points="{pts_str(sil_pts)}" fill="none" stroke="{pal["stroke"]}" '
        f'stroke-width="{fmt(sil_width)}" stroke-linecap="round" stroke-linejoin="round" />',
    )


def _rot2d(x: float, y: float, angle_rad: float) -> Tuple[float, float]:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return (x * c - y * s, x * s + y * c)


def draw_iso_convex_prism(
    scene: SvgScene,
    cam: IsoCamera,
    pts_base: Sequence[Tuple[float, float]],
    z0: float,
    dz: float,
    *,
    palette: str = "blueprint",
    layer: str = "upper_relief",
    bevel_inset: float = 0.08,
    sil_width: float = STROKE["edge"],
    crease_width: float = STROKE["detail"],
    ao_shadow: bool = True,
) -> None:
    """Extrude a CCW 2D convex polygon into a shallow beveled 3D isometric plateau with zero Z-fighting."""
    pal = PALETTES[palette]
    cx = sum(p[0] for p in pts_base) / len(pts_base)
    cy = sum(p[1] for p in pts_base) / len(pts_base)

    # Ensure counter-clockwise orientation in (x, y)
    area = 0.0
    for i in range(len(pts_base)):
        x1, y1 = pts_base[i]
        x2, y2 = pts_base[(i + 1) % len(pts_base)]
        area += x1 * y2 - x2 * y1
    ring = list(pts_base) if area > 0 else list(reversed(pts_base))

    top_ring = [(cx + (x - cx) * (1.0 - bevel_inset), cy + (y - cy) * (1.0 - bevel_inset)) for x, y in ring]

    if ao_shadow:
        ao = [cam.p(x + 0.07, y + 0.07, z0) for x, y in ring]
        scene.add(layer, f'<polygon points="{pts_str(ao)}" fill="#11141a" fill-opacity="0.065" stroke="none" />')

    # View vector in XY plane is (+1, +1) -> side wall is front-facing if outward normal · (1, 1) > 0
    front_walls = []
    n = len(ring)
    for i in range(n):
        a0, b0 = ring[i], ring[(i + 1) % n]
        a1, b1 = top_ring[i], top_ring[(i + 1) % n]
        ex, ey = b0[0] - a0[0], b0[1] - a0[1]
        # Outward normal for CCW polygon is (+ey, -ex)
        nx, ny = ey, -ex
        norm_len = math.hypot(nx, ny) or 1.0
        nx, ny = nx / norm_len, ny / norm_len
        view_dot = nx + ny
        if view_dot > 0.02:
            # Shade by light from upper-left (-0.35, +0.94): +Y faces lighter, +X faces darker
            fill = pal["left"] if ny > nx else pal["right"]
            depth = (a0[0] + b0[0] + a0[1] + b0[1]) * 0.5
            quad = [cam.p(a1[0], a1[1], z0 + dz), cam.p(b1[0], b1[1], z0 + dz), cam.p(b0[0], b0[1], z0), cam.p(a0[0], a0[1], z0)]
            front_walls.append((depth, fill, quad))

    front_walls.sort(key=lambda w: w[0])
    for _, fill, quad in front_walls:
        scene.add(layer, f'<polygon points="{pts_str(quad)}" fill="{fill}" stroke="{pal["crease"]}" stroke-width="{fmt(crease_width)}" stroke-linejoin="round" />')

    top_proj = [cam.p(x, y, z0 + dz) for x, y in top_ring]
    scene.add(
        layer,
        f'<polygon points="{pts_str(top_proj)}" fill="{pal["top"]}" stroke="{pal["stroke"]}" '
        f'stroke-width="{fmt(sil_width)}" stroke-linejoin="round" />',
    )


def draw_iso_ring_relief(
    scene: SvgScene,
    cam: IsoCamera,
    cx: float,
    cy: float,
    z0: float,
    dz: float,
    r_outer: float,
    r_inner: float,
    *,
    palette: str = "blueprint",
    layer: str = "upper_relief",
    sil_width: float = STROKE["edge"],
    crease_width: float = STROKE["detail"],
    ao_shadow: bool = True,
) -> None:
    """Analytically split hollow 3D ring (PlayStation Circle ○) into inner back-wall + outer front-wall + top annulus."""
    pal = PALETTES[palette]
    steps = 36

    if ao_shadow:
        ao = [
            cam.p(cx + 0.07 + r_outer * math.cos(2 * math.pi * k / steps), cy + 0.07 + r_outer * math.sin(2 * math.pi * k / steps), z0)
            for k in range(steps)
        ]
        scene.add(layer, f'<polygon points="{pts_str(ao)}" fill="#11141a" fill-opacity="0.065" stroke="none" />')

    # Analytic isometric tangent split: view direction in XY is +45° (pi/4).
    # Outer visible front skirt spans [-45° .. +135°]; inner visible back bore spans [+135° .. +315°].
    def arc_pts(rad: float, z: float, a0: float, a1: float, n: int = 20) -> List[Tuple[float, float]]:
        return [
            cam.p(cx + rad * math.cos(a0 + (a1 - a0) * k / n), cy + rad * math.sin(a0 + (a1 - a0) * k / n), z)
            for k in range(n + 1)
        ]

    # 1. Inner visible bore wall (back half facing camera)
    ib_top = arc_pts(r_inner, z0 + dz, math.radians(135), math.radians(315), 18)
    ib_bot = list(reversed(arc_pts(r_inner, z0, math.radians(135), math.radians(315), 18)))
    scene.add(layer, f'<polygon points="{pts_str(ib_top + ib_bot)}" fill="{pal["right"]}" stroke="{pal["crease"]}" stroke-width="{fmt(crease_width)}" stroke-linejoin="round" />')

    # 2. Outer visible front skirt (split at +45° into shaded +X half and lit +Y half)
    o_right_top = arc_pts(r_outer, z0 + dz, math.radians(-45), math.radians(45), 12)
    o_right_bot = list(reversed(arc_pts(r_outer, z0, math.radians(-45), math.radians(45), 12)))
    scene.add(layer, f'<polygon points="{pts_str(o_right_top + o_right_bot)}" fill="{pal["right"]}" stroke="{pal["right"]}" stroke-width="0.3" />')

    o_left_top = arc_pts(r_outer, z0 + dz, math.radians(45), math.radians(135), 12)
    o_left_bot = list(reversed(arc_pts(r_outer, z0, math.radians(45), math.radians(135), 12)))
    scene.add(layer, f'<polygon points="{pts_str(o_left_top + o_left_bot)}" fill="{pal["left"]}" stroke="{pal["left"]}" stroke-width="0.3" />')

    # Clean outer front base rim stroke
    o_rim = arc_pts(r_outer, z0, math.radians(-45), math.radians(135), 22)
    scene.add(
        layer,
        f'<polyline points="{pts_str(o_rim)}" fill="none" stroke="{pal["stroke"]}" stroke-width="{fmt(sil_width)}" stroke-linecap="round" />',
    )
    # Two vertical tangent edges
    for deg in (-45, 135):
        a = math.radians(deg)
        p_t = cam.p(cx + r_outer * math.cos(a), cy + r_outer * math.sin(a), z0 + dz)
        p_b = cam.p(cx + r_outer * math.cos(a), cy + r_outer * math.sin(a), z0)
        scene.add(layer, f'<line x1="{fmt(p_t[0])}" y1="{fmt(p_t[1])}" x2="{fmt(p_b[0])}" y2="{fmt(p_b[1])}" stroke="{pal["stroke"]}" stroke-width="{fmt(sil_width)}" />')

    # 3. Top annulus face (evenodd path)
    outer_top = [cam.p(cx + r_outer * math.cos(2 * math.pi * k / steps), cy + r_outer * math.sin(2 * math.pi * k / steps), z0 + dz) for k in range(steps)]
    inner_top = [cam.p(cx + r_inner * math.cos(2 * math.pi * k / steps), cy + r_inner * math.sin(2 * math.pi * k / steps), z0 + dz) for k in range(steps)]
    d_out = "M " + " L ".join(f"{fmt(x)},{fmt(y)}" for x, y in outer_top) + " Z"
    d_in = "M " + " L ".join(f"{fmt(x)},{fmt(y)}" for x, y in reversed(inner_top)) + " Z"
    scene.add(
        layer,
        f'<path d="{d_out} {d_in}" fill="{pal["top"]}" fill-rule="evenodd" stroke="{pal["stroke"]}" stroke-width="{fmt(sil_width)}" stroke-linejoin="round" />',
    )


def draw_iso_symbol_relief(
    scene: SvgScene,
    cam: IsoCamera,
    kind: str,
    cx: float,
    cy: float,
    z0: float,
    dz: float,
    size: float,
    rot_deg: float = 0.0,
    *,
    palette: str = "blueprint",
    layer: str = "upper_relief",
) -> None:
    """Render an extruded 3D shallow-beveled PlayStation micro-symbol ('triangle', 'circle', 'cross', 'square')."""
    ang = math.radians(rot_deg)

    def xform(pts: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
        return [(cx + _rot2d(px, py, ang)[0], cy + _rot2d(px, py, ang)[1]) for px, py in pts]

    if kind == "circle":
        draw_iso_ring_relief(scene, cam, cx, cy, z0, dz, size * 0.50, size * 0.25, palette=palette, layer=layer)
        return

    if kind == "square":
        # Hollow square rendered as 4 depth-sorted convex bars + crisp continuous top hollow square
        h = size * 0.48
        t = size * 0.19
        bars = [
            [(-h, -h), (h, -h), (h, -h + t), (-h, -h + t)],         # back bar (-y)
            [(-h, -h + t), (-h + t, -h + t), (-h + t, h - t), (-h, h - t)],  # back-left (-x)
            [(h - t, -h + t), (h, -h + t), (h, h - t), (h - t, h - t)],      # front-right (+x)
            [(-h, h - t), (h, h - t), (h, h), (-h, h)],             # front bar (+y)
        ]
        ordered = sorted(
            (xform(b) for b in bars),
            key=lambda poly: sum(p[0] + p[1] for p in poly) / len(poly),
        )
        for poly in ordered:
            draw_iso_convex_prism(scene, cam, poly, z0, dz, palette=palette, layer=layer, bevel_inset=0.04, sil_width=STROKE["detail"], crease_width=STROKE["detail"])
        # Clean continuous top hollow square silhouette (hides internal seam joins!)
        pal = PALETTES[palette]
        out_p = [cam.p(x, y, z0 + dz) for x, y in xform([(-h, -h), (h, -h), (h, h), (-h, h)])]
        in_p = [cam.p(x, y, z0 + dz) for x, y in xform([(-h + t, -h + t), (h - t, -h + t), (h - t, h - t), (-h + t, h - t)])]
        d_out = "M " + " L ".join(f"{fmt(x)},{fmt(y)}" for x, y in out_p) + " Z"
        d_in = "M " + " L ".join(f"{fmt(x)},{fmt(y)}" for x, y in reversed(in_p)) + " Z"
        scene.add(layer, f'<path d="{d_out} {d_in}" fill="{pal["top"]}" fill-rule="evenodd" stroke="{pal["stroke"]}" stroke-width="0.75" stroke-linejoin="round" />')
        return

    if kind == "triangle":
        # Equilateral hollow triangle decomposed into 3 depth-sorted trapezoid bars + seamless top face
        R = size * 0.56
        r = size * 0.27
        outer = [(R * math.cos(math.radians(90 + 120 * k)), R * math.sin(math.radians(90 + 120 * k))) for k in range(3)]
        inner = [(r * math.cos(math.radians(90 + 120 * k)), r * math.sin(math.radians(90 + 120 * k))) for k in range(3)]
        bars = [[outer[k], outer[(k + 1) % 3], inner[(k + 1) % 3], inner[k]] for k in range(3)]
        ordered = sorted(
            (xform(b) for b in bars),
            key=lambda poly: sum(p[0] + p[1] for p in poly) / len(poly),
        )
        for poly in ordered:
            draw_iso_convex_prism(scene, cam, poly, z0, dz, palette=palette, layer=layer, bevel_inset=0.04, sil_width=STROKE["detail"], crease_width=STROKE["detail"])
        pal = PALETTES[palette]
        out_p = [cam.p(x, y, z0 + dz) for x, y in xform(outer)]
        in_p = [cam.p(x, y, z0 + dz) for x, y in xform(inner)]
        d_out = "M " + " L ".join(f"{fmt(x)},{fmt(y)}" for x, y in out_p) + " Z"
        d_in = "M " + " L ".join(f"{fmt(x)},{fmt(y)}" for x, y in reversed(in_p)) + " Z"
        scene.add(layer, f'<path d="{d_out} {d_in}" fill="{pal["top"]}" fill-rule="evenodd" stroke="{pal["stroke"]}" stroke-width="0.75" stroke-linejoin="round" />')
        return

    if kind == "cross":
        # Cross (×) rotated 45° + rot_deg, decomposed into 5 depth-sorted convex quads + continuous 12-vertex top face
        L = size * 0.50
        w = size * 0.135
        x_ang = ang + math.radians(45.0)

        def xf45(pts: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
            return [(cx + _rot2d(px, py, x_ang)[0], cy + _rot2d(px, py, x_ang)[1]) for px, py in pts]

        parts = [
            [(-w, -L), (w, -L), (w, -w), (-w, -w)],  # arm -y
            [(-L, -w), (-w, -w), (-w, w), (-L, w)],  # arm -x
            [(-w, -w), (w, -w), (w, w), (-w, w)],    # core
            [(w, -w), (L, -w), (L, w), (w, w)],      # arm +x
            [(-w, w), (w, w), (w, L), (-w, L)],      # arm +y
        ]
        ordered = sorted(
            (xf45(p) for p in parts),
            key=lambda poly: sum(p[0] + p[1] for p in poly) / len(poly),
        )
        for poly in ordered:
            draw_iso_convex_prism(scene, cam, poly, z0, dz, palette=palette, layer=layer, bevel_inset=0.04, sil_width=STROKE["detail"], crease_width=STROKE["detail"])
        pal = PALETTES[palette]
        outline_12 = [
            (-w, -L), (w, -L), (w, -w), (L, -w), (L, w), (w, w),
            (w, L), (-w, L), (-w, w), (-L, w), (-L, -w), (-w, -w),
        ]
        top_p = [cam.p(x, y, z0 + dz) for x, y in xf45(outline_12)]
        scene.add(layer, f'<polygon points="{pts_str(top_p)}" fill="{pal["top"]}" stroke="{pal["stroke"]}" stroke-width="0.75" stroke-linejoin="round" />')
        return

    raise ValueError(f"Unknown symbol kind: {kind}")


# ==========================================================================
# True 3D Compound-Curvature Saddle Surface (Planar vs. Conformal UV)
# ==========================================================================

def _lerp_hex(c1: Tuple[int, int, int], c2: Tuple[int, int, int], t: float) -> str:
    t = max(0.0, min(1.0, t))
    r = round(c1[0] + (c2[0] - c1[0]) * t)
    g = round(c1[1] + (c2[1] - c1[1]) * t)
    b = round(c1[2] + (c2[2] - c1[2]) * t)
    return f"#{r:02x}{g:02x}{b:02x}"


def draw_compound_saddle(
    scene: SvgScene,
    cam: IsoCamera,
    fn_z: Callable[[float, float], float],
    u_range: Tuple[float, float],
    v_range: Tuple[float, float],
    *,
    u_steps: int = 16,
    v_steps: int = 14,
    thickness: float = 0.55,
    layer: str = "substrate",
    show_uv_grid: bool = False,
    uv_tint: str = "#cbd5e1",
    halftone_shadow: bool = True,
) -> None:
    """Render a solid 3D compound-curved steel mold block with smooth Lambertian shading & crisp silhouette."""
    u0, u1 = u_range
    v0, v1 = v_range
    us = [u0 + (u1 - u0) * i / u_steps for i in range(u_steps + 1)]
    vs = [v0 + (v1 - v0) * j / v_steps for j in range(v_steps + 1)]

    # Light direction from upper-left
    lx, ly, lz = -0.38, 0.45, 0.81

    # 1. Back-to-front shaded surface strips (strokeless with 0.35px fill bleed)
    cells = []
    eps = 0.02
    for i in range(u_steps):
        for j in range(v_steps):
            ua, ub = us[i], us[i + 1]
            va, vb = vs[j], vs[j + 1]
            um, vm = (ua + ub) * 0.5, (va + vb) * 0.5
            dz_du = (fn_z(um + eps, vm) - fn_z(um - eps, vm)) / (2 * eps)
            dz_dv = (fn_z(um, vm + eps) - fn_z(um, vm - eps)) / (2 * eps)
            nx, ny, nz = -dz_du, -dz_dv, 1.0
            nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
            nx, ny, nz = nx / nlen, ny / nlen, nz / nlen
            ndotl = max(0.0, min(1.0, nx * lx + ny * ly + nz * lz))
            shade = 1.0 - ndotl
            fill = _lerp_hex((255, 255, 255), (230, 234, 240), shade * 1.18)
            quad = [
                cam.p(ua, va, fn_z(ua, va)),
                cam.p(ub, va, fn_z(ub, va)),
                cam.p(ub, vb, fn_z(ub, vb)),
                cam.p(ua, vb, fn_z(ua, vb)),
            ]
            depth = um + vm
            cells.append((depth, fill, shade, um, vm, quad))

    cells.sort(key=lambda c: c[0])
    for _, fill, shade, um, vm, quad in cells:
        scene.add(layer, f'<polygon points="{pts_str(quad)}" fill="{fill}" stroke="{fill}" stroke-width="0.3" />')
        if halftone_shadow and shade > 0.34:
            px, py = cam.p(um, vm, fn_z(um, vm))
            rad = 0.42 + (shade - 0.34) * 0.9
            scene.add(layer, f'<circle cx="{fmt(px)}" cy="{fmt(py)}" r="{fmt(rad)}" fill="#64748b" opacity="0.28" />')

    # 2. Front-left wall (v = v1) and Front-right wall (u = u1) giving real machined steel thickness
    z_base = min(fn_z(u, v) for u in us for v in vs) - thickness
    fl_top = [cam.p(u, v1, fn_z(u, v1)) for u in us]
    fl_bot = [cam.p(u, v1, z_base) for u in reversed(us)]
    scene.add(layer, f'<polygon points="{pts_str(fl_top + fl_bot)}" fill="#f4f6f9" stroke="#565e6d" stroke-width="0.75" stroke-linejoin="round" />')

    fr_top = [cam.p(u1, v, fn_z(u1, v)) for v in vs]
    fr_bot = [cam.p(u1, v, z_base) for v in reversed(vs)]
    scene.add(layer, f'<polygon points="{pts_str(fr_top + fr_bot)}" fill="#e5e8ef" stroke="#565e6d" stroke-width="0.75" stroke-linejoin="round" />')

    # 3. Whisper-faint conformal UV hairlines (0.45px) if enabled
    if show_uv_grid:
        for i in range(2, u_steps, 2):
            pts = [cam.p(us[i], v, fn_z(us[i], v)) for v in vs]
            scene.add(layer, f'<polyline points="{pts_str(pts)}" fill="none" stroke="{uv_tint}" stroke-width="0.5" opacity="0.7" />')
        for j in range(2, v_steps, 2):
            pts = [cam.p(u, vs[j], fn_z(u, vs[j])) for u in us]
            scene.add(layer, f'<polyline points="{pts_str(pts)}" fill="none" stroke="{uv_tint}" stroke-width="0.5" opacity="0.7" />')

    # 4. Crisp outer silhouette contour (1.1px)
    back_left = [cam.p(u0, v, fn_z(u0, v)) for v in reversed(vs)]
    back_right = [cam.p(u, v0, fn_z(u, v0)) for u in us]
    outer_loop = (
        back_left
        + back_right[1:]
        + [cam.p(u1, v0, z_base), cam.p(u1, v1, z_base), cam.p(u0, v1, z_base)]
    )
    scene.add(layer, f'<polygon points="{pts_str(outer_loop)}" fill="none" stroke="#11141a" stroke-width="1.25" stroke-linejoin="round" />')
    # Subtle front crest creases
    scene.add(layer, f'<polyline points="{pts_str(fl_top)}" fill="none" stroke="#565e6d" stroke-width="0.75" />')
    scene.add(layer, f'<polyline points="{pts_str(fr_top)}" fill="none" stroke="#565e6d" stroke-width="0.75" />')


def project_glyph_on_surface(
    scene: SvgScene,
    cam: IsoCamera,
    fn_z: Callable[[float, float], float],
    kind: str,
    u: float,
    v: float,
    radius: float,
    *,
    mode: str = "conformal",
    stroke: str = "#2563eb",
    stroke_width: float = STROKE["edge"],
    fill: str = "none",
    layer: str = "upper_relief",
) -> None:
    """
    Project a crisp △ ○ × □ vector glyph onto a 3D compound-curved surface z = fn_z(u, v).
    - 'conformal': uses the true local orthonormal tangent frame (t_u, t_v) so symbols stay 1:1 on steep curves.
    - 'planar': drops straight down in world (u, v) from a flat 2D stencil, visibly stretching on steep slopes!
    """
    eps = 0.015
    dz_du = (fn_z(u + eps, v) - fn_z(u - eps, v)) / (2 * eps)
    dz_dv = (fn_z(u, v + eps) - fn_z(u, v - eps)) / (2 * eps)

    # Local orthonormal tangent basis on the curved surface
    tu = (1.0, 0.0, dz_du)
    tu_len = math.sqrt(tu[0] ** 2 + tu[1] ** 2 + tu[2] ** 2)
    eu = (tu[0] / tu_len, tu[1] / tu_len, tu[2] / tu_len)

    # Orthogonalize tv against eu
    tv = (0.0, 1.0, dz_dv)
    dot = tv[0] * eu[0] + tv[1] * eu[1] + tv[2] * eu[2]
    tv_o = (tv[0] - dot * eu[0], tv[1] - dot * eu[1], tv[2] - dot * eu[2])
    tv_len = math.sqrt(tv_o[0] ** 2 + tv_o[1] ** 2 + tv_o[2] ** 2)
    ev = (tv_o[0] / tv_len, tv_o[1] / tv_len, tv_o[2] / tv_len)

    def map_pt(lu: float, lv: float) -> Tuple[float, float]:
        if mode == "conformal":
            # Step exact arc-length distances along true surface tangents (1:1 conformal!)
            du = lu * eu[0] + lv * ev[0]
            dv = lu * eu[1] + lv * ev[1]
            return cam.p(u + du, v + dv, fn_z(u + du, v + dv) + 0.015)
        else:
            # Planar drop from flat sheet -> slope secant stretches glyph along steep flank!
            # Exaggerate physical flank stretch slightly where slope is steep so distortion reads cleanly.
            slope_u = math.sqrt(1.0 + dz_du * dz_du)
            slope_v = math.sqrt(1.0 + dz_dv * dz_dv)
            pu = u + lu * (1.0 + (slope_u - 1.0) * 1.45)
            pv = v + lv * (1.0 + (slope_v - 1.0) * 1.45)
            return cam.p(pu, pv, fn_z(pu, pv) + 0.015)

    if kind == "circle":
        pts = [map_pt(radius * math.cos(2 * math.pi * k / 24), radius * math.sin(2 * math.pi * k / 24)) for k in range(24)]
        scene.add(layer, f'<polygon points="{pts_str(pts)}" fill="{fill}" stroke="{stroke}" stroke-width="{fmt(stroke_width)}" stroke-linejoin="round" />')
    elif kind == "square":
        r = radius * 0.88
        pts = [map_pt(x, y) for x, y in [(-r, -r), (r, -r), (r, r), (-r, r)]]
        scene.add(layer, f'<polygon points="{pts_str(pts)}" fill="{fill}" stroke="{stroke}" stroke-width="{fmt(stroke_width)}" stroke-linejoin="round" />')
    elif kind == "triangle":
        pts = [map_pt(radius * 1.08 * math.cos(math.radians(90 + 120 * k)), radius * 1.08 * math.sin(math.radians(90 + 120 * k))) for k in range(3)]
        scene.add(layer, f'<polygon points="{pts_str(pts)}" fill="{fill}" stroke="{stroke}" stroke-width="{fmt(stroke_width)}" stroke-linejoin="round" />')
    elif kind == "cross":
        r = radius * 0.85
        a1, a2 = map_pt(-r, -r), map_pt(r, r)
        b1, b2 = map_pt(r, -r), map_pt(-r, r)
        scene.add(layer, f'<line x1="{fmt(a1[0])}" y1="{fmt(a1[1])}" x2="{fmt(a2[0])}" y2="{fmt(a2[1])}" stroke="{stroke}" stroke-width="{fmt(stroke_width)}" stroke-linecap="round" />')
        scene.add(layer, f'<line x1="{fmt(b1[0])}" y1="{fmt(b1[1])}" x2="{fmt(b2[0])}" y2="{fmt(b2[1])}" stroke="{stroke}" stroke-width="{fmt(stroke_width)}" stroke-linecap="round" />')


# ==========================================================================
# 2.5D Oblique Architectural Section Helper (For Undistorted Mechanical Cutaways)
# ==========================================================================

def oblique_extrude_path(
    profile_pts: Sequence[Tuple[float, float]],
    dx: float = 16.0,
    dy: float = -12.0,
    *,
    top_fill: str = "#f4f6f9",
    side_fill: str = "#e5e8ef",
    crease: str = "#565e6d",
    crease_w: float = STROKE["edge"],
) -> List[str]:
    """Generate receding top/right 2.5D oblique extrusion quads behind an undistorted orthographic front profile."""
    out: List[str] = []
    n = len(profile_pts)
    for i in range(n - 1):
        x1, y1 = profile_pts[i]
        x2, y2 = profile_pts[i + 1]
        # Draw visible receding faces where edge exposes upper-right extrusion (+dx, +dy)
        # Outward normal for clockwise top profile segments points upward/right
        ex, ey = x2 - x1, y2 - y1
        # Cross product of edge vector with extrusion vector (dx, dy)
        cross = ex * dy - ey * dx
        if cross < -0.5:
            quad = [(x1, y1), (x2, y2), (x2 + dx, y2 + dy), (x1 + dx, y1 + dy)]
            fill = top_fill if abs(ex) >= abs(ey) else side_fill
            out.append(
                f'<polygon points="{pts_str(quad)}" fill="{fill}" stroke="{crease}" '
                f'stroke-width="{fmt(crease_w)}" stroke-linejoin="round" />'
            )
    return out
