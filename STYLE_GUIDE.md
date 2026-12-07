# Blueprint Kit — Visual & Figure System Style Guide (v4)

A disciplined visual grammar distilled from Dan Hollick's *Making Software*: cool-neutral pure white, one cobalt accent, rounded monograph plates, and figures that are **uniform by construction**. Every rule below is enforced in code. [`scripts/iso_draw.py`](file:///home/antigravity/blueprint-kit/scripts/iso_draw.py) supplies the tokens and the drawing API, and [`scripts/figure_lint.py`](file:///home/antigravity/blueprint-kit/scripts/figure_lint.py) is the hard gate, which [`scripts/export_figures.py`](file:///home/antigravity/blueprint-kit/scripts/export_figures.py) runs on every export.

---

## 1. Page Rules

1. **Pure `#FFFFFF` canvas** with cool tonal surfaces (`#F4F6F9`, `#E5E8EF`). There are no warm or cream tones anywhere.
2. **Figures sit on soft rounded `12px` plates** over faint graph paper. The corner tags are horizontal: `FIG_00X` top-left, `[ SUBJECT ]` top-right, `[ scale/unit ]` bottom-right. Captions start with `Fig #.`.
3. **Two typefaces.** `Inter` is for prose and UI. `JetBrains Mono` (weight 400, `font-synthesis: none`) is for every label, tag and dimension.
4. **95% monochrome plus cobalt `#2563EB`** for the focal mechanism. Vermilion `#B93815` is reserved for defects and failure states.
5. **One mental model per figure.** Use 3–6 callouts at most.

---

## 2. Figure System v4 (non-negotiable)

### 2.1 Canvas tiers and lanes
Every figure is **680 wide** and one of three heights. Use `SvgScene(..., tier="S"|"M"|"L")`.

| Tier | Height | Use for |
|---|---|---|
| **S** | 240 | Single-row comparisons, scale bars |
| **M** | 300 | The default. Single objects and two-panel comparisons |
| **L** | 420 | Exploded stacks and tall cutaways only |

- **Heading lane:** panel headings use `scene.heading(x, text, tone=)` and all sit on the same baseline (`y = 22`) in every figure. The art always starts below `y = 44`.
- **Art lane:** `scene.auto_center()` centres the art vertically in the lane and centres everything horizontally. If the art doesn't fit, it **raises an error**. In that case pick a taller tier or tighten the drawing. Never stretch the canvas.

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
- **Warm greys fail the lint.** A warm grey is a near-neutral colour where red is greater than blue.

### 2.4 Labels: margin rails (option A1)
- **One label size: 11px.** Tone carries the meaning:
  - `ink` for headings and primary callouts
  - `muted` for secondary callouts
  - `blue` for the focal mechanism
  - `defect` for failure
- **Callouts live on rails.** First call `scene.set_rails(left=..., right=...)`. Then `scene.callout(target, text, side=, y=, tone=, note=None)` draws:
  - an anchor dot on the target,
  - one straight run to a 14 px horizontal stub,
  - the text on the rail.

  All callouts on one side share one x position and must be at least 20 units apart vertically.
- **Text never touches artwork.** Labels never sit on a stroke, fill, stipple or hatch. Leaders cross **at most one** outline: the outline of the object they anchor into. Leaders never cross each other.
- **Dimensions** use `scene.dimension(p1, p2, text, offset=, tone=, flip=)`. This draws extension lines and end ticks, and keeps the text clear of the line automatically.
- **Free labels** (`scene.label`) are only for panel verdicts in clear space under a panel, for example `2-edge contact · slips`.

### 2.5 Projection grammar (option B1, mixed 2D/3D)
Each figure declares one mode:
- **Object mode: 30° isometric** (`IsoCamera`, `draw_iso_*`). Use it for anatomy, process, molds and exploded stacks.
- **Measurement mode: orthographic section or elevation.** Use it for gaps, tolerances, scale and fits. It uses the **same** stroke tiers, fills, `hatch-steel` section hatch and `stipple-abs` material fill.
- 2D and 3D can be mixed across a set. Within a single panel, stay in one mode.

### 2.6 Shared components (same concept, same drawing)
- `draw_baseline(scene, x0, x1, y)` is the datum for every scale comparison.
- `draw_hair_section(scene, cx, baseline_y, d)` is the canonical human-hair cross-section: one silhouette with a halftone shade. Put labels outside the circle.
- `exploded_z_levels(n, W, clearance>=0.65)` sets the tier spacing for exploded stacks.

### 2.7 Corner tags
- The bottom-right tag is a **scale or unit only** (`[ mm ]`, `[ µm · 1:1 ]`, `[ ±40 µm ]`, `[ z ×3 ]`). It must never repeat an in-figure label; the lint checks this.

### 2.8 Interactive figures
- Every state the sliders can reach must pass the same lint. `figure_lint.py` re-checks each range input at its min, mid and max.
- Status and readout text belongs in the HTML scrub bar or in a rail or heading position. It must never go inside the moving geometry.

---

## 3. Gates

```bash
python diagrams/<slug>/generate_figures.py          # bounds, label overlap, rail spacing, tier fit
python scripts/figure_lint.py diagrams/<slug>       # tokens + rendered collisions per SVG
python scripts/build_article.py articles/<slug>.md
python scripts/figure_lint.py dist/<slug>/index.html  # rendered + interactive states + corner tags
python scripts/export_figures.py dist/<slug>/index.html --strict-framing   # runs the lint again; fails on any issue
```

---

## 4. Copy-Paste AI Diagram Prompt Spec (v4)

```text
Create a frameless, museum-grade technical SVG illustration in the Blueprint Kit v4 Figure System style:

- Canvas Tier (width is always 680; transparent background over the page's faint 18px graph paper):
  - Tier S: viewBox="0 0 680 240" (single-row comparisons, scale bars, 2-panel elevations)
  - Tier M: viewBox="0 0 680 300" (default: single 3D objects, cutaways, interactive plates)
  - Tier L: viewBox="0 0 680 420" (exploded 3D isometric wafer stacks only)
- Lanes & Framing (NON-NEGOTIABLE):
  - Fixed heading lane: panel headings sit on baseline y="22"; all artwork stays below y="44".
  - Leave >= 12px clearance on all 4 edges; center composition horizontally within +/- 15px.
  - For exploded 30° iso stacks, keep vertical clearance >= 0.65 x footprint width between layers.
- Strict Cool-Neutral + Surgical Cobalt Palette (ZERO warm greys!):
  - Ink & text: #11141a (ink), #565e6d (secondary), #687080 (muted), #94a3b8 (guides)
  - Neutral 3-plane iso shading: top #ffffff, left #f4f6f9, right #e5e8ef
  - Steel solids: top #fbfcfd, left #eef1f5, right #dfe4ec
  - Focal cobalt solids: top #f2f7ff, left #ddebfd, right #c2dbfd, stroke #2563eb
  - Defects / heat: #b93815 (wash #fff4ed)
  - BANNED: NO warm greys (#141413, #f5f5f3, #575752, #4a4a46), NO rounded cards around labels, NO drop shadows.
- 4-Tier Stroke System (linecap="round", linejoin="round"):
  - Silhouette / section cut: 1.25px | Creases / secondary parts / dimensions: 0.75px
  - Leaders (with 2px dot marker): 0.6px | Hatch / UV grid / dashed hidden guides: 0.5px | Contact bar: 2.5px
- Typography & A1 Margin-Rail Callouts:
  - Font: 'JetBrains Mono', monospace; strictly font-weight="400", font-size="11" everywhere.
  - Align callout labels on clean left/right vertical rails (>= 20px vertical spacing). Each leader uses at most 1 horizontal stub + 1 straight segment to an anchor dot, crossing <= 1 outline, zero leader-leader crossings, zero text over stroke/stipple/hatch.
- B1 Mixed Projection Rule:
  - Objects/processes use 30° isometric; measurements/tolerances/scales use crisp orthographic sections with identical stroke tiers, fills, and stipple/hatch patterns.
```

