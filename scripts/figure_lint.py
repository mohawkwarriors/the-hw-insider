#!/usr/bin/env python3
"""
Blueprint Explainer Kit (v4) — Figure Lint (hard quality gate)

Two layers of checks so overlaps and drift can never ship again:

1. STATIC token lint (pure Python, on SVG / JS source text)
   - stroke-width must be a v4 tier (iso_draw.STROKE) — except same-colour seam bleeds (stroke == fill)
   - no warm-grey hex colours (near-neutral with red > blue) outside the token allowlist
   - every <text> must use the single label size (no font-size overrides other than 11)
   - every figure SVG must use a canvas tier (680 x 240 | 300 | 420)

2. RENDERED geometry lint (Chromium, real glyph boxes + real stroke geometry)
   - text vs text overlap
   - text vs stroke (any visible stroke passing through a label box)
   - text on fill (label sitting on a non-white fill, stipple or hatch)
   - leader crossings (a leader may cross at most ONE outline: the object it anchors into)
   - leader vs leader crossings
   - bottom-right corner tag must not duplicate an in-figure label (html mode)
   - interactive figures are re-linted at min / mid / max of every range input (html mode)

Usage:
  python scripts/figure_lint.py dist/lego-brick/index.html            # rendered + states
  python scripts/figure_lint.py diagrams/lego                          # static + rendered per SVG
  python scripts/figure_lint.py diagrams/lego --static-only
Exit code is non-zero when any error is found.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import Dict, List

KIT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from iso_draw import CANVAS_TIERS, CANVAS_W, INK, LABEL_SIZE, PALETTES, SEAM_WIDTH, STROKE  # noqa: E402

ALLOWED_WIDTHS = sorted(set(STROKE.values()))
ALLOWED_HEX = (
    {c.lower() for c in INK.values()}
    | {c.lower() for pal in PALETTES.values() for c in pal.values()}
    | {"#fff", "#ffffff", "#f5f8ff", "#93b4e8", "#64748b"}
)

_HEX_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
_DEFS_RE = re.compile(r"<defs>.*?</defs>", re.S)
_EL_RE = re.compile(r"<(path|line|polyline|polygon|rect|circle|ellipse)\b([^>]*)>", re.S)
_ATTR_RE = re.compile(r'([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*"([^"]*)"')


def _expand_hex(hex_str: str) -> str:
    h = hex_str.lower().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return h


def _is_warm_grey(hex6: str) -> bool:
    h = _expand_hex(hex6)
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    near_neutral = max(r, g, b) - min(r, g, b) < 30
    return near_neutral and r > b and ("#" + h) not in ALLOWED_HEX


def _is_offbrand_hue(hex6: str) -> bool:
    h = _expand_hex(hex6)
    if ("#" + h) in ALLOWED_HEX:
        return False
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return (max(r, g, b) - min(r, g, b)) >= 25


def lint_static_text(name: str, text: str, *, is_svg: bool) -> List[str]:
    errs: List[str] = []
    for m in _HEX_RE.finditer(text):
        tok = m.group(0)
        if _is_warm_grey(tok):
            line = text.count("\n", 0, m.start()) + 1
            errs.append(f"{name}:{line}: warm-grey colour {tok} (use a cool INK token)")
        elif is_svg and _is_offbrand_hue(tok):
            line = text.count("\n", 0, m.start()) + 1
            errs.append(f"{name}:{line}: off-brand colour {tok} (use cool-neutral + cobalt/defect tokens)")
    if not is_svg:
        return errs

    vb = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', text)
    if vb:
        w, h = float(vb.group(1)), float(vb.group(2))
        if w != CANVAS_W or int(h) not in CANVAS_TIERS.values():
            errs.append(f"{name}: canvas {w:g}x{h:g} is not a v4 tier (680 x {sorted(CANVAS_TIERS.values())})")

    svg_tag = re.search(r"<svg\b([^>]*)>", text, re.S)
    if svg_tag:
        s_attrs = dict(_ATTR_RE.findall(svg_tag.group(1)))
        if not s_attrs.get("aria-label", "").strip():
            errs.append(f"{name}: <svg> must define a non-empty aria-label")

    for pat, label in (
        (r"<filter\b", "<filter>"),
        (r"drop-shadow\s*\(", "drop-shadow()"),
        (r"<linearGradient\b", "<linearGradient>"),
        (r"<radialGradient\b", "<radialGradient>"),
    ):
        if re.search(pat, text, re.I):
            errs.append(f"{name}: visual gimmick {label} is banned in v4 flat technical plates")

    body = _DEFS_RE.sub("", text)
    for m in _EL_RE.finditer(body):
        attrs = dict(_ATTR_RE.findall(m.group(2)))
        if attrs.get("data-lint") == "ignore":
            continue
        sw = attrs.get("stroke-width")
        if sw is None:
            continue
        try:
            v = float(sw)
        except ValueError:
            continue
        stroke = attrs.get("stroke", "").lower()
        fill = attrs.get("fill", "").lower()
        if abs(v - SEAM_WIDTH) < 0.011 and stroke and stroke == fill:
            continue
        if not any(abs(v - a) < 0.011 for a in ALLOWED_WIDTHS):
            line = body.count("\n", 0, m.start()) + 1
            errs.append(f"{name}:~{line}: <{m.group(1)}> stroke-width={sw} is off-tier (allowed {ALLOWED_WIDTHS})")
    for m in re.finditer(r"<text\b([^>]*)>", body, re.S):
        attrs = dict(_ATTR_RE.findall(m.group(1)))
        if attrs.get("data-lint") == "ignore":
            continue
        fs = attrs.get("font-size")
        if fs is not None and abs(float(fs) - LABEL_SIZE) > 0.01:
            errs.append(f"{name}: <text> font-size={fs} (single label size is {LABEL_SIZE:g})")
        fw = attrs.get("font-weight")
        if fw is not None and fw not in ("400", "normal"):
            errs.append(f"{name}: <text> font-weight={fw} (single weight is 400)")
        tr = attrs.get("transform", "")
        if "rotate(" in tr:
            errs.append(f"{name}: rotated <text> transform='{tr}' is banned (all labels stay horizontal)")
        cls = attrs.get("class", "")
        if not any(tok == "ms-lbl" or tok.startswith("ms-lbl-") for tok in cls.split()):
            errs.append(f"{name}: <text> missing ms-lbl class (got class='{cls}')")
    return errs


# --------------------------------------------------------------------------- rendered
GEOMETRY_LINT_JS = r"""
(svg) => {
  const errs = [];
  const visible = el => { for (let n = el; n && n.nodeType === 1; n = n.parentNode) {
      const cs = getComputedStyle(n);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) <= 0.01) return false;
      if (n === svg) break; }
    return true; };
  const ignored = el => !!el.closest('[data-lint="ignore"]');
  const vb = svg.viewBox.baseVal; const R = svg.getBoundingClientRect(); const k = R.width / vb.width;
  const toVB = (x, y) => [(x - R.left) / k + vb.x, (y - R.top) / k + vb.y];
  const pt = svg.createSVGPoint();

  const texts = [...svg.querySelectorAll('text')].filter(t => visible(t) && t.textContent.trim() && !ignored(t)).map(t => {
    const r = t.getBoundingClientRect(); const [x0, y0] = toVB(r.left, r.top); const [x1, y1] = toVB(r.right, r.bottom);
    const cs = getComputedStyle(t);
    const h = y1 - y0;
    return {
      el: t, s: t.textContent.trim(), role: t.getAttribute('data-role') || '',
      anchor: t.getAttribute('text-anchor') || 'start', xRaw: parseFloat(t.getAttribute('x') || '0'),
      fontFamily: cs.fontFamily || '', fontWeight: String(cs.fontWeight || ''),
      box: [x0, y0 + h * 0.18, x1, y1 - h * 0.14],
    };
  });

  // 1. text vs text overlap
  for (let i = 0; i < texts.length; i++) for (let j = i + 1; j < texts.length; j++) {
    const a = texts[i].box, b = texts[j].box;
    if (a[0] < b[2] + 3 && a[2] + 3 > b[0] && a[1] < b[3] + 2 && a[3] + 2 > b[1]) errs.push(`text overlap: '${texts[i].s}' x '${texts[j].s}'`);
  }

  // 1b. Computed font consistency
  for (const t of texts) {
    if (!/JetBrains Mono/i.test(t.fontFamily)) errs.push(`font mismatch on '${t.s}': '${t.fontFamily}' (expected JetBrains Mono)`);
    if (t.fontWeight !== '400') errs.push(`font-weight mismatch on '${t.s}': ${t.fontWeight} (expected 400)`);
  }

  const geo = [...svg.querySelectorAll('path,line,polyline,polygon,rect,circle,ellipse')]
    .filter(g => !g.closest('defs,pattern,marker,clipPath,mask') && visible(g) && !ignored(g));
  const isWhite = f => /^rgb\(255, 255, 255\)$/.test(f) || f === '#ffffff' || f === 'white';
  const leaders = geo.filter(g => g.getAttribute('data-role') === 'leader' || (g.tagName === 'path' && /-dot/.test(g.getAttribute('marker-start') || '') && getComputedStyle(g).fill === 'none'));
  const dims = geo.filter(g => ['dim', 'dim-ext'].includes(g.getAttribute('data-role')));
  const dimSamples = [];

  // 2/3. text clearance (>= 3.5px) & text on fill
  for (const g of geo) {
    const cs = getComputedStyle(g);
    const sw = parseFloat(cs.strokeWidth) || 0;
    const stroked = cs.stroke !== 'none' && sw > 0 && parseFloat(cs.strokeOpacity || 1) > 0.15 && !(cs.stroke === cs.fill && sw <= 0.35);
    const filled = cs.fill !== 'none' && !isWhite(cs.fill) && parseFloat(cs.fillOpacity || 1) * parseFloat(cs.opacity || 1) > 0.05;
    const m = g.getScreenCTM(); let len = 0; try { len = g.getTotalLength(); } catch (e) {}
    const samples = [];
    const role = g.getAttribute('data-role') || g.tagName;
    if (stroked && len > 0) {
      for (let d = 0; d <= len; d += 0.8) {
        const p = g.getPointAtLength(d); pt.x = p.x; pt.y = p.y;
        const s = pt.matrixTransform(m); const vbp = toVB(s.x, s.y);
        samples.push(vbp);
        if (role === 'dim' || role === 'dim-ext') dimSamples.push({ p: vbp, role });
      }
    }
    for (const t of texts) {
      const [x0, y0, x1, y1] = t.box;
      let minDist = Infinity;
      for (const [x, y] of samples) {
        const dx = Math.max(x0 - x, 0, x - x1), dy = Math.max(y0 - y, 0, y - y1);
        const dist = Math.hypot(dx, dy);
        if (dist < minDist) minDist = dist;
      }
      if (minDist < 3.5) {
        const msg = minDist < 0.8 ? `text on stroke: '${t.s}' touches <${role}> (${cs.stroke}, ${sw}px)`
          : `text too close to stroke (${minDist.toFixed(1)}px < 3.5px): '${t.s}' near <${role}>`;
        errs.push(msg);
        continue;
      }
      if (filled) {
        const inv = m.inverse(); let c = 0;
        for (const [fx, fy] of [[.1,.5],[.3,.5],[.5,.5],[.7,.5],[.9,.5]]) {
          pt.x = R.left + (x0 + (x1 - x0) * fx - vb.x) * k; pt.y = R.top + (y0 + (y1 - y0) * fy - vb.y) * k;
          if (g.isPointInFill(pt.matrixTransform(inv))) c++; }
        if (c >= 1) errs.push(`text on fill: '${t.s}' sits on <${role}> fill ${cs.fill}`);
      }
    }
  }

  // 4. leader crossings (allowed <= 1: the outline of the object it anchors into)
  const outlines = geo.filter(g => { const cs = getComputedStyle(g); const sw = parseFloat(cs.strokeWidth) || 0;
    return !leaders.includes(g) && cs.stroke !== 'none' && sw >= 0.7 && !(cs.stroke === cs.fill && sw <= 0.35) && !['dim','dim-ext'].includes(g.getAttribute('data-role')); });
  const polyOf = L => { const len = L.getTotalLength(); const m = L.getScreenCTM(); const out = [];
    for (let d = 0; d <= len; d += 1.2) { const p = L.getPointAtLength(d); pt.x = p.x; pt.y = p.y; const s = pt.matrixTransform(m); out.push(toVB(s.x, s.y)); } return out; };
  const lpolys = leaders.map(polyOf);
  leaders.forEach((L, li) => {
    const len = L.getTotalLength(); const m = L.getScreenCTM(); let crossings = 0; const names = [];
    for (const S of outlines) {
      const inv = S.getScreenCTM().inverse(); let inside = false;
      for (let d = 4.5; d <= len - 2; d += 0.9) {
        const p = L.getPointAtLength(d); pt.x = p.x; pt.y = p.y; const sp = pt.matrixTransform(m);
        let st = false; try { st = S.isPointInStroke(sp.matrixTransform(inv)); } catch (e) {}
        if (st && !inside) { crossings++; names.push(S.getAttribute('data-role') || S.tagName); }
        inside = st;
      }
    }
    if (crossings > 1) {
      const lbl = (() => { const end = lpolys[li][lpolys[li].length - 1]; let best = null, bd = 1e9;
        for (const t of texts) { const cx = (t.box[0] + t.box[2]) / 2, cy = (t.box[1] + t.box[3]) / 2;
          const d = Math.min(Math.abs(end[0] - t.box[0]), Math.abs(end[0] - t.box[2])) + Math.abs(end[1] - cy); if (d < bd) { bd = d; best = t.s; } } return best; })();
      errs.push(`leader crossing: leader for '${lbl}' crosses ${crossings} outlines (${names.slice(0,4).join(', ')}) — max 1`);
    }
    // 4b. No leader anchored onto a dimension element
    if (lpolys[li].length > 0 && dimSamples.length > 0) {
      const a0 = lpolys[li][0], a1 = lpolys[li][lpolys[li].length - 1];
      for (const ep of [a0, a1]) {
        const hit = dimSamples.find(ds => Math.hypot(ep[0] - ds.p[0], ep[1] - ds.p[1]) <= 5.0);
        if (hit) { errs.push(`leader-on-dimension: callout leader touches <${hit.role}> — label dimensions directly`); break; }
      }
    }
  });

  // 5. leader vs leader
  const segX = (p, q, r, s) => { const d = (q[0]-p[0])*(s[1]-r[1]) - (q[1]-p[1])*(s[0]-r[0]); if (Math.abs(d) < 1e-9) return false;
    const u = ((r[0]-p[0])*(s[1]-r[1]) - (r[1]-p[1])*(s[0]-r[0])) / d; const v = ((r[0]-p[0])*(q[1]-p[1]) - (r[1]-p[1])*(q[0]-p[0])) / d;
    return u > 0.02 && u < 0.98 && v > 0.02 && v < 0.98; };
  for (let i = 0; i < lpolys.length; i++) for (let j = i + 1; j < lpolys.length; j++) {
    let x = false; const A = lpolys[i], B = lpolys[j];
    for (let a = 0; a < A.length - 1 && !x; a += 2) for (let b = 0; b < B.length - 1 && !x; b += 2) x = segX(A[a], A[Math.min(a+2, A.length-1)], B[b], B[Math.min(b+2, B.length-1)]);
    if (x) errs.push(`leader x leader: two leaders cross each other (#${i + 1} and #${j + 1})`);
  }

  // 6. Dimension drafting integrity: strict 0/30/90 axis alignment & non-headless dim-text
  const dimTexts = texts.filter(t => t.role === 'dim-text');
  for (const d of dims) {
    if (d.tagName !== 'line') continue;
    const m = d.getScreenCTM();
    const x1 = parseFloat(d.getAttribute('x1') || '0'), y1 = parseFloat(d.getAttribute('y1') || '0');
    const x2 = parseFloat(d.getAttribute('x2') || '0'), y2 = parseFloat(d.getAttribute('y2') || '0');
    pt.x = x1; pt.y = y1; const sp1 = pt.matrixTransform(m); const vp1 = toVB(sp1.x, sp1.y);
    pt.x = x2; pt.y = y2; const sp2 = pt.matrixTransform(m); const vp2 = toVB(sp2.x, sp2.y);
    const ln = Math.hypot(vp2[0] - vp1[0], vp2[1] - vp1[1]);
    if (ln >= 6.0) {
      let ang = Math.abs(Math.atan2(vp2[1] - vp1[1], vp2[0] - vp1[0]) * 180 / Math.PI);
      if (ang > 90) ang = 180 - ang;
      if (![0, 30, 90].some(a => Math.abs(ang - a) <= 1.5)) {
        errs.push(`off-axis dimension (${d.getAttribute('data-role')}, angle=${ang.toFixed(1)}°, expected 0°/30°/90°)`);
      }
    }
    if (d.getAttribute('data-role') === 'dim' && ln >= 12.0) {
      const mx = (vp1[0] + vp2[0]) / 2, my = (vp1[1] + vp2[1]) / 2;
      const hasLabel = dimTexts.some(t => {
        const dx = Math.max(t.box[0] - mx, 0, mx - t.box[2]), dy = Math.max(t.box[1] - my, 0, my - t.box[3]);
        return Math.hypot(dx, dy) <= 36.0;
      });
      if (!hasLabel) errs.push(`headless dimension bar (no dim-text label within 36px of midpoint)`);
    }
  }

  // 7. Callout budget (<= 8) & rail vertical spacing (>= 18px)
  const callouts = texts.filter(t => t.role === 'callout');
  if (callouts.length > 8) errs.push(`callout overload: ${callouts.length} callouts (max 8)`);
  const railGroups = new Map();
  for (const c of callouts) {
    const key = `${c.anchor}|${Math.round(c.xRaw / 4)}`;
    if (!railGroups.has(key)) railGroups.set(key, []);
    railGroups.get(key).push({ y: (c.box[1] + c.box[3]) / 2, s: c.s });
  }
  for (const [, grp] of railGroups) {
    grp.sort((a, b) => a.y - b.y);
    for (let i = 0; i < grp.length - 1; i++) {
      const dy = grp[i + 1].y - grp[i].y;
      if (dy < 18.0) errs.push(`crowded rail callouts (${dy.toFixed(1)}px < 18px): '${grp[i].s}' and '${grp[i + 1].s}'`);
    }
  }

  // 8. Heading lane discipline & viewBox framing margins (>= 8px, H asymmetry <= 42px)
  const headings = texts.filter(t => t.role === 'heading');
  if (headings.length > 0) {
    for (const h of headings) if (h.box[3] > 36.0) errs.push(`heading '${h.s}' leaves header lane (bottom=${h.box[3].toFixed(1)} > 36)`);
    for (const t of texts) if (t.role !== 'heading' && t.box[1] < 30.0) errs.push(`label '${t.s}' intrudes into header lane (top=${t.box[1].toFixed(1)} < 30)`);
  }
  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  for (const el of [...geo, ...texts.map(t => t.el)]) {
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) continue;
    const [x0, y0] = toVB(r.left, r.top); const [x1, y1] = toVB(r.right, r.bottom);
    if (x0 < minX) minX = x0; if (y0 < minY) minY = y0;
    if (x1 > maxX) maxX = x1; if (y1 > maxY) maxY = y1;
  }
  if (isFinite(minX)) {
    const L = minX - vb.x, Rm = vb.x + vb.width - maxX, T = minY - vb.y, B = vb.y + vb.height - maxY;
    for (const [side, g] of [['left', L], ['right', Rm], ['top', T], ['bottom', B]]) {
      if (g < 0) errs.push(`viewBox clipped past ${side} edge by ${(-g).toFixed(1)}px`);
      else if (g < 8.0) errs.push(`margin too tight on ${side} edge (${g.toFixed(1)}px < 8px)`);
    }
    if (svg.getAttribute('data-asymmetric') !== 'true' && Math.abs(L - Rm) > 42.0) {
      errs.push(`off-center composition: left=${L.toFixed(1)}px vs right=${Rm.toFixed(1)}px (delta ${Math.abs(L - Rm).toFixed(1)}px > 42px)`);
    }
  }

  return {errs: [...new Set(errs)], labels: texts.map(t => t.s.toLowerCase()), vb: [vb.width, vb.height]};
}
"""


def _lint_svg_handle(svg_handle, fig_id: str) -> tuple[List[str], List[str]]:
    res = svg_handle.evaluate(GEOMETRY_LINT_JS)
    errs = [f"{fig_id}: {e}" for e in res["errs"]]
    w, h = res["vb"]
    if w != CANVAS_W or int(h) not in CANVAS_TIERS.values():
        errs.append(f"{fig_id}: canvas {w:g}x{h:g} is not a v4 tier")
    return errs, res["labels"]


STATE_JS = r"""
(fig, frac) => {
  const inputs = [...fig.querySelectorAll('input[type=range]')];
  for (const inp of inputs) {
    const lo = parseFloat(inp.min || 0), hi = parseFloat(inp.max || 100);
    inp.value = String(lo + (hi - lo) * frac);
    inp.dispatchEvent(new Event('input', {bubbles: true}));
    inp.dispatchEvent(new Event('change', {bubbles: true}));
  }
  return inputs.length;
}
"""


def lint_rendered_html(html_path: Path, page) -> List[str]:
    errors: List[str] = []
    page.goto(html_path.resolve().as_uri(), wait_until="networkidle")
    page.evaluate("() => document.fonts.ready")
    page.wait_for_timeout(250)

    # Cross-figure SVG <defs> ID uniqueness check
    dup_ids = page.evaluate("""() => {
      const seen = new Map(), dups = [];
      for (const svg of document.querySelectorAll('svg.ms-svg')) {
        const fig = svg.closest('figure');
        const fid = fig ? (fig.getAttribute('data-fig-id') || fig.id || 'fig') : 'svg';
        for (const el of svg.querySelectorAll('defs [id]')) {
          if (seen.has(el.id)) dups.push(`duplicate SVG <defs> id '#${el.id}' across ${seen.get(el.id)} and ${fid}`);
          else seen.set(el.id, fid);
        }
      }
      return dups;
    }""")
    errors += dup_ids

    figs = page.locator("figure.ms-figure")
    for i in range(figs.count()):
        fig = figs.nth(i)
        fig_id = fig.get_attribute("data-fig-id") or f"FIG_{i + 1:03d}"
        svg = fig.locator("svg.ms-svg").first
        if not svg.count():
            continue
        errs, labels = _lint_svg_handle(svg, fig_id)
        errors += errs
        br = fig.locator(".ms-figure__tag--br")
        if br.count():
            tag = br.first.inner_text().strip().strip("[] ").strip().lower()
            if tag and any(tag == lab for lab in labels):
                errors.append(f"{fig_id}: corner tag '[ {tag} ]' duplicates an in-figure label (tag = scale/unit only)")
        n_inputs = fig.evaluate("f => f.querySelectorAll('input[type=range]').length")
        if n_inputs:
            mode_btns = fig.locator("button[data-sim-mode]")
            n_modes = mode_btns.count()
            if n_modes > 0:
                init_active = [mi for mi in range(n_modes) if "is-active" in (mode_btns.nth(mi).get_attribute("class") or "")]
                for mi in range(n_modes):
                    mname = mode_btns.nth(mi).get_attribute("data-sim-mode") or f"m{mi}"
                    mode_btns.nth(mi).click()
                    for frac in (0.0, 0.5, 1.0):
                        fig.evaluate(STATE_JS, frac)
                        page.wait_for_timeout(200)
                        errs, _ = _lint_svg_handle(svg, f"{fig_id}[{mname}@{int(frac * 100)}%]")
                        errors += errs
                if init_active:
                    mode_btns.nth(init_active[0]).click()
            else:
                for frac in (0.0, 0.5, 1.0):
                    fig.evaluate(STATE_JS, frac)
                    page.wait_for_timeout(260)
                    errs, _ = _lint_svg_handle(svg, f"{fig_id}@{int(frac * 100)}%")
                    errors += errs
            fig.evaluate(STATE_JS, 0.5)
    return errors


def lint_rendered_svgs(svg_paths: List[Path], page) -> List[str]:
    tokens_css = (KIT_ROOT / "styles" / "tokens.css").read_text(encoding="utf-8")
    diag_css = (KIT_ROOT / "diagrams" / "diagram-tokens.css").read_text(encoding="utf-8")
    from export_figures import _embedded_departure_mono_css  # lazy: avoids PIL import for static runs
    fonts = _embedded_departure_mono_css()
    errors: List[str] = []
    for p in svg_paths:
        doc = (f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{fonts}{tokens_css}{diag_css}"
               f"body{{margin:0}} .w{{width:704px;padding:24px 28px;box-sizing:border-box}} .w svg{{display:block;width:100%;height:auto}}"
               f"</style></head><body><div class='w'>{p.read_text(encoding='utf-8')}</div></body></html>")
        page.set_content(doc, wait_until="load")
        page.evaluate("() => document.fonts.ready")
        errs, _ = _lint_svg_handle(page.locator("svg.ms-svg").first, p.name)
        errors += errs
    return errors


def run(source: Path, *, static_only: bool = False) -> List[str]:
    errors: List[str] = []
    svg_paths: List[Path] = []
    if source.is_dir():
        svg_paths = sorted(source.glob("*.svg"))
        for p in svg_paths:
            errors += lint_static_text(p.name, p.read_text(encoding="utf-8"), is_svg=True)
        for p in sorted(source.glob("*.js")) + sorted(source.glob("*.py")):
            errors += lint_static_text(p.name, p.read_text(encoding="utf-8"), is_svg=False)
    elif source.suffix == ".svg":
        svg_paths = [source]
        errors += lint_static_text(source.name, source.read_text(encoding="utf-8"), is_svg=True)
    if static_only:
        return errors
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1100, "height": 1000})
        if source.suffix in (".html", ".htm"):
            errors += lint_rendered_html(source, page)
        elif svg_paths:
            errors += lint_rendered_svgs(svg_paths, page)
        browser.close()
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description="v4 figure quality gate (tokens + collisions + leaders + states)")
    ap.add_argument("source", type=Path, help="article .html, a diagrams/<slug> directory, or a single .svg")
    ap.add_argument("--static-only", action="store_true")
    args = ap.parse_args()
    errs = run(args.source.resolve(), static_only=args.static_only)
    if errs:
        print(f"FIGURE LINT FAILED — {len(errs)} issue(s):")
        for e in errs:
            print("  ✗", e)
        return 1
    print("FIGURE LINT PASSED — 0 issues")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
