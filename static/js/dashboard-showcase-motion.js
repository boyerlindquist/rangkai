/* ==========================================================================
   Rangkai Ringkasan — Showcase Motion Choreography
   - Single-clock deterministic reveals (quintic camera & cubic-out arrival)
   - Linked Sankey <-> Pos Pengeluaran Terbesar interactive focus & filter
   - Linked 5-Phase Strip <-> Fokus Persiapan interactive task focus
   - Animated SVG radial arc, 11-segment readiness gauge, 5x10 heatmap wave
   - HTMX-safe (skips re-hiding on in-place task/payment mutations)
   - Reduced-motion safe & zero heavy mobile blur
   ========================================================================== */
(function () {
  'use strict';

  var REDUCED_MQ = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)');
  function prefersReduced() {
    return Boolean(REDUCED_MQ && REDUCED_MQ.matches);
  }

  // Normalized easing curves from showcase-motion choreography spec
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

  // Format a counter element based on its data-sm-fmt attribute
  function writeCounter(el, val) {
    var fmt = el.getAttribute('data-sm-fmt') || 'int';
    var num = Math.round(val);
    if (fmt === 'rp') {
      el.textContent = 'Rp ' + formatIdInt(num);
    } else if (fmt === 'pct') {
      el.textContent = num + '%';
    } else if (fmt === 'pct-lunas') {
      el.textContent = num + '% lunas';
    } else if (fmt === 'days') {
      el.innerHTML = formatIdInt(num) + ' <span class="bento-kpi-unit">Hari</span>';
    } else if (fmt === 'pax') {
      el.innerHTML = formatIdInt(num) + ' <span class="bento-kpi-unit">pax</span>';
    } else {
      el.textContent = formatIdInt(num);
    }
  }

  // Module state so HTMX swaps cleanly tear down previous RAF / observers
  var state = {
    rafId: 0,
    observers: [],
    cleanups: [],
    lastPathname: null,
    isInPlaceMutation: false,
    lockedBudgetCat: null,
    hoveredBudgetCat: null,
    lockedPhaseKey: null
  };

  function teardown() {
    if (state.rafId) {
      cancelAnimationFrame(state.rafId);
      state.rafId = 0;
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

  // --------------------------------------------------------------------------
  // 1. Single-Clock Choreographed Entrance (Counters + Hatch + Arc + Gauge + Heat)
  // --------------------------------------------------------------------------
  function runClockAnimations(root, skipEntrance) {
    var reduced = prefersReduced() || skipEntrance;
    var jobs = [];

    // 1a. Numeric counters (KPIs & Readiness sub-tiles)
    root.querySelectorAll('[data-sm-count]').forEach(function (el) {
      var target = parseFloat(el.getAttribute('data-sm-count'));
      if (isNaN(target)) return;
      var delay = parseInt(el.getAttribute('data-sm-delay') || '80', 10);
      var dur = parseInt(el.getAttribute('data-sm-dur') || '560', 10);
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

    // 1b. Hatched Progress Bars (Realisasi Anggaran + Tabungan Bersama KPI)
    root.querySelectorAll('.dw-hatch-fill[data-sm-width]').forEach(function (hatchFill, hIdx) {
      var targetW = parseFloat(hatchFill.getAttribute('data-sm-width')) || 0;
      if (reduced) {
        hatchFill.style.width = targetW + '%';
      } else {
        hatchFill.style.transition = 'none';
        hatchFill.style.width = '0%';
        jobs.push({
          start: 140 + hIdx * 80,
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
    });

    // 1c. KPI 3 Solid Emerald Radial RSVP Arc & 12 perimeter dots
    var rsvpArc = root.querySelector('.dw-rsvp-arc');
    if (rsvpArc) {
      var circ = parseFloat(rsvpArc.getAttribute('data-circ')) || 194.78;
      var targetOffset = parseFloat(rsvpArc.getAttribute('data-target-offset'));
      if (isNaN(targetOffset)) targetOffset = circ;
      if (reduced) {
        rsvpArc.setAttribute('stroke-dashoffset', targetOffset.toFixed(2));
      } else {
        rsvpArc.setAttribute('stroke-dashoffset', circ.toFixed(2));
        jobs.push({
          start: 180,
          dur: 640,
          update: function (u) {
            var cur = circ + (targetOffset - circ) * easeQuintic(u);
            rsvpArc.setAttribute('stroke-dashoffset', cur.toFixed(2));
          },
          finish: function () {
            rsvpArc.setAttribute('stroke-dashoffset', targetOffset.toFixed(2));
          }
        });
      }
    }

    var rsvpDots = root.querySelectorAll('.dw-rsvp-dot');
    if (rsvpDots.length && !reduced) {
      rsvpDots.forEach(function (dot, i) {
        dot.style.opacity = '0';
        dot.style.transition = 'opacity 220ms ease';
        jobs.push({
          start: 140 + i * 24,
          dur: 16,
          update: function () {},
          finish: function () {
            dot.style.opacity = '';
          }
        });
      });
    }

    // 1d. KPI 4 5x10 Heatmap Diagonal Wave Ignite
    var heatRows = root.querySelectorAll('.dw-heat-row');
    if (heatRows.length && !reduced) {
      heatRows.forEach(function (row, rIdx) {
        row.querySelectorAll('.dw-heat-cell.is-on').forEach(function (cell, cIdx) {
          var targetOp = cell.style.opacity || '0.95';
          cell.setAttribute('data-sm-op', targetOp);
          cell.style.opacity = '0.12';
          cell.style.transform = 'scale(0.65)';
          cell.style.transition = 'opacity 240ms cubic-bezier(0.22, 1, 0.36, 1), transform 240ms cubic-bezier(0.22, 1, 0.36, 1)';
          var stepDelay = 210 + (rIdx * 2 + cIdx) * 18;
          jobs.push({
            start: stepDelay,
            dur: 16,
            update: function () {},
            finish: function () {
              cell.style.opacity = targetOp;
              cell.style.transform = 'scale(1)';
            }
          });
        });
      });
    }

    // 1d-b. KPI 4 10-Step Savings Milestone Blocks sequential ignite
    var savBlocks = root.querySelectorAll('.dw-sav-block.is-on');
    if (savBlocks.length && !reduced) {
      savBlocks.forEach(function (blk, idx) {
        var targetOp = blk.style.opacity || '1';
        blk.style.opacity = '0.12';
        blk.style.transform = 'scaleY(0.55)';
        blk.style.transition = 'opacity 240ms cubic-bezier(0.22, 1, 0.36, 1), transform 240ms cubic-bezier(0.22, 1, 0.36, 1)';
        jobs.push({
          start: 220 + idx * 32,
          dur: 16,
          update: function () {},
          finish: function () {
            blk.style.opacity = targetOp;
            blk.style.transform = 'scaleY(1)';
          }
        });
      });
    }

    // 1e. Dynamic N-Phase Curved Pill-Arc Gauge sequential stroke draw (Opsi C4)
    var arcFills = root.querySelectorAll('.dw-gauge-arc-fill[data-arc-len]');
    if (arcFills.length) {
      arcFills.forEach(function (arc, idx) {
        var len = parseFloat(arc.getAttribute('data-arc-len')) || 60;
        if (reduced) {
          arc.removeAttribute('stroke-dasharray');
          arc.removeAttribute('stroke-dashoffset');
          return;
        }
        arc.setAttribute('stroke-dasharray', len.toFixed(2));
        arc.setAttribute('stroke-dashoffset', len.toFixed(2));
        jobs.push({
          start: 260 + idx * 75,
          dur: 460,
          update: function (u) {
            var rem = len * (1 - easeQuintic(u));
            arc.setAttribute('stroke-dashoffset', rem.toFixed(2));
          },
          finish: function () {
            arc.removeAttribute('stroke-dasharray');
            arc.removeAttribute('stroke-dashoffset');
          }
        });
      });
    }

    // Legacy fallback if 11-segment gauge is ever present
    var gaugeSegs = root.querySelectorAll('.dw-gauge-seg[data-active="1"]');
    if (gaugeSegs.length) {
      if (reduced) {
        gaugeSegs.forEach(function (seg) {
          seg.style.opacity = seg.getAttribute('data-target-op') || '1';
        });
      } else {
        gaugeSegs.forEach(function (seg, idx) {
          var tOp = seg.getAttribute('data-target-op') || '1';
          seg.style.opacity = '0.12';
          seg.style.transition = 'opacity 280ms cubic-bezier(0.22, 1, 0.36, 1)';
          jobs.push({
            start: 260 + idx * 42,
            dur: 16,
            update: function () {},
            finish: function () {
              seg.style.opacity = tOp;
            }
          });
        });
      }
    }

    // 1f. 5-Phase Strip mini progress bars
    var phaseBars = root.querySelectorAll('.dw-phase-chip-bar span[data-sm-width]');
    if (phaseBars.length) {
      phaseBars.forEach(function (bar, idx) {
        var tw = parseFloat(bar.getAttribute('data-sm-width')) || 0;
        if (reduced) {
          bar.style.width = tw + '%';
          return;
        }
        bar.style.width = '0%';
        jobs.push({
          start: 300 + idx * 48,
          dur: 420,
          update: function (u) {
            bar.style.width = (tw * easeQuickOut(u)).toFixed(2) + '%';
          },
          finish: function () {
            bar.style.width = tw + '%';
          }
        });
      });
    }

    // 1g. Top 4 Pos Pengeluaran Vertical Bars rise from baseline
    var colBars = root.querySelectorAll('.dw-col-bar[data-sm-height]');
    if (colBars.length) {
      colBars.forEach(function (bar, idx) {
        var th = parseFloat(bar.getAttribute('data-sm-height')) || 28;
        var pill = bar.querySelector('.dw-col-val-pill');
        if (reduced) {
          bar.style.height = th + '%';
          if (pill) pill.style.opacity = '1';
          return;
        }
        bar.style.height = th + '%';
        bar.style.transformOrigin = 'bottom center';
        bar.style.transform = 'scaleY(0.08)';
        if (pill) {
          pill.style.opacity = '0';
          pill.style.transform = 'translateY(4px)';
          pill.style.transition = 'opacity 220ms ease, transform 220ms cubic-bezier(0.22, 1, 0.36, 1)';
        }
        jobs.push({
          start: 280 + idx * 65,
          dur: 420,
          update: function (u) {
            // Subtle carrier overshoot (max +2.5%) on the bar only, never on text pill
            var eased = easeQuintic(u);
            var bump = Math.sin(u * Math.PI) * 0.024 * (1 - u * 0.4);
            var scale = Math.max(0.08, eased + bump);
            bar.style.transform = 'scaleY(' + scale.toFixed(4) + ')';
            if (pill && u > 0.52) {
              pill.style.opacity = '1';
              pill.style.transform = 'translateY(0)';
            }
          },
          finish: function () {
            bar.style.transform = '';
            if (pill) {
              pill.style.opacity = '';
              pill.style.transform = '';
            }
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
  // 2. Staggered Bento Card Reveals (Above-the-fold immediate, below-fold IO ONCE)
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

    root.classList.add('sm-dash-animate');
    var vh = window.innerHeight || 900;

    var immediateIdx = 0;
    var deferred = [];

    items.forEach(function (el) {
      var rect = el.getBoundingClientRect();
      if (rect.top < vh * 0.94) {
        var customDelay = el.getAttribute('data-sm-stagger');
        var delayMs = customDelay !== null ? parseInt(customDelay, 10) : (immediateIdx * 55);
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
          target.style.setProperty('--sm-delay', (batch * 60) + 'ms');
          batch++;
          target.classList.add('is-sm-in');
          io.unobserve(target);
        });
      }, { threshold: 0.08, rootMargin: '0px 0px -24px 0px' });

      deferred.forEach(function (el) { io.observe(el); });
      state.observers.push(io);
    } else {
      deferred.forEach(function (el) {
        el.classList.add('is-sm-in');
      });
    }
  }

  // --------------------------------------------------------------------------
  // 3. Linked Budget Sankey <-> Pos Pengeluaran Terbesar Focus & Filter
  // --------------------------------------------------------------------------
  function setupBudgetCrossFocus(root) {
    var sankeyCard = root.querySelector('#guide-sankey');
    if (!sankeyCard) return;

    var sankeyContainer = sankeyCard.querySelector('#sankey_chart');
    var barItems = Array.prototype.slice.call(sankeyCard.querySelectorAll('.dw-col-item[data-cat]'));
    var statusSlot = sankeyCard.querySelector('#sm-budget-focus-pill');
    var statusLabel = sankeyCard.querySelector('#sm-budget-focus-name');
    var resetBtn = sankeyCard.querySelector('#sm-budget-focus-reset');

    state.lockedBudgetCat = null;
    state.hoveredBudgetCat = null;

    function activeCat() {
      return state.hoveredBudgetCat || state.lockedBudgetCat || null;
    }

    function applyBudgetFocus() {
      var cat = activeCat();
      var locked = state.lockedBudgetCat;

      // Update Filter Pill
      if (statusSlot && statusLabel) {
        if (locked) {
          statusLabel.textContent = locked;
          statusSlot.hidden = false;
          statusSlot.classList.add('is-active');
        } else {
          statusSlot.classList.remove('is-active');
          statusSlot.hidden = true;
          statusLabel.textContent = '';
        }
      }

      // Update Vertical Column Bars
      barItems.forEach(function (item) {
        var itemCat = item.getAttribute('data-cat');
        var isMatch = Boolean(cat && itemCat === cat);
        var isLocked = Boolean(locked && itemCat === locked);
        item.classList.toggle('is-sm-focused', isMatch);
        item.classList.toggle('is-sm-locked', isLocked);
        item.classList.toggle('is-sm-dimmed', Boolean(cat && !isMatch));
        item.setAttribute('aria-pressed', isLocked ? 'true' : 'false');
      });

      // Update SVG Sankey Links & Nodes
      if (sankeyContainer) {
        var svg = sankeyContainer.querySelector('svg.dw-sankey-svg');
        if (svg) {
          svg.classList.toggle('has-sm-focus', Boolean(cat));
          svg.querySelectorAll('.dw-sk-link').forEach(function (link) {
            var lCat = link.getAttribute('data-cat');
            var match = Boolean(cat && lCat === cat);
            link.classList.toggle('is-sm-hot', match);
            link.classList.toggle('is-sm-dim', Boolean(cat && !match));
          });
          svg.querySelectorAll('.dw-sk-node').forEach(function (node) {
            var nCat = node.getAttribute('data-cat');
            var match = Boolean(cat && (nCat === cat || nCat === '__root__'));
            node.classList.toggle('is-sm-hot', Boolean(cat && nCat === cat));
            node.classList.toggle('is-sm-dim', Boolean(cat && !match));
          });
        }
      }
    }

    function bindSankeySvg(animateSweep) {
      if (!sankeyContainer) return;
      var svg = sankeyContainer.querySelector('svg.dw-sankey-svg');
      if (!svg) return;

      // Smooth curtain reveal for ribbons on first render
      if (animateSweep && !prefersReduced() && !state.isInPlaceMutation) {
        svg.classList.add('sm-sankey-entering');
        requestAnimationFrame(function () {
          requestAnimationFrame(function () {
            svg.classList.add('sm-sankey-revealed');
          });
        });
      } else {
        svg.classList.add('sm-sankey-revealed');
      }

      svg.querySelectorAll('.dw-sk-link, .dw-sk-node').forEach(function (el) {
        var cat = el.getAttribute('data-cat');
        if (!cat || cat === '__root__') return;

        el.addEventListener('mouseenter', function () {
          state.hoveredBudgetCat = cat;
          applyBudgetFocus();
        });
        el.addEventListener('mouseleave', function () {
          if (state.hoveredBudgetCat === cat) {
            state.hoveredBudgetCat = null;
            applyBudgetFocus();
          }
        });
        el.addEventListener('click', function () {
          state.lockedBudgetCat = (state.lockedBudgetCat === cat) ? null : cat;
          applyBudgetFocus();
        });
      });

      applyBudgetFocus();
    }

    // Bind interactive Pos Pengeluaran Terbesar bar tiles
    barItems.forEach(function (item) {
      var cat = item.getAttribute('data-cat');
      addListener(item, 'mouseenter', function () {
        state.hoveredBudgetCat = cat;
        applyBudgetFocus();
      });
      addListener(item, 'mouseleave', function () {
        if (state.hoveredBudgetCat === cat) {
          state.hoveredBudgetCat = null;
          applyBudgetFocus();
        }
      });
      addListener(item, 'click', function () {
        state.lockedBudgetCat = (state.lockedBudgetCat === cat) ? null : cat;
        state.hoveredBudgetCat = null;
        applyBudgetFocus();
      });
      addListener(item, 'keydown', function (evt) {
        if (evt.key === 'Enter' || evt.key === ' ') {
          evt.preventDefault();
          state.lockedBudgetCat = (state.lockedBudgetCat === cat) ? null : cat;
          state.hoveredBudgetCat = null;
          applyBudgetFocus();
        }
      });
    });

    if (resetBtn) {
      addListener(resetBtn, 'click', function () {
        state.lockedBudgetCat = null;
        state.hoveredBudgetCat = null;
        applyBudgetFocus();
      });
    }

    addListener(document, 'keydown', function (evt) {
      if (evt.key === 'Escape' && (state.lockedBudgetCat || state.lockedPhaseKey)) {
        state.lockedBudgetCat = null;
        state.hoveredBudgetCat = null;
        applyBudgetFocus();
      }
    });

    // Hook initial Sankey & future re-renders (resize / theme toggle)
    bindSankeySvg(true);
    addListener(window, 'rangkai:sankeyRendered', function () {
      bindSankeySvg(false);
    });
  }

  // --------------------------------------------------------------------------
  // 4. Linked 5-Phase Strip <-> Fokus Persiapan Task Focus Filter
  // --------------------------------------------------------------------------
  function setupPhaseTaskFilter(root) {
    var taskCard = root.querySelector('#guide-active-tasks');
    if (!taskCard) return;

    var chips = Array.prototype.slice.call(taskCard.querySelectorAll('.dw-phase-chip[data-phase-key]'));
    var rows = Array.prototype.slice.call(taskCard.querySelectorAll('.bento-row[data-phase-key]'));
    var emptyNote = taskCard.querySelector('#sm-phase-filter-empty');
    var emptyLabel = taskCard.querySelector('#sm-phase-filter-label');
    var clearBtn = taskCard.querySelector('#sm-phase-filter-clear');

    if (!chips.length || !rows.length) return;
    state.lockedPhaseKey = null;

    function applyPhaseFilter(phaseKey, phaseLabel) {
      state.lockedPhaseKey = phaseKey;
      var visibleCount = 0;

      chips.forEach(function (chip) {
        var key = chip.getAttribute('data-phase-key');
        var isSelected = Boolean(phaseKey && key === phaseKey);
        chip.classList.toggle('is-sm-selected', isSelected);
        chip.setAttribute('aria-pressed', isSelected ? 'true' : 'false');
      });

      rows.forEach(function (row) {
        var rKey = row.getAttribute('data-phase-key');
        var match = !phaseKey || rKey === phaseKey;
        row.classList.toggle('is-sm-hidden', !match);
        row.classList.toggle('is-sm-highlighted', Boolean(phaseKey && match));
        if (match) visibleCount++;
      });

      if (emptyNote) {
        if (phaseKey && visibleCount === 0) {
          if (emptyLabel) emptyLabel.textContent = phaseLabel || phaseKey;
          emptyNote.hidden = false;
        } else {
          emptyNote.hidden = true;
        }
      }
    }

    chips.forEach(function (chip) {
      var key = chip.getAttribute('data-phase-key');
      var lbl = chip.getAttribute('data-phase-label') || chip.getAttribute('title') || key;

      function toggle() {
        if (state.lockedPhaseKey === key) {
          applyPhaseFilter(null, null);
        } else {
          applyPhaseFilter(key, lbl);
        }
      }

      addListener(chip, 'click', toggle);
      addListener(chip, 'keydown', function (evt) {
        if (evt.key === 'Enter' || evt.key === ' ') {
          evt.preventDefault();
          toggle();
        }
      });
    });

    if (clearBtn) {
      addListener(clearBtn, 'click', function () {
        applyPhaseFilter(null, null);
      });
    }

    addListener(document, 'keydown', function (evt) {
      if (evt.key === 'Escape' && state.lockedPhaseKey) {
        applyPhaseFilter(null, null);
      }
    });
  }

  // --------------------------------------------------------------------------
  // 5. Public Mount Entrypoint (Idempotent across Page Load & HTMX Swaps)
  // --------------------------------------------------------------------------
  function mount() {
    var root = document.querySelector('.bento-page[data-sm-dashboard="1"]');
    if (!root) {
      teardown();
      state.lastPathname = window.location.pathname;
      return;
    }

    // Prevent duplicate mount when both <script src> and htmx:afterSwap fire on the same swapped DOM
    if (root.getAttribute('data-sm-mounted') === '1') {
      return;
    }

    teardown();

    var currentPath = window.location.pathname;
    var isMutation = Boolean(state.isInPlaceMutation || state.lastPathname === currentPath);
    state.lastPathname = currentPath;
    state.isInPlaceMutation = false;
    root.setAttribute('data-sm-mounted', '1');

    // Wait one tick so Alpine x-data SVGs (RSVP ring & Kesiapan gauge) are stamped in DOM
    requestAnimationFrame(function () {
      setupCardReveals(root, isMutation);
      runClockAnimations(root, isMutation);
      setupBudgetCrossFocus(root);
      setupPhaseTaskFilter(root);
    });
  }

  // Track in-place HTMX mutations on Ringkasan (task check / payment settle) so we don't replay full page entrance
  if (!window.__rangkaiDashMotionBound) {
    window.__rangkaiDashMotionBound = true;

    document.body.addEventListener('htmx:beforeRequest', function (evt) {
      var elt = evt.detail && evt.detail.elt;
      if (!elt) return;
      var postUrl = elt.getAttribute && (elt.getAttribute('hx-post') || '');
      if (postUrl.indexOf('from=dashboard') !== -1) {
        state.isInPlaceMutation = true;
      }
    });

    document.body.addEventListener('htmx:afterSwap', function () {
      mount();
    });

    // Rollback optimistic checkbox visual if HTMX toggle fails on poor network
    function rollbackOptimisticCheckbox(evt) {
      var elt = evt.detail && evt.detail.elt;
      if (!elt || !elt.matches || !elt.matches('[data-slot="checkbox"][data-orig-state]')) return;
      elt.setAttribute('data-state', elt.getAttribute('data-orig-state') || 'unchecked');
      if (elt.dataset && typeof elt.dataset.prevHtml === 'string') {
        elt.innerHTML = elt.dataset.prevHtml;
      }
      var row = elt.closest('.bento-row');
      if (row) {
        row.style.opacity = '';
        var title = row.querySelector('.arch-row-title');
        if (title) title.style.textDecoration = '';
      }
    }
    document.body.addEventListener('htmx:responseError', rollbackOptimisticCheckbox);
    document.body.addEventListener('htmx:sendError', rollbackOptimisticCheckbox);
  }

  window.RangkaiDashMotion = {
    mount: mount,
    teardown: teardown
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mount, { once: true });
  } else {
    mount();
  }
})();
