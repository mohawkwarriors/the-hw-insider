#!/usr/bin/env python3
"""
Blueprint Explainer Kit (v2) — Automated 2x/3x Retina PNG Figure Exporter
Exports crisp, frameless, dark-mode-safe PNG plates for Substack, Beehiiv, Ghost, or Buttondown.

Upgrades in v2:
  - Awaits document.fonts.ready so bundled Departure Mono + Newsreader render natively
  - Pure #FFFFFF archival white paper backing (opaque RGB — safe in dark-mode email clients)
  - Preserves rotated FIG_00X corner metadata & captions while stripping [data-export-hide] scrub bars
  - Supports both v2 .ms-figure plates and standalone .svg files/directories
"""

from __future__ import annotations

import argparse
import base64
import json
import sys
from pathlib import Path
from typing import Dict, List

from PIL import Image
from playwright.sync_api import sync_playwright

KIT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
PAPER_HEX = "#ffffff"
PAPER_RGB = (255, 255, 255)


def bake_solid_paper_background(png_path: Path, pad_px: int = 24) -> Dict[str, int | bool]:
    """Flatten any alpha onto pure solid #FFFFFF paper and add clean outer breathing room."""
    with Image.open(png_path) as im:
        rgba = im.convert("RGBA")
        w, h = rgba.size
        canvas = Image.new("RGB", (w + pad_px * 2, h + pad_px * 2), PAPER_RGB)
        canvas.paste(rgba, (pad_px, pad_px), rgba)
        canvas.save(png_path, format="PNG", optimize=True)
        return {
            "width": canvas.width,
            "height": canvas.height,
            "opaque_rgb": canvas.mode == "RGB",
        }


def _embedded_departure_mono_css() -> str:
    rules: List[str] = []
    for fam, fname, wt in [
        ("JetBrains Mono", "JetBrainsMono-Regular.woff2", "400"),
        ("Inter", "Inter-Variable.woff2", "400 700"),
    ]:
        fpath = KIT_ROOT / "fonts" / fname
        if fpath.exists():
            b64 = base64.b64encode(fpath.read_bytes()).decode("ascii")
            rules.append(
                f"@font-face {{ font-family: '{fam}'; "
                f"src: url('data:font/woff2;base64,{b64}') format('woff2'); font-weight: {wt}; font-style: normal; }}"
            )
    return "\n".join(rules)


_SVG_FRAMING_JS = """(svgEl) => {
  if (!svgEl) return null;
  const vb = svgEl.viewBox && svgEl.viewBox.baseVal;
  if (!vb || vb.width <= 0 || vb.height <= 0) return null;

  // Measure visible descendants so opacity="0" animation overlays (e.g. hidden injection arrows)
  // do not skew visible margin/centering metrics.
  const svgRect = svgEl.getBoundingClientRect();
  if (svgRect.width <= 0 || svgRect.height <= 0) return null;
  const sx = vb.width / svgRect.width;
  const sy = vb.height / svgRect.height;

  let minX = Infinity, minY = Infinity, maxX = -Infinity, maxY = -Infinity;
  const tags = 'path,polygon,polyline,line,rect,circle,ellipse,text';
  for (const el of svgEl.querySelectorAll(tags)) {
    if (el.closest('defs,clipPath,mask,marker,pattern')) continue;
    // Walk ancestors for opacity:0 / display:none / visibility:hidden
    let hidden = false;
    let cur = el;
    while (cur && cur !== svgEl) {
      const cs = getComputedStyle(cur);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) <= 0.01) {
        hidden = true;
        break;
      }
      cur = cur.parentElement;
    }
    if (hidden) continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) continue;
    const x0 = (r.left - svgRect.left) * sx + vb.x;
    const y0 = (r.top - svgRect.top) * sy + vb.y;
    const x1 = (r.right - svgRect.left) * sx + vb.x;
    const y1 = (r.bottom - svgRect.top) * sy + vb.y;
    if (x0 < minX) minX = x0;
    if (y0 < minY) minY = y0;
    if (x1 > maxX) maxX = x1;
    if (y1 > maxY) maxY = y1;
  }

  // Also check raw svg.getBBox() strictly for clipping past viewBox edges (visible elements
  // clipped by SVG viewport still report full geometry in getBBox() even when getBoundingClientRect clamps!)
  for (const el of svgEl.querySelectorAll(tags)) {
    if (el.closest('defs,clipPath,mask,marker,pattern')) continue;
    let hidden = false;
    let cur = el;
    while (cur && cur !== svgEl) {
      const cs = getComputedStyle(cur);
      if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) <= 0.01) {
        hidden = true;
        break;
      }
      cur = cur.parentElement;
    }
    if (hidden) continue;
    try {
      const bb = el.getBBox();
      if (bb.width === 0 && bb.height === 0) continue;
      const ctm = el.getCTM();
      const rootCtm = svgEl.getCTM();
      if (ctm && rootCtm) {
        const inv = rootCtm.inverse();
        const m = inv.multiply(ctm);
        const corners = [
          [bb.x, bb.y],
          [bb.x + bb.width, bb.y],
          [bb.x, bb.y + bb.height],
          [bb.x + bb.width, bb.y + bb.height],
        ];
        for (const [cx, cy] of corners) {
          const px = m.a * cx + m.c * cy + m.e;
          const py = m.b * cx + m.d * cy + m.f;
          if (px < minX) minX = px;
          if (py < minY) minY = py;
          if (px > maxX) maxX = px;
          if (py > maxY) maxY = py;
        }
      }
    } catch (_) {}
  }

  if (!isFinite(minX)) return null;
  const left = +(minX - vb.x).toFixed(1);
  const right = +(vb.x + vb.width - maxX).toFixed(1);
  const top = +(minY - vb.y).toFixed(1);
  const bottom = +(vb.y + vb.height - maxY).toFixed(1);
  const asymmetric = svgEl.getAttribute('data-asymmetric') === 'true';
  return {
    viewBox: [vb.width, vb.height],
    margins: { left, right, top, bottom },
    hDelta: +Math.abs(left - right).toFixed(1),
    vDelta: +Math.abs(top - bottom).toFixed(1),
    asymmetric,
  };
}"""


def _evaluate_framing_issues(
    fig_id: str,
    framing: Dict | None,
    *,
    min_margin: float = 8.0,
    max_h_delta: float = 36.0,
    max_v_delta: float = 28.0,
) -> tuple[List[str], List[str]]:
    """Return (clip_errors, balance_warnings) for an exported SVG's measured margins."""
    if not framing:
        return [], []
    m = framing["margins"]
    clip_errors: List[str] = []
    warnings: List[str] = []
    for side in ("left", "right", "top", "bottom"):
        val = m[side]
        if val < -0.5:
            clip_errors.append(
                f"{fig_id}: CLIPPED past {side} edge by {-val:.1f}px "
                f"(margins L={m['left']} R={m['right']} T={m['top']} B={m['bottom']})"
            )
        elif val < min_margin:
            warnings.append(
                f"{fig_id}: tight {side} margin ({val:.1f}px < {min_margin:.0f}px recommended)"
            )
    if not framing.get("asymmetric"):
        if framing["hDelta"] > max_h_delta:
            warnings.append(
                f"{fig_id}: horizontally off-center (L={m['left']}px vs R={m['right']}px, delta {framing['hDelta']}px > {max_h_delta:.0f}px)"
            )
        if framing["vDelta"] > max_v_delta:
            warnings.append(
                f"{fig_id}: vertically off-center (T={m['top']}px vs B={m['bottom']}px, delta {framing['vDelta']}px > {max_v_delta:.0f}px)"
            )
    return clip_errors, warnings


def _report_lint(errors: List[str], allow: bool, browser) -> None:
    if not errors:
        print("  Figure lint: 0 collisions / crossings / token violations")
        return
    for e in errors:
        print(f"    [LINT]  {e}", file=sys.stderr)
    if not allow:
        browser.close()
        raise RuntimeError(
            f"Figure lint failed with {len(errors)} issue(s) (overlaps, leader crossings, off-tier tokens). "
            "Fix the figures, or pass --allow-collisions to export anyway."
        )


def export_from_html(
    html_path: Path,
    out_dir: Path,
    scale: int,
    css_width: int,
    pad_px: int,
    *,
    allow_clip: bool = False,
    strict_framing: bool = False,
    allow_collisions: bool = False,
) -> List[Dict]:
    manifest: List[Dict] = []
    all_clip_errors: List[str] = []
    all_warnings: List[str] = []
    out_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch()
        # v4 hard gate: text/geometry collisions, leader crossings, tiers, corner tags, interactive states
        from figure_lint import lint_rendered_html
        lint_page = browser.new_page(viewport={"width": 1100, "height": 1000})
        lint_errors = lint_rendered_html(html_path, lint_page)
        lint_page.close()
        _report_lint(lint_errors, allow_collisions, browser)
        context = browser.new_context(
            viewport={"width": max(css_width + 120, 960), "height": 1200},
            device_scale_factor=scale,
        )
        page = context.new_page()
        page.goto(html_path.resolve().as_uri(), wait_until="networkidle")
        page.evaluate("() => document.fonts.ready")

        page.evaluate(
            """(targetWidth) => {
                document.body.classList.add('export-mode');
                document.querySelectorAll('figure.ms-figure, figure.bp-figure').forEach((fig) => {
                    fig.style.width = targetWidth + 'px';
                    fig.style.maxWidth = targetWidth + 'px';
                });
            }""",
            css_width,
        )
        page.wait_for_timeout(140)

        figures = page.locator("figure.ms-figure, figure.bp-figure")
        count = figures.count()
        if count == 0:
            browser.close()
            raise RuntimeError(f"No <figure class='ms-figure'> or <figure class='bp-figure'> elements found in {html_path}")

        for idx in range(count):
            fig = figures.nth(idx)
            fig_id = fig.get_attribute("data-fig-id") or f"FIG_{idx + 1:03d}"
            title_attr = fig.get_attribute("data-fig-title")
            if not title_attr:
                t_el = fig.locator(".ms-figure__tag--tr, .bp-figure__title")
                title_attr = t_el.first.inner_text().strip(" []") if t_el.count() else fig_id
            cap_el = fig.locator("figcaption")
            caption_text = cap_el.first.inner_text().strip() if cap_el.count() else ""

            svg_loc = fig.locator("svg").first
            framing = svg_loc.evaluate(_SVG_FRAMING_JS) if svg_loc.count() else None
            clip_errs, warns = _evaluate_framing_issues(fig_id, framing)
            all_clip_errors.extend(clip_errs)
            all_warnings.extend(warns)

            out_file = out_dir / f"{fig_id}.png"
            fig.screenshot(path=str(out_file), animations="disabled")
            img_info = bake_solid_paper_background(out_file, pad_px=pad_px * scale)

            entry = {
                "id": fig_id,
                "file": out_file.name,
                "title": title_attr,
                "caption": caption_text,
                "scale": scale,
                "width_px": img_info["width"],
                "height_px": img_info["height"],
                "opaque_paper_bg": img_info["opaque_rgb"],
                "bytes": out_file.stat().st_size,
            }
            if framing:
                entry["framing"] = framing
            manifest.append(entry)

            m_txt = ""
            if framing:
                m = framing["margins"]
                m_txt = f", margins L={m['left']:.0f} R={m['right']:.0f} T={m['top']:.0f} B={m['bottom']:.0f}"
            print(
                f"  Exported {out_file.name}: {img_info['width']}x{img_info['height']}px "
                f"({out_file.stat().st_size // 1024} KB, opaque={img_info['opaque_rgb']}{m_txt})"
            )
            for err in clip_errs:
                print(f"    [ERROR] {err}", file=sys.stderr)
            for w in warns:
                print(f"    [WARN]  {w}", file=sys.stderr)

        browser.close()

    if all_clip_errors and not allow_clip:
        raise RuntimeError(
            f"Framing check failed with {len(all_clip_errors)} clipped figure(s). "
            "Fix SVG bounds/viewBox or pass --allow-clip to bypass."
        )
    if all_warnings and strict_framing:
        raise RuntimeError(
            f"Strict framing check failed with {len(all_warnings)} centering/margin warning(s)."
        )

    return manifest


def export_from_svgs(
    svg_paths: List[Path],
    out_dir: Path,
    scale: int,
    css_width: int,
    pad_px: int,
    *,
    allow_clip: bool = False,
    strict_framing: bool = False,
    allow_collisions: bool = False,
) -> List[Dict]:
    manifest: List[Dict] = []
    all_clip_errors: List[str] = []
    all_warnings: List[str] = []
    out_dir.mkdir(parents=True, exist_ok=True)

    from figure_lint import lint_rendered_svgs, lint_static_text
    static_errs: List[str] = []
    for sp in svg_paths:
        static_errs += lint_static_text(sp.name, sp.read_text(encoding="utf-8"), is_svg=True)

    tokens_css = (KIT_ROOT / "styles" / "tokens.css").read_text(encoding="utf-8")
    diag_css = (KIT_ROOT / "diagrams" / "diagram-tokens.css").read_text(encoding="utf-8")
    dep_css = _embedded_departure_mono_css()

    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(
            viewport={"width": css_width + 80, "height": 1000},
            device_scale_factor=scale,
        )
        page = context.new_page()
        _report_lint(static_errs + lint_rendered_svgs(svg_paths, page), allow_collisions, browser)

        for svg_path in svg_paths:
            svg_raw = svg_path.read_text(encoding="utf-8")
            doc = f"""<!DOCTYPE html>
            <html><head><meta charset="utf-8"><style>
            {dep_css}
            {tokens_css}
            {diag_css}
            html, body {{ margin: 0; padding: 0; background: {PAPER_HEX}; }}
            .wrap {{
              width: {css_width}px;
              padding: 24px 28px;
              box-sizing: border-box;
              background-color: #ffffff;
              background-image:
                linear-gradient(to right, rgba(17, 24, 39, 0.045) 1px, transparent 1px),
                linear-gradient(to bottom, rgba(17, 24, 39, 0.045) 1px, transparent 1px);
              background-size: 18px 18px;
            }}
            .wrap svg {{ display: block; width: 100%; height: auto; }}
            </style></head>
            <body><div class="wrap" id="stage">{svg_raw}</div></body></html>"""
            page.set_content(doc, wait_until="load")
            page.evaluate("() => document.fonts.ready")

            svg_loc = page.locator("#stage svg").first
            framing = svg_loc.evaluate(_SVG_FRAMING_JS) if svg_loc.count() else None
            clip_errs, warns = _evaluate_framing_issues(svg_path.name, framing)
            all_clip_errors.extend(clip_errs)
            all_warnings.extend(warns)

            out_file = out_dir / f"{svg_path.stem}.png"
            page.locator("#stage").screenshot(path=str(out_file), animations="disabled")
            img_info = bake_solid_paper_background(out_file, pad_px=pad_px * scale)
            entry = {
                "id": svg_path.stem,
                "file": out_file.name,
                "source": svg_path.name,
                "scale": scale,
                "width_px": img_info["width"],
                "height_px": img_info["height"],
                "opaque_paper_bg": img_info["opaque_rgb"],
                "bytes": out_file.stat().st_size,
            }
            if framing:
                entry["framing"] = framing
            manifest.append(entry)

            m_txt = ""
            if framing:
                m = framing["margins"]
                m_txt = f", margins L={m['left']:.0f} R={m['right']:.0f} T={m['top']:.0f} B={m['bottom']:.0f}"
            print(
                f"  Exported {out_file.name}: {img_info['width']}x{img_info['height']}px "
                f"({out_file.stat().st_size // 1024} KB{m_txt})"
            )
            for err in clip_errs:
                print(f"    [ERROR] {err}", file=sys.stderr)
            for w in warns:
                print(f"    [WARN]  {w}", file=sys.stderr)

        browser.close()

    if all_clip_errors and not allow_clip:
        raise RuntimeError(
            f"Framing check failed with {len(all_clip_errors)} clipped SVG(s). "
            "Fix SVG bounds/viewBox or pass --allow-clip to bypass."
        )
    if all_warnings and strict_framing:
        raise RuntimeError(
            f"Strict framing check failed with {len(all_warnings)} centering/margin warning(s)."
        )

    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Export v2 Blueprint HTML figures or SVG files to dark-mode-safe 2x/3x retina PNGs with automated framing checks."
    )
    parser.add_argument("source", type=Path, help="HTML article file, single .svg file, or directory of .svg files")
    parser.add_argument("--out", type=Path, default=None, help="Output directory for PNGs + manifest.json")
    parser.add_argument("--scale", type=int, default=2, choices=[1, 2, 3], help="Retina pixel scale factor (default: 2)")
    parser.add_argument("--width", type=int, default=704, help="Logical CSS figure width before outer pad (default: 704 -> 1456px @2x with 12px pad)")
    parser.add_argument("--pad", type=int, default=12, help="Outer pure white margin in CSS px before scaling (default: 12)")
    parser.add_argument("--strict-framing", action="store_true", help="Exit non-zero on centering imbalance or tight margins (< 8px), not only hard clipping")
    parser.add_argument("--allow-clip", action="store_true", help="Do not fail export if SVG geometry clips outside viewBox")
    parser.add_argument("--allow-collisions", action="store_true", help="Export even if the v4 figure lint finds overlaps/crossings/token drift")
    args = parser.parse_args()

    src = args.source.resolve()
    if not src.exists():
        print(f"Error: Source not found: {src}", file=sys.stderr)
        return 1

    try:
        if src.is_dir():
            svg_paths = sorted(p for p in src.glob("*.svg") if p.name != "primitives.svg")
            if not svg_paths:
                print(f"Error: No .svg files found in {src}", file=sys.stderr)
                return 1
            out_dir = (args.out or (src / "png")).resolve()
            print(f"Exporting {len(svg_paths)} SVG files at {args.scale}x -> {out_dir}")
            manifest = export_from_svgs(
                svg_paths, out_dir, args.scale, args.width, args.pad,
                allow_clip=args.allow_clip, strict_framing=args.strict_framing, allow_collisions=args.allow_collisions,
            )
        elif src.suffix.lower() == ".svg":
            out_dir = (args.out or src.parent / "png").resolve()
            print(f"Exporting SVG '{src.name}' at {args.scale}x -> {out_dir}")
            manifest = export_from_svgs(
                [src], out_dir, args.scale, args.width, args.pad,
                allow_clip=args.allow_clip, strict_framing=args.strict_framing, allow_collisions=args.allow_collisions,
            )
        elif src.suffix.lower() in {".html", ".htm"}:
            out_dir = (args.out or (src.parent / "figures")).resolve()
            print(f"Exporting figures from '{src.name}' at {args.scale}x -> {out_dir}")
            manifest = export_from_html(
                src, out_dir, args.scale, args.width, args.pad,
                allow_clip=args.allow_clip, strict_framing=args.strict_framing, allow_collisions=args.allow_collisions,
            )
        else:
            print(f"Error: Unsupported file type '{src.suffix}'.", file=sys.stderr)
            return 1
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Done. Wrote {len(manifest)} retina PNG(s) + {manifest_path.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
