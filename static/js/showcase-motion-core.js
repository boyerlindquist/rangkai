/* ==========================================================================
   Rangkai — Universal Showcase Motion Core (All Workspace & Portal Pages)
   - Single-clock deterministic RAF entrance (quintic & cubic-out easing)
   - Staggered Bento reveals (above-fold immediate, below-fold IO once)
   - Animated counters, radial SVG dot-arc rings, hatched bars, cadence bars
   - Staggered list/grid cascade (capped at 12 visible items, zero drag clash)
   - HTMX hx-boost & OOB-safe (smooth delta tween on OOB swaps, zero re-hide)
   - Zero heavy mobile blur, full prefers-reduced-motion support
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
    if (fmt === 'rp') {
      el.textContent = 'Rp ' + formatIdInt(num);
    } else if (fmt === 'pct') {
      el.textContent = num + '%';
    } else if (fmt === 'pct-1') {
      el.textContent = val.toFixed(1).replace('.', ',') + '%';
    } else if (fmt === 'pax') {
      el.textContent = formatIdInt(num) + ' pax';
    } else if (fmt === 'days') {
      el.innerHTML = formatIdInt(num) + ' <span class="bento-kpi-unit">Hari</span>';
    } else if (fmt === 'bulan') {
      el.innerHTML = formatIdInt(num) + ' <span class="bento-kpi-unit">Bulan</span>';
    } else if (fmt === 'plus') {
      el.textContent = formatIdInt(num) + '+';
    } else {
      el.textContent = formatIdInt(num);
    }
  }

  var state = {
    rafId: 0,
    observers: [],
    revealCleanupTimer: 0,
    lastPathname: null,
    ringPcts: {},
    hatchPcts: {}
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
  }

  function getRingKey(wrap, idx) {
    var host = wrap.closest('[id]');
    return (host ? host.id : 'ring') + ':' + idx;
  }

  function snapshotMetrics(root) {
    if (!root) return;
    root.querySelectorAll('.dw-dark-ring-wrap[data-sm-ring-pct]').forEach(function (wrap, idx) {
      var p = parseFloat(wrap.getAttribute('data-sm-ring-pct'));
      if (!isNaN(p)) state.ringPcts[getRingKey(wrap, idx)] = p;
    });
    root.querySelectorAll('.dw-hatch-fill[data-sm-width]').forEach(function (fill, idx) {
      var w = parseFloat(fill.getAttribute('data-sm-width'));
      var host = fill.closest('[id]');
      var key = (host ? host.id : 'hatch') + ':' + idx;
      if (!isNaN(w)) state.hatchPcts[key] = w;
    });
  }

  // --------------------------------------------------------------------------
  // 1. Single-Clock Choreographed Entrance
  // --------------------------------------------------------------------------
  function runClockAnimations(root, skipEntrance) {
    var reduced = prefersReduced() || skipEntrance;
    var jobs = [];

    // 1a. Numeric counters
    root.querySelectorAll('[data-sm-count]').forEach(function (el) {
      var raw = (el.getAttribute('data-sm-count') || '').replace(/[^\d.\-]/g, '');
      var target = parseFloat(raw);
      if (isNaN(target)) return;
      var delay = parseInt(el.getAttribute('data-sm-delay') || '90', 10);
      var dur = parseInt(el.getAttribute('data-sm-dur') || '520', 10);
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

    // 1b. Radial SVG dot-arc rings
    root.querySelectorAll('.dw-dark-ring-wrap[data-sm-ring-pct]').forEach(function (ringWrap, rIdx) {
      var targetPct = parseFloat(ringWrap.getAttribute('data-sm-ring-pct'));
      if (isNaN(targetPct)) targetPct = 0;
      var targetOffset = CIRC * (1 - clamp01(targetPct / 100));
      var arc = ringWrap.querySelector('.dw-ring-arc');
      var pctEl = ringWrap.querySelector('.dw-dark-ring-pct');
      var dots = ringWrap.querySelectorAll('.dw-ring-dots circle');
      var baseDelay = 120 + rIdx * 60;

      if (arc) {
        if (reduced) {
          arc.style.strokeDashoffset = targetOffset.toFixed(2);
        } else {
          arc.style.transition = 'none';
          arc.style.strokeDashoffset = CIRC.toFixed(2);
          jobs.push({
            start: baseDelay,
            dur: 600,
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
          start: baseDelay,
          dur: 540,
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
          dot.style.transition = 'opacity 190ms ease';
          jobs.push({
            start: baseDelay - 30 + i * 18,
            dur: 16,
            update: function () {},
            finish: function () {
              dot.style.opacity = '';
            }
          });
        });
      }
    });

    // 1c. Hatched & Shadcn progress bars
    root.querySelectorAll('.dw-hatch-fill[data-sm-width], [data-slot="progress-indicator"][data-sm-width], [data-sm-bar-width]').forEach(function (bar, bIdx) {
      var rawW = bar.getAttribute('data-sm-width') || bar.getAttribute('data-sm-bar-width') || '';
      var targetW = clamp01((parseFloat(rawW) || 0) / 100) * 100;
      if (reduced || targetW <= 0) {
        if (!isNaN(targetW) && rawW !== '') bar.style.width = targetW + '%';
        return;
      }
      bar.style.transition = 'none';
      bar.style.width = '0%';
      jobs.push({
        start: 140 + Math.min(bIdx, 6) * 40,
        dur: 520,
        update: function (u) {
          bar.style.width = (targetW * easeQuintic(u)).toFixed(2) + '%';
        },
        finish: function () {
          bar.style.width = targetW + '%';
          bar.style.transition = '';
        }
      });
    });

    // 1d. Cadence mini bars (e.g., Tabungan Bersama)
    root.querySelectorAll('.dw-cadence-bars').forEach(function (group) {
      var bars = group.querySelectorAll('span');
      if (!bars.length || reduced) return;
      bars.forEach(function (bar, idx) {
        bar.style.transformOrigin = 'bottom center';
        bar.style.transform = 'scaleY(0.14)';
        bar.style.opacity = '0.3';
        jobs.push({
          start: 200 + idx * 36,
          dur: 340,
          update: function (u) {
            var e = easeQuickOut(u);
            bar.style.transform = 'scaleY(' + (0.14 + 0.86 * e).toFixed(3) + ')';
            bar.style.opacity = (0.3 + 0.7 * e).toFixed(3);
          },
          finish: function () {
            bar.style.transform = '';
            bar.style.opacity = '';
          }
        });
      });
    });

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
  // 2. Staggered Bento Card Reveals (Above-the-fold immediate, below-fold IO)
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

    root.classList.add('sm-page-animate');
    var vh = window.innerHeight || 900;
    var immediateIdx = 0;
    var deferred = [];

    items.forEach(function (el) {
      var rect = el.getBoundingClientRect();
      if (rect.top < vh * 0.94) {
        var customDelay = el.getAttribute('data-sm-stagger');
        var delayMs = customDelay !== null ? parseInt(customDelay, 10) : (immediateIdx * 48);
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
          target.style.setProperty('--sm-delay', (batch * 52) + 'ms');
          batch++;
          target.classList.add('is-sm-in');
          io.unobserve(target);
        });
      }, { threshold: 0.06, rootMargin: '0px 0px -20px 0px' });

      deferred.forEach(function (el) { io.observe(el); });
      state.observers.push(io);
    } else {
      deferred.forEach(function (el) {
        el.classList.add('is-sm-in');
      });
    }

    // Release entrance gate once above-the-fold cards finish so future HTMX OOB swaps never hide
    state.revealCleanupTimer = setTimeout(function () {
      if (deferred.length === 0) {
        root.classList.remove('sm-page-animate');
      }
    }, 950);
  }

  // --------------------------------------------------------------------------
  // 3. Staggered List / Card Cascade (capped at 12 visible items)
  // --------------------------------------------------------------------------
  function runCascades(root, skipEntrance) {
    if (prefersReduced() || skipEntrance || !root) return;
    var containers = root.querySelectorAll('[data-sm-cascade]');
    if (!containers.length) return;

    containers.forEach(function (container) {
      var selector = container.getAttribute('data-sm-cascade') || ':scope > *';
      var nodes;
      try {
        nodes = Array.prototype.slice.call(container.querySelectorAll(selector));
      } catch (e) {
        nodes = Array.prototype.slice.call(container.children);
      }
      var visible = [];
      for (var i = 0; i < nodes.length; i++) {
        if (nodes[i].offsetParent !== null) {
          visible.push(nodes[i]);
          if (visible.length >= 12) break;
        }
      }
      if (!visible.length) return;

      var baseDelay = parseInt(container.getAttribute('data-sm-cascade-delay') || '150', 10);
      visible.forEach(function (el, idx) {
        var d = baseDelay + idx * 20;
        el.style.setProperty('--sm-row-delay', d + 'ms');
        el.classList.add('sm-item-in');
        setTimeout(function () {
          el.classList.remove('sm-item-in');
          el.style.removeProperty('--sm-row-delay');
        }, d + 300);
      });
    });
  }

  // --------------------------------------------------------------------------
  // 4. Smooth HTMX OOB Delta Tweening (Radial Rings + Hatched Bars)
  // --------------------------------------------------------------------------
  function animateOobSwap(target) {
    if (!target || prefersReduced()) return;

    target.querySelectorAll('.dw-dark-ring-wrap[data-sm-ring-pct]').forEach(function (wrap, idx) {
      var key = getRingKey(wrap, idx);
      var nextPct = parseFloat(wrap.getAttribute('data-sm-ring-pct'));
      var prevPct = state.ringPcts[key];
      var arc = wrap.querySelector('.dw-ring-arc');
      if (!isNaN(nextPct) && arc && prevPct !== undefined && prevPct !== nextPct) {
        var prevOffset = CIRC * (1 - clamp01(prevPct / 100));
        var nextOffset = CIRC * (1 - clamp01(nextPct / 100));
        arc.style.transition = 'none';
        arc.style.strokeDashoffset = prevOffset.toFixed(2);
        void arc.getBoundingClientRect();
        arc.style.transition = '';
        arc.style.strokeDashoffset = nextOffset.toFixed(2);
      }
      if (!isNaN(nextPct)) state.ringPcts[key] = nextPct;
    });

    target.querySelectorAll('.dw-hatch-fill[data-sm-width]').forEach(function (fill, idx) {
      var host = fill.closest('[id]');
      var key = (host ? host.id : 'hatch') + ':' + idx;
      var nextW = parseFloat(fill.getAttribute('data-sm-width'));
      var prevW = state.hatchPcts[key];
      if (!isNaN(nextW) && prevW !== undefined && prevW !== nextW) {
        fill.style.transition = 'none';
        fill.style.width = prevW + '%';
        void fill.offsetWidth;
        fill.style.transition = '';
        fill.style.width = nextW + '%';
      }
      if (!isNaN(nextW)) state.hatchPcts[key] = nextW;
    });
  }

  // --------------------------------------------------------------------------
  // 5. Universal Mount Entrypoint (Idempotent across Load & HTMX Swaps)
  // --------------------------------------------------------------------------
  function mount() {
    // Pages with bespoke engines manage themselves
    if (document.querySelector('.bento-page[data-sm-dashboard="1"], .bento-page[data-sm-checklist="1"]')) {
      teardown();
      state.lastPathname = window.location.pathname;
      return;
    }

    var root = document.querySelector('[data-sm-page]');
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
      snapshotMetrics(root);
      setupCardReveals(root, isSamePath);
      runClockAnimations(root, isSamePath);
      runCascades(root, isSamePath);
    });
  }

  if (!window.__rangkaiShowcaseCoreBound) {
    window.__rangkaiShowcaseCoreBound = true;

    document.body.addEventListener('htmx:afterSwap', function () {
      mount();
    });

    document.body.addEventListener('htmx:oobAfterSwap', function (evt) {
      var target = evt.detail && evt.detail.target;
      if (target) animateOobSwap(target);
    });
  }

  window.RangkaiShowcaseCore = {
    mount: mount,
    teardown: teardown,
    cascade: function (el) {
      if (el) runCascades(el, false);
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', mount, { once: true });
  } else {
    mount();
  }
})();
