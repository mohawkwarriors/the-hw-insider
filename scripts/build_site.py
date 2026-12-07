#!/usr/bin/env python3
"""
Blueprint Kit (v4) — Multi-Article Static Site & Newsletter Pipeline Builder
Discovers all published Markdown issues in articles/, lints every diagram plate,
compiles linked multi-page HTML + newsletters, hash-caches 2x PNG & 1200x630 OG
exports, and emits a deploy-ready site/ root for Cloudflare Pages.

Usage:
  python3 scripts/build_site.py
  python3 scripts/build_site.py --force-figures
  python3 scripts/build_site.py --preview-artifact dist/site-preview.html
"""

from __future__ import annotations

import argparse
import email.utils
import hashlib
import html
import json
import re
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Tuple

KIT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from build_article import (  # noqa: E402
    build_embedded_fonts_css,
    compile_markdown,
    get_tags,
    parse_frontmatter,
    render_newsletter_html,
    render_newsletter_md,
    render_sponsor_card,
    render_subscribe_card,
    render_subscribe_script,
    render_web_html,
    slugify,
)
from export_figures import export_from_html  # noqa: E402
from export_social import export_og_card  # noqa: E402
import figure_lint  # noqa: E402

CACHE_FILE = KIT_ROOT / ".cache" / "site_build.json"


# --------------------------------------------------------------------------- config & helpers
def _strip_yaml_comment(val: str) -> str:
    in_quote: str | None = None
    for idx, ch in enumerate(val):
        if ch in ('"', "'"):
            in_quote = None if in_quote == ch else (ch if in_quote is None else in_quote)
        elif ch == "#" and in_quote is None and (idx == 0 or val[idx - 1].isspace()):
            return val[:idx].strip()
    return val.strip()


def _parse_scalar(val: str):
    v = _strip_yaml_comment(val).strip()
    if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
        return v[1:-1]
    low = v.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    return v


def load_site_config(yaml_path: Path) -> Dict:
    cfg: Dict[str, Dict] = {}
    if not yaml_path.exists():
        return {
            "site": {"title": "Hardware Blueprint", "tagline": "", "base_url": "https://example.com", "copyright_year": 2026},
            "author": {"name": "Author"},
            "subscribe": {"provider": "beehiiv"},
            "sponsor_page": {"enabled": True, "show_in_nav": False},
            "social": {"og_enabled": True, "carousel_enabled": False},
        }
    section: str | None = None
    for raw in yaml_path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        indent = len(raw) - len(raw.lstrip(" "))
        stripped = raw.strip()
        if indent == 0 and stripped.endswith(":"):
            section = stripped[:-1].strip()
            cfg.setdefault(section, {})
        elif indent >= 2 and section and ":" in stripped:
            k, v = stripped.split(":", 1)
            cfg[section][k.strip()] = _parse_scalar(v)
    return cfg


def _sha256_texts(parts: List[str]) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8", errors="ignore"))
        h.update(b"\x00")
    return h.hexdigest()


def _load_cache() -> Dict:
    if CACHE_FILE.exists():
        try:
            return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {"figures": {}, "og": {}}


def _save_cache(data: Dict) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _rfc822_date(iso_date: str) -> str:
    try:
        dt = datetime.strptime(iso_date.strip(), "%Y-%m-%d").replace(hour=9, tzinfo=timezone.utc)
    except ValueError:
        dt = datetime.now(timezone.utc)
    return email.utils.format_datetime(dt)


def _namespace_svg_ids(svg_markup: str, prefix: str = "feat-") -> str:
    """Prefix SVG <defs> ids and url(#...) references so featured preview SVG never collides in multi-view HTML."""
    ids = re.findall(r'\bid="([^"]+)"', svg_markup)
    out = svg_markup
    for raw_id in sorted(set(ids), key=len, reverse=True):
        new_id = f"{prefix}{raw_id}"
        out = out.replace(f'id="{raw_id}"', f'id="{new_id}"')
        out = out.replace(f"url(#{raw_id})", f"url(#{new_id})")
    return out


def _issue_sort_key(item: Dict) -> Tuple[str, int, str]:
    date_s = str(item["meta"].get("date") or "1970-01-01")
    iss_s = str(item["meta"].get("issue") or "0")
    iss_n = int(iss_s) if iss_s.isdigit() else 0
    return (date_s, iss_n, item["slug"])


def _extract_diagram_dirs(raw_body: str) -> List[Path]:
    dirs: List[Path] = []
    for m in re.finditer(r"diagrams/([a-zA-Z0-9_-]+)/", raw_body):
        cand = KIT_ROOT / "diagrams" / m.group(1)
        if cand.is_dir() and cand not in dirs:
            dirs.append(cand)
    return dirs


# --------------------------------------------------------------------------- shared shell HTML builders
def _site_masthead(site_cfg: Dict, active: str, root_rel: str, *, extra_cta_href: str = "#subscribe") -> str:
    site = site_cfg.get("site", {})
    sp = site_cfg.get("sponsor_page", {})
    title = site.get("title", "Hardware Blueprint")
    show_sp = bool(sp.get("enabled", True)) and bool(sp.get("show_in_nav", False))

    def pill(href: str, label: str, key: str, data_view: str) -> str:
        cls = "masthead__pill is-active" if active == key else "masthead__pill"
        return f'<a class="{cls}" href="{href}" data-site-nav="{data_view}">{html.escape(label)}</a>'

    nav = [
        pill(f"{root_rel}", "Issues", "issues", "home"),
        pill(f"{root_rel}about/", "About", "about", "about"),
    ]
    if show_sp:
        nav.append(pill(f"{root_rel}sponsor/", "Sponsor", "sponsor", "sponsor"))
    nav.append(f'<a class="masthead__pill" href="{root_rel}rss.xml">RSS</a>')
    nav.append(f'<a class="masthead__pill masthead__pill--primary" href="{extra_cta_href}">Subscribe</a>')

    return (
        f'<header class="masthead">\n'
        f'  <div class="masthead__left">\n'
        f'    <a class="masthead__title" href="{root_rel}" data-site-nav="home">{html.escape(title)}</a>\n'
        f'  </div>\n'
        f'  <nav class="masthead__nav" aria-label="Publication navigation">\n'
        f'    {"".join(nav)}\n'
        f'  </nav>\n'
        f'</header>'
    )


def _site_footer(site_cfg: Dict, root_rel: str) -> str:
    site = site_cfg.get("site", {})
    author = site_cfg.get("author", {})
    sp = site_cfg.get("sponsor_page", {})
    title = site.get("title", "Hardware Blueprint")
    year = site.get("copyright_year", 2026)

    links = [
        f'<a href="{root_rel}" data-site-nav="home">Issues</a>',
        f'<a href="{root_rel}about/" data-site-nav="about">About</a>',
    ]
    if author.get("portfolio_url"):
        links.append(f'<a href="{html.escape(author["portfolio_url"])}" target="_blank" rel="noopener">Portfolio</a>')
    if author.get("linkedin_url"):
        links.append(f'<a href="{html.escape(author["linkedin_url"])}" target="_blank" rel="noopener">LinkedIn</a>')
    if sp.get("enabled", True):
        links.append(f'<a href="{root_rel}sponsor/" data-site-nav="sponsor">Sponsor</a>')
    links.append(f'<a href="{root_rel}rss.xml">RSS</a>')

    return (
        f'<footer class="article-colophon-footer">\n'
        f'  <div class="colophon-bar">\n'
        f'    <span>{html.escape(title)} · © {html.escape(str(year))}</span>\n'
        f'    <span class="colophon-links">{" · ".join(links)}</span>\n'
        f'  </div>\n'
        f'</footer>'
    )


def _page_shell(
    *,
    title: str,
    description: str,
    site_cfg: Dict,
    active: str,
    root_rel: str,
    canonical: str,
    main_html: str,
    og_image: str = "",
    extra_js: str = "",
    standalone_css: str | None = None,
) -> str:
    site_title = site_cfg.get("site", {}).get("title", "Hardware Blueprint")
    full_title = title if title == site_title else f"{title} — {site_title}"
    if standalone_css is not None:
        css_block = f"<style>\n{standalone_css}\n</style>"
    else:
        css_block = "\n  ".join(
            [
                f'<link rel="stylesheet" href="{root_rel}assets/styles/fonts.css" />',
                f'<link rel="stylesheet" href="{root_rel}assets/styles/tokens.css" />',
                f'<link rel="stylesheet" href="{root_rel}assets/styles/article.css" />',
                f'<link rel="stylesheet" href="{root_rel}assets/styles/diagram-tokens.css" />',
                f'<link rel="stylesheet" href="{root_rel}assets/styles/site.css" />',
            ]
        )

    og_tags = "\n  ".join(
        p
        for p in [
            f'<link rel="canonical" href="{html.escape(canonical)}" />' if canonical else "",
            f'<link rel="alternate" type="application/rss+xml" title="{html.escape(site_title)}" href="{root_rel}rss.xml" />',
            '<meta property="og:type" content="website" />',
            f'<meta property="og:site_name" content="{html.escape(site_title)}" />',
            f'<meta property="og:title" content="{html.escape(full_title)}" />',
            f'<meta property="og:description" content="{html.escape(description)}" />',
            f'<meta property="og:image" content="{html.escape(og_image)}" />' if og_image else "",
            f'<meta name="twitter:card" content="summary_large_image" />' if og_image else '<meta name="twitter:card" content="summary" />',
        ]
        if p
    )
    js_block = f"<script>\n{render_subscribe_script()}\n{extra_js}\n</script>"

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(full_title)}</title>
  <meta name="description" content="{html.escape(description)}" />
  {og_tags}
  {css_block}
</head>
<body>
  <div id="top" class="page-shell">
    {_site_masthead(site_cfg, active, root_rel)}
    <main>
      {main_html}
    </main>
    {_site_footer(site_cfg, root_rel)}
  </div>
  {js_block}
</body>
</html>
"""


def _filter_script() -> str:
    return """(function () {
  var pills = Array.from(document.querySelectorAll('[data-tag-filter]'));
  var rows = Array.from(document.querySelectorAll('[data-issue-tags]'));
  var countEl = document.querySelector('[data-archive-count]');
  if (!pills.length || !rows.length) return;
  pills.forEach(function (pill) {
    pill.addEventListener('click', function () {
      var sel = pill.getAttribute('data-tag-filter');
      pills.forEach(function (p) {
        var on = p === pill;
        p.classList.toggle('is-active', on);
        p.setAttribute('aria-pressed', String(on));
      });
      var shown = 0;
      rows.forEach(function (row) {
        var tags = (row.getAttribute('data-issue-tags') || '').split('|');
        var match = sel === 'all' || tags.indexOf(sel) !== -1;
        row.hidden = !match;
        if (match) shown++;
      });
      if (countEl) {
        countEl.textContent = shown + (shown === 1 ? ' issue' : ' issues');
      }
    });
  });
})();"""


def build_home_main(site_cfg: Dict, issues_desc: List[Dict], *, in_preview: bool = False) -> str:
    site = site_cfg.get("site", {})
    author = site_cfg.get("author", {})
    title = site.get("title", "Hardware Blueprint")
    tagline = site.get("tagline", "")

    strip_parts: List[str] = []
    who = " · ".join(p for p in [author.get("name", ""), author.get("role", "")] if p)
    if who:
        strip_parts.append(f'<span>{html.escape(who)}</span>')
    if author.get("portfolio_url"):
        strip_parts.append(f'<a href="{html.escape(author["portfolio_url"])}" target="_blank" rel="noopener">Portfolio ↗</a>')
    if author.get("linkedin_url"):
        strip_parts.append(f'<a href="{html.escape(author["linkedin_url"])}" target="_blank" rel="noopener">LinkedIn ↗</a>')
    if author.get("github_url"):
        strip_parts.append(f'<a href="{html.escape(author["github_url"])}" target="_blank" rel="noopener">GitHub ↗</a>')

    hero_html = (
        f'<section class="site-hero">\n'
        f'  <div class="article-pill">\n'
        f'    <span class="article-pill__kicker">Weekly Publication</span>\n'
        f'    <span class="article-pill__dot" aria-hidden="true">·</span>\n'
        f'    <span>{len(issues_desc)} published monograph{"s" if len(issues_desc) != 1 else ""}</span>\n'
        f'  </div>\n'
        f'  <h1>{html.escape(title)}</h1>\n'
        f'  <p class="site-hero__tagline">{html.escape(tagline)}</p>\n'
        f'  <div class="author-strip">{" <span aria-hidden=\\\"true\\\">·</span> ".join(strip_parts)}</div>\n'
        f'</section>\n'
        f'{render_subscribe_card(site_cfg, id_attr="subscribe", compact=True)}'
    )

    featured_html = ""
    if issues_desc:
        lat = issues_desc[0]
        href = f'issues/{lat["slug"]}/'
        view_attr = f' data-site-nav="issue:{lat["slug"]}"'
        hero_svg = ""
        if lat["hero_svg"]:
            ns_svg = _namespace_svg_ids(lat["hero_svg"], "feat-")
            hero_svg = (
                f'<a class="featured-issue__plate" href="{href}"{view_attr} aria-label="Open {html.escape(lat["title"])}">\n'
                f'  <span class="ms-figure__tag ms-figure__tag--tl">{html.escape(lat["hero_code"])}</span>\n'
                f'  <span class="ms-figure__tag ms-figure__tag--tr">[ {html.escape(lat["hero_title"])} ]</span>\n'
                f'  {ns_svg}\n'
                f'</a>'
            )
        chips = "".join(f'<span class="topic-chip">{html.escape(t)}</span>' for t in lat["tags"])
        featured_html = (
            f'<div class="section-head">\n'
            f'  <h2 class="section-head__title">Latest Monograph</h2>\n'
            f'  <span class="section-head__meta">{html.escape(lat["date"])}</span>\n'
            f'</div>\n'
            f'<article class="featured-issue">\n'
            f'  <div class="featured-issue__top">\n'
            f'    <span class="featured-issue__badge">Issue {html.escape(lat["issue_label"])} · Latest</span>\n'
            f'    <span class="featured-issue__stats">{lat["compiled"]["read_minutes"]} min · {len(lat["compiled"]["figures"])} figures · {lat["compiled"]["word_count"]:,} words</span>\n'
            f'  </div>\n'
            f'  <h3 class="featured-issue__title"><a href="{href}"{view_attr}>{html.escape(lat["title"])}</a></h3>\n'
            f'  <p class="featured-issue__subtitle">{html.escape(lat["subtitle"])}</p>\n'
            f'  {hero_svg}\n'
            f'  <div class="featured-issue__foot">\n'
            f'    <div class="chip-row">{chips}</div>\n'
            f'    <a class="read-cta" href="{href}"{view_attr}>Read monograph →</a>\n'
            f'  </div>\n'
            f'</article>'
        )

    all_tags = sorted({t for it in issues_desc for t in it["tags"]})
    tag_pills = ['<button type="button" class="tag-pill is-active" data-tag-filter="all" aria-pressed="true">All</button>']
    for t in all_tags:
        tag_pills.append(f'<button type="button" class="tag-pill" data-tag-filter="{html.escape(t)}" aria-pressed="false">{html.escape(t)}</button>')

    rows_html = []
    for it in issues_desc:
        href = f'issues/{it["slug"]}/'
        view_attr = f' data-site-nav="issue:{it["slug"]}"'
        tag_attr = "|".join(it["tags"])
        chips = "".join(f'<span class="topic-chip">{html.escape(t)}</span>' for t in it["tags"])
        rows_html.append(
            f'<li class="archive-row" data-issue-tags="{html.escape(tag_attr)}">\n'
            f'  <a class="archive-row__link" href="{href}"{view_attr}>\n'
            f'    <span class="archive-row__num">{html.escape(it["issue_label"])}</span>\n'
            f'    <span class="archive-row__main">\n'
            f'      <span class="archive-row__title">{html.escape(it["title"])}</span>\n'
            f'      <span class="archive-row__sub">{html.escape(it["subtitle"])}</span>\n'
            f'      <span class="archive-row__tags">{chips}</span>\n'
            f'    </span>\n'
            f'    <span class="archive-row__meta">{html.escape(it["date"])}<br>{it["compiled"]["read_minutes"]} min · {len(it["compiled"]["figures"])} figs</span>\n'
            f'  </a>\n'
            f'</li>'
        )

    archive_html = (
        f'<section id="archive" aria-label="Issue archive">\n'
        f'  <div class="section-head">\n'
        f'    <h2 class="section-head__title">All Issues</h2>\n'
        f'    <span class="section-head__meta" data-archive-count>{len(issues_desc)} issues</span>\n'
        f'  </div>\n'
        f'  <div class="tag-bar" role="group" aria-label="Filter issues by topic">\n'
        f'    {"".join(tag_pills)}\n'
        f'  </div>\n'
        f'  <ol class="archive-list">\n'
        f'    {"".join(rows_html)}\n'
        f'  </ol>\n'
        f'</section>'
    )
    return hero_html + "\n" + featured_html + "\n" + archive_html


def build_about_main(site_cfg: Dict, issues_desc: List[Dict], *, root_rel: str) -> str:
    author = site_cfg.get("author", {})
    site = site_cfg.get("site", {})
    tiles: List[str] = []
    for key, kicker, label in [
        ("portfolio_url", "Portfolio", "Work & Case Studies"),
        ("linkedin_url", "LinkedIn", "Weekly Carousels & Notes"),
        ("github_url", "GitHub", "Code & Tools"),
    ]:
        url = (author.get(key) or "").strip()
        if url:
            tiles.append(
                f'<a class="link-tile" href="{html.escape(url)}" target="_blank" rel="noopener">\n'
                f'  <span class="link-tile__kicker">{kicker}</span>\n'
                f'  <span class="link-tile__label">{label}</span>\n'
                f'  <span class="link-tile__arrow">Open ↗</span>\n'
                f'</a>'
            )

    topics = sorted({t for it in issues_desc for t in it["tags"]})
    topic_chips = "".join(f'<span class="topic-chip">{html.escape(t)}</span>' for t in topics)

    return f"""
<header class="article-hero">
  <div class="article-pill">
    <span class="article-pill__kicker">About</span>
    <span class="article-pill__dot" aria-hidden="true">·</span>
    <span>{html.escape(site.get("title", "Hardware Blueprint"))}</span>
  </div>
  <h1>{html.escape(author.get("name", "Your Name"))}</h1>
  <p class="article-subtitle">{html.escape(author.get("role", "Mechanical & Systems Engineer"))} — {html.escape(author.get("bio", ""))}</p>
</header>

<div class="link-grid">
  {"".join(tiles)}
</div>

<article class="prose">
  <h2>Why this publication exists</h2>
  <p>Most engineering lessons live inside closed post-mortems, factory floor notes, or dense handbooks. Every issue here takes one real component or mechanism—a molded grip, an interference joint, a compliant latch—and strips it down to first-principles tolerances, material physics, and clear diagrams.</p>
  <p>Writing one illustrated breakdown each week serves three goals: sharpening personal engineering judgment, building a visual reference library for engineers, and documenting hands-on systems thinking openly.</p>
  <h2>Topics covered</h2>
  <div class="chip-row" style="margin-bottom:2rem;">{topic_chips}</div>
</article>

{render_subscribe_card(site_cfg, id_attr="subscribe")}
"""


def build_sponsor_main(site_cfg: Dict, issues_desc: List[Dict]) -> str:
    sp = site_cfg.get("sponsor_page", {})
    site = site_cfg.get("site", {})
    contact = (sp.get("contact_email") or site_cfg.get("author", {}).get("email") or "sponsors@example.com").strip()
    sample_sponsor = render_sponsor_card(
        {
            "name": "Example Metrology Tooling",
            "url": f"mailto:{contact}",
            "blurb": "Sub-micron optical inspection and DFM workflows for hardware teams — 1 clean placement, no tracking pixels.",
        },
        mode="web",
    )

    return f"""
<header class="article-hero">
  <div class="article-pill">
    <span class="article-pill__kicker">Sponsorship</span>
    <span class="article-pill__dot" aria-hidden="true">·</span>
    <span>1 primary slot per issue</span>
  </div>
  <h1>Sponsor {html.escape(site.get("title", "Hardware Blueprint"))}</h1>
  <p class="article-subtitle">Reach engineers, product designers, and manufacturing leaders with one quiet, high-trust placement integrated cleanly into both the web monograph and the weekly Beehiiv edition.</p>
</header>

<article class="prose">
  <h2>Format & Audience</h2>
  <div class="spec-table-wrap">
    <table class="spec-table">
      <thead><tr><th>Detail</th><th>Spec</th></tr></thead>
      <tbody>
        <tr><td>Audience</td><td>{html.escape(sp.get("audience_summary", "Hardware and systems engineers"))}</td></tr>
        <tr><td>Cadence</td><td>{html.escape(sp.get("cadence", "Weekly"))}</td></tr>
        <tr><td>Published library</td><td>{len(issues_desc)} illustrated monographs</td></tr>
        <tr><td>Placement</td><td>Top of web monograph + top of weekly newsletter HTML</td></tr>
      </tbody>
    </table>
  </div>
  <h2>Sample placement</h2>
  {sample_sponsor}
  <h2>Book an issue</h2>
  <p>Reach out directly to reserve upcoming weekly slots or request subscriber metrics: <a href="mailto:{html.escape(contact)}">{html.escape(contact)}</a>.</p>
</article>
"""


def build_404_main(site_cfg: Dict) -> str:
    title = site_cfg.get("site", {}).get("title", "Hardware Blueprint")
    return f"""
<header class="article-hero">
  <div class="article-pill">
    <span class="article-pill__kicker">404</span>
    <span class="article-pill__dot" aria-hidden="true">·</span>
    <span>Page not found</span>
  </div>
  <h1>That blueprint is missing.</h1>
  <p class="article-subtitle">The page you requested does not exist on {html.escape(title)}.</p>
  <p style="margin-top:1.5rem;"><a class="read-cta" href="/">← Browse all published issues</a></p>
</header>
"""


# --------------------------------------------------------------------------- XML feeds & Cloudflare headers
def render_rss_xml(site_cfg: Dict, issues_desc: List[Dict]) -> str:
    site = site_cfg.get("site", {})
    base = site.get("base_url", "https://example.com").rstrip("/")
    title = site.get("title", "Hardware Blueprint")
    desc = site.get("tagline", "")
    lang = site.get("language", "en-us")
    build_dt = email.utils.format_datetime(datetime.now(timezone.utc))

    items = []
    for it in issues_desc:
        link = f"{base}/issues/{it['slug']}/"
        cats = "".join(f"      <category>{html.escape(t)}</category>\n" for t in it["tags"])
        items.append(
            f"    <item>\n"
            f"      <title>{html.escape(it['title'])}</title>\n"
            f"      <link>{html.escape(link)}</link>\n"
            f"      <guid isPermaLink=\"true\">{html.escape(link)}</guid>\n"
            f"      <pubDate>{_rfc822_date(it['date'])}</pubDate>\n"
            f"      <description>{html.escape(it['subtitle'])}</description>\n"
            f"{cats}"
            f"    </item>"
        )

    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">\n'
        "  <channel>\n"
        f"    <title>{html.escape(title)}</title>\n"
        f"    <link>{html.escape(base)}/</link>\n"
        f"    <description>{html.escape(desc)}</description>\n"
        f"    <language>{html.escape(lang)}</language>\n"
        f"    <lastBuildDate>{build_dt}</lastBuildDate>\n"
        f'    <atom:link href="{html.escape(base)}/rss.xml" rel="self" type="application/rss+xml" />\n'
        + "\n".join(items)
        + "\n  </channel>\n</rss>\n"
    )


def render_sitemap_xml(site_cfg: Dict, issues_desc: List[Dict]) -> str:
    base = site_cfg.get("site", {}).get("base_url", "https://example.com").rstrip("/")
    sp_enabled = bool(site_cfg.get("sponsor_page", {}).get("enabled", True))
    latest_date = issues_desc[0]["date"] if issues_desc else datetime.now(timezone.utc).strftime("%Y-%m-%d")

    urls = [
        (f"{base}/", latest_date),
        (f"{base}/about/", latest_date),
    ]
    if sp_enabled:
        urls.append((f"{base}/sponsor/", latest_date))
    for it in issues_desc:
        urls.append((f"{base}/issues/{it['slug']}/", it["date"]))

    rows = "\n".join(
        f"  <url><loc>{html.escape(loc)}</loc><lastmod>{html.escape(dt)}</lastmod></url>" for loc, dt in urls
    )
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f"{rows}\n"
        "</urlset>\n"
    )


def copy_shared_assets(site_dir: Path, extra_scripts: List[Path]) -> None:
    assets = site_dir / "assets"
    for sub in ("fonts", "styles", "js"):
        (assets / sub).mkdir(parents=True, exist_ok=True)
    for fname in ("Inter-Variable.woff2", "JetBrainsMono-Regular.woff2"):
        src = KIT_ROOT / "fonts" / fname
        if src.exists():
            shutil.copy2(src, assets / "fonts" / fname)
    for src in [
        KIT_ROOT / "styles" / "fonts.css",
        KIT_ROOT / "styles" / "tokens.css",
        KIT_ROOT / "styles" / "article.css",
        KIT_ROOT / "styles" / "site.css",
        KIT_ROOT / "diagrams" / "diagram-tokens.css",
    ]:
        if src.exists():
            shutil.copy2(src, assets / "styles" / src.name)
    shutil.copy2(KIT_ROOT / "scripts" / "article-runtime.js", assets / "js" / "article-runtime.js")
    for js in extra_scripts:
        if js.exists():
            shutil.copy2(js, assets / "js" / js.name)


# --------------------------------------------------------------------------- side-pane interactive multi-page preview
def build_site_preview_artifact(site_cfg: Dict, issues_desc: List[Dict], out_path: Path) -> None:
    """Build one standalone self-contained HTML simulating Home, Issues, About, and Sponsor views."""
    site = site_cfg.get("site", {})
    sp = site_cfg.get("sponsor_page", {})
    title = site.get("title", "Hardware Blueprint")

    css_files = [
        KIT_ROOT / "styles" / "tokens.css",
        KIT_ROOT / "styles" / "article.css",
        KIT_ROOT / "diagrams" / "diagram-tokens.css",
        KIT_ROOT / "styles" / "site.css",
    ]
    fonts_css = build_embedded_fonts_css()
    all_css = fonts_css + "\n\n" + "\n\n".join(p.read_text(encoding="utf-8") for p in css_files)
    view_css = """
.site-view { display: none; }
.site-view.is-active { display: block; }
"""

    views: List[str] = []
    # Home view
    home_main = build_home_main(site_cfg, issues_desc, in_preview=True)
    views.append(
        f'<div class="site-view is-active" data-view="home">\n'
        f'  <div class="page-shell">\n'
        f'    {_site_masthead(site_cfg, "issues", "./")}\n'
        f'    <main>{home_main}</main>\n'
        f'    {_site_footer(site_cfg, "./")}\n'
        f'  </div>\n'
        f'</div>'
    )
    # Issue views (extract body inside index.html cleanly)
    extra_js_files: List[Path] = []
    for it in issues_desc:
        for s in it["compiled"]["extra_scripts"]:
            if s not in extra_js_files:
                extra_js_files.append(s)
        art_html = it["html"]
        m_body = re.search(r"<body>(.*?)<script", art_html, re.S)
        inner = m_body.group(1).strip() if m_body else ""
        # Give each issue view's float-nav a specific data-view-nav hook
        inner = inner.replace('<aside class="float-nav"', f'<aside class="float-nav" data-issue-float="{it["slug"]}"', 1)
        views.append(f'<div class="site-view" data-view="issue:{html.escape(it["slug"])}">\n{inner}\n</div>')

    # About view
    views.append(
        f'<div class="site-view" data-view="about">\n'
        f'  <div class="page-shell">\n'
        f'    {_site_masthead(site_cfg, "about", "./")}\n'
        f'    <main>{build_about_main(site_cfg, issues_desc, root_rel="./")}</main>\n'
        f'    {_site_footer(site_cfg, "./")}\n'
        f'  </div>\n'
        f'</div>'
    )
    if sp.get("enabled", True):
        views.append(
            f'<div class="site-view" data-view="sponsor">\n'
            f'  <div class="page-shell">\n'
            f'    {_site_masthead(site_cfg, "sponsor", "./")}\n'
            f'    <main>{build_sponsor_main(site_cfg, issues_desc)}</main>\n'
            f'    {_site_footer(site_cfg, "./")}\n'
            f'  </div>\n'
            f'</div>'
        )

    runtime_chunks = [(KIT_ROOT / "scripts" / "article-runtime.js").read_text(encoding="utf-8")]
    for js in extra_js_files:
        runtime_chunks.append(js.read_text(encoding="utf-8"))
    runtime_chunks.append(render_subscribe_script())
    runtime_chunks.append(_filter_script())
    switcher_js = """(function () {
  var views = Array.from(document.querySelectorAll('.site-view[data-view]'));
  function showView(target) {
    var matched = false;
    views.forEach(function (v) {
      var on = v.getAttribute('data-view') === target;
      v.classList.toggle('is-active', on);
      if (on) matched = true;
    });
    if (matched) window.scrollTo(0, 0);
    return matched;
  }
  document.addEventListener('click', function (ev) {
    var link = ev.target.closest('a');
    if (!link) return;
    var nav = link.getAttribute('data-site-nav');
    if (nav) {
      ev.preventDefault();
      showView(nav);
      return;
    }
    var href = link.getAttribute('href') || '';
    if (href === '#subscribe') {
      ev.preventDefault();
      var active = document.querySelector('.site-view.is-active');
      var sub = active ? active.querySelector('.subscribe-card') : null;
      if (sub) sub.scrollIntoView({ behavior: 'smooth' });
      return;
    }
    if (href.indexOf('issues/') !== -1) {
      var m = href.match(/issues\\/([^/#]+)/);
      if (m && showView('issue:' + m[1])) ev.preventDefault();
    } else if (href === './about/' || href === '../about/' || href === '../../about/') {
      ev.preventDefault();
      showView('about');
    } else if (href === './sponsor/' || href === '../sponsor/' || href === '../../sponsor/') {
      ev.preventDefault();
      showView('sponsor');
    } else if (href === './' || href === '../' || href === '../../' || href === '/') {
      ev.preventDefault();
      showView('home');
    }
  });
})();"""

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} — Multi-Article Site Preview</title>
  <style>
{all_css}
{view_css}
  </style>
</head>
<body>
  {"".join(views)}
  <script>
{chr(10).join(runtime_chunks)}
{switcher_js}
  </script>
</body>
</html>
"""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(doc, encoding="utf-8")


# --------------------------------------------------------------------------- main site build
def build_site(
    *,
    out_dir: Path,
    include_drafts: bool = False,
    skip_lint: bool = False,
    force_figures: bool = False,
    preview_artifact: Path | None = None,
) -> int:
    site_cfg = load_site_config(KIT_ROOT / "site.yaml")
    site_meta = site_cfg.get("site", {})
    base_url = str(site_meta.get("base_url") or "https://example.com").rstrip("/")
    site_title = str(site_meta.get("title") or "Hardware Blueprint")
    site_tagline = str(site_meta.get("tagline") or "")
    sp_cfg = site_cfg.get("sponsor_page", {})
    social_cfg = site_cfg.get("social", {})

    articles_dir = KIT_ROOT / "articles"
    md_files = sorted(articles_dir.glob("*.md"))
    raw_items: List[Dict] = []

    linted_dirs: set[Path] = set()
    for md_path in md_files:
        raw = md_path.read_text(encoding="utf-8")
        meta, body = parse_frontmatter(raw)
        status = str(meta.get("status") or "published").strip().lower()
        if status == "draft" and not include_drafts:
            print(f"Skipping draft: {md_path.name}")
            continue
        slug = meta.get("slug") or slugify(md_path.stem)
        diag_dirs = _extract_diagram_dirs(body)
        if not skip_lint:
            for ddir in diag_dirs:
                if ddir not in linted_dirs:
                    errs = figure_lint.run(ddir, static_only=True)
                    if errs:
                        for e in errs:
                            print(f"  [LINT FAIL] {e}", file=sys.stderr)
                        raise RuntimeError(f"Static figure lint failed on {ddir.relative_to(KIT_ROOT)}")
                    linted_dirs.add(ddir)
        raw_items.append({"md_path": md_path, "meta": meta, "body": body, "slug": slug})

    if not raw_items:
        raise RuntimeError("No published articles found under articles/")

    # Chronological ascending -> prev/next links; descending -> archive/home order
    issues_asc = sorted(raw_items, key=_issue_sort_key)
    extra_scripts: List[Path] = []
    cache = _load_cache()

    for idx, item in enumerate(issues_asc):
        meta = item["meta"]
        slug = item["slug"]
        iss_raw = str(meta.get("issue") or (idx + 1)).strip()
        item["issue_label"] = iss_raw.zfill(2) if iss_raw.isdigit() else iss_raw
        item["date"] = str(meta.get("date") or f"{meta.get('year', '2026')}-01-01")
        item["title"] = str(meta.get("title") or slug)
        item["subtitle"] = str(meta.get("subtitle") or "")
        item["tags"] = get_tags(meta)

        issue_url = f"{base_url}/issues/{slug}"
        compiled = compile_markdown(
            item["body"],
            meta,
            item["md_path"].parent,
            base_url=issue_url,
            asset_base_url=issue_url,
        )
        item["compiled"] = compiled
        for js in compiled["extra_scripts"]:
            if js not in extra_scripts:
                extra_scripts.append(js)

        hero_code = str(meta.get("hero_figure") or "FIG_001").strip().upper()
        hero_fig = next((f for f in compiled["figures"] if f["code"] == hero_code), compiled["figures"][0] if compiled["figures"] else None)
        item["hero_code"] = hero_fig["code"] if hero_fig else "FIG_001"
        item["hero_title"] = hero_fig["title"] if hero_fig else item["title"]
        item["hero_svg"] = hero_fig["svg_raw"] if hero_fig else ""

    # Populate neighbor metadata now that every item has read_minutes & title
    for idx, item in enumerate(issues_asc):
        def brief(it: Dict) -> Dict:
            return {"slug": it["slug"], "title": it["title"], "issue_label": it["issue_label"], "read_minutes": it["compiled"]["read_minutes"]}

        prev_it = brief(issues_asc[idx - 1]) if idx > 0 else None
        next_it = brief(issues_asc[idx + 1]) if idx + 1 < len(issues_asc) else None
        slug = item["slug"]
        canonical = f"{base_url}/issues/{slug}/"
        og_url = f"{base_url}/issues/{slug}/og.png" if social_cfg.get("og_enabled", True) else ""
        site_ctx = {
            "site_cfg": site_cfg,
            "root_rel": "../../",
            "canonical_url": canonical,
            "og_image_url": og_url,
            "prev_issue": prev_it,
            "next_issue": next_it,
        }
        item["html"] = render_web_html(item["meta"], item["compiled"], standalone=False, site_ctx=site_ctx)
        item["nl_md"] = render_newsletter_md(item["meta"], item["compiled"], web_url=canonical)
        item["nl_html"] = render_newsletter_html(item["meta"], item["compiled"], web_url=canonical)

    issues_desc = list(reversed(issues_asc))

    # Write shared assets BEFORE exporting figures so Chromium resolves local CSS & fonts
    out_dir.mkdir(parents=True, exist_ok=True)
    copy_shared_assets(out_dir, extra_scripts)

    shared_css_hash = _sha256_texts(
        [(KIT_ROOT / "styles" / f).read_text(encoding="utf-8") for f in ("tokens.css", "article.css")]
        + [(KIT_ROOT / "diagrams" / "diagram-tokens.css").read_text(encoding="utf-8")]
    )

    for item in issues_desc:
        slug = item["slug"]
        issue_dir = out_dir / "issues" / slug
        issue_dir.mkdir(parents=True, exist_ok=True)
        html_path = issue_dir / "index.html"
        html_path.write_text(item["html"], encoding="utf-8")
        (issue_dir / "newsletter.md").write_text(item["nl_md"], encoding="utf-8")
        (issue_dir / "newsletter.html").write_text(item["nl_html"], encoding="utf-8")
        if not skip_lint:
            errs = figure_lint.run(html_path)
            if errs:
                for e in errs:
                    print(f"  [LINT FAIL] {e}", file=sys.stderr)
                raise RuntimeError(f"Rendered figure lint failed on {html_path.relative_to(KIT_ROOT)}")

        # Export 2x retina PNGs (hash-cached)
        fig_dir = issue_dir / "figures"
        svg_key = _sha256_texts(
            [shared_css_hash] + [f["svg_raw"] + f["title"] + f["meta"] for f in item["compiled"]["figures"]]
        )
        cached_fig_key = cache["figures"].get(slug)
        pngs_ok = (fig_dir / "manifest.json").exists() and all(
            (fig_dir / f"{f['code']}.png").exists() for f in item["compiled"]["figures"]
        )
        if force_figures or cached_fig_key != svg_key or not pngs_ok:
            print(f"Exporting figures for '{slug}'...")
            manifest = export_from_html(html_path, fig_dir, scale=2, css_width=704, pad_px=12, strict_framing=True)
            (fig_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
            cache["figures"][slug] = svg_key
        else:
            print(f"Cached PNGs current for '{slug}' ({len(item['compiled']['figures'])} figures)")

        # Export 1200x630 Open Graph card (hash-cached)
        if social_cfg.get("og_enabled", True):
            hero_png = fig_dir / f"{item['hero_code']}.png"
            og_path = issue_dir / "og.png"
            og_key = _sha256_texts(
                [
                    item["title"],
                    item["subtitle"],
                    item["issue_label"],
                    site_title,
                    base_url,
                    str(site_cfg.get("author", {}).get("name", "")),
                    hashlib.sha256(hero_png.read_bytes()).hexdigest(),
                    (KIT_ROOT / "scripts" / "export_social.py").read_text(encoding="utf-8"),
                ]
            )
            if force_figures or cache["og"].get(slug) != og_key or not og_path.exists():
                info = export_og_card(item["meta"], hero_png, site_cfg, og_path)
                print(f"  Exported {slug}/og.png: {info['width']}x{info['height']}px")
                cache["og"][slug] = og_key

    _save_cache(cache)

    # Top-level pages
    latest_og = f"{base_url}/issues/{issues_desc[0]['slug']}/og.png" if (issues_desc and social_cfg.get("og_enabled", True)) else ""
    (out_dir / "index.html").write_text(
        _page_shell(
            title=site_title,
            description=site_tagline,
            site_cfg=site_cfg,
            active="issues",
            root_rel="./",
            canonical=f"{base_url}/",
            og_image=latest_og,
            main_html=build_home_main(site_cfg, issues_desc),
            extra_js=_filter_script(),
        ),
        encoding="utf-8",
    )

    about_dir = out_dir / "about"
    about_dir.mkdir(parents=True, exist_ok=True)
    (about_dir / "index.html").write_text(
        _page_shell(
            title="About",
            description=site_cfg.get("author", {}).get("bio", site_tagline),
            site_cfg=site_cfg,
            active="about",
            root_rel="../",
            canonical=f"{base_url}/about/",
            og_image=latest_og,
            main_html=build_about_main(site_cfg, issues_desc, root_rel="../"),
        ),
        encoding="utf-8",
    )

    if sp_cfg.get("enabled", True):
        sp_dir = out_dir / "sponsor"
        sp_dir.mkdir(parents=True, exist_ok=True)
        (sp_dir / "index.html").write_text(
            _page_shell(
                title="Sponsor",
                description=f"Sponsorship info for {site_title}",
                site_cfg=site_cfg,
                active="sponsor",
                root_rel="../",
                canonical=f"{base_url}/sponsor/",
                og_image=latest_og,
                main_html=build_sponsor_main(site_cfg, issues_desc),
            ),
            encoding="utf-8",
        )

    # 404.html uses root-absolute / paths because Cloudflare Pages serves it from arbitrary missing subpaths
    (out_dir / "404.html").write_text(
        _page_shell(
            title="Page Not Found",
            description=site_tagline,
            site_cfg=site_cfg,
            active="",
            root_rel="/",
            canonical="",
            main_html=build_404_main(site_cfg),
        ),
        encoding="utf-8",
    )

    # Feeds, robots, and Cloudflare _headers
    (out_dir / "rss.xml").write_text(render_rss_xml(site_cfg, issues_desc), encoding="utf-8")
    (out_dir / "sitemap.xml").write_text(render_sitemap_xml(site_cfg, issues_desc), encoding="utf-8")
    (out_dir / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {base_url}/sitemap.xml\n", encoding="utf-8")
    (out_dir / "_headers").write_text(
        "/assets/*\n"
        "  Cache-Control: public, max-age=31536000, immutable\n\n"
        "/*\n"
        "  X-Content-Type-Options: nosniff\n"
        "  X-Frame-Options: SAMEORIGIN\n"
        "  Referrer-Policy: strict-origin-when-cross-origin\n",
        encoding="utf-8",
    )

    if preview_artifact:
        build_site_preview_artifact(site_cfg, issues_desc, preview_artifact)
        print(f"Wrote interactive multi-page preview -> {preview_artifact} ({preview_artifact.stat().st_size // 1024} KB)")

    print(f"Site built cleanly -> {out_dir} ({len(issues_desc)} published issue(s))")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Build the multi-article Hardware Blueprint static site.")
    ap.add_argument("--out", type=Path, default=KIT_ROOT / "site", help="Output root directory (default: site/)")
    ap.add_argument("--include-drafts", action="store_true", help="Include articles with status: draft")
    ap.add_argument("--skip-lint", action="store_true", help="Skip figure_lint pre-check (faster)")
    ap.add_argument("--force-figures", action="store_true", help="Bypass hash cache and re-export all PNGs + OG cards")
    ap.add_argument("--preview-artifact", type=Path, default=None, help="Also emit a self-contained multi-page preview HTML")
    args = ap.parse_args()

    return build_site(
        out_dir=args.out.resolve(),
        include_drafts=args.include_drafts,
        skip_lint=args.skip_lint,
        force_figures=args.force_figures,
        preview_artifact=args.preview_artifact.resolve() if args.preview_artifact else None,
    )


if __name__ == "__main__":
    raise SystemExit(main())
