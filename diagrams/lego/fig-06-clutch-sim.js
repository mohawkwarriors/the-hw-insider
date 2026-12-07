/* ==========================================================================
   FIG_006 — Interactive LEGO Clutch Power & Interference Fit Controller (v4)
   Scrub stud tolerance deviation Δ from -40 µm (loose) through ±10 µm (LEGO)
   to +40 µm (jammed) and watch wall deflection, contact bands, and force update.
   ========================================================================== */

(function () {
  function initClutchSim(root) {
    const svg = root.querySelector('#fig-06-clutch-svg');
    if (!svg) return;

    const slider = root.querySelector('[data-clutch-slider]');
    const readout = root.querySelector('[data-clutch-readout]');
    const statusText = root.querySelector('[data-clutch-status]');
    const presets = Array.from(root.querySelectorAll('[data-clutch-preset]'));

    const studPath = svg.querySelector('#lc-stud');
    const leftWall = svg.querySelector('#lc-left-wall');
    const rightTube = svg.querySelector('#lc-right-tube');
    const contactGrp = svg.querySelector('#lc-contact');
    const bandL = svg.querySelector('#lc-band-l');
    const bandR = svg.querySelector('#lc-band-r');
    const arrowsOk = svg.querySelector('#lc-arrows-ok');
    const arrowsJam = svg.querySelector('#lc-arrows-jam');
    const stateLbl = svg.querySelector('#lc-state-lbl');
    const gaugeDot = svg.querySelector('#lc-gauge-dot');

    // v4 build_fig_06() coordinates
    const WT = 88;
    const ST = 105;
    const SB = 182;
    const LW0 = 156;
    const LW1 = 210;
    const TW0 = 428;
    const TW1 = 466;
    const G0 = 160;
    const G1 = 480;
    const GM = (G0 + G1) / 2;

    let delta = 0; // micrometers (-40 .. +40)

    function setFill(el, color) {
      if (!el) return;
      el.setAttribute('fill', color);
      el.style.fill = color;
    }

    function setVisible(el, on) {
      if (!el) return;
      el.setAttribute('opacity', on ? '1' : '0');
      if (on) {
        el.removeAttribute('display');
      } else {
        el.setAttribute('display', 'none');
      }
    }

    function render() {
      const d = Math.max(-40, Math.min(40, Math.round(delta)));
      const sign = d > 0 ? '+' : (d < 0 ? '−' : '');
      if (readout) readout.textContent = `Δ = ${sign}${Math.abs(d)} µm`;
      if (slider && parseInt(slider.value, 10) !== d) slider.value = String(d);

      // -40 µm opens ~12.8 px air gap/side; +40 µm expands stud +5.6 px/side and bows wall/tube
      const studExpand = d < 0 ? d * 0.32 : d * 0.14;
      const sx0 = LW1 - studExpand;
      const sx1 = TW0 + studExpand;
      if (studPath) {
        studPath.setAttribute(
          'd',
          `M ${sx0.toFixed(1)},${SB + 1} L ${sx0.toFixed(1)},${ST} L ${sx1.toFixed(1)},${ST} L ${sx1.toFixed(1)},${SB + 1}`
        );
      }

      // Elastic outward deflection of wall & tube when Δ > 10 µm; outer edges stay pinned for rail callouts
      const bow = d > 10 ? (d - 10) * 0.22 : 0;
      if (leftWall) {
        leftWall.setAttribute(
          'd',
          `M ${LW0},${WT} L ${LW1},${WT} Q ${(LW1 - bow).toFixed(1)},138 ${(LW1 - bow * 0.55).toFixed(1)},${SB} L ${LW0},${SB} Z`
        );
      }
      if (rightTube) {
        rightTube.setAttribute(
          'd',
          `M ${TW0},${WT} L ${TW1},${WT} L ${TW1},${SB} L ${(TW0 + bow * 0.55).toFixed(1)},${SB} Q ${(TW0 + bow).toFixed(1)},138 ${TW0},${WT} Z`
        );
      }

      if (bandL) {
        bandL.setAttribute('x1', sx0.toFixed(1));
        bandL.setAttribute('x2', sx0.toFixed(1));
      }
      if (bandR) {
        bandR.setAttribute('x1', sx1.toFixed(1));
        bandR.setAttribute('x2', sx1.toFixed(1));
      }

      // Gauge dot position along x = 160..480 (center 320, half-span 160)
      if (gaugeDot) {
        const gx = GM + (d / 40) * ((G1 - G0) / 2);
        gaugeDot.setAttribute('cx', gx.toFixed(1));
      }

      let force = 2.1;
      let msg = '';
      let tone = '#2563eb';
      if (d < -10) {
        force = Math.max(0.1, 1.4 * Math.exp((d + 10) / 11));
        msg = `loose · ~${force.toFixed(1)} N · falls apart`;
        tone = '#687080';
        setVisible(contactGrp, false);
        setVisible(arrowsOk, false);
        setVisible(arrowsJam, false);
        if (studPath) studPath.setAttribute('stroke', tone);
      } else if (d <= 10) {
        force = 2.1 + (d / 10) * 0.45;
        msg = `±10 µm spec · ~${force.toFixed(1)} N snap`;
        tone = '#2563eb';
        setVisible(contactGrp, true);
        if (bandL) bandL.setAttribute('stroke', tone);
        if (bandR) bandR.setAttribute('stroke', tone);
        setVisible(arrowsOk, true);
        setVisible(arrowsJam, false);
        if (studPath) studPath.setAttribute('stroke', tone);
      } else {
        force = 2.55 + Math.pow((d - 10) / 10, 1.45) * 1.15;
        msg = `jammed · ~${force.toFixed(1)} N · stress whitening`;
        tone = '#b93815';
        setVisible(contactGrp, true);
        if (bandL) bandL.setAttribute('stroke', tone);
        if (bandR) bandR.setAttribute('stroke', tone);
        setVisible(arrowsOk, false);
        setVisible(arrowsJam, true);
        if (studPath) studPath.setAttribute('stroke', tone);
      }

      if (gaugeDot) gaugeDot.setAttribute('fill', tone);
      if (stateLbl) {
        stateLbl.textContent = msg;
        setFill(stateLbl, tone);
      }
      if (statusText) statusText.textContent = msg;

      presets.forEach((btn) => {
        const pv = parseInt(btn.getAttribute('data-clutch-preset'), 10);
        const active = (pv < -10 && d < -10) || (pv === 0 && d >= -10 && d <= 10) || (pv > 10 && d > 10);
        btn.classList.toggle('is-active', active);
        btn.setAttribute('aria-pressed', String(active));
      });
    }

    if (slider) {
      slider.addEventListener('input', () => {
        delta = parseInt(slider.value, 10) || 0;
        render();
      });
    }
    presets.forEach((btn) => {
      btn.addEventListener('click', () => {
        delta = parseInt(btn.getAttribute('data-clutch-preset'), 10) || 0;
        render();
      });
    });

    render();
  }

  function boot() {
    document.querySelectorAll('[data-clutch-sim]').forEach(initClutchSim);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
