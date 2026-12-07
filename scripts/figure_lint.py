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
ALLOWED_HEX = {c.lower() for c in INK.values()} | {
    c.lower() for pal in PALETTES.values() for c in pal.values()
}

_HEX_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")
_DEFS_RE = re.compile(r"<defs>.*?</defs>", re.S)
_EL_RE = re.compile(r"<(path|line|polyline|polygon|rect|circle|ellipse)\b([^>]*)>", re.S)
_ATTR_RE = re.compile(r'([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*"([^"]*)"')


def _is_warm_grey(hex6: str) -> bool:
    h = hex6.lower().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    near_neutral = max(r, g, b) - min(r, g, b) < 30
    return near_neutral and r > b and ("#" + h) not in ALLOWED_HEX


def lint_static_text(name: str, text: str, *, is_svg: bool) -> List[str]:
    errs: List[str] = []
    for m in _HEX_RE.finditer(text):
        if _is_warm_grey(m.group(0)):
            line = text.count("\n", 0, m.start()) + 1
            errs.append(f"{name}:{line}: warm-grey colour {m.group(0)} (use a cool INK token)")
    if not is_svg:
        return errs
    vb = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', text)
    if vb:
        w, h = float(vb.group(1)), float(vb.group(2))
        if w != CANVAS_W or int(h) not in CANVAS_TIERS.values():
            errs.append(f"{name}: canvas {w:g}x{h:g} is not a v4 tier (680 x {sorted(CANVAS_TIERS.values())})")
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
    for m in re.finditer(r"<text\b([^>]*)>", body):
        attrs = dict(_ATTR_RE.findall(m.group(1)))
        fs = attrs.get("font-size")
        if fs is not None and abs(float(fs) - LABEL_SIZE) > 0.01:
            errs.append(f"{name}: <text> font-size={fs} (single label size is {LABEL_SIZE:g})")
    return errs


# --------------------------------------------------------------------------- rendered
GEOMETRY_LINT_JS = r"""
(svg) => {
  const errs = [];
  const visible = el => { for (let n = el; n && n.nodeType === 1; n = n.parentNode) {
      const cs = getComputedStyle(n);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return false;
      if (n === svg) break; }
    return true; };
  const ignored = el => !!el.closest('[data-lint="ignore"]');
  const vb = svg.viewBox.baseVal; const R = svg.getBoundingClientRect(); const k = R.width / vb.width;
  const toVB = (x, y) => [(x - R.left) / k, (y - R.top) / k];
  const texts = [...svg.querySelectorAll('text')].filter(t => visible(t) && t.textContent.trim() && !ignored(t)).map(t => {
    const r = t.getBoundingClientRect(); const [x0, y0] = toVB(r.left, r.top); const [x1, y1] = toVB(r.right, r.bottom);
    // tighten glyph box to cap-height band (line box includes generous ascent/descent)
    const h = y1 - y0; return {el: t, s: t.textContent.trim(), box: [x0, y0 + h * 0.18, x1, y1 - h * 0.14]};
  });
  // 1. text vs text
  for (let i = 0; i < texts.length; i++) for (let j = i + 1; j < texts.length; j++) {
    const a = texts[i].box, b = texts[j].box;
    if (a[0] < b[2] + 3 && a[2] + 3 > b[0] && a[1] < b[3] + 2 && a[3] + 2 > b[1]) errs.push(`text overlap: '${texts[i].s}' x '${texts[j].s}'`);
  }
  const geo = [...svg.querySelectorAll('path,line,polyline,polygon,rect,circle,ellipse')]
    .filter(g => !g.closest('defs,pattern,marker,clipPath,mask') && visible(g) && !ignored(g));
  const pt = svg.createSVGPoint();
  const isWhite = f => /^rgb\(255, 255, 255\)$/.test(f) || f === '#ffffff' || f === 'white';
  const leaders = geo.filter(g => g.getAttribute('data-role') === 'leader' || (g.tagName === 'path' && /-dot/.test(g.getAttribute('marker-start') || '') && getComputedStyle(g).fill === 'none'));
  // 2/3. text vs stroke & text on fill
  for (const g of geo) {
    const cs = getComputedStyle(g);
    const sw = parseFloat(cs.strokeWidth) || 0;
    const stroked = cs.stroke !== 'none' && sw > 0 && parseFloat(cs.strokeOpacity || 1) > 0.15 && !(cs.stroke === cs.fill && sw <= 0.35);
    const filled = cs.fill !== 'none' && !isWhite(cs.fill) && parseFloat(cs.fillOpacity || 1) * parseFloat(cs.opacity || 1) > 0.05;
    const m = g.getScreenCTM(); let len = 0; try { len = g.getTotalLength(); } catch (e) {}
    const samples = [];
    if (stroked && len > 0) for (let d = 0; d <= len; d += 0.8) { const p = g.getPointAtLength(d); pt.x = p.x; pt.y = p.y; const s = pt.matrixTransform(m); samples.push(toVB(s.x, s.y)); }
    const role = g.getAttribute('data-role') || g.tagName;
    for (const t of texts) {
      const [x0, y0, x1, y1] = t.box; const pad = 2.0;
      let hit = 0; for (const [x, y] of samples) if (x > x0 - pad && x < x1 + pad && y > y0 - pad && y < y1 + pad) hit++;
      if (hit >= 2) { errs.push(`text on stroke: '${t.s}' touches <${role}> (${cs.stroke}, ${sw}px)`); continue; }
      if (filled) {
        const inv = m.inverse(); let c = 0;
        for (const [fx, fy] of [[.1,.5],[.3,.5],[.5,.5],[.7,.5],[.9,.5]]) {
          pt.x = R.left + (x0 + (x1 - x0) * fx) * k; pt.y = R.top + (y0 + (y1 - y0) * fy) * k;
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
