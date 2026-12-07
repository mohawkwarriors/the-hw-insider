/* ==========================================================================
   Blueprint Explainer Kit (v3) — Editorial Runtime
   1. Accessible rounded glossary chips & popovers (auto-dismiss on scroll-out,
      mobile bottom sheet)
   2. Fade-away hover / collapsible floating outline rail with live scroll spy,
      pin/collapse state, and narrow-screen toggle drawer
   ========================================================================== */

(function () {
  function initGlossary() {
    const glossaryMap = new Map();
    document.querySelectorAll('.glossary-row[data-term-slug], .glossary-item[data-term-slug]').forEach((item, idx) => {
      const slug = item.getAttribute('data-term-slug');
      const numEl = item.querySelector('.glossary-row__num, .glossary-item__num');
      const termEl = item.querySelector('.glossary-row__term, .glossary-item__term');
      const defEl = item.querySelector('.glossary-row__def, .glossary-item__def');
      const num = numEl ? numEl.textContent.replace(/[^\d]/g, '').replace(/^0+/, '') || String(idx + 1) : String(idx + 1);
      const rawTitle = termEl ? termEl.textContent.replace(/^\s*\d+\s*/, '').trim() : slug;
      glossaryMap.set(slug, {
        num,
        title: rawTitle,
        definition: defEl ? defEl.textContent.trim() : '',
        id: item.id || `glossary-${slug}`,
      });
    });

    const refs = Array.from(document.querySelectorAll('.term-ref[data-term]'));
    if (!refs.length) return;

    const counters = new Map();
    refs.forEach((ref) => {
      const slug = ref.getAttribute('data-term');
      const entry = glossaryMap.get(slug);
      const count = (counters.get(slug) || 0) + 1;
      counters.set(slug, count);
      if (!ref.id) ref.id = `ref-${slug}-${count}`;
      if (entry && !ref.querySelector('.term-ref__sup')) {
        const sup = document.createElement('sup');
        sup.className = 'term-ref__sup';
        sup.textContent = entry.num;
        ref.appendChild(sup);
      }
    });

    let popover = document.querySelector('.glossary-popover');
    if (!popover) {
      popover = document.createElement('div');
      popover.className = 'glossary-popover';
      popover.setAttribute('role', 'dialog');
      popover.setAttribute('aria-modal', 'false');
      popover.setAttribute('aria-label', 'Glossary definition');
      popover.innerHTML = `
        <div class="glossary-popover__top">
          <span class="glossary-popover__title"></span>
          <button type="button" class="glossary-popover__close" aria-label="Close definition">×</button>
        </div>
        <p class="glossary-popover__body"></p>
        <div class="glossary-popover__footer">
          <a href="#glossary">See in glossary ↓</a>
        </div>
      `;
      document.body.appendChild(popover);
    }

    const titleEl = popover.querySelector('.glossary-popover__title');
    const bodyEl = popover.querySelector('.glossary-popover__body');
    const jumpEl = popover.querySelector('.glossary-popover__footer a');
    const closeBtn = popover.querySelector('.glossary-popover__close');
    let activeRef = null;

    function positionPopover(trigger) {
      if (window.innerWidth <= 680) return;
      const rect = trigger.getBoundingClientRect();
      if (rect.bottom < 16 || rect.top > window.innerHeight - 16) {
        closePopover();
        return;
      }
      const popW = Math.min(350, window.innerWidth - 24);
      const popH = popover.offsetHeight || 132;
      let left = rect.left + rect.width / 2 - popW / 2;
      left = Math.max(12, Math.min(window.innerWidth - popW - 12, left));
      let top = rect.bottom + 10;
      if (top + popH > window.innerHeight - 14) {
        top = Math.max(12, rect.top - popH - 10);
      }
      popover.style.left = `${Math.round(left)}px`;
      popover.style.top = `${Math.round(top)}px`;
    }

    function closePopover() {
      if (activeRef) {
        activeRef.classList.remove('is-open');
        activeRef.setAttribute('aria-expanded', 'false');
        activeRef = null;
      }
      popover.classList.remove('is-visible');
    }

    function openPopover(trigger) {
      const slug = trigger.getAttribute('data-term');
      const entry = glossaryMap.get(slug);
      if (!entry) return;
      if (activeRef && activeRef !== trigger) {
        activeRef.classList.remove('is-open');
        activeRef.setAttribute('aria-expanded', 'false');
      }
      activeRef = trigger;
      trigger.classList.add('is-open');
      trigger.setAttribute('aria-expanded', 'true');
      titleEl.textContent = `${entry.num.padStart(2, '0')} · ${entry.title}`;
      bodyEl.textContent = entry.definition;
      jumpEl.setAttribute('href', `#${entry.id}`);
      popover.classList.add('is-visible');
      positionPopover(trigger);
    }

    refs.forEach((ref) => {
      ref.setAttribute('aria-expanded', 'false');
      ref.addEventListener('click', (ev) => {
        ev.stopPropagation();
        if (activeRef === ref) {
          closePopover();
        } else {
          openPopover(ref);
        }
      });
    });

    closeBtn.addEventListener('click', closePopover);

    jumpEl.addEventListener('click', () => {
      const targetId = jumpEl.getAttribute('href').slice(1);
      closePopover();
      const target = document.getElementById(targetId);
      if (target) {
        target.classList.add('is-highlighted');
        setTimeout(() => target.classList.remove('is-highlighted'), 1600);
      }
    });

    document.addEventListener('click', (ev) => {
      if (activeRef && !popover.contains(ev.target) && !activeRef.contains(ev.target)) {
        closePopover();
      }
    });

    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && activeRef) {
        const prev = activeRef;
        closePopover();
        prev.focus();
      }
    });

    window.addEventListener('scroll', () => {
      if (activeRef) positionPopover(activeRef);
    }, { passive: true });

    window.addEventListener('resize', () => {
      if (activeRef) positionPopover(activeRef);
    }, { passive: true });
  }

  function initFloatingNav() {
    document.querySelectorAll('[data-float-nav]').forEach((nav) => {
      const scope = nav.closest('.site-view') || document;
      const trigger = nav.querySelector('[data-float-nav-trigger]');
      const pinBtn = nav.querySelector('[data-float-nav-pin]');
      const closeBtn = nav.querySelector('[data-float-nav-close]');
      const links = Array.from(nav.querySelectorAll('.float-nav__link'));
      const ticks = Array.from(nav.querySelectorAll('.float-nav__tick'));
      const headerToggles = Array.from(scope.querySelectorAll('[data-open-float-nav]'));

    function setOpen(open) {
      nav.classList.toggle('is-open', open);
      nav.classList.remove('is-dismissed');
      if (trigger) trigger.setAttribute('aria-expanded', String(open));
    }

    function setPinned(pinned) {
      nav.classList.toggle('is-pinned', pinned);
      nav.classList.toggle('is-open', pinned);
      nav.classList.remove('is-dismissed');
      if (pinBtn) {
        pinBtn.classList.toggle('is-active', pinned);
        pinBtn.setAttribute('aria-pressed', String(pinned));
        pinBtn.textContent = pinned ? 'Pinned' : 'Pin';
      }
    }

    if (trigger) {
      trigger.addEventListener('click', (ev) => {
        ev.stopPropagation();
        const next = !nav.classList.contains('is-open');
        if (!next) setPinned(false);
        setOpen(next);
      });
    }

    headerToggles.forEach((btn) => {
      btn.addEventListener('click', (ev) => {
        ev.preventDefault();
        ev.stopPropagation();
        const next = !nav.classList.contains('is-open');
        setOpen(next);
      });
    });

    if (pinBtn) {
      pinBtn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        setPinned(!nav.classList.contains('is-pinned'));
      });
    }

    if (closeBtn) {
      closeBtn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        setPinned(false);
        setOpen(false);
        nav.classList.add('is-dismissed');
      });
    }

    nav.addEventListener('mouseleave', () => {
      nav.classList.remove('is-dismissed');
    });

    links.forEach((lnk) => {
      lnk.addEventListener('click', () => {
        if (!nav.classList.contains('is-pinned')) {
          setOpen(false);
        }
      });
    });

    document.addEventListener('click', (ev) => {
      if (nav.classList.contains('is-open') && !nav.classList.contains('is-pinned') && !nav.contains(ev.target)) {
        setOpen(false);
      }
    });

    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && nav.classList.contains('is-open')) {
        setPinned(false);
        setOpen(false);
      }
    });

      // Live active-section scroll spy
      const targets = links
        .map((lnk) => {
          const href = lnk.getAttribute('href') || '';
          const id = href.startsWith('#') ? href.slice(1) : '';
          const el = id ? scope.querySelector(`[id="${id}"]`) : null;
          return el ? { id: el.id, el } : null;
        })
        .filter(Boolean);

      function updateActive() {
        if (!targets.length) return;
        let activeId = targets[0].id;
        const offset = 150;
        for (const item of targets) {
          if (item.el.getBoundingClientRect().top <= offset) {
            activeId = item.id;
          }
        }
        links.forEach((lnk, idx) => {
          const match = lnk.getAttribute('href') === `#${activeId}`;
          lnk.classList.toggle('is-active', match);
          if (ticks[idx]) ticks[idx].classList.toggle('is-active', match);
        });
      }

      updateActive();
      window.addEventListener('scroll', updateActive, { passive: true });
    });
  }

  function boot() {
    initGlossary();
    initFloatingNav();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', boot);
  } else {
    boot();
  }
})();
