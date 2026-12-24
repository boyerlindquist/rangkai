/* ==========================================================================
   Rangkai Daftar Tugas — Showcase Motion Choreography
   - Single-clock deterministic reveals (quintic camera & cubic-out arrival)
   - Animated radial SVG dot-arc ring, hatched KPI bar & staggered phase bars
   - Choreographed task cascade on initial load & phase switch (drag-safe)
   - Live optimistic & HTMX OOB delta tweening (zero flash / zero re-hide)
   - Tactile completion pulse & phase-complete celebration
   - Reduced-motion safe & zero heavy mobile blur
   ========================================================================== */
(function () {
  'use strict';

  var CIRC = 194.78;
  var REDUCED_MQ = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)');
  function prefersReduced() {
    return Boolean(REDUCED_MQ && REDUCED_MQ.matches);
  }

  function clamp01(u) {
    return u < 0 ? 0 : (u > 1 ? 1 : u);
  }
  function easeQuintic(u) {
    u = clamp01(u);
    return u * u * u * (10 - 15 * u + 6 * u * u);
  }
  function easeQuickOut(u) {
    u = clamp01(u);
    var inv = 1 - u;
    return 1 - inv * inv * inv;
  }

  function formatIdInt(val) {
    return Math.round(val).toLocaleString('id-ID');
  }

  function writeCounter(el, val) {
    var fmt = el.getAttribute('data-sm-fmt') || 'int';
    var num = Math.round(val);
    if (fmt === 'pct') {
      el.textContent = num + '%';
    } else if (fmt === 'h-minus') {
      el.textContent = 'H-' + formatIdInt(num);
    } else if (fmt === 'days-strong') {
      el.textContent = formatIdInt(num) + ' Hari';
    } else if (fmt === 'overdue') {
      el.textContent = formatIdInt(num) + ' Perlu Tindak Lanjut';
    } else {
      el.textContent = formatIdInt(num);
    }
  }

  var state = {
    rafId: 0,
    observers: [],
    cleanups: [],
    revealCleanupTimer: 0,
    lastPathname: null,
    lastOverallPct: null,
    lastPhasePcts: {}
  };

  function teardown() {
    if (state.rafId) {
      cancelAnimationFrame(state.rafId);
      state.rafId = 0;
    }
    if (state.revealCleanupTimer) {
      clearTimeout(state.revealCleanupTimer);
      state.revealCleanupTimer = 0;
    }
    state.observers.forEach(function (obs) {
      try { obs.disconnect(); } catch (e) {}
    });
    state.observers = [];
    state.cleanups.forEach(function (fn) {
      try { fn(); } catch (e) {}
    });
    state.cleanups = [];
  }

  function addListener(target, type, handler, opts) {
    if (!target) return;
    target.addEventListener(type, handler, opts);
    state.cleanups.push(function () {
      try { target.removeEventListener(type, handler, opts); } catch (e) {}
    });
  }

  function snapshotProgress(root) {
    if (!root) return;
    var ring = root.querySelector('#checklist-metrics .dw-dark-ring-wrap[data-sm-ring-pct]');
    if (ring) {
      var p = parseFloat(ring.getAttribute('data-sm-ring-pct'));
      if (!isNaN(p)) state.lastOverallPct = p;
    }
    root.querySelectorAll('[id^="phase-rail-card-"]').forEach(function (card) {
      var key = card.id.replace('phase-rail-card-', '');
      var pctAttr = card.getAttribute('data-sm-phase-pct');
      var val = pctAttr !== null ? parseFloat(pctAttr) : NaN;
      if (isNaN(val)) {
        var fill = card.querySelector('.cl-progress-fill');
        if (fill && fill.style.width) val = parseFloat(fill.style.width);
      }
      if (!isNaN(val)) state.lastPhasePcts[key] = val;
    });
  }

  // --------------------------------------------------------------------------
  // 1. Single-Clock Choreographed Entrance
  // --------------------------------------------------------------------------
  function runClockAnimations(root, skipEntrance) {
    var reduced = prefersReduced() || skipEntrance;
    var jobs = [];

    // 1a. Numeric counters (Overall %, H-minus, Days, Overdue)
    root.querySelectorAll('[data-sm-count]').forEach(function (el) {
      var target = parseFloat(el.getAttribute('data-sm-count'));
      if (isNaN(target)) return;
      var delay = parseInt(el.getAttribute('data-sm-delay') || '80', 10);
      var dur = parseInt(el.getAttribute('data-sm-dur') || '540', 10);
      var finalHtml = el.getAttribute('data-sm-final');
      if (finalHtml === null) {
        finalHtml = el.innerHTML;
        el.setAttribute('data-sm-final', finalHtml);
      }
      if (reduced || target === 0) {
        el.innerHTML = finalHtml;
        return;
      }
      writeCounter(el, 0);
      jobs.push({
        start: delay,
        dur: dur,
        update: function (u) {
          writeCounter(el, target * easeQuickOut(u));
        },
        finish: function () {
          el.innerHTML = finalHtml;
        }
      });
    });

    // 1b. KPI 1 Radial Dot-Arc Ring
    var ringWrap = root.querySelector('#checklist-metrics .dw-dark-ring-wrap');
    if (ringWrap) {
      var targetPct = parseFloat(ringWrap.getAttribute('data-sm-ring-pct'));
      if (isNaN(targetPct)) targetPct = 0;
      var targetOffset = CIRC * (1 - clamp01(targetPct / 100));
      var arc = ringWrap.querySelector('.dw-ring-arc');
      var pctEl = ringWrap.querySelector('.dw-dark-ring-pct');
      var dots = ringWrap.querySelectorAll('.dw-ring-dots circle');

      if (arc) {
        if (reduced) {
          arc.style.strokeDashoffset = targetOffset.toFixed(2);
        } else {
          arc.style.transition = 'none';
          arc.style.strokeDashoffset = CIRC.toFixed(2);
          jobs.push({
            start: 140,
            dur: 620,
            update: function (u) {
              var cur = CIRC + (targetOffset - CIRC) * easeQuintic(u);
              arc.style.strokeDashoffset = cur.toFixed(2);
            },
            finish: function () {
              arc.style.strokeDashoffset = targetOffset.toFixed(2);
              arc.style.transition = '';
            }
          });
        }
      }

      if (pctEl && !reduced && targetPct > 0) {
        var pctFinal = pctEl.textContent;
        pctEl.textContent = '0%';
        jobs.push({
          start: 140,
          dur: 560,
          update: function (u) {
            pctEl.textContent = Math.round(targetPct * easeQuickOut(u)) + '%';
          },
          finish: function () {
            pctEl.textContent = pctFinal;
          }
        });
      }

      if (dots.length && !reduced) {
        dots.forEach(function (dot, i) {
          dot.style.opacity = '0';
          dot.style.transition = 'opacity 200ms ease';
          jobs.push({
            start: 100 + i * 20,
            dur: 16,
            update: function () {},
            finish: function () {
              dot.style.opacity = '';
            }
          });
        });
      }
    }

    // 1c. KPI 2 Hatched Progress Bar
    var hatchFill = root.querySelector('#checklist-metrics .dw-hatch-fill[data-sm-width]');
    if (hatchFill) {
      var targetW = parseFloat(hatchFill.getAttribute('data-sm-width')) || 0;
      if (reduced) {
        hatchFill.style.width = targetW + '%';
      } else {
        hatchFill.style.transition = 'none';
        hatchFill.style.width = '0%';
        jobs.push({
          start: 145,
          dur: 560,
          update: function (u) {
            hatchFill.style.width = (targetW * easeQuintic(u)).toFixed(2) + '%';
          },
          finish: function () {
            hatchFill.style.width = targetW + '%';
            hatchFill.style.transition = '';
          }
        });
      }
    }

    // 1d. Left Phase Rail Mini Progress Bars (staggered)
    var railBars = root.querySelectorAll('.cl-phase-nav .cl-progress-fill');
    if (railBars.length && !reduced) {
      railBars.forEach(function (bar, idx) {
        var tw = parseFloat(bar.style.width) || 0;
        if (tw <= 0) return;
        bar.style.transition = 'none';
        bar.style.width = '0%';
        jobs.push({
          start: 220 + idx * 42,
          dur: 400,
          update: function (u) {
            bar.style.width = (tw * easeQuickOut(u)).toFixed(2) + '%';
          },
          finish: function () {
            bar.style.width = tw + '%';
            bar.style.transition = '';
          }
        });
      });
    }

    // 1e. Visible Sheet Header Progress Bar
    if (!reduced) {
      root.querySelectorAll('.cl-task-sheet .cl-sheet-progress-row .cl-progress-fill').forEach(function (bar) {
        if (bar.offsetParent === null) return;
        var tw = parseFloat(bar.style.width) || 0;
        if (tw <= 0) return;
        bar.style.transition = 'none';
        bar.style.width = '0%';
        jobs.push({
          start: 260,
          dur: 440,
          update: function (u) {
            bar.style.width = (tw * easeQuintic(u)).toFixed(2) + '%';
          },
          finish: function () {
            bar.style.width = tw + '%';
            bar.style.transition = '';
          }
        });
      });
    }

    if (!jobs.length) return;

    var maxEnd = 0;
    jobs.forEach(function (j) {
      j.done = false;
      var end = j.start + j.dur;
      if (end > maxEnd) maxEnd = end;
    });

    var t0 = null;
    function tick(now) {
      if (t0 === null) t0 = now;
      var elapsed = now - t0;
      var allDone = true;

      for (var i = 0; i < jobs.length; i++) {
        var job = jobs[i];
        if (job.done) continue;
        if (elapsed < job.start) {
          allDone = false;
          continue;
        }
        var u = job.dur > 0 ? clamp01((elapsed - job.start) / job.dur) : 1;
        if (u >= 1) {
          job.finish();
          job.done = true;
        } else {
          job.update(u);
          allDone = false;
        }
      }

      if (!allDone && elapsed < maxEnd + 250) {
        state.rafId = requestAnimationFrame(tick);
      } else {
        for (var k = 0; k < jobs.length; k++) {
          if (!jobs[k].done) {
            jobs[k].finish();
            jobs[k].done = true;
          }
        }
        state.rafId = 0;
      }
    }

    state.rafId = requestAnimationFrame(tick);
  }

  // --------------------------------------------------------------------------
  // 2. Staggered Bento Card Reveals (Safe across HTMX OOB swaps)
  // --------------------------------------------------------------------------
  function setupCardReveals(root, skipEntrance) {
    var reduced = prefersReduced() || skipEntrance;
    var items = root.querySelectorAll('[data-sm-reveal]');
    if (!items.length) return;

    if (reduced) {
      items.forEach(function (el) {
        el.classList.add('is-sm-in');
      });
      return;
    }

    root.classList.add('sm-cl-animate');
    var vh = window.innerHeight || 900;
    var immediateIdx = 0;
    var deferred = [];

    items.forEach(function (el) {
      var rect = el.getBoundingClientRect();
      if (rect.top < vh * 0.94) {
        var customDelay = el.getAttribute('data-sm-stagger');
        var delayMs = customDelay !== null ? parseInt(customDelay, 10) : (immediateIdx * 50);
        el.style.setProperty('--sm-delay', delayMs + 'ms');
        immediateIdx++;
        requestAnimationFrame(function () {
          requestAnimationFrame(function () {
            el.classList.add('is-sm-in');
          });
        });
      } else {
        deferred.push(el);
      }
    });

    if (deferred.length && 'IntersectionObserver' in window) {
      var io = new IntersectionObserver(function (entries) {
        var batch = 0;
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          var target = entry.target;
          target.style.setProperty('--sm-delay', (batch * 55) + 'ms');
          batch++;
          target.classList.add('is-sm-in');
          io.unobserve(target);
        });
      }, { threshold: 0.08, rootMargin: '0px 0px -20px 0px' });

      deferred.forEach(function (el) { io.observe(el); });
      state.observers.push(io);
    } else {
      deferred.forEach(function (el) {
        el.classList.add('is-sm-in');
      });
    }

    // Release entrance gate once above-the-fold cards finish so future OOB swaps never stay hidden
    state.revealCleanupTimer = setTimeout(function () {
      if (deferred.length === 0) {
        root.classList.remove('sm-cl-animate');
      }
    }, 950);
  }

  // --------------------------------------------------------------------------
  // 3. Choreographed Task Cascade (Initial + Phase Switch, Drag-Safe)
  // --------------------------------------------------------------------------
  function cascadeVisibleTasks(root, baseDelayMs) {
    if (prefersReduced() || !root) return;
    var sheet = root.querySelector('.cl-task-sheet');
    if (!sheet) return;

    var allRows = Array.prototype.slice.call(sheet.querySelectorAll('.task-item'));
    var visible = [];
    for (var i = 0; i < allRows.length; i++) {
      if (allRows[i].offsetParent !== null) {
        visible.push(allRows[i]);
        if (visible.length >= 14) break;
      }
    }
    if (!visible.length) return;

    var base = typeof baseDelayMs === 'number' ? baseDelayMs : 0;
    visible.forEach(function (row, idx) {
      row.classList.remove('sm-task-in');
      row.style.setProperty('--sm-row-delay', (base + idx * 18) + 'ms');
      void row.offsetWidth;
      row.classList.add('sm-task-in');
      var totalMs = base + idx * 18 + 300;
      setTimeout(function () {
        row.classList.remove('sm-task-in');
        row.style.removeProperty('--sm-row-delay');
      }, totalMs);
    });
  }

  function animateVisiblePhaseBar(root) {
    if (prefersReduced() || !root) return;
    root.querySelectorAll('.cl-task-sheet .cl-sheet-progress-row .cl-progress-fill').forEach(function (bar) {
      if (bar.offsetParent === null) return;
      var tw = parseFloat(bar.style.width) || 0;
      if (tw <= 0) return;
      bar.style.transition = 'none';
      bar.style.width = '0%';
      requestAnimationFrame(function () {
        requestAnimationFrame(function () {
          bar.style.transition = 'width 420ms cubic-bezier(0.22, 1, 0.36, 1)';
          bar.style.width = tw + '%';
          setTimeout(function () {
            bar.style.transition = '';
          }, 440);
        });
      });
    });
  }

  // --------------------------------------------------------------------------
  // 4. Live Optimistic & OOB Delta Updates (Radial Ring + Bars + Row Glow)
  // --------------------------------------------------------------------------
  function setRingPercent(pct, animate) {
    var strip = document.getElementById('checklist-metrics');
    if (!strip) return;
    var wrap = strip.querySelector('.dw-dark-ring-wrap');
    if (wrap) {
      wrap.setAttribute('data-sm-ring-pct', String(pct));
      var arc = wrap.querySelector('.dw-ring-arc');
      var pctTxt = wrap.querySelector('.dw-dark-ring-pct');
      var targetOffset = CIRC * (1 - clamp01(pct / 100));
      if (arc) {
        if (!animate || prefersReduced()) {
          arc.style.transition = 'none';
          arc.style.strokeDashoffset = targetOffset.toFixed(2);
          void arc.getBoundingClientRect();
          arc.style.transition = '';
        } else {
          arc.style.strokeDashoffset = targetOffset.toFixed(2);
        }
      }
      if (pctTxt) pctTxt.textContent = pct + '%';
    }
    var hatch = strip.querySelector('.dw-hatch-fill');
    if (hatch) {
      hatch.setAttribute('data-sm-width', String(pct));
      hatch.style.width = pct + '%';
    }
    state.lastOverallPct = pct;
  }

  function triggerTaskCompleteCelebration(row) {
    if (!row || prefersReduced()) return;
    row.classList.remove('is-sm-just-done');
    void row.offsetWidth;
    row.classList.add('is-sm-just-done');
    setTimeout(function () {
      row.classList.remove('is-sm-just-done');
    }, 480);

    var cb = row.querySelector('.task-checkbox');
    if (cb) {
      cb.classList.remove('is-sm-ring-burst');
      void cb.offsetWidth;
      cb.classList.add('is-sm-ring-burst');
      setTimeout(function () {
        cb.classList.remove('is-sm-ring-burst');
      }, 360);
    }
  }

  function animateOobSwappedElement(el) {
    if (!el || prefersReduced()) return;

    if (el.id === 'checklist-metrics') {
      var wrap = el.querySelector('.dw-dark-ring-wrap');
      var nextPct = wrap ? parseFloat(wrap.getAttribute('data-sm-ring-pct')) : NaN;
      if (!isNaN(nextPct) && state.lastOverallPct !== null && state.lastOverallPct !== nextPct) {
        var prevPct = state.lastOverallPct;
        var arc = wrap.querySelector('.dw-ring-arc');
        var hatch = el.querySelector('.dw-hatch-fill');
        if (arc) {
          var prevOffset = CIRC * (1 - clamp01(prevPct / 100));
          var nextOffset = CIRC * (1 - clamp01(nextPct / 100));
          arc.style.transition = 'none';
          arc.style.strokeDashoffset = prevOffset.toFixed(2);
          void arc.getBoundingClientRect();
          arc.style.transition = '';
          arc.style.strokeDashoffset = nextOffset.toFixed(2);
        }
        if (hatch) {
          hatch.style.transition = 'none';
          hatch.style.width = prevPct + '%';
          void hatch.offsetWidth;
          hatch.style.transition = '';
          hatch.style.width = nextPct + '%';
        }
      }
      if (!isNaN(nextPct)) state.lastOverallPct = nextPct;
      return;
    }

    if (el.id && el.id.indexOf('phase-rail-card-') === 0) {
      var key = el.id.replace('phase-rail-card-', '');
      var nextPhasePct = parseFloat(el.getAttribute('data-sm-phase-pct'));
      var prevPhasePct = state.lastPhasePcts[key];
      var fill = el.querySelector('.cl-progress-fill');
      if (!isNaN(nextPhasePct) && fill && prevPhasePct !== undefined && prevPhasePct !== nextPhasePct) {
        fill.style.transition = 'none';
        fill.style.width = prevPhasePct + '%';
        void fill.offsetWidth;
        fill.style.transition = '';
        fill.style.width = nextPhasePct + '%';
      }
      if (!isNaN(nextPhasePct) && prevPhasePct !== undefined && prevPhasePct < 100 && nextPhasePct === 100) {
        var badge = el.querySelector('.cl-phase-step-badge.is-done');
        if (badge) {
          badge.classList.add('is-sm-phase-complete');
          setTimeout(function () {
            badge.classList.remove('is-sm-phase-complete');
          }, 520);
        }
      }
      if (!isNaN(nextPhasePct)) state.lastPhasePcts[key] = nextPhasePct;
      return;
    }

    if (el.id && el.id.indexOf('phase-detail-header-stats-') === 0) {
      var hKey = el.id.replace('phase-detail-header-stats-', '');
      var hNext = parseFloat(el.getAttribute('data-sm-phase-pct'));
      var hPrev = state.lastPhasePcts[hKey];
      var hFill = el.querySelector('.cl-progress-fill');
      if (!isNaN(hNext) && hFill && hPrev !== undefined && hPrev !== hNext) {
        hFill.style.transition = 'none';
        hFill.style.width = hPrev + '%';
        void hFill.offsetWidth;
        hFill.style.transition = '';
        hFill.style.width = hNext + '%';
      }
    }
  }

  // --------------------------------------------------------------------------
  // 5. Interactive Overdue Shortcut & Phase Switch Listeners
  // --------------------------------------------------------------------------
  function setupInteractions(root) {
    // Phase switch cascade + bar sweep
    addListener(window, 'rangkai:phaseSelected', function () {
      requestAnimationFrame(function () {
        cascadeVisibleTasks(root, 0);
        animateVisiblePhaseBar(root);
      });
    });

    function activateOverdueJump() {
      if (window.Alpine && typeof window.Alpine.$data === 'function') {
        try {
          var data = window.Alpine.$data(root);
          if (data) {
            data.statusFilter = 'open';
            if (typeof data.selectPhase === 'function') {
              data.selectPhase('all');
            }
          }
        } catch (e) {}
      }
      var listSec = document.getElementById('task-list-section');
      if (listSec) {
        listSec.scrollIntoView({ behavior: prefersReduced() ? 'auto' : 'smooth', block: 'start' });
      }
    }

    // Clicking or pressing Enter/Space on "Fokus Penyelesaian" when overdue > 0 jumps to open tasks
    addListener(root, 'click', function (evt) {
      var trigger = evt.target && evt.target.closest ? evt.target.closest('[data-sm-overdue-trigger="1"]') : null;
      if (trigger) activateOverdueJump();
    });
    addListener(root, 'keydown', function (evt) {
      if (evt.key !== 'Enter' && evt.key !== ' ') return;
      var trigger = evt.target && evt.target.closest ? evt.target.closest('[data-sm-overdue-trigger="1"]') : null;
      if (!trigger) return;
      evt.preventDefault();
      activateOverdueJump();
    });
  }

  // --------------------------------------------------------------------------
  // 6. Public Mount Entrypoint (Idempotent across Page Load & HTMX Swaps)
  // --------------------------------------------------------------------------
  function mount() {
    var root = document.querySelector('.bento-page[data-sm-checklist="1"]');
    if (!root) {
      teardown();
      state.lastPathname = window.location.pathname;
      return;
    }

    if (root.getAttribute('data-sm-mounted') === '1') {
      return;
    }

    teardown();

    var currentPath = window.location.pathname;
    var isSamePath = state.lastPathname === currentPath;
    state.lastPathname = currentPath;
    root.setAttribute('data-sm-mounted', '1');

    requestAnimationFrame(function () {
      snapshotProgress(root);
      setupCardReveals(root, isSamePath);
      runClockAnimations(root, isSamePath);
      if (!isSamePath) {
        cascadeVisibleTasks(root, 180);
      }
      setupInteractions(root);
    });
  }

  if (!window.__rangkaiChecklistMotionBound) {
    window.__rangkaiChecklistMotionBound = true;

    document.body.addEventListener('htmx:afterSwap', function () {
      mount();
    });

    document.body.addEventListener('htmx:oobAfterSwap', function (evt) {
      var target = evt.detail && evt.detail.target;
      if (target) animateOobSwappedElement(target);
    });
  }

  window.RangkaiChecklistMotion = {
    mount: mount,
    teardown: teardown,
    onTaskToggled: function (row, nextStatus, newPct) {
      if (nextStatus === 'done') {
        triggerTaskCompleteCelebration(row);
      }
      if (typeof newPct === 'number' && !isNaN(newPct)) {
        setRingPercent(newPct, true);
      }
    },
    syncMetricPct: function (newPct) {
      if (typeof newPct === 'number' && !isNaN(newPct)) {
        setRingPercent(newPct, true);
      }
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mount, { once: true });
  } else {
    mount();
  }
})();
