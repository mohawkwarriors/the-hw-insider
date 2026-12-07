/* ==========================================================================
   FIG_006 — 2.5D Oblique Cutaway Molding & Mold Release Controller (v4)
   Reads all geometry paths and limits from data-* attributes emitted by
   diagrams/dualsense/generate_figures.py so Python stays the single source of truth.
   ========================================================================== */

(function () {
  function initMoldingSim(root) {
    const svg = root.querySelector('#fig-06-svg');
    if (!svg) return;

    const slider = root.querySelector('[data-sim-slider]');
    const playBtn = root.querySelector('[data-sim-play]');
    const modeGood = root.querySelector('[data-sim-mode="engineered"]');
    const modeBad = root.querySelector('[data-sim-mode="zero"]');
    const readout = root.querySelector('[data-sim-readout]');
    const statusText = root.querySelector('[data-sim-status]');

    const flowRect = svg.querySelector('#f6-flow-rect');
    const polymerFront = svg.querySelector('#f6-polymer-front');
    const polymerRight = svg.querySelector('#f6-polymer-right');
    const rimEng = svg.querySelector('#f6-rim-eng');
    const rimZero = svg.querySelector('#f6-rim-zero');
    const upperMold = svg.querySelector('#f6-upper-mold');
    const moldFront = svg.querySelector('#f6-mold-front');
    const moldAccent = svg.querySelector('#f6-mold-accent');
    const injectOv = svg.querySelector('#f6-inject-overlay');
    const releaseOv = svg.querySelector('#f6-release-overlay');
    const dragOv = svg.querySelector('#f6-drag-overlay');
    const stateLbl = svg.querySelector('#f6-state-lbl');

    const fullW = flowRect ? (parseFloat(flowRect.dataset.fullWidth) || 501) : 501;
    const minW = flowRect ? (parseFloat(flowRect.dataset.minWidth) || 18) : 18;
    const maxLift = upperMold ? (parseFloat(upperMold.dataset.maxLift) || 44) : 44;

    const polyEng = polymerFront ? polymerFront.dataset.dEng : '';
    const polyZero = polymerFront ? polymerFront.dataset.dZero : '';
    const polyDrag = polymerFront ? polymerFront.dataset.dDrag : '';
    const moldEng = moldFront ? moldFront.dataset.dEng : '';
    const moldZero = moldFront ? moldFront.dataset.dZero : '';
    const accEng = moldAccent ? moldAccent.dataset.dEng : '';
    const accZero = moldAccent ? moldAccent.dataset.dZero : '';

    const st = { t: 0.88, mode: 'engineered', playing: false, raf: null, last: null };

    function setDisplayed(el, on) {
      if (!el) return;
      if (on) {
        el.removeAttribute('display');
      } else {
        el.setAttribute('display', 'none');
      }
    }

    function setRimTone(isHot, isDefect) {
      const topC = isHot ? '#fff4ed' : '#f2f7ff';
      const sideC = isHot ? '#ffe6d5' : '#ddebfd';
      const strokeC = isHot || isDefect ? '#b93815' : '#3b82f6';
      [rimEng, rimZero].forEach((grp) => {
        if (!grp) return;
        grp.querySelectorAll('polygon').forEach((poly) => {
          const face = poly.getAttribute('data-face');
          poly.setAttribute('fill', face === 'top' ? topC : sideC);
          poly.setAttribute('stroke', strokeC);
        });
      });
      if (polymerRight) {
        polymerRight.setAttribute('fill', isHot ? '#fed7aa' : '#c2dbfd');
        polymerRight.setAttribute('stroke', strokeC);
      }
    }

    function render() {
      const t = Math.max(0, Math.min(1, st.t));
      const isZero = st.mode === 'zero';

      if (readout) readout.textContent = `t = ${t.toFixed(2)}`;
      if (slider && Math.abs(parseFloat(slider.value) - t) > 0.004) slider.value = t.toFixed(2);

      if (moldFront && (isZero ? moldZero : moldEng)) {
        moldFront.setAttribute('d', isZero ? moldZero : moldEng);
      }
      if (moldAccent && (isZero ? accZero : accEng)) {
        moldAccent.setAttribute('d', isZero ? accZero : accEng);
        moldAccent.setAttribute('stroke', isZero ? '#b93815' : '#2563eb');
      }
      setDisplayed(rimEng, !isZero);
      setDisplayed(rimZero, isZero);

      let msg = '';
      let tone = '#2563eb';
      if (t < 0.35) {
        const p = t / 0.35;
        if (flowRect) flowRect.setAttribute('width', Math.max(minW, p * fullW).toFixed(2));
        if (upperMold) upperMold.setAttribute('transform', 'translate(0, 0)');
        if (polymerFront) {
          polymerFront.setAttribute('d', isZero ? polyZero : polyEng);
          polymerFront.setAttribute('fill', 'url(#f6-molten)');
          polymerFront.setAttribute('stroke', '#b93815');
        }
        setRimTone(true, false);
        setDisplayed(injectOv, true);
        setDisplayed(releaseOv, false);
        setDisplayed(dragOv, false);
        msg = 'phase 01 · molten ABS injection';
        tone = '#b93815';
      } else if (t < 0.65) {
        const p = (t - 0.35) / 0.30;
        const cooled = p > 0.45;
        if (flowRect) flowRect.setAttribute('width', fullW.toFixed(2));
        if (upperMold) upperMold.setAttribute('transform', 'translate(0, 0)');
        if (polymerFront) {
          polymerFront.setAttribute('d', isZero ? polyZero : polyEng);
          polymerFront.setAttribute('fill', cooled ? 'url(#f6-stipple-abs)' : 'url(#f6-molten)');
          polymerFront.setAttribute('stroke', cooled ? '#2563eb' : '#b93815');
        }
        setRimTone(!cooled, false);
        setDisplayed(injectOv, false);
        setDisplayed(releaseOv, false);
        setDisplayed(dragOv, false);
        msg = cooled ? 'phase 02 · solidified in mold' : 'phase 02 · packing pressure';
        tone = cooled ? '#2563eb' : '#b93815';
      } else {
        const p = (t - 0.65) / 0.35;
        const lift = Math.round(p * maxLift);
        if (flowRect) flowRect.setAttribute('width', fullW.toFixed(2));
        if (upperMold) upperMold.setAttribute('transform', `translate(0, -${lift})`);
        setDisplayed(injectOv, false);

        if (isZero) {
          if (polymerFront) {
            polymerFront.setAttribute('d', p > 0.24 ? polyDrag : polyZero);
            polymerFront.setAttribute('fill', 'url(#f6-stipple-abs)');
            polymerFront.setAttribute('stroke', '#b93815');
          }
          setRimTone(false, true);
          setDisplayed(releaseOv, false);
          setDisplayed(dragOv, p > 0.14);
          msg = '0° vertical · sidewall drag';
          tone = '#b93815';
        } else {
          if (polymerFront) {
            polymerFront.setAttribute('d', polyEng);
            polymerFront.setAttribute('fill', 'url(#f6-stipple-abs)');
            polymerFront.setAttribute('stroke', '#2563eb');
          }
          setRimTone(false, false);
          setDisplayed(releaseOv, p > 0.18);
          setDisplayed(dragOv, false);
          msg = '3° draft · clean release';
          tone = '#2563eb';
        }
      }

      if (stateLbl) {
        stateLbl.textContent = msg;
        stateLbl.setAttribute('fill', tone);
        stateLbl.style.fill = tone;
      }
      if (statusText) statusText.textContent = msg;

      if (modeGood && modeBad) {
        modeGood.classList.toggle('is-active', !isZero);
        modeGood.setAttribute('aria-pressed', String(!isZero));
        modeBad.classList.toggle('is-active', isZero);
        modeBad.setAttribute('aria-pressed', String(isZero));
      }
      if (playBtn) {
        playBtn.textContent = st.playing ? '❚❚ pause' : '▶ play';
      }
    }

    function step(now) {
      if (!st.playing) return;
      if (st.last === null) st.last = now;
      st.t += ((now - st.last) / 1000) * 0.21;
      st.last = now;
      if (st.t > 1) st.t = 0;
      render();
      st.raf = requestAnimationFrame(step);
    }

    function setPlaying(on) {
      st.playing = on;
      st.last = null;
      if (st.raf) cancelAnimationFrame(st.raf);
      if (on) {
        if (st.t >= 0.99) st.t = 0;
        st.raf = requestAnimationFrame(step);
      }
      render();
    }

    if (slider) {
      slider.addEventListener('input', () => {
        if (st.playing) setPlaying(false);
        st.t = parseFloat(slider.value);
        render();
      });
    }
    if (playBtn) playBtn.addEventListener('click', () => setPlaying(!st.playing));
    if (modeGood) modeGood.addEventListener('click', () => { st.mode = 'engineered'; render(); });
    if (modeBad) modeBad.addEventListener('click', () => { st.mode = 'zero'; render(); });

    render();
  }

  function boot() {
    document.querySelectorAll('[data-molding-sim]').forEach(initMoldingSim);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
