# Blueprint Kit (v4) — Multi-Article Technical Blog & Newsletter Engine

A reusable technical publishing system distilled from *Making Software*: cool pure-white `#FFFFFF` pages, surgical `#2563EB` cobalt accents, `Inter` + `JetBrains Mono` offline fonts, procedural v4 SVG diagrams enforced by automated collision/token lint, interactive simulations on the web, and clean email-ready editions for Beehiiv.

## Project Structure

```text
blueprint-kit/
├── site.yaml                           # Publication title, domain, author bio, Beehiiv & sponsor config
├── Makefile                            # Weekly commands: make new / lint / build / serve
├── STYLE_GUIDE.md                      # v4 visual spec, tiers (S/M/L), stroke tokens & AI prompt
├── articles/
│   ├── dualsense-grip.md               # Issue 01
│   └── lego-brick.md                   # Issue 02
├── diagrams/
│   ├── diagram-tokens.css              # 4-tier stroke classes & 11px label tokens
│   ├── dualsense/                      # Issue 01 plates + interactive FIG_006 controller
│   └── lego/                           # Issue 02 plates + interactive FIG_006 controller
├── styles/
│   ├── fonts.css / tokens.css / article.css / site.css
├── scripts/
│   ├── build_site.py                   # Multi-article static generator -> site/
│   ├── build_article.py                # Single-article & newsletter MD/HTML compiler
│   ├── new_issue.py                    # Scaffolds next numbered draft issue + diagram script
│   ├── figure_lint.py                  # Hard gate: text/geo collisions, leaders, warm greys, tiers
│   ├── export_figures.py               # 2x opaque RGB PNG exporter (--strict-framing)
│   ├── export_social.py                # 1200x630 Open Graph cards (og.png) + Phase 2 carousel hook
│   └── iso_draw.py                     # Layer-safe 3D isometric + 2.5D engine
└── site/                               # Deploy-ready static output (generated for Cloudflare Pages)
```

## Weekly Publishing Workflow

```bash
# 1. Scaffold the next numbered issue (creates articles/<slug>.md + diagrams/<slug>/generate_figures.py)
make new TITLE="How AirPods Hinge Springs Snap" SLUG="airpods-hinge" TAGS="Mechanisms, Tolerances"

# 2. Draft your prose & diagrams, regenerate figures, and preview including drafts
python3 diagrams/<slug>/generate_figures.py
make drafts

# 3. Flip `status: published` in articles/<slug>.md and run the full gated build
make build

# 4. Deploy by pushing to main (GitHub Actions lints + builds + deploys site/ to Cloudflare Pages)
#    Then paste site/issues/<slug>/newsletter.html into Beehiiv to send the weekly email edition.
```

## Connecting Beehiiv & Cloudflare Pages

1. **Beehiiv (`site.yaml`):** Create your publication at Beehiiv and either paste your embed iframe URL into `subscribe.embed_src` or set `subscribe.subscribe_url` to `https://<yourpub>.beehiiv.com/subscribe`.
2. **Cloudflare Pages:** Connect this GitHub repository in Cloudflare Pages (Option A: run `python3 scripts/build_site.py` with output directory `site`; Option B: let `.github/workflows/deploy.yml` deploy `site/` via `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID`).
3. **Sponsor Slots:** Set `sponsor_page.show_in_nav: true` in `site.yaml` when ready to advertise your media kit, and add a `sponsor:` block in any issue's frontmatter to render subtle placements in both web and email editions.
