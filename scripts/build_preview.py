#!/usr/bin/env python3
"""
build_preview.py — Assemble the unified single-header v3 (D x E) 3-Tab Preview HTML.

Combines the compiled standalone DualSense article (with embedded Inter + JetBrains Mono
WOFF2 fonts, fade-away/collapsible floating outline navigation, and all 6 procedural SVGs),
the Diagram Component Kit + AI Prompt Spec, and Workflow A vs. B quick reference under ONE
clean rounded pill header aligned to the exact 700px reading spine.
"""

from __future__ import annotations

import argparse
import html
import pathlib
import re
import sys

KIT_ROOT = pathlib.Path(__file__).resolve().parent.parent


def extract_between(text: str, start_pat: str, end_pat: str, label: str) -> str:
    m = re.search(start_pat + r"(.*?)" + end_pat, text, re.S)
    if not m:
        raise RuntimeError(f"Could not extract {label} from source HTML")
    return m.group(1)


def extract_ai_prompt(style_guide_md: str) -> str:
    m = re.search(r"```text\n(.*?)\n```", style_guide_md, re.S)
    if not m:
        raise RuntimeError("Could not extract AI SVG Prompt Spec from STYLE_GUIDE.md")
    return m.group(1).strip()


def build_preview_html(slug: str = "dualsense-grip") -> str:
    article_html = (KIT_ROOT / "dist" / slug / "index.html").read_text(encoding="utf-8")
    kit_html = (KIT_ROOT / "diagrams" / "kit-showcase.html").read_text(encoding="utf-8")
    style_guide = (KIT_ROOT / "STYLE_GUIDE.md").read_text(encoding="utf-8")

    embedded_css = extract_between(article_html, r"<style>", r"</style>", "article <style>")
    kit_extra_css = extract_between(kit_html, r"<style>", r"</style>", "kit <style>")
    m_nav = re.search(r'<aside class="float-nav".*?</aside>', article_html, re.S)
    if not m_nav:
        raise RuntimeError("Could not extract <aside class='float-nav'>")
    float_nav_block = m_nav.group(0)

    m_title = re.search(r"<title>(.*?)</title>", article_html, re.S)
    page_title = m_title.group(1).strip() if m_title else "Hardware Field Notes"
    m_sub = re.search(r'<span class="masthead__sub">(.*?)</span>', article_html, re.S)
    masthead_sub = m_sub.group(1).strip() if m_sub else "Field Note"
    m_h1 = re.search(r"<h1>(.*?)</h1>", article_html, re.S)
    article_h1 = m_h1.group(1).strip() if m_h1 else slug

    article_main = extract_between(article_html, r"<main>", r"</main>", "article <main>")
    kit_main = extract_between(kit_html, r"<main>", r"</main>", "kit <main>")

    scripts = re.findall(r"<script>(.*?)</script>", article_html, re.S)
    if not scripts:
        raise RuntimeError("Could not extract runtime scripts from compiled article")
    runtime_js = "\n\n".join(s.strip() for s in scripts)
    ai_prompt = extract_ai_prompt(style_guide)

    preview_css = """
    /* Preview Panel Visibility */
    .preview-panel { display: none; }
    .preview-panel.is-active { display: block; }
    .float-nav.is-hidden-tab { display: none !important; }

    /* Prompt & Workflow Rounded Cool-Neutral Code Blocks */
    .prompt-pre {
      margin: 0;
      padding: 1.15rem 1.25rem;
      background: var(--surface-tint);
      border: 1px solid var(--rule);
      border-radius: var(--radius-md);
      font-family: var(--font-mono);
      font-size: 11.5px;
      font-weight: 400;
      font-synthesis: none;
      line-height: 1.62;
      color: var(--ink-body);
      white-space: pre-wrap;
      word-break: break-word;
      overflow-x: auto;
    }

    .wf-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 1.5rem;
      margin-top: 1.5rem;
    }

    .wf-card {
      padding: 1.25rem;
      border: 1px solid var(--rule);
      border-radius: var(--radius-md);
      background: var(--paper);
    }

    .wf-col__title {
      font-family: var(--font-sans);
      font-size: 1.05rem;
      font-weight: 600;
      letter-spacing: -0.015em;
      color: var(--ink);
      margin: 0 0 0.45rem;
    }

    .wf-col__desc {
      font-family: var(--font-sans);
      font-size: 0.9rem;
      line-height: 1.58;
      color: var(--ink-secondary);
      margin: 0 0 1rem;
    }

    @media (max-width: 680px) {
      .wf-grid { grid-template-columns: 1fr; }
    }
    """

    workflow_a_code = """---
title: 40,000 Invisible Shapes
subtitle: How Sony turned the PlayStation icons...
---

The micro-grip relies on {{term:5-axis laser ablation|five-axis laser ablation}}...

{{figure:FIG_002|file=diagrams/dualsense/fig-02-exploded-wafer.svg|title=Exploded Wafer|unit=15 µm + 30 µm}}
Caption text...
{{/figure}}"""

    workflow_b_code = """<figure class="ms-figure" data-fig-id="FIG_001">
  <div class="ms-figure__plate">
    <span class="ms-figure__tag ms-figure__tag--tl">FIG_001</span>
    <span class="ms-figure__tag ms-figure__tag--tr">[ EXPLODED LAYER ]</span>
    <span class="ms-figure__tag ms-figure__tag--br">[ 1:1 ]</span>
    <svg class="ms-svg" viewBox="0 0 680 232">...</svg>
  </div>
  <figcaption class="ms-figure__caption">
    <span class="ms-figure__caption-num">Fig 1.</span> ...
  </figcaption>
</figure>"""

    cli_commands = f"""# 1. Regenerate all 6 procedural v4 SVGs + run bounds & rail-spacing checks
python3 diagrams/{slug.replace('-grip','').replace('-brick','')}/generate_figures.py

# 2. Compile Markdown -> standalone web HTML + newsletter.md + newsletter.html
python3 scripts/build_article.py articles/{slug}.md --standalone

# 3. Verify zero collisions, leader crossings, or token drift (incl. interactive states)
python3 scripts/figure_lint.py dist/{slug}/index.html

# 4. Export dark-mode-safe 2x Retina PNGs with strict framing + hard lint gate
python3 scripts/export_figures.py dist/{slug}/index.html --out dist/{slug}/figures --scale 2 --strict-framing"""

    tab2_main = f"""
        {kit_main}

        <section class="kit-section">
          <div class="kit-head">
            <span class="kit-head__title">04 · Copy-Paste AI Diagram Prompt Spec</span>
            <span class="kit-head__meta">STYLE_GUIDE.md</span>
          </div>
          <pre class="prompt-pre" id="ai-prompt-text">{html.escape(ai_prompt)}</pre>
          <div class="kit-copy-row">
            <span>Paste into any LLM to draft new frameless 680px SVG plates on spec</span>
            <button type="button" class="kit-copy-btn" data-copy="prompt">Copy Prompt</button>
          </div>
        </section>
    """

    tab3_main = f"""
        <header class="article-hero">
          <div class="article-pill">
            <span class="article-pill__kicker">Dual Publishing Pipeline</span>
            <span class="article-pill__dot" aria-hidden="true">·</span>
            <span>Markdown Compiler + Zero-Build HTML</span>
          </div>
          <h1>Authoring Workflows</h1>
          <p class="article-subtitle">
            Write in clean Markdown for recurring newsletter issues or duplicate a zero-build HTML file for quick notes—both share the same design system and 2× PNG exporter.
          </p>
        </header>

        <section class="kit-section">
          <div class="kit-head">
            <span class="kit-head__title">01 · Compare Authoring Paths</span>
            <span class="kit-head__meta">Shared Tokens + Exporter</span>
          </div>

          <div class="spec-table-wrap">
            <table class="spec-table">
              <thead>
                <tr>
                  <th>Capability</th>
                  <th>Workflow A · Markdown</th>
                  <th>Workflow B · Zero-Build HTML</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>Authoring File</td>
                  <td><code>articles/*.md</code> with <code>{{{{term:...}}}}</code> &amp; <code>{{{{figure:...}}}}</code></td>
                  <td>Duplicate <code>template/article-starter.html</code></td>
                </tr>
                <tr>
                  <td>Build Step</td>
                  <td>1 command: <code>scripts/build_article.py --standalone</code></td>
                  <td>None — open directly in any browser</td>
                </tr>
                <tr>
                  <td>Offline Fonts</td>
                  <td>Auto-embeds <code>Inter</code> + <code>JetBrains Mono</code> WOFF2</td>
                  <td>Links local <code>styles/fonts.css</code></td>
                </tr>
                <tr>
                  <td>Newsletter Outputs</td>
                  <td>Generates <code>newsletter.md</code>, <code>newsletter.html</code> &amp; 2× PNGs</td>
                  <td>Export 2× PNGs directly via <code>scripts/export_figures.py</code></td>
                </tr>
                <tr>
                  <td>Best For</td>
                  <td>Recurring blog / newsletter issues</td>
                  <td>Personal reference notes &amp; custom interactive essays</td>
                </tr>
              </tbody>
            </table>
          </div>

          <div class="wf-grid">
            <div class="wf-card">
              <h3 class="wf-col__title">Workflow A · Markdown</h3>
              <p class="wf-col__desc">Write plain prose with lightweight directives. The compiler wires glossary chips, floating outline nav, horizontal figure tags, and newsletter packages automatically.</p>
              <pre class="prompt-pre">{html.escape(workflow_a_code)}</pre>
            </div>
            <div class="wf-card">
              <h3 class="wf-col__title">Workflow B · Zero-Build HTML</h3>
              <p class="wf-col__desc">Zero compiler required. Duplicate the starter file, swap inline SVGs (or output from <code>scripts/iso_draw.py</code>), and export retina PNGs whenever you publish.</p>
              <pre class="prompt-pre">{html.escape(workflow_b_code)}</pre>
            </div>
          </div>
        </section>

        <section class="kit-section">
          <div class="kit-head">
            <span class="kit-head__title">02 · Full Pipeline Commands</span>
            <span class="kit-head__meta">Python 3 + Playwright + Pillow</span>
          </div>
          <pre class="prompt-pre" id="cli-commands-text">{html.escape(cli_commands)}</pre>
          <div class="kit-copy-row">
            <span>Exported PNGs are 1456px @2x RGB on pure #FFFFFF — dark-mode safe in email clients</span>
            <button type="button" class="kit-copy-btn" data-copy="cli">Copy Commands</button>
          </div>
        </section>
    """

    switcher_js = """
    (function () {
      const tabs = document.querySelectorAll('.preview-tab');
      const panels = document.querySelectorAll('.preview-panel');
      const floatNav = document.querySelector('[data-float-nav]');

      tabs.forEach((tab) => {
        tab.addEventListener('click', () => {
          const targetId = tab.getAttribute('data-panel');
          tabs.forEach((t) => {
            const active = t === tab;
            t.classList.toggle('is-active', active);
            t.setAttribute('aria-selected', active ? 'true' : 'false');
          });
          panels.forEach((p) => {
            p.classList.toggle('is-active', p.id === targetId);
          });
          if (floatNav) {
            floatNav.classList.toggle('is-hidden-tab', targetId !== 'panel-article');
          }
          window.scrollTo({ top: 0, behavior: 'auto' });
        });
      });

      const SNIPPETS = {
        stroke: `<line x1="16" y1="26" x2="140" y2="26" class="ms-sil" />\\n<line x1="16" y1="64" x2="140" y2="64" class="ms-sil-blue" />\\n<line x1="16" y1="102" x2="140" y2="102" class="ms-crease" />\\n<line x1="16" y1="140" x2="140" y2="140" class="ms-guide" />`,
        iso: `from iso_draw import IsoCamera, SvgScene, draw_iso_box, draw_iso_symbol_relief, exploded_z_levels\\ncam = IsoCamera(ox=242, oy=266, scale=31.0)\\nmid_z, top_z = exploded_z_levels(2, 4.6, base_z=0.42, clearance=0.74)\\ndraw_iso_box(scene, cam, 0, 0, 0, 4.6, 4.6, 0.42, palette="neutral")\\ndraw_iso_symbol_relief(scene, cam, "triangle", 1.8, 2.1, top_z, 0.24, 0.9, -12, palette="blueprint")\\nscene.auto_center(pad_x=24, pad_y=36)`,
      };

      document.querySelectorAll('[data-copy]').forEach((btn) => {
        btn.addEventListener('click', async () => {
          const key = btn.getAttribute('data-copy');
          let text = SNIPPETS[key] || '';
          if (key === 'prompt') {
            const el = document.getElementById('ai-prompt-text');
            text = el ? el.textContent : '';
          } else if (key === 'cli') {
            const el = document.getElementById('cli-commands-text');
            text = el ? el.textContent : '';
          }
          try {
            await navigator.clipboard.writeText(text);
            const prev = btn.textContent;
            btn.textContent = 'Copied ✓';
            btn.classList.add('is-active');
            setTimeout(() => {
              btn.textContent = prev;
              btn.classList.remove('is-active');
            }, 1400);
          } catch (_) {
            btn.textContent = 'Select to copy';
          }
        });
      });
    })();
    """

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{page_title}</title>
  <!-- build: v3.0-{slug}-preview -->
  <style>
{embedded_css}
{kit_extra_css}
{preview_css}
  </style>
</head>
<body>
  {float_nav_block}

  <div id="top" class="page-shell">
    <header class="masthead">
      <div class="masthead__left">
        <a class="masthead__title" href="#top">Hardware Field Notes</a>
        <span class="masthead__sep" aria-hidden="true">/</span>
        <span class="masthead__sub">{masthead_sub}</span>
      </div>
      <nav class="masthead__nav" role="tablist" aria-label="Preview sections">
        <button type="button" class="masthead__pill preview-tab is-active" role="tab" aria-selected="true" data-panel="panel-article">Article</button>
        <button type="button" class="masthead__pill preview-tab" role="tab" aria-selected="false" data-panel="panel-kit">Diagram Kit</button>
        <button type="button" class="masthead__pill preview-tab" role="tab" aria-selected="false" data-panel="panel-workflow">Workflows</button>
      </nav>
    </header>

    <section id="panel-article" class="preview-panel is-active" role="tabpanel">
      <main>
        {article_main}
      </main>
    </section>

    <section id="panel-kit" class="preview-panel" role="tabpanel">
      <main>
        {tab2_main}
      </main>
    </section>

    <section id="panel-workflow" class="preview-panel" role="tabpanel">
      <main>
        {tab3_main}
      </main>
    </section>

    <footer class="article-colophon-footer">
      <div class="colophon-bar">
        <span>Hardware Field Notes</span>
        <span>{article_h1} · v4.0</span>
        <span>© 2026</span>
      </div>
    </footer>
  </div>

  <script>
{runtime_js}
{switcher_js}
  </script>
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Build standalone 3-tab v3 (D x E) preview HTML for any compiled article.")
    parser.add_argument(
        "--slug",
        default="dualsense-grip",
        help="Article slug under dist/<slug>/index.html (default: dualsense-grip)",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="Output HTML path (default: dist/<slug>/preview.html)",
    )
    args = parser.parse_args()
    out_path = pathlib.Path(args.out) if args.out else (KIT_ROOT / "dist" / args.slug / "preview.html")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rendered = build_preview_html(slug=args.slug)
    out_path.write_text(rendered, encoding="utf-8")
    print(f"Wrote {out_path} ({len(rendered) // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
