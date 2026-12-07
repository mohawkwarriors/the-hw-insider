#!/usr/bin/env python3
"""
Blueprint Kit (v4) — Weekly Issue Scaffolder
Creates the next numbered article draft under articles/<slug>.md (status: draft)
plus a pre-wired v4 diagram generator under diagrams/<slug>/generate_figures.py.

Usage:
  python3 scripts/new_issue.py "How AirPods Hinge Springs Snap" --slug airpods-hinge --tags "Mechanisms, Consumer Hardware"
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_article import parse_frontmatter, slugify  # noqa: E402


def _next_issue_number() -> int:
    highest = 0
    for md in (KIT_ROOT / "articles").glob("*.md"):
        try:
            meta, _ = parse_frontmatter(md.read_text(encoding="utf-8"))
        except ValueError:
            continue
        raw = str(meta.get("issue") or "0").strip()
        if raw.isdigit():
            highest = max(highest, int(raw))
    return highest + 1


def _diag_prefix(slug: str) -> str:
    letters = re.sub(r"[^a-zA-Z0-9]", "", slug)[:3].lower() or "fig"
    return f"{letters}1"


def main() -> int:
    ap = argparse.ArgumentParser(description="Scaffold a new weekly Blueprint Kit issue + diagram generator.")
    ap.add_argument("title", help="Article title")
    ap.add_argument("--slug", default="", help="URL slug (defaults to slugified title)")
    ap.add_argument("--tags", default="Mechanical Design, Tolerances", help="Comma-separated topic tags")
    ap.add_argument("--format", choices=("monograph", "note"), default="monograph",
                    help="Full monograph (4-6 figs) or compact Field Note (2-3 figs)")
    ap.add_argument("--force", action="store_true", help="Overwrite if files already exist")
    args = ap.parse_args()

    slug = slugify(args.slug or args.title)
    if not slug:
        print("Error: slug cannot be empty.", file=sys.stderr)
        return 1

    md_path = KIT_ROOT / "articles" / f"{slug}.md"
    diag_dir = KIT_ROOT / "diagrams" / slug
    gen_path = diag_dir / "generate_figures.py"

    if not args.force and (md_path.exists() or gen_path.exists()):
        print(f"Error: '{slug}' already exists. Pass --force to overwrite.", file=sys.stderr)
        return 1

    num = _next_issue_number()
    today = datetime.now().strftime("%Y-%m-%d")
    year = today[:4]
    prefix = _diag_prefix(slug)

    article_tpl = f"""---
title: {args.title}
subtitle: Concise one-sentence thesis explaining why this mechanism or system works the way it does.
slug: {slug}
issue: {num:02d}
date: {today}
status: draft
tags: {args.tags}
hero_figure: FIG_001
manual: HARDWARE BLUEPRINT
byline_line1: A technical reference monograph on physical craft.
byline_line2: Issue {num:02d} · {args.title}
version: v1.0
year: {year}
# Optional subtle sponsor slot (uncomment to activate):
# sponsor:
#   name: Sponsor Name
#   url: https://sponsor.example.com
#   blurb: One crisp engineering-focused sentence without buzzwords.
glossary:
  key-concept:
    term: Key Concept
    def: One concise, plain-English technical definition referenced inline with a chip.
---

Lead paragraph hooks the reader with the concrete physical phenomenon they have held in their hands, explaining why getting it right takes unexpected discipline.

{{{{figure:fig-01-overview|Mechanism Overview|mm · iso 30°|diagrams/{slug}/fig-01-overview.svg|Concise figure caption describing the focal mechanism highlighted in cobalt blue.}}}}

## First Principles & Geometry

Explain the core geometric trick, tolerance budget, or {{term:key-concept|key concept}} here. Keep sections grounded with concrete numbers.

## Real-World Engineering Trade-offs

:::qa
IN: Why don't lower-cost alternatives replicate this easily?
OUT: State the underlying physics, tooling, or tolerance bottleneck in two direct sentences.
:::
"""

    gen_tpl = f'''#!/usr/bin/env python3
"""Generate v4 figures for Issue {num:02d} — {args.title}."""

from __future__ import annotations

import sys
from pathlib import Path

KIT_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(KIT_ROOT / "scripts"))

from iso_draw import (  # noqa: E402
    INK,
    STROKE,
    IsoCamera,
    SvgScene,
    draw_iso_box,
    fmt,
)

OUT_DIR = Path(__file__).resolve().parent


def build_fig_01() -> SvgScene:
    s = SvgScene(0, 0, "{prefix}", "{args.title} — overview diagram.", tier="M")
    cam = IsoCamera(ox=320.0, oy=160.0, scale=42.0)

    draw_iso_box(s, cam, 0.0, 0.0, 0.0, 2.4, 2.4, 0.45, palette="neutral", layer="substrate")
    draw_iso_box(s, cam, 0.4, 0.4, 0.45, 1.6, 1.6, 0.55, palette="blueprint", layer="upper_relief")

    s.heading(320.0, "overview · placeholder block")
    s.set_rails(left=140.0, right=490.0)
    pt_top = cam.p(2.0, 0.4, 1.0)
    pt_sub = cam.p(0.0, 2.4, 0.22)
    s.callout(pt_top, "focal component", side="right", y=pt_top[1] - 18, tone="blue")
    s.callout(pt_sub, "neutral housing", side="left", y=pt_sub[1] + 10, tone="ink")

    s.auto_center()
    return s


def main() -> int:
    builders = [
        ("fig-01-overview.svg", build_fig_01),
    ]
    issues = []
    for fname, fn in builders:
        scene = fn()
        errs = scene.check_label_overlaps()
        be, bw = scene.check_bounds()
        errs.extend(be)
        errs.extend(bw)
        (OUT_DIR / fname).write_text(scene.render(), encoding="utf-8")
        print(f"Generated {{fname}} (tier {{scene.tier}}) -> {{'OK' if not errs else 'FAIL'}}")
        issues.extend(f"{{fname}}: {{e}}" for e in errs)
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

    md_path.parent.mkdir(parents=True, exist_ok=True)
    diag_dir.mkdir(parents=True, exist_ok=True)
    md_path.write_text(article_tpl, encoding="utf-8")
    gen_path.write_text(gen_tpl, encoding="utf-8")

    print(
        f"Scaffolded Issue {num:02d} ({args.format}, status=draft):\n"
        f"  Article:  {md_path}\n"
        f"  Diagrams: {gen_path}\n"
        f"Next:\n"
        f"  1. python3 {gen_path.relative_to(KIT_ROOT)}\n"
        f"  2. python3 scripts/build_site.py --include-drafts\n"
        f"  3. Flip 'status: published' in articles/{slug}.md when ready to deploy"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
