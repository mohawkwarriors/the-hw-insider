# Blueprint Kit — Visual & Figure System Style Guide (v4.1)

A disciplined visual grammar distilled from Dan Hollick's *Making Software*: cool-neutral pure white, one cobalt accent, rounded monograph plates, and figures that are **uniform by construction**. Every rule below is enforced in code. [`scripts/iso_draw.py`](file:///home/antigravity/blueprint-kit/scripts/iso_draw.py) supplies the tokens and the drawing API, and [`scripts/figure_lint.py`](file:///home/antigravity/blueprint-kit/scripts/figure_lint.py) is the hard gate (backed by [`scripts/test_guardrails.py`](file:///home/antigravity/blueprint-kit/scripts/test_guardrails.py)), which [`scripts/build_site.py`](file:///home/antigravity/blueprint-kit/scripts/build_site.py) and [`scripts/export_figures.py`](file:///home/antigravity/blueprint-kit/scripts/export_figures.py) enforce on every build.

---

## 1. Page Rules

1. **Pure `#FFFFFF` canvas** with cool tonal surfaces (`#F4F6F9`, `#E5E8EF`). There are no warm or cream tones anywhere.
2. **Figures sit on soft rounded `12px` plates** over faint graph paper. The corner tags are horizontal: `FIG_00X` top-left, `[ SUBJECT ]` top-right, `[ scale/unit ]` bottom-right. Captions start with `Fig #.`.
3. **Two typefaces.** `Inter` is for prose and UI. `JetBrains Mono` (weight 400, `font-synthesis: none`) is for every label, tag and dimension.
4. **95% monochrome plus cobalt `#2563EB`** for the focal mechanism. Vermilion `#B93815` is reserved for defects and failure states. Off-brand hues, SVG `<filter>`/`drop-shadow()`/`<linearGradient>` gimmicks, rotated `<text>`, and bold `<text>` are rejected automatically.
5. **One mental model per figure.** Use `<= 8` callouts cleanly (3–6 preferred).

---

## 2. Figure System v4.1 (non-negotiable)

### 2.1 Canvas tiers, lanes & framing
Every figure is **680 wide** and one of three heights with a non-empty `aria-label`. Use `SvgScene(..., tier="S"|"M"|"L")`.

| Tier | Height | Use for |
|---|---|---|
| **S** | 240 | Single-row comparisons, scale bars |
| **M** | 300 | The default. Single objects and two-panel comparisons |
| **L** | 420 | Exploded stacks and tall cutaways only |

- **Heading lane:** panel headings use `scene.heading(x, text, tone=)` and all sit on the same baseline (`y = 22`) in every figure. Headings stay inside `y <= 36` and art starts at `y >= 30` (below `y = 44` preferred).
- **Art lane & symmetry:** `scene.auto_center()` centres art cleanly in the lane. Every margin must be `>= 8 px` (`L/R/T/B`), and left/right margins stay within `<= 42 px` unless `data-asymmetric="true"`.

### 2.2 Stroke tiers (`iso_draw.STROKE`)
| Token | Width | Use |
|---|---|---|
| `sil` | **1.25** | Primary object silhouettes and section outlines |
| `edge` | **0.75** | Creases, secondary objects, small glyphs, dimension lines |
| `detail` | **0.5** | Hatch, UV grids, hidden or dashed construction lines, extension lines |
| `leader` | **0.6** | Callout leaders, always with a 2 px anchor dot |
| `accent` | **2.5** | Contact-zone or highlight bars only |

The only other width allowed is a `0.3` same-colour seam bleed (where `stroke == fill`).

### 2.3 Palette (`iso_draw.INK` / `PALETTES`)
- Ink is `#11141a`. Secondary is `#565e6d`, muted `#687080` and guide `#94a3b8`.
- Neutral solids are top `#FFFFFF`, left `#F4F6F9` and right `#E5E8EF`. Steel is `#FBFCFD`, `#EEF1F5` and `#DFE4EC`.
- Cobalt solids are `#F2F7FF`, `#DDEBFD` and `#C2DBFD`. Defect solids are `#FFF4ED`, `#FFE6D5` and `#FED7AA`.
- **Tone validation & discipline:** only `ink`, `muted`, `blue`, and `defect` are valid tones. Neutral housing dimensions stay `muted`; cobalt `blue` dimensions are reserved strictly for focal highlighted features.
- **Warm greys and off-brand hues fail the lint.** Never invent green/orange/purple/yellow hex codes or warm greys (`r > b`).

### 2.4 Labels, Callouts & Dimensions (option A1)
- **Single typography spec:** `JetBrains Mono`, `font-size: 11px`, `font-weight: 400`, horizontal only (`rotate(...)` banned). Every `<text>` uses an `ms-lbl*` class.
- **Callouts live on rails:** first call `scene.set_rails(left=..., right=...)`, then `scene.callout(target, text, side=, y=, tone=, note=None)`. Callouts on the same rail stay `>= 18 px` apart vertically (`>= 20 px` construction target), max 8 per plate.
- **Clearance:** labels keep `>= 3.5 px` clearance from every visible stroke and never sit on non-white fills, stipple, or hatch. Leaders cross **at most one** outline and never cross each other.
- **Strict dimension vs. callout separation:**
  - **2D orthographic spans** (horizontal or vertical only) use `scene.dimension(p1, p2, text, offset=, tone=, flip=)`. It raises an error on blank text or sloped spans.
  - **3D isometric spans** use `scene.iso_dimension(cam, p1_3d, p2_3d, text, ext_axis=, offset=, tone=, center_marks=)`. Extension lines project strictly along true 30° isometric axes (`0° / ±30° / 90°`), using `+` center marks (`center_marks=True`) when measuring between circular feature centers (studs, holes, bosses).
  - **Never bolt a dot-leader onto a dimension bar** or pass blank `text=""` to `dimension()`/`iso_dimension()`. The linter rejects off-axis dimensions, headless bars, and `leader-on-dimension` anchors automatically.

### 2.5 Projection grammar (option B1, mixed 2D/3D)
Each figure declares one mode:
- **Object mode: 30° isometric** (`IsoCamera`, `draw_iso_*`, `iso_dimension`). Use it for anatomy, process, molds and exploded stacks.
- **Measurement mode: orthographic section or elevation** (`dimension`). Use it for gaps, tolerances, scale and fits. It uses the **same** stroke tiers, fills, `hatch-steel` section hatch and `stipple-abs` material fill.
- 2D and 3D can be mixed across a set. Within a single panel, stay in one mode.

### 2.6 Shared components & `<defs>` ID uniqueness
- `draw_baseline(scene, x0, x1, y)` is the datum for every scale comparison.
- `draw_hair_section(scene, cx, baseline_y, d)` is the canonical human-hair cross-section: keep labels OUTSIDE the circle.
- `exploded_z_levels(n, W, clearance>=0.65)` sets tier spacing for exploded stacks.
- Every `<defs>` ID must use the unique figure prefix (`{prefix}-...`) so multiple figures on one HTML page never collide.

### 2.7 Corner tags & interactive figures
- Bottom-right corner tag is a **scale or unit only** (`[ mm ]`, `[ µm · 1:1 ]`, `[ ±40 µm ]`, `[ z ×3 ]`) and must never repeat an in-figure label.
- Interactive figures are linted at **every** `[data-sim-mode]` preset and at `0% / 50% / 100%` of every range input. Keep live status readouts in the HTML scrub bar or fixed header lane—never inside moving geometry.

---

## 3. Gates

```bash
make lint                                                  # adversarial guardrail suite + all SVG dirs + all built HTMLs
python3 scripts/test_guardrails.py                         # verify every guardrail catches broken fixtures
python3 diagrams/<slug>/generate_figures.py                # construction-time validate(), overlaps, bounds
python3 scripts/figure_lint.py diagrams/<slug>             # static tokens + rendered geometry per SVG
python3 scripts/build_site.py                              # enforces static + full rendered HTML lint across every issue
python3 scripts/export_figures.py site/issues/<slug>/index.html --strict-framing
```

---

## 4. Copy-Paste AI Diagram Prompt Spec (v4.1)

```text
Create a frameless, museum-grade technical SVG illustration in the Blueprint Kit v4.1 Figure System style:

- Canvas Tier (width is always 680; transparent background over the page's faint graph paper; non-empty aria-label):
  - Tier S: viewBox="0 0 680 240" | Tier M: viewBox="0 0 680 300" (default) | Tier L: viewBox="0 0 680 420" (exploded stacks)
- Lanes & Framing (NON-NEGOTIABLE):
  - Header lane: panel headings at baseline y="22" (bottom <= 36); all art starts at y >= 30 (y >= 44 preferred).
  - Margins >= 8 px on all 4 sides; center horizontally within <= 42 px delta. Prefix all <defs> IDs uniquely per figure.
- Strict Cool-Neutral + Surgical Cobalt Palette (ZERO warm greys or off-brand hues):
  - Ink & text: #11141a (ink), #565e6d (secondary), #687080 (muted), #94a3b8 (guides)
  - Neutral 3-plane iso: top #ffffff, left #f4f6f9, right #e5e8ef | Steel: #fbfcfd, #eef1f5, #dfe4ec
  - Focal cobalt solids: top #f2f7ff, left #ddebfd, right #c2dbfd, stroke #2563eb | Defect: #b93815 (wash #fff4ed)
  - BANNED: warm greys, off-brand hues, <filter>, drop-shadow(), <linearGradient>, <radialGradient>, rotated or bold text.
- 4-Tier Stroke System (linecap="round", linejoin="round"):
  - Silhouette: 1.25px | Creases / secondary / dimension bars: 0.75px | Leaders (2px dot): 0.6px | Hatch / guides / ext lines: 0.5px | Contact bar: 2.5px
- Typography, Margin-Rail Callouts & True-Axis Dimensions:
  - Font: 'JetBrains Mono', monospace; ms-lbl* class; strictly font-weight="400", font-size="11", horizontal only.
  - Keep >= 3.5px clearance from any stroke and zero overlap with non-white fills.
  - <= 8 callouts aligned on clean left/right vertical rails (>= 20px vertical spacing); leaders cross <= 1 outline and never touch dimensions.
  - Dimensions: orthographic bars strictly 0°/90°; isometric dims strictly 30° iso via iso_dimension() with center '+' marks for circular features and direct dim-text labels (no blank bars, no attached dot-leaders; neutral dims muted, focal only blue).
- B1 Mixed Projection Rule:
  - Objects use 30° isometric; tolerances/gaps/scales use orthographic sections with identical stroke tiers, fills, and stipple/hatch patterns.
```

