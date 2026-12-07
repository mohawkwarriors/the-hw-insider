#!/usr/bin/env python3
"""
Blueprint Explainer Kit (v2) — Making Software Print-Manual Markdown Compiler
Compiles a clean Markdown source with {{term:...}} and {{figure:...}} tags into:
  1. dist/<slug>/index.html        (Frameless print-manual web article, embedded Departure Mono + Newsreader)
  2. dist/<slug>/newsletter.md     (Clean Markdown referencing exported 2x PNGs)
  3. dist/<slug>/newsletter.html   (Email-safe inline-styled serif print-manual HTML)

Zero third-party dependencies (Python 3 standard library only).
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

KIT_ROOT = Path(__file__).resolve().parent.parent


def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9\s-]", "", text).strip().lower()
    return re.sub(r"[\s-]+", "-", s)


def build_embedded_fonts_css() -> str:
    """Encode bundled SIL OFL .woff2 fonts as data URIs for 100% offline/CSP-safe rendering."""
    fonts_dir = KIT_ROOT / "fonts"
    rules = []
    specs = [
        ("Inter", "Inter-Variable.woff2", "400 700", "normal"),
        ("JetBrains Mono", "JetBrainsMono-Regular.woff2", "400", "normal"),
    ]
    for fam, fname, weight, style in specs:
        fpath = fonts_dir / fname
        if fpath.exists():
            b64 = base64.b64encode(fpath.read_bytes()).decode("ascii")
            rules.append(
                f"@font-face {{\n"
                f"  font-family: '{fam}';\n"
                f"  src: url('data:font/woff2;base64,{b64}') format('woff2');\n"
                f"  font-weight: {weight};\n"
                f"  font-style: {style};\n"
                f"  font-display: swap;\n"
                f"}}"
            )
    return "\n".join(rules)


def parse_frontmatter(raw: str) -> Tuple[Dict, str]:
    if not raw.startswith("---\n"):
        return {}, raw
    end = raw.find("\n---\n", 4)
    if end == -1:
        raise ValueError("Unterminated YAML frontmatter block (missing closing '---').")
    fm_text = raw[4:end]
    body = raw[end + 5 :].lstrip("\n")

    meta: Dict = {}
    glossary: Dict[str, Dict[str, str]] = {}
    sponsor: Dict[str, str] = {}
    section_mode: str | None = None
    current_slug: str | None = None

    for line in fm_text.splitlines():
        if not line.strip() or line.strip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip(" "))
        stripped = line.strip()
        if indent == 0:
            section_mode = None
            current_slug = None
            if ":" not in stripped:
                continue
            key, val = stripped.split(":", 1)
            key, val = key.strip(), val.strip().strip('"').strip("'")
            if key == "glossary" and val == "":
                section_mode = "glossary"
                meta["glossary"] = glossary
            elif key == "sponsor" and val == "":
                section_mode = "sponsor"
                meta["sponsor"] = sponsor
            else:
                meta[key] = val
        elif section_mode == "glossary" and indent == 2 and stripped.endswith(":"):
            current_slug = stripped[:-1].strip()
            glossary[current_slug] = {"term": current_slug, "def": ""}
        elif section_mode == "glossary" and indent >= 4 and current_slug and ":" in stripped:
            k, v = stripped.split(":", 1)
            glossary[current_slug][k.strip()] = v.strip().strip('"').strip("'")
        elif section_mode == "sponsor" and indent >= 2 and ":" in stripped:
            k, v = stripped.split(":", 1)
            sponsor[k.strip()] = v.strip().strip('"').strip("'")

    meta.setdefault("glossary", glossary)
    return meta, body


def get_tags(meta: Dict) -> List[str]:
    raw = str(meta.get("tags") or meta.get("topic") or "").strip()
    if not raw:
        return []
    return [t.strip() for t in raw.split(",") if t.strip()]


def render_subscribe_card(site_cfg: Dict, *, id_attr: str = "subscribe", compact: bool = False) -> str:
    sub = site_cfg.get("subscribe", {})
    provider = (sub.get("provider") or "beehiiv").strip()
    embed_src = (sub.get("embed_src") or "").strip()
    subscribe_url = (sub.get("subscribe_url") or "").strip()
    action_url = (sub.get("action_url") or "").strip()
    heading = sub.get("cta_heading") or "One illustrated breakdown, every week."
    body = sub.get("cta_body") or "Concise visual breakdowns of precision engineering straight to your inbox."
    btn_label = sub.get("button_label") or "Subscribe"
    id_part = f' id="{html.escape(id_attr)}"' if id_attr else ""

    if embed_src:
        inner = (
            f'<iframe class="subscribe-card__embed" src="{html.escape(embed_src)}" '
            f'data-test-id="beehiiv-embed" frameborder="0" scrolling="no" title="Newsletter signup"></iframe>'
        )
    else:
        inner = (
            f'<form class="subscribe-form" data-subscribe-form '
            f'data-provider="{html.escape(provider)}" '
            f'data-subscribe-url="{html.escape(subscribe_url)}" '
            f'data-action-url="{html.escape(action_url)}">\n'
            f'  <input class="subscribe-form__input" type="email" name="email" autocomplete="email" '
            f'placeholder="you@company.com" aria-label="Email address" required />\n'
            f'  <button type="submit" class="subscribe-form__btn">{html.escape(btn_label)}</button>\n'
            f'</form>\n'
            f'<p class="subscribe-form__note" data-subscribe-note aria-live="polite"></p>'
        )

    eyebrow = "Weekly Newsletter · Beehiiv" if provider == "beehiiv" else f"Weekly Newsletter · {provider.title()}"
    desc_html = "" if compact else f'<p class="subscribe-card__desc">{html.escape(body)}</p>\n  '
    return (
        f'<section class="subscribe-card"{id_part} aria-label="Newsletter subscription">\n'
        f'  <div class="subscribe-card__eyebrow">{html.escape(eyebrow)}</div>\n'
        f'  <h2 class="subscribe-card__title">{html.escape(heading)}</h2>\n'
        f'  {desc_html}{inner}\n'
        f'</section>'
    )


def render_subscribe_script() -> str:
    return """(function () {
  document.querySelectorAll('[data-subscribe-form]').forEach(function (form) {
    form.addEventListener('submit', function (ev) {
      ev.preventDefault();
      var input = form.querySelector('input[type="email"]');
      var note = form.parentElement ? form.parentElement.querySelector('[data-subscribe-note]') : null;
      var email = (input && input.value ? input.value : '').trim();
      if (!email) return;
      var subUrl = (form.getAttribute('data-subscribe-url') || '').trim();
      var actUrl = (form.getAttribute('data-action-url') || '').trim();
      if (subUrl) {
        var sep = subUrl.indexOf('?') === -1 ? '?' : '&';
        window.open(subUrl + sep + 'email=' + encodeURIComponent(email), '_blank', 'noopener');
        if (note) note.textContent = 'Opening Beehiiv signup for ' + email + '…';
        return;
      }
      if (actUrl) {
        form.setAttribute('action', actUrl);
        form.setAttribute('method', 'post');
        form.submit();
        return;
      }
      if (note) {
        note.textContent = 'Saved locally (' + email + '). Add your Beehiiv embed_src or subscribe_url in site.yaml to activate live signups.';
      }
      if (input) input.value = '';
    });
  });
})();"""


def render_sponsor_card(sponsor: Dict | None, *, mode: str = "web") -> str:
    if not sponsor:
        return ""
    name = (sponsor.get("name") or "").strip()
    blurb = (sponsor.get("blurb") or "").strip()
    url = (sponsor.get("url") or "").strip()
    if not (name or blurb):
        return ""
    if mode == "newsletter_md":
        head = f"[{name}]({url})" if url else name
        return f"> **Sponsored by {head}:** {blurb}"
    if mode == "newsletter_html":
        link = (
            f'<a href="{html.escape(url)}" style="color:#2563eb;font-weight:600;text-decoration:none;">{html.escape(name)}</a>'
            if url
            else f'<strong style="color:#11141a;">{html.escape(name)}</strong>'
        )
        return (
            f'<div style="margin:0 0 26px;padding:13px 16px;background:#f4f6f9;border:1px solid #e5e8ef;border-radius:8px;">'
            f'<div style="font-family:monospace;font-size:10px;letter-spacing:0.06em;text-transform:uppercase;color:#687080;margin-bottom:4px;">Sponsored by</div>'
            f'<div style="font-family:Georgia,serif;font-size:14.5px;line-height:1.5;color:#272c36;">{link} — {html.escape(blurb)}</div>'
            f'</div>'
        )
    link = (
        f'<a class="sponsor-card__link" href="{html.escape(url)}" target="_blank" rel="noopener sponsored">{html.escape(name)}</a>'
        if url
        else f'<strong class="sponsor-card__link">{html.escape(name)}</strong>'
    )
    return (
        f'<aside class="sponsor-card" aria-label="Sponsor">\n'
        f'  <span class="sponsor-card__kicker">Sponsored by</span>\n'
        f'  <span class="sponsor-card__line">{link} {html.escape(blurb)}</span>\n'
        f'</aside>'
    )



def render_inline(
    text: str,
    glossary: Dict[str, Dict[str, str]],
    used_terms: List[str],
    term_counts: Dict[str, int],
    first_ref_ids: Dict[str, str],
    mode: str = "web",
) -> str:
    code_tokens: List[str] = []

    def stash_code(m: re.Match) -> str:
        code_tokens.append(m.group(1))
        return f"\x00CODE{len(code_tokens) - 1}\x00"

    text = re.sub(r"`([^`]+)`", stash_code, text)

    term_tokens: List[Tuple[str, str]] = []

    def stash_term(m: re.Match) -> str:
        slug = m.group(1).strip()
        label = m.group(2).strip()
        if slug not in glossary:
            raise ValueError(f"Unknown glossary term slug '{{{{term:{slug}|...}}}}' not defined in frontmatter.")
        if slug not in used_terms:
            used_terms.append(slug)
        term_tokens.append((slug, label))
        return f"\x00TERM{len(term_tokens) - 1}\x00"

    text = re.sub(r"\{\{term:([a-zA-Z0-9_-]+)\|([^}]+)\}\}", stash_term, text)

    if mode == "newsletter_md":
        for idx, (slug, label) in enumerate(term_tokens):
            num = used_terms.index(slug) + 1
            text = text.replace(f"\x00TERM{idx}\x00", f"{label} [{num}]")
        for idx, code_val in enumerate(code_tokens):
            text = text.replace(f"\x00CODE{idx}\x00", f"`{code_val}`")
        return text

    text = html.escape(text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r'<a href="\2" target="_blank" rel="noopener">\1</a>', text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"\*([^*]+)\*", r"<em>\1</em>", text)

    for idx, code_val in enumerate(code_tokens):
        escaped = html.escape(code_val)
        if mode == "newsletter_html":
            repl = f'<code style="font-family:monospace;font-size:0.86em;background:#f8f9fb;padding:1px 4px;">{escaped}</code>'
        else:
            repl = f"<code>{escaped}</code>"
        text = text.replace(f"\x00CODE{idx}\x00", repl)

    for idx, (slug, label) in enumerate(term_tokens):
        num = used_terms.index(slug) + 1
        escaped_label = html.escape(label)
        if mode == "newsletter_html":
            repl = (
                f'<span style="border-bottom:1px dotted #2563eb;">{escaped_label}</span>'
                f'<sup style="color:#2563eb;font-family:monospace;font-size:10px;">{num}</sup>'
            )
        else:
            term_counts[slug] = term_counts.get(slug, 0) + 1
            ref_id = f"ref-{slug}-{term_counts[slug]}"
            first_ref_ids.setdefault(slug, ref_id)
            repl = (
                f'<button type="button" class="term-ref" id="{ref_id}" '
                f'data-term="{html.escape(slug)}">{escaped_label}'
                f'<sup class="term-ref__sup">{num}</sup></button>'
            )
        text = text.replace(f"\x00TERM{idx}\x00", repl)

    return text


def build_minimal_scrub_bar(widget_kind: str) -> str:
    if widget_kind == "molding-sim":
        return """
        <div class="ms-scrub" data-export-hide aria-label="Injection molding simulation controls">
          <div class="ms-scrub__left">
            <button type="button" class="ms-scrub__play" data-sim-play>▶ play</button>
            <label class="ms-scrub__slider-label">
              <span class="ms-scrub__readout" data-sim-readout>t = 0.88</span>
              <input class="ms-scrub__range" type="range" min="0" max="1" step="0.01" value="0.88" data-sim-slider aria-label="Molding cycle progress" />
            </label>
          </div>
          <div class="ms-scrub__right">
            <div class="ms-scrub__modes" role="group" aria-label="Cavity draft wall mode">
              <button type="button" class="ms-scrub__mode is-active" data-sim-mode="engineered" aria-pressed="true">3° draft</button>
              <span class="ms-scrub__sep">/</span>
              <button type="button" class="ms-scrub__mode" data-sim-mode="zero" aria-pressed="false">0° vertical</button>
            </div>
            <span class="ms-scrub__status" data-sim-status aria-live="polite">3° draft · clean release</span>
          </div>
        </div>
        """.strip()
    if widget_kind == "clutch-sim":
        return """
        <div class="ms-scrub" data-export-hide>
          <div class="ms-scrub__left">
            <label class="ms-scrub__slider-label">
              <span class="ms-scrub__readout" data-clutch-readout>Δ = 0 µm</span>
              <input class="ms-scrub__range" type="range" min="-40" max="40" step="1" value="0" data-clutch-slider aria-label="Stud diameter tolerance deviation in micrometers" />
            </label>
          </div>
          <div class="ms-scrub__right">
            <div class="ms-scrub__modes" role="group" aria-label="Tolerance presets">
              <button type="button" class="ms-scrub__mode" data-clutch-preset="-34" aria-pressed="false">−34 µm loose</button>
              <button type="button" class="ms-scrub__mode is-active" data-clutch-preset="0" aria-pressed="true">0 µm LEGO spec</button>
              <button type="button" class="ms-scrub__mode" data-clutch-preset="34" data-sim-mode="zero" aria-pressed="false">+34 µm jammed</button>
            </div>
            <span class="ms-scrub__status" data-clutch-status aria-live="polite">±10 µm LEGO window · ~2.1 N crisp snap</span>
          </div>
        </div>
        """.strip()
    return ""


def compile_markdown(
    body: str,
    meta: Dict,
    article_dir: Path,
    base_url: str = "",
    asset_base_url: str = "",
) -> Dict:
    glossary = meta.get("glossary", {})
    lines = body.splitlines()
    i = 0
    web_blocks: List[str] = []
    nl_md_blocks: List[str] = []
    nl_html_blocks: List[str] = []

    sections: List[Tuple[str, str, str]] = []
    figures: List[Dict[str, str]] = []
    used_terms: List[str] = []
    term_counts: Dict[str, int] = {}
    first_ref_ids: Dict[str, str] = {}
    extra_scripts: List[Path] = []
    word_count_parts: List[str] = []
    first_para_emitted = False

    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        if not stripped:
            i += 1
            continue

        # Clean hairline divider on '---'
        if stripped == "---":
            web_blocks.append('<hr class="dashed-rule" />')
            nl_md_blocks.append("---")
            nl_html_blocks.append('<hr style="border:0;border-top:1px solid #e5e8ef;margin:34px 0;" />')
            i += 1
            continue

        # Figure directive: {{figure:id|title|meta|svg_path|caption[|interactive:kind]}}
        fig_match = re.match(r"^\{\{figure:(.+)\}\}$", stripped)
        if fig_match:
            parts = [p.strip() for p in fig_match.group(1).split("|")]
            if len(parts) < 5:
                raise ValueError(f"Malformed figure directive: {stripped}")
            fig_slug, fig_title, fig_meta, svg_rel, fig_caption = parts[:5]
            extra_opt = parts[5] if len(parts) > 5 else ""

            fig_num = len(figures) + 1
            fig_code = f"FIG_{fig_num:03d}"

            svg_path = (KIT_ROOT / svg_rel) if not Path(svg_rel).is_absolute() else Path(svg_rel)
            if not svg_path.exists():
                alt = article_dir / svg_rel
                if alt.exists():
                    svg_path = alt
                else:
                    raise FileNotFoundError(f"Figure SVG not found: {svg_rel}")

            svg_raw = svg_path.read_text(encoding="utf-8").strip()
            interactive_kind = ""
            wrapper_attr = ""
            controls_html = ""

            if extra_opt.startswith("interactive:"):
                interactive_kind = extra_opt.split(":", 1)[1].strip()
                if interactive_kind in ("molding-sim", "clutch-sim"):
                    wrapper_attr = f" data-{interactive_kind}"
                    controls_html = build_minimal_scrub_bar(interactive_kind)
                    js_sibling = svg_path.with_suffix(".js")
                    if js_sibling.exists() and js_sibling not in extra_scripts:
                        extra_scripts.append(js_sibling)

            figures.append(
                {
                    "code": fig_code,
                    "slug": fig_slug,
                    "title": fig_title,
                    "meta": fig_meta,
                    "caption": fig_caption,
                    "interactive": interactive_kind,
                    "svg_raw": svg_raw,
                }
            )
            word_count_parts.append(fig_caption)

            num_match = re.search(r"(\d+)$", fig_code)
            fig_num = int(num_match.group(1)) if num_match else len(figures)
            fig_prefix_label = f"Fig {fig_num}."

            cap_web = render_inline(fig_caption, glossary, used_terms, term_counts, first_ref_ids, "web")
            cap_nl_md = render_inline(fig_caption, glossary, used_terms, term_counts, first_ref_ids, "newsletter_md")
            cap_nl_html = render_inline(fig_caption, glossary, used_terms, term_counts, first_ref_ids, "newsletter_html")

            br_tag = f'<span class="ms-figure__tag ms-figure__tag--br">[ {html.escape(fig_meta)} ]</span>' if fig_meta else ""

            web_blocks.append(
                f'<figure class="ms-figure" id="{html.escape(fig_slug)}" data-fig-id="{fig_code}" data-fig-title="{html.escape(fig_title)}"{wrapper_attr}>\n'
                f'  <div class="ms-figure__plate">\n'
                f'    <span class="ms-figure__tag ms-figure__tag--tl">{fig_code}</span>\n'
                f'    <span class="ms-figure__tag ms-figure__tag--tr">[ {html.escape(fig_title)} ]</span>\n'
                f'    {br_tag}\n'
                f'    {svg_raw}\n'
                f'  </div>\n'
                f'  {controls_html}\n'
                f'  <figcaption class="ms-figure__caption"><span class="ms-figure__caption-num">{fig_prefix_label}</span> {cap_web}</figcaption>\n'
                f'</figure>'
            )

            img_src = f"{asset_base_url.rstrip('/')}/figures/{fig_code}.png" if asset_base_url else f"./figures/{fig_code}.png"
            web_fig_href = f"{base_url.rstrip('/')}/#{fig_slug}" if base_url else ""
            if interactive_kind:
                note_md = f" *([Play with the interactive simulation on the web →]({web_fig_href}))*" if web_fig_href else " *(Interactive scrub version on the web.)*"
                note_html = (
                    f'<br><a href="{html.escape(web_fig_href)}" style="font-family:monospace;font-size:11px;color:#2563eb;text-decoration:none;">'
                    f'Open interactive simulation on the web →</a>'
                    if web_fig_href
                    else '<br><span style="font-family:monospace;font-size:11px;color:#2563eb;">Interactive version available in the web edition.</span>'
                )
            else:
                note_md = ""
                note_html = ""
            nl_md_blocks.append(f"![{fig_code} — {fig_title}]({img_src})\n*{fig_prefix_label} {cap_nl_md}*{note_md}")

            nl_html_blocks.append(
                f'<figure style="margin:34px 0;padding:0;border:0;background:#ffffff;">'
                f'<img src="{html.escape(img_src)}" alt="{html.escape(fig_code + " — " + fig_title)}" '
                f'style="display:block;width:100%;height:auto;border:0;" />'
                f'<figcaption style="padding:10px 0 0;font-family:Georgia,serif;font-size:14.5px;'
                f'line-height:1.55;color:#565e6d;">'
                f'<span style="font-family:monospace;font-size:11.5px;color:#11141a;letter-spacing:0.04em;margin-right:6px;">{fig_prefix_label}</span>'
                f'{cap_nl_html}{note_html}</figcaption></figure>'
            )
            i += 1
            continue

        # Retro-manual IN / OUT Q&A block
        if stripped == ":::qa":
            qa_lines = []
            i += 1
            while i < len(lines) and lines[i].strip() != ":::":
                qa_lines.append(lines[i].strip())
                i += 1
            i += 1
            rows_web, rows_nl_md, rows_nl_html = [], [], []
            for ql in qa_lines:
                if not ql:
                    continue
                if ql.startswith("IN:"):
                    tag, content = "IN:", ql[3:].strip()
                elif ql.startswith("OUT:"):
                    tag, content = "OUT:", ql[4:].strip()
                else:
                    tag, content = "NOTE:", ql
                word_count_parts.append(content)
                rows_web.append(
                    f'<div class="qa-row"><span class="qa-row__tag">{tag}</span>'
                    f'<div>{render_inline(content, glossary, used_terms, term_counts, first_ref_ids, "web")}</div></div>'
                )
                rows_nl_md.append(f"> **{tag}** {render_inline(content, glossary, used_terms, term_counts, first_ref_ids, 'newsletter_md')}")
                rows_nl_html.append(
                    f'<p style="margin:0 0 10px;font-size:15.5px;line-height:1.58;color:#272c36;">'
                    f'<span style="font-family:monospace;font-size:11px;color:#2563eb;margin-right:8px;">{tag}</span>'
                    f'{render_inline(content, glossary, used_terms, term_counts, first_ref_ids, "newsletter_html")}</p>'
                )
            web_blocks.append(f'<div class="qa-block">{"".join(rows_web)}</div>')
            nl_md_blocks.append("\n>\n".join(rows_nl_md))
            nl_html_blocks.append(
                f'<div style="margin:28px 0;padding:14px 0;border-top:1px solid #11141a;border-bottom:1px solid #e5e8ef;">'
                f'{"".join(rows_nl_html)}</div>'
            )
            continue

        # Section Heading (##)
        if stripped.startswith("## "):
            title = stripped[3:].strip()
            sec_num = f"{len(sections) + 1:02d}"
            sec_id = slugify(title)
            sections.append((sec_num, sec_id, title))
            word_count_parts.append(title)
            web_blocks.append(
                f'<h2 id="{sec_id}">'
                f'<span class="section-num">{sec_num}</span>'
                f'{html.escape(title)}'
                f'<a class="heading-anchor" href="#{sec_id}" aria-label="Link to section {sec_num}">#</a>'
                f'</h2>'
            )
            nl_md_blocks.append(f"## {sec_num}. {title}")
            nl_html_blocks.append(
                f'<h2 style="margin:40px 0 14px;font-family:Georgia,serif;font-weight:500;'
                f'font-size:23px;line-height:1.25;color:#11141a;">'
                f'<span style="display:block;font-family:monospace;font-size:11px;color:#687080;'
                f'letter-spacing:0.08em;margin-bottom:4px;">{sec_num}</span>{html.escape(title)}</h2>'
            )
            i += 1
            continue

        # Subheading (###)
        if stripped.startswith("### "):
            title = stripped[4:].strip()
            sub_id = slugify(title)
            word_count_parts.append(title)
            web_blocks.append(f'<h3 id="{sub_id}">{html.escape(title)}</h3>')
            nl_md_blocks.append(f"### {title}")
            nl_html_blocks.append(f'<h3 style="margin:24px 0 8px;font-family:monospace;font-size:12px;text-transform:uppercase;color:#11141a;">{html.escape(title)}</h3>')
            i += 1
            continue

        # Blockquote
        if stripped.startswith("> "):
            q_lines = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                q_lines.append(lines[i].strip().lstrip(">").strip())
                i += 1
            joined = " ".join(q_lines)
            word_count_parts.append(joined)
            web_blocks.append(
                f'<blockquote><p>{render_inline(joined, glossary, used_terms, term_counts, first_ref_ids, "web")}</p></blockquote>'
            )
            nl_md_blocks.append(f"> {render_inline(joined, glossary, used_terms, term_counts, first_ref_ids, 'newsletter_md')}")
            nl_html_blocks.append(
                f'<blockquote style="margin:24px 0;padding:2px 0 2px 16px;border-left:1.5px solid #2563eb;'
                f'font-family:Georgia,serif;font-size:16px;line-height:1.6;color:#565e6d;">'
                f'{render_inline(joined, glossary, used_terms, term_counts, first_ref_ids, "newsletter_html")}</blockquote>'
            )
            continue

        # Open-Edge Booktabs Table
        if stripped.startswith("|") and i + 1 < len(lines) and re.match(r"^\|[\s:|-]+\|$", lines[i + 1].strip()):
            headers = [c.strip() for c in stripped.strip("|").split("|")]
            i += 2
            rows = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            word_count_parts.extend(headers)
            for r in rows:
                word_count_parts.extend(r)

            th_web = "".join(f"<th>{html.escape(h)}</th>" for h in headers)
            tr_web = "".join(
                "<tr>"
                + "".join(f"<td>{render_inline(c, glossary, used_terms, term_counts, first_ref_ids, 'web')}</td>" for c in row)
                + "</tr>"
                for row in rows
            )
            web_blocks.append(
                f'<div class="spec-table-wrap"><table class="spec-table"><thead><tr>{th_web}</tr></thead>'
                f'<tbody>{tr_web}</tbody></table></div>'
            )

            md_rows = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
            for row in rows:
                md_rows.append(
                    "| " + " | ".join(render_inline(c, glossary, used_terms, term_counts, first_ref_ids, "newsletter_md") for c in row) + " |"
                )
            nl_md_blocks.append("\n".join(md_rows))

            th_nl = "".join(
                f'<th style="padding:8px 10px 8px 0;border-top:1px solid #cfd5e2;border-bottom:1px solid #11141a;'
                f'font-family:monospace;font-size:11px;text-transform:uppercase;text-align:left;color:#687080;">{html.escape(h)}</th>'
                for h in headers
            )
            tr_nl = "".join(
                "<tr>"
                + "".join(
                    f'<td style="padding:9px 10px 9px 0;border-bottom:1px solid #e5e8ef;font-family:Georgia,serif;font-size:14.5px;color:#565e6d;">'
                    f'{render_inline(c, glossary, used_terms, term_counts, first_ref_ids, "newsletter_html")}</td>'
                    for c in row
                )
                + "</tr>"
                for row in rows
            )
            nl_html_blocks.append(
                f'<table style="width:100%;border-collapse:collapse;margin:26px 0;"><thead><tr>{th_nl}</tr></thead><tbody>{tr_nl}</tbody></table>'
            )
            continue

        # Unordered List
        if stripped.startswith("- "):
            items = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(lines[i].strip()[2:].strip())
                i += 1
            word_count_parts.extend(items)
            li_web = "".join(f"<li>{render_inline(it, glossary, used_terms, term_counts, first_ref_ids, 'web')}</li>" for it in items)
            web_blocks.append(f"<ul>{li_web}</ul>")
            nl_md_blocks.append("\n".join(f"- {render_inline(it, glossary, used_terms, term_counts, first_ref_ids, 'newsletter_md')}" for it in items))
            li_nl = "".join(
                f'<li style="margin-bottom:7px;font-family:Georgia,serif;font-size:16.5px;line-height:1.62;color:#272c36;">'
                f'{render_inline(it, glossary, used_terms, term_counts, first_ref_ids, "newsletter_html")}</li>'
                for it in items
            )
            nl_html_blocks.append(f'<ul style="margin:0 0 20px;padding-left:20px;">{li_nl}</ul>')
            continue

        # Ordered List
        if re.match(r"^\d+\.\s+", stripped):
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s+", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s+", "", lines[i].strip()))
                i += 1
            word_count_parts.extend(items)
            li_web = "".join(f"<li>{render_inline(it, glossary, used_terms, term_counts, first_ref_ids, 'web')}</li>" for it in items)
            web_blocks.append(f"<ol>{li_web}</ol>")
            nl_md_blocks.append(
                "\n".join(
                    f"{idx + 1}. {render_inline(it, glossary, used_terms, term_counts, first_ref_ids, 'newsletter_md')}"
                    for idx, it in enumerate(items)
                )
            )
            li_nl = "".join(
                f'<li style="margin-bottom:8px;font-family:Georgia,serif;font-size:16.5px;line-height:1.62;color:#272c36;">'
                f'{render_inline(it, glossary, used_terms, term_counts, first_ref_ids, "newsletter_html")}</li>'
                for it in items
            )
            nl_html_blocks.append(f'<ol style="margin:0 0 20px;padding-left:20px;">{li_nl}</ol>')
            continue

        # Standard Paragraph
        para_lines = []
        while i < len(lines):
            cur = lines[i].strip()
            if (
                not cur
                or cur == "---"
                or cur.startswith("#")
                or cur.startswith(">")
                or cur.startswith("- ")
                or cur.startswith("|")
                or cur.startswith(":::")
                or cur.startswith("{{figure:")
                or re.match(r"^\d+\.\s+", cur)
            ):
                break
            para_lines.append(cur)
            i += 1
        para_text = " ".join(para_lines)
        word_count_parts.append(para_text)
        p_cls = ' class="lead-paragraph"' if not first_para_emitted else ""
        first_para_emitted = True
        web_blocks.append(f"<p{p_cls}>{render_inline(para_text, glossary, used_terms, term_counts, first_ref_ids, 'web')}</p>")
        nl_md_blocks.append(render_inline(para_text, glossary, used_terms, term_counts, first_ref_ids, "newsletter_md"))
        nl_html_blocks.append(
            f'<p style="margin:0 0 20px;font-family:Georgia,serif;font-size:17px;line-height:1.66;color:#272c36;">'
            f'{render_inline(para_text, glossary, used_terms, term_counts, first_ref_ids, "newsletter_html")}</p>'
        )

    clean_words = re.sub(r"\{\{term:[^|]+\|([^}]+)\}\}", r"\1", " ".join(word_count_parts))
    word_count = len(re.findall(r"\b\w+\b", clean_words))
    read_minutes = max(1, round(word_count / 215))

    return {
        "web_body": "\n\n".join(web_blocks),
        "nl_md_body": "\n\n".join(nl_md_blocks),
        "nl_html_body": "\n".join(nl_html_blocks),
        "sections": sections,
        "figures": figures,
        "used_terms": used_terms,
        "first_ref_ids": first_ref_ids,
        "extra_scripts": extra_scripts,
        "word_count": word_count,
        "read_minutes": read_minutes,
    }


def _render_issue_pager(prev_issue: Dict | None, next_issue: Dict | None, root_rel: str) -> str:
    if not prev_issue and not next_issue:
        return ""
    cards: List[str] = []
    if prev_issue:
        cards.append(
            f'<a class="issue-pager__card" data-site-nav="issue:{html.escape(prev_issue["slug"])}" href="{html.escape(root_rel)}issues/{html.escape(prev_issue["slug"])}/">\n'
            f'  <span class="issue-pager__dir">← Previous issue</span>\n'
            f'  <span class="issue-pager__title">{html.escape(prev_issue["title"])}</span>\n'
            f'  <span class="issue-pager__sub">Issue {html.escape(prev_issue["issue_label"])} · {prev_issue["read_minutes"]} min</span>\n'
            f'</a>'
        )
    if next_issue:
        cards.append(
            f'<a class="issue-pager__card issue-pager__card--next" data-site-nav="issue:{html.escape(next_issue["slug"])}" href="{html.escape(root_rel)}issues/{html.escape(next_issue["slug"])}/">\n'
            f'  <span class="issue-pager__dir">Next issue →</span>\n'
            f'  <span class="issue-pager__title">{html.escape(next_issue["title"])}</span>\n'
            f'  <span class="issue-pager__sub">Issue {html.escape(next_issue["issue_label"])} · {next_issue["read_minutes"]} min</span>\n'
            f'</a>'
        )
    return f'<nav class="issue-pager" aria-label="Adjacent issues">\n{"".join(cards)}\n</nav>'


def render_web_html(
    meta: Dict,
    compiled: Dict,
    standalone: bool,
    *,
    site_ctx: Dict | None = None,
) -> str:
    title = meta.get("title", "Untitled Explainer")
    subtitle = meta.get("subtitle", "")
    manual = meta.get("manual", "HARDWARE BLUEPRINT")
    by2 = meta.get("byline_line2", f"{title}")
    version = meta.get("version", "v1.0")
    year = meta.get("year", "2026")
    glossary = meta.get("glossary", {})
    sponsor = meta.get("sponsor")

    site_cfg = site_ctx.get("site_cfg", {}) if site_ctx else {}
    site_meta = site_cfg.get("site", {})
    author_meta = site_cfg.get("author", {})
    sponsor_page_meta = site_cfg.get("sponsor_page", {})
    root_rel = site_ctx.get("root_rel", "") if site_ctx else ""

    css_files = [
        KIT_ROOT / "styles" / "tokens.css",
        KIT_ROOT / "styles" / "article.css",
        KIT_ROOT / "diagrams" / "diagram-tokens.css",
    ]
    if site_ctx:
        css_files.append(KIT_ROOT / "styles" / "site.css")
    js_files = [KIT_ROOT / "scripts" / "article-runtime.js"] + compiled["extra_scripts"]

    if standalone:
        fonts_css = build_embedded_fonts_css()
        all_css = fonts_css + "\n\n" + "\n\n".join(p.read_text(encoding="utf-8") for p in css_files)
        css_block = f"<style>\n{all_css}\n</style>"
        js_inline = "\n\n".join(p.read_text(encoding="utf-8") for p in js_files)
        if site_ctx:
            js_inline += "\n\n" + render_subscribe_script()
        js_block = f"<script>\n{js_inline}\n</script>"
    elif site_ctx:
        css_block = "\n  ".join(
            [
                f'<link rel="stylesheet" href="{root_rel}assets/styles/fonts.css" />',
                f'<link rel="stylesheet" href="{root_rel}assets/styles/tokens.css" />',
                f'<link rel="stylesheet" href="{root_rel}assets/styles/article.css" />',
                f'<link rel="stylesheet" href="{root_rel}assets/styles/diagram-tokens.css" />',
                f'<link rel="stylesheet" href="{root_rel}assets/styles/site.css" />',
            ]
        )
        js_tags = [f'<script src="{root_rel}assets/js/article-runtime.js"></script>']
        for extra in compiled["extra_scripts"]:
            js_tags.append(f'<script src="{root_rel}assets/js/{extra.name}"></script>')
        js_tags.append(f"<script>\n{render_subscribe_script()}\n</script>")
        js_block = "\n  ".join(js_tags)
    else:
        css_block = "\n  ".join(
            [
                '<link rel="stylesheet" href="../../styles/fonts.css" />',
                '<link rel="stylesheet" href="../../styles/tokens.css" />',
                '<link rel="stylesheet" href="../../styles/article.css" />',
                '<link rel="stylesheet" href="../../diagrams/diagram-tokens.css" />',
            ]
        )
        js_tags = ['<script src="../../scripts/article-runtime.js"></script>']
        for extra in compiled["extra_scripts"]:
            rel = extra.relative_to(KIT_ROOT)
            js_tags.append(f'<script src="../../{rel.as_posix()}"></script>')
        js_block = "\n  ".join(js_tags)

    # Floating Fade-Away / Collapsible Outline Rail Items
    nav_items = [("00", "top", "Overview")] + list(compiled["sections"])
    if compiled["used_terms"]:
        nav_items.append(("GL", "glossary", "Glossary"))

    float_ticks = "\n        ".join(
        f'<span class="float-nav__tick{" is-active" if idx == 0 else ""}" aria-hidden="true"></span>'
        for idx, _ in enumerate(nav_items)
    )
    float_links = "\n          ".join(
        f'<li><a class="float-nav__link{" is-active" if idx == 0 else ""}" href="#{sec_id}">'
        f'<span class="float-nav__num">{sec_num}</span><span>{html.escape(sec_title)}</span></a></li>'
        for idx, (sec_num, sec_id, sec_title) in enumerate(nav_items)
    )

    # Single-column Rounded Glossary
    glossary_rows = []
    for idx, slug in enumerate(compiled["used_terms"], start=1):
        entry = glossary[slug]
        back_href = f"#{compiled['first_ref_ids'].get(slug, 'top')}"
        glossary_rows.append(
            f'<li id="glossary-{html.escape(slug)}" class="glossary-row" data-term-slug="{html.escape(slug)}">\n'
            f'  <span class="glossary-row__num">{idx:02d}</span>\n'
            f'  <span class="glossary-row__term">{html.escape(entry["term"])}</span>\n'
            f'  <p class="glossary-row__def">{html.escape(entry["def"])}</p>\n'
            f'  <a class="glossary-row__back" href="{back_href}">↑ text</a>\n'
            f'</li>'
        )

    glossary_section = ""
    if glossary_rows:
        glossary_section = (
            f'<section id="glossary" class="glossary-section" aria-label="Glossary">\n'
            f'  <div class="glossary-head">\n'
            f'    <h2>Glossary</h2>\n'
            f'    <span class="glossary-head__count">{len(glossary_rows):02d} terms</span>\n'
            f'  </div>\n'
            f'  <ol class="glossary-list">\n'
            f'    {"".join(glossary_rows)}\n'
            f'  </ol>\n'
            f'</section>'
        )

    fig_count = len(compiled["figures"])
    brand_label = site_meta.get("title") or (manual.title() if manual.isupper() else manual)
    issue_num = str(meta.get("issue") or "").strip()
    kicker = (
        f"Issue {issue_num.zfill(2)}"
        if issue_num.isdigit()
        else (by2.split("·")[0].strip() if "·" in by2 else by2)
    )
    tags = get_tags(meta)
    tags_html = (
        '<div class="chip-row" style="margin-top:0.9rem;">'
        + "".join(f'<span class="topic-chip">{html.escape(t)}</span>' for t in tags)
        + "</div>"
        if site_ctx and tags
        else ""
    )

    seo_meta = ""
    if site_ctx:
        canonical = site_ctx.get("canonical_url", "")
        og_img = site_ctx.get("og_image_url", "")
        pub_date = str(meta.get("date") or f"{year}-01-01")
        author_name = author_meta.get("name") or brand_label
        ld_obj = {
            "@context": "https://schema.org",
            "@type": "Article",
            "headline": title,
            "description": subtitle,
            "datePublished": pub_date,
            "author": {"@type": "Person", "name": author_name},
            "publisher": {"@type": "Organization", "name": brand_label},
        }
        if canonical:
            ld_obj["mainEntityOfPage"] = canonical
        if og_img:
            ld_obj["image"] = og_img
        seo_parts = [
            f'<link rel="canonical" href="{html.escape(canonical)}" />' if canonical else "",
            f'<link rel="alternate" type="application/rss+xml" title="{html.escape(brand_label)}" href="{root_rel}rss.xml" />',
            '<meta property="og:type" content="article" />',
            f'<meta property="og:site_name" content="{html.escape(brand_label)}" />',
            f'<meta property="og:title" content="{html.escape(title)}" />',
            f'<meta property="og:description" content="{html.escape(subtitle)}" />',
            f'<meta property="og:url" content="{html.escape(canonical)}" />' if canonical else "",
            f'<meta property="og:image" content="{html.escape(og_img)}" />' if og_img else "",
            f'<meta property="og:image:width" content="1200" /><meta property="og:image:height" content="630" />' if og_img else "",
            '<meta name="twitter:card" content="summary_large_image" />',
            f'<meta name="twitter:title" content="{html.escape(title)}" />',
            f'<meta name="twitter:description" content="{html.escape(subtitle)}" />',
            f'<meta name="twitter:image" content="{html.escape(og_img)}" />' if og_img else "",
            f'<script type="application/ld+json">{json.dumps(ld_obj, ensure_ascii=False)}</script>',
        ]
        seo_meta = "\n  ".join(p for p in seo_parts if p)

        masthead_html = (
            f'<header class="masthead">\n'
            f'  <div class="masthead__left">\n'
            f'    <a class="masthead__title" href="{root_rel}" data-site-nav="home">{html.escape(brand_label)}</a>\n'
            f'    <span class="masthead__sep" aria-hidden="true">/</span>\n'
            f'    <span class="masthead__sub">{html.escape(kicker)}</span>\n'
            f'  </div>\n'
            f'  <nav class="masthead__nav" aria-label="Publication navigation">\n'
            f'    <a class="masthead__pill" href="{root_rel}" data-site-nav="home">Issues</a>\n'
            f'    <a class="masthead__pill" href="{root_rel}about/" data-site-nav="about">About</a>\n'
            f'    <button type="button" class="masthead__pill" data-open-float-nav>Outline</button>\n'
            f'    <a class="masthead__pill masthead__pill--primary" href="#subscribe">Subscribe</a>\n'
            f'  </nav>\n'
            f'</header>'
        )
        sponsor_html = render_sponsor_card(sponsor, mode="web")
        bottom_blocks = (
            render_subscribe_card(site_cfg, id_attr="subscribe", compact=False)
            + "\n"
            + _render_issue_pager(site_ctx.get("prev_issue"), site_ctx.get("next_issue"), root_rel)
        )
        footer_links: List[str] = [f'<a href="{root_rel}" data-site-nav="home">All issues</a>']
        if author_meta.get("portfolio_url"):
            footer_links.append(f'<a href="{html.escape(author_meta["portfolio_url"])}" target="_blank" rel="noopener">Portfolio</a>')
        if author_meta.get("linkedin_url"):
            footer_links.append(f'<a href="{html.escape(author_meta["linkedin_url"])}" target="_blank" rel="noopener">LinkedIn</a>')
        if sponsor_page_meta.get("enabled", True):
            footer_links.append(f'<a href="{root_rel}sponsor/" data-site-nav="sponsor">Sponsor</a>')
        footer_links.append(f'<a href="{root_rel}rss.xml">RSS</a>')
        footer_html = (
            f'<footer class="article-colophon-footer">\n'
            f'  <div class="colophon-bar">\n'
            f'    <span>{html.escape(brand_label)} · {html.escape(kicker)}</span>\n'
            f'    <span class="colophon-links">{" · ".join(footer_links)}</span>\n'
            f'  </div>\n'
            f'</footer>'
        )
    else:
        masthead_html = (
            f'<header class="masthead">\n'
            f'  <div class="masthead__left">\n'
            f'    <a class="masthead__title" href="#top">{html.escape(brand_label)}</a>\n'
            f'    <span class="masthead__sep" aria-hidden="true">/</span>\n'
            f'    <span class="masthead__sub">{html.escape(kicker)}</span>\n'
            f'  </div>\n'
            f'  <nav class="masthead__nav" aria-label="Article navigation">\n'
            f'    <button type="button" class="masthead__pill is-active" data-open-float-nav>Contents</button>\n'
            f'    <a class="masthead__pill" href="#glossary">Glossary</a>\n'
            f'  </nav>\n'
            f'</header>'
        )
        sponsor_html = render_sponsor_card(sponsor, mode="web")
        bottom_blocks = ""
        footer_html = (
            f'<footer class="article-colophon-footer">\n'
            f'  <div class="colophon-bar">\n'
            f'    <span>{html.escape(brand_label)}</span>\n'
            f'    <span>{html.escape(title)} · {html.escape(version)}</span>\n'
            f'    <span>© {html.escape(str(year))}</span>\n'
            f'  </div>\n'
            f'</footer>'
        )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} — {html.escape(brand_label)}</title>
  <meta name="description" content="{html.escape(subtitle)}" />
  {seo_meta}
  {css_block}
</head>
<body>
  <aside class="float-nav" data-float-nav data-export-hide aria-label="Section outline">
    <button type="button" class="float-nav__trigger" data-float-nav-trigger aria-expanded="false" aria-label="Toggle section outline">
        {float_ticks}
    </button>
    <div class="float-nav__panel">
      <div class="float-nav__head">
        <span class="float-nav__label">On this page</span>
        <div class="float-nav__actions">
          <button type="button" class="float-nav__icon-btn" data-float-nav-pin aria-pressed="false" title="Pin outline open">Pin</button>
          <button type="button" class="float-nav__icon-btn" data-float-nav-close aria-label="Collapse outline" title="Collapse">×</button>
        </div>
      </div>
      <div class="float-nav__meta">{compiled['word_count']:,} words · {fig_count} figs · {compiled['read_minutes']} min</div>
      <ol class="float-nav__list">
          {float_links}
      </ol>
    </div>
  </aside>

  <div id="top" class="page-shell">
    {masthead_html}

    <main>
      <header class="article-hero">
        <div class="article-pill">
          <span class="article-pill__kicker">{html.escape(kicker)}</span>
          <span class="article-pill__dot" aria-hidden="true">·</span>
          <span>{compiled['read_minutes']} min read</span>
          <span class="article-pill__dot" aria-hidden="true">·</span>
          <span>{fig_count} figures</span>
          <span class="article-pill__dot" aria-hidden="true">·</span>
          <span>{compiled['word_count']:,} words</span>
        </div>
        <h1>{html.escape(title)}</h1>
        <p class="article-subtitle">{html.escape(subtitle)}</p>
        {tags_html}
      </header>

      {sponsor_html}

      <article class="prose">
        {compiled['web_body']}
      </article>

      {glossary_section}

      {bottom_blocks}
    </main>

    {footer_html}
  </div>

  {js_block}
</body>
</html>
"""


def render_newsletter_md(meta: Dict, compiled: Dict, *, web_url: str = "") -> str:
    glossary = meta.get("glossary", {})
    parts = [f"# {meta.get('title', 'Untitled')}", f"*{meta.get('subtitle', '')}*"]
    if web_url:
        parts.append(f"*[Read the interactive web edition with live diagrams →]({web_url})*")
    sp = render_sponsor_card(meta.get("sponsor"), mode="newsletter_md")
    if sp:
        parts.append(sp)
    parts.extend(["---", compiled["nl_md_body"]])
    if compiled["used_terms"]:
        parts.append("---\n\n## Glossary")
        parts.append(
            "\n".join(
                f"{idx}. **{glossary[slug]['term']}** — {glossary[slug]['def']}"
                for idx, slug in enumerate(compiled["used_terms"], start=1)
            )
        )
    if web_url:
        parts.append(f"---\n\n*Enjoyed this breakdown? [Browse the archive or explore interactive diagrams on the web →]({web_url})*")
    return "\n\n".join(parts) + "\n"


def render_newsletter_html(meta: Dict, compiled: Dict, *, web_url: str = "") -> str:
    glossary = meta.get("glossary", {})
    glossary_rows = [
        f'<li style="margin-bottom:10px;font-family:Georgia,serif;font-size:14.5px;line-height:1.55;color:#565e6d;">'
        f'<strong style="color:#11141a;font-weight:600;">{html.escape(glossary[slug]["term"])}</strong> — '
        f'{html.escape(glossary[slug]["def"])}</li>'
        for slug in compiled["used_terms"]
    ]
    glossary_html = (
        f'<hr style="border:0;border-top:1px solid #11141a;margin:38px 0 18px;" />'
        f'<h2 style="margin:0 0 14px;font-family:monospace;font-size:12px;letter-spacing:0.08em;text-transform:uppercase;color:#11141a;">Glossary</h2>'
        f'<ol style="margin:0;padding-left:20px;">{"".join(glossary_rows)}</ol>'
        if glossary_rows
        else ""
    )
    web_banner = (
        f'<p style="margin:0 0 22px;font-family:monospace;font-size:12px;">'
        f'<a href="{html.escape(web_url)}" style="color:#2563eb;text-decoration:none;">'
        f'View interactive diagrams in browser →</a></p>'
        if web_url
        else ""
    )
    sponsor_html = render_sponsor_card(meta.get("sponsor"), mode="newsletter_html")
    web_footer = (
        f'<p style="margin:28px 0 0;padding-top:16px;border-top:1px solid #e5e8ef;font-family:monospace;font-size:12px;color:#565e6d;">'
        f'<a href="{html.escape(web_url)}" style="color:#2563eb;text-decoration:none;">Read online with interactive simulations →</a></p>'
        if web_url
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>{html.escape(meta.get('title', 'Newsletter Edition'))}</title>
</head>
<body style="margin:0;padding:32px 16px;background:#ffffff;font-family:Georgia,serif;color:#272c36;">
  <div style="max-width:620px;margin:0 auto;background:#ffffff;">
    <div style="font-family:monospace;font-size:11px;letter-spacing:0.08em;color:#2563eb;text-transform:uppercase;margin-bottom:14px;">
      {html.escape(meta.get('manual', 'HARDWARE BLUEPRINT'))} · {html.escape(meta.get('version', 'v1.0'))}
    </div>
    <h1 style="margin:0 0 10px;font-family:Georgia,serif;font-weight:400;font-size:34px;line-height:1.12;letter-spacing:-0.02em;color:#11141a;">
      {html.escape(meta.get('title', 'Untitled'))}
    </h1>
    <p style="margin:0 0 18px;font-family:Georgia,serif;font-size:18px;line-height:1.5;color:#565e6d;padding-bottom:18px;border-bottom:1px solid #e5e8ef;">
      {html.escape(meta.get('subtitle', ''))}
    </p>
    {web_banner}
    {sponsor_html}
    {compiled['nl_html_body']}
    {glossary_html}
    {web_footer}
  </div>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Compile v4 Blueprint Markdown article to Web HTML + Newsletter outputs.")
    parser.add_argument("markdown_file", type=Path, help="Path to source .md article")
    parser.add_argument("--out", type=Path, default=None, help="Output directory (defaults to dist/<slug>)")
    parser.add_argument("--standalone", action="store_true", help="Embed base64 fonts, CSS, and JS into one portable index.html")
    parser.add_argument("--web-url", type=str, default="", help="Optional canonical web URL for interactive figure notes")
    args = parser.parse_args()

    md_path = args.markdown_file.resolve()
    if not md_path.exists():
        print(f"Error: Markdown file not found: {md_path}", file=sys.stderr)
        return 1

    raw = md_path.read_text(encoding="utf-8")
    meta, body = parse_frontmatter(raw)
    slug = meta.get("slug") or slugify(md_path.stem)
    out_dir = (args.out or (KIT_ROOT / "dist" / slug)).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    asset_base = args.web_url.rstrip("/") if args.web_url else ""
    compiled = compile_markdown(body, meta, md_path.parent, base_url=args.web_url, asset_base_url=asset_base)
    (out_dir / "index.html").write_text(render_web_html(meta, compiled, standalone=args.standalone), encoding="utf-8")
    (out_dir / "newsletter.md").write_text(render_newsletter_md(meta, compiled, web_url=args.web_url), encoding="utf-8")
    (out_dir / "newsletter.html").write_text(render_newsletter_html(meta, compiled, web_url=args.web_url), encoding="utf-8")

    print(
        f"Built '{slug}' (v4 Monograph) -> {out_dir}\n"
        f"  Words: {compiled['word_count']:,} ({compiled['read_minutes']} min read)\n"
        f"  Figures: {len(compiled['figures'])} ({', '.join(f['code'] for f in compiled['figures'])})\n"
        f"  Glossary terms linked: {len(compiled['used_terms'])}\n"
        f"  Outputs: index.html ({'standalone + embedded fonts' if args.standalone else 'linked'}), newsletter.md, newsletter.html"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

