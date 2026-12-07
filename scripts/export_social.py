#!/usr/bin/env python3
"""
Blueprint Kit (v4) — Social & Open Graph Card Exporter
Generates 1200x630 opaque RGB Open Graph share cards (og.png) per issue for crisp
LinkedIn / X / Slack link previews, and reserves the Phase 2 LinkedIn 4:5 portrait
carousel PDF pipeline.
"""

from __future__ import annotations

import argparse
import base64
import html
import re
import sys
from pathlib import Path
from typing import Dict, List

from PIL import Image
from playwright.sync_api import sync_playwright

KIT_ROOT = Path(__file__).resolve().parent.parent


def _embedded_fonts_css() -> str:
    rules: List[str] = []
    for fam, fname, wt in [
        ("Inter", "Inter-Variable.woff2", "400 700"),
        ("JetBrains Mono", "JetBrainsMono-Regular.woff2", "400"),
    ]:
        fpath = KIT_ROOT / "fonts" / fname
        if fpath.exists():
            b64 = base64.b64encode(fpath.read_bytes()).decode("ascii")
            rules.append(
                f"@font-face {{ font-family: '{fam}'; "
                f"src: url('data:font/woff2;base64,{b64}') format('woff2'); "
                f"font-weight: {wt}; font-style: normal; }}"
            )
    return "\n".join(rules)


def _domain_label(base_url: str) -> str:
    clean = re.sub(r"^https?://", "", (base_url or "").strip()).rstrip("/")
    return clean or "hardwareblueprint.pages.dev"


def render_og_html(meta: Dict, fig_png_path: Path, site_cfg: Dict) -> str:
    site = site_cfg.get("site", {})
    author = site_cfg.get("author", {})
    pub_title = site.get("title", "Hardware Blueprint")
    domain = _domain_label(site.get("base_url", ""))
    issue_raw = str(meta.get("issue", "01")).strip()
    issue_label = f"ISSUE {issue_raw.zfill(2)}" if issue_raw.isdigit() else issue_raw.upper()
    title = meta.get("title", "Untitled Monograph")
    subtitle = meta.get("subtitle", "")
    author_name = author.get("name", "")
    footer_left = f"{author_name} · {domain}" if author_name and author_name != "Your Name" else domain

    fig_b64 = base64.b64encode(fig_png_path.read_bytes()).decode("ascii")
    fig_src = f"data:image/png;base64,{fig_b64}"
    title_size = "42px" if len(title) <= 28 else ("36px" if len(title) <= 44 else "32px")
    fonts_css = _embedded_fonts_css()

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<style>
{fonts_css}
* {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: 0;
  width: 1200px;
  height: 630px;
  overflow: hidden;
  background-color: #ffffff;
  background-image:
    linear-gradient(to right, rgba(17, 24, 39, 0.045) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(17, 24, 39, 0.045) 1px, transparent 1px);
  background-size: 20px 20px;
  font-family: 'Inter', system-ui, sans-serif;
  color: #11141a;
  -webkit-font-smoothing: antialiased;
}}
.frame {{
  width: 1200px;
  height: 630px;
  padding: 46px 52px;
  display: grid;
  grid-template-columns: 1.06fr 1fr;
  gap: 38px;
  align-items: center;
}}
.left {{
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  height: 100%;
  min-width: 0;
}}
.kicker {{
  display: inline-flex;
  align-items: center;
  gap: 10px;
  align-self: flex-start;
  padding: 6px 14px;
  border-radius: 999px;
  background: #f4f6f9;
  border: 1px solid #e5e8ef;
  font-family: 'JetBrains Mono', monospace;
  font-size: 13px;
  font-weight: 400;
  color: #565e6d;
  letter-spacing: 0.03em;
}}
.kicker__num {{
  color: #2563eb;
}}
.copy {{
  margin: auto 0;
  padding-top: 12px;
}}
h1 {{
  margin: 0 0 18px;
  font-size: {title_size};
  font-weight: 700;
  line-height: 1.12;
  letter-spacing: -0.03em;
  color: #11141a;
}}
.sub {{
  margin: 0;
  font-size: 20px;
  line-height: 1.48;
  color: #565e6d;
  display: -webkit-box;
  -webkit-line-clamp: 4;
  -webkit-box-orient: vertical;
  overflow: hidden;
}}
.foot {{
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 18px;
  border-top: 1px solid #e5e8ef;
  font-family: 'JetBrains Mono', monospace;
  font-size: 13px;
  color: #687080;
}}
.foot__cta {{
  color: #2563eb;
}}
.right {{
  height: auto;
  align-self: center;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 18px;
  background: #ffffff;
  border: 1px solid #e5e8ef;
  border-radius: 14px;
  box-shadow: 0 12px 32px -8px rgba(17, 20, 26, 0.12), 0 2px 6px rgba(17, 20, 26, 0.05);
}}
.right img {{
  display: block;
  width: 100%;
  height: auto;
  max-height: 490px;
  object-fit: contain;
}}
</style>
</head>
<body>
  <div class="frame">
    <div class="left">
      <div class="kicker">
        <span class="kicker__num">{html.escape(issue_label)}</span>
        <span>·</span>
        <span>{html.escape(pub_title)}</span>
      </div>
      <div class="copy">
        <h1>{html.escape(title)}</h1>
        <p class="sub">{html.escape(subtitle)}</p>
      </div>
      <div class="foot">
        <span>{html.escape(footer_left)}</span>
        <span class="foot__cta">Illustrated Monograph →</span>
      </div>
    </div>
    <div class="right">
      <img src="{fig_src}" alt="" />
    </div>
  </div>
</body>
</html>
"""


def export_og_card(meta: Dict, fig_png_path: Path, site_cfg: Dict, out_path: Path) -> Dict[str, int | bool]:
    """Render a 1200x630 opaque RGB Open Graph share card PNG."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc = render_og_html(meta, fig_png_path, site_cfg)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
        page.set_content(doc, wait_until="load")
        page.evaluate("() => document.fonts.ready")
        page.wait_for_timeout(80)
        page.screenshot(path=str(out_path), animations="disabled")
        browser.close()

    with Image.open(out_path) as im:
        rgb = im.convert("RGB")
        if rgb.size != (1200, 630):
            rgb = rgb.resize((1200, 630), Image.Resampling.LANCZOS)
        rgb.save(out_path, format="PNG", optimize=True)
        return {"width": rgb.width, "height": rgb.height, "opaque_rgb": rgb.mode == "RGB"}


def export_linkedin_carousel(*args, **kwargs) -> None:
    """Phase 2 hook: native 1080x1350 LinkedIn portrait PDF carousel exporter."""
    raise NotImplementedError(
        "LinkedIn 1080x1350 portrait carousel PDF export is queued for Phase 2 "
        "(OG 1200x630 share cards are active in Phase 1)."
    )


def main() -> int:
    ap = argparse.ArgumentParser(description="Export Open Graph (1200x630) and social cards for an issue.")
    ap.add_argument("markdown_file", type=Path, help="Path to articles/<slug>.md")
    ap.add_argument("--fig", type=Path, required=True, help="Path to exported hero FIG PNG (e.g. FIG_001.png)")
    ap.add_argument("--out", type=Path, required=True, help="Output path for og.png")
    ap.add_argument("--carousel", action="store_true", help="Invoke Phase 2 LinkedIn carousel exporter")
    args = ap.parse_args()

    if args.carousel:
        export_linkedin_carousel()
        return 0

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from build_article import parse_frontmatter
    from build_site import load_site_config

    meta, _ = parse_frontmatter(args.markdown_file.resolve().read_text(encoding="utf-8"))
    site_cfg = load_site_config(KIT_ROOT / "site.yaml")
    info = export_og_card(meta, args.fig.resolve(), site_cfg, args.out.resolve())
    print(f"Exported {args.out}: {info['width']}x{info['height']}px (opaque={info['opaque_rgb']})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
