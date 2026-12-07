#!/usr/bin/env python3
"""
Blueprint Kit (v4.1) — Adversarial Guardrail Test Suite
Proves every construction-time API assertion, static token gate, rendered geometry/axis/
clearance gate, and HTML cross-figure <defs> check actually rejects broken figures.

Usage:
  python3 scripts/test_guardrails.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import List

from playwright.sync_api import sync_playwright

KIT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT_ROOT / "scripts"))

import figure_lint  # noqa: E402
from iso_draw import INK, STROKE, IsoCamera, SvgScene, draw_iso_box  # noqa: E402


def _assert_raises(fn, needle: str, label: str) -> None:
    try:
        fn()
    except ValueError as exc:
        if needle not in str(exc):
            raise AssertionError(f"{label}: ValueError did not mention '{needle}': {exc}") from exc
        return
    raise AssertionError(f"{label}: expected ValueError('{needle}') but call succeeded")


def test_api_fail_fast(page) -> None:
    cam = IsoCamera(ox=320.0, oy=160.0, scale=42.0)

    def make_scene() -> SvgScene:
        return SvgScene(0, 0, "tst", "Guardrail unit test", tier="M")

    # 1. Blank dimension label
    s = make_scene()
    _assert_raises(lambda: s.dimension((100, 120), (200, 120), ""), "non-empty", "blank dimension text")

    # 2. Sloped 2D dimension (misused on isometric span)
    s = make_scene()
    _assert_raises(lambda: s.dimension((100, 120), (186.6, 170), "8.0 mm"), "iso_dimension", "sloped 2D dimension")

    # 3. Unknown tone validation across heading / callout / dimension / iso_dimension
    _assert_raises(lambda: make_scene().heading(340, "hdr", tone="grey"), "Unknown tone", "invalid heading tone")
    sc = make_scene()
    sc.set_rails(right=500)
    _assert_raises(lambda: sc.callout((300, 120), "lbl", side="right", y=120, tone="purple"), "Unknown tone", "invalid callout tone")
    _assert_raises(lambda: make_scene().dimension((100, 120), (200, 120), "10 mm", tone="red"), "Unknown tone", "invalid dim tone")
    _assert_raises(
        lambda: make_scene().iso_dimension(cam, (0, 0, 0), (0, 1, 0), "8 mm", ext_axis=(-1, 0, 0), tone="orange"),
        "Unknown tone",
        "invalid iso_dim tone",
    )

    # 4. Non-principal or non-orthogonal iso_dimension axes
    _assert_raises(
        lambda: make_scene().iso_dimension(cam, (0, 0, 0), (1, 1, 0), "bad", ext_axis=(0, 0, 1)),
        "principal axis",
        "diagonal 3D span",
    )
    _assert_raises(
        lambda: make_scene().iso_dimension(cam, (0, 0, 0), (0, 1, 0), "bad", ext_axis=(0, 1, 0)),
        "orthogonal",
        "parallel ext_axis",
    )

    # 5. Valid iso_dimension figure passes both validate() and Chromium figure_lint
    good = make_scene()
    draw_iso_box(good, cam, 0.0, 0.0, 0.0, 2.0, 1.5, 0.8, palette="neutral", layer="substrate")
    good.heading(320.0, "isometric check")
    good.iso_dimension(
        cam,
        (0.5, 0.3, 0.8),
        (0.5, 1.2, 0.8),
        "8.0 mm pitch",
        ext_axis=(-1, 0, 0),
        offset=0.72,
        tone="muted",
        center_marks=True,
    )
    good.auto_center()
    assert good.validate() == [], f"valid iso_dimension failed validate(): {good.validate()}"
    with tempfile.TemporaryDirectory() as td:
        p = Path(td) / "good.svg"
        p.write_text(good.render(), encoding="utf-8")
        errs = figure_lint.lint_static_text(p.name, p.read_text(), is_svg=True)
        errs += figure_lint.lint_rendered_svgs([p], page)
        assert not errs, f"valid iso_dimension failed figure_lint: {errs}"
    print("  [PASS] api_fail_fast (invalid inputs rejected, valid iso_dimension passed)")


def test_static_lints() -> None:
    base_svg = (
        '<svg class="ms-svg" viewBox="0 0 680 240" xmlns="http://www.w3.org/2000/svg" '
        'role="img" aria-label="test">\n<defs></defs>\n'
        '<rect x="100" y="60" width="200" height="80" fill="#f4f6f9" stroke="#11141a" stroke-width="1.25" />\n'
        '{body}\n</svg>\n'
    )

    cases = [
        ("warm grey", base_svg.format(body='<rect x="120" y="70" width="10" height="10" fill="#575752" />'), "warm-grey"),
        ("off-brand hue", base_svg.format(body='<rect x="120" y="70" width="10" height="10" fill="#00cc44" />'), "off-brand"),
        ("off-tier stroke", base_svg.format(body='<line x1="120" y1="80" x2="180" y2="80" stroke="#11141a" stroke-width="1.9" />'), "off-tier"),
        ("off-tier canvas", base_svg.replace("680 240", "680 350").format(body=""), "not a v4 tier"),
        ("missing aria", base_svg.replace('aria-label="test"', "").format(body=""), "aria-label"),
        ("filter gimmick", base_svg.format(body='<filter id="glow"></filter>'), "<filter>"),
        ("rotated text", base_svg.format(body='<text x="150" y="80" class="ms-lbl" transform="rotate(90 150 80)">bad</text>'), "rotated <text>"),
        ("bold text", base_svg.format(body='<text x="150" y="80" class="ms-lbl" font-weight="700">bold</text>'), "font-weight=700"),
        ("unclassed text", base_svg.format(body='<text x="150" y="80">plain</text>'), "missing ms-lbl"),
    ]
    for label, svg_txt, needle in cases:
        errs = figure_lint.lint_static_text(f"{label}.svg", svg_txt, is_svg=True)
        assert any(needle in e for e in errs), f"static lint '{label}' missed '{needle}': got {errs}"
    print(f"  [PASS] static_lints ({len(cases)} adversarial SVG cases rejected)")


def _make_base_plate(prefix: str = "adv") -> SvgScene:
    s = SvgScene(0, 0, prefix, "Adversarial guardrail test plate", tier="S")
    s.add("substrate", f'<rect x="180" y="80" width="320" height="100" fill="{INK["surface"]}" stroke="{INK["ink"]}" stroke-width="{STROKE["sil"]}" />')
    s.heading(340.0, "test plate")
    return s


def test_rendered_lints(page) -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        cases: List[tuple[str, str, str]] = []

        # 1. Off-axis 60-degree dimension extension (reproduces original FIG_001 bug)
        s1 = _make_base_plate("a1")
        s1.add("annotations", f'<line x1="200" y1="80" x2="230" y2="132" stroke="{INK["muted"]}" stroke-width="{STROKE["detail"]}" data-role="dim-ext" />')
        s1.add("annotations", f'<line x1="260" y1="80" x2="290" y2="132" stroke="{INK["muted"]}" stroke-width="{STROKE["detail"]}" data-role="dim-ext" />')
        cases.append(("off_axis_dim.svg", s1.render(), "off-axis dimension"))

        # 2. Leader bolted onto a dimension line
        s2 = _make_base_plate("a2")
        s2.add("annotations", f'<line x1="200" y1="68" x2="360" y2="68" stroke="{INK["blue"]}" stroke-width="{STROKE["edge"]}" data-role="dim" />')
        s2.label(280, 56, "16.0 mm", cls="ms-lbl-blue", anchor="middle", role="dim-text")
        s2.leader((280, 68), (150, 68), (136, 68), tone="blue")
        s2.label(130, 71.9, "bolted callout", cls="ms-lbl-blue", anchor="end", role="callout")
        cases.append(("leader_on_dim.svg", s2.render(), "leader-on-dimension"))

        # 3. Headless dimension bar (missing dim-text)
        s3 = _make_base_plate("a3")
        s3.add("annotations", f'<line x1="220" y1="68" x2="380" y2="68" stroke="{INK["muted"]}" stroke-width="{STROKE["edge"]}" data-role="dim" />')
        cases.append(("headless_dim.svg", s3.render(), "headless dimension bar"))

        # 4. Label too close to stroke (< 3.5 px clearance, without touching)
        s4 = _make_base_plate("a4")
        s4.add("annotations", f'<line x1="220" y1="200" x2="420" y2="200" stroke="{INK["ink"]}" stroke-width="{STROKE["sil"]}" />')
        s4.label(320, 196.5, "too close", cls="ms-lbl-ink", anchor="middle")
        cases.append(("close_stroke.svg", s4.render(), "too close to stroke"))

        # 5. Crowded callouts on the same rail (< 18 px)
        s5 = _make_base_plate("a5")
        s5.set_rails(right=540.0)
        s5.callout((500, 100), "first callout", side="right", y=100.0, tone="ink")
        s5.callout((500, 130), "second callout", side="right", y=112.0, tone="muted")
        cases.append(("crowded_rail.svg", s5.render(), "crowded rail callouts"))

        # 6. Clipped / tight canvas margin (< 8 px)
        s6 = _make_base_plate("a6")
        s6.add("contours", f'<rect x="650" y="100" width="26" height="40" fill="none" stroke="{INK["ink"]}" stroke-width="{STROKE["sil"]}" />')
        cases.append(("clipped_margin.svg", s6.render(), "margin too tight"))

        for fname, content, needle in cases:
            p = tmp / fname
            p.write_text(content, encoding="utf-8")
            errs = figure_lint.lint_rendered_svgs([p], page)
            assert any(needle in e for e in errs), f"rendered lint '{fname}' missed '{needle}': got {errs}"

        # 7. Cross-figure duplicate <defs> ID in HTML
        sa = _make_base_plate("dup")
        sb = _make_base_plate("dup")
        html_doc = (
            "<!DOCTYPE html><html><head><meta charset='utf-8'></head><body>"
            f'<figure class="ms-figure" data-fig-id="FIG_001">{sa.render()}</figure>'
            f'<figure class="ms-figure" data-fig-id="FIG_002">{sb.render()}</figure>'
            "</body></html>"
        )
        hp = tmp / "dup.html"
        hp.write_text(html_doc, encoding="utf-8")
        html_errs = figure_lint.lint_rendered_html(hp, page)
        assert any("duplicate SVG <defs> id" in e for e in html_errs), f"HTML defs check failed: {html_errs}"

    print(f"  [PASS] rendered_lints ({len(cases)} adversarial SVGs + duplicate defs HTML rejected)")


def main() -> int:
    print("Running v4.1 adversarial guardrail suite...")
    test_static_lints()
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1100, "height": 1000})
        test_api_fail_fast(page)
        test_rendered_lints(page)
        browser.close()
    print("ALL GUARDRAIL TESTS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
