/* ==========================================================================
   Rangkai.click — Showcase Motion Choreography Engine (Spot A Hero + Spot B Fitur)
   Scoped IIFE, single deterministic clock, horizontal slide stage with queued
   left/right neighbors, IntersectionObserver offscreen pause, touch & keyboard
   navigation, and prefers-reduced-motion support.
   ========================================================================== */
(function () {
  'use strict';

  var prefersReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  function clamp01(v) {
    return v < 0 ? 0 : (v > 1 ? 1 : v);
  }

  // Quintic smootherstep for camera & bar movement: u^3 (10 - 15u + 6u^2)
  function easeCamera(u) {
    var t = clamp01(u);
    return t * t * t * (10 - 15 * t + 6 * t * t);
  }

  // Cubic out for quick UI arrivals: 1 - (1 - u)^3
  function easeOutCubic(u) {
    var t = clamp01(u);
    var inv = 1 - t;
    return 1 - inv * inv * inv;
  }

  function seg(t, t0, dur) {
    if (dur <= 0) return t >= t0 ? 1 : 0;
    return clamp01((t - t0) / dur);
  }

  /* ========================================================================
     SPOT A: HERO CHOREOGRAPHED 4-BEAT SLIDE SHOWCASE (#sm-hero-root)
     ======================================================================== */
  function initHeroShowcase() {
    var root = document.getElementById('sm-hero-root');
    if (!root) return;

    var BEAT_MS = 2650;
    var BEAT_COUNT = 4;
    var stage = root.querySelector('.sm-hero-stage');
    var tabs = Array.prototype.slice.call(root.querySelectorAll('[data-sm-tab]'));
    var scenes = Array.prototype.slice.call(root.querySelectorAll('[data-sm-scene]'));

    var state = {
      beat: 0,
      beatElapsed: 0,
      autoPlay: !prefersReduced,
      inView: true,
      lastTs: 0,
      rafId: 0
    };

    // Cached dynamic elements inside each beat
    var b0CityAll = root.querySelector('#sm-b0-city-all');
    var b0CityJkt = root.querySelector('#sm-b0-city-jkt');
    var b0Row1 = root.querySelector('#sm-b0-row-1');
    var b0Btn1 = root.querySelector('#sm-b0-btn-1');
    var b0Count = root.querySelector('#sm-b0-count');
    var b0Ptr = root.querySelector('#sm-b0-ptr');
    var b0Ring = root.querySelector('#sm-b0-ring');

    var b1Bars = [
      { el: root.querySelector('#sm-b1-bar-0'), target: 100, t0: 0.16 },
      { el: root.querySelector('#sm-b1-bar-1'), target: 100, t0: 0.22 },
      { el: root.querySelector('#sm-b1-bar-2'), target: 100, t0: 0.28 },
      { el: root.querySelector('#sm-b1-bar-3'), target: 80,  t0: 0.34 }
    ];
    var b1TotalBar = root.querySelector('#sm-b1-total-bar');
    var b1Score = root.querySelector('#sm-b1-score');
    var b1Status = root.querySelector('#sm-b1-status');
    var b1Strip = root.querySelector('#sm-b1-booked-strip');

    var b2Flows = Array.prototype.slice.call(root.querySelectorAll('[data-sm-flow]'));
    var b2SavBar = root.querySelector('#sm-b2-sav-bar');
    var b2SavVal = root.querySelector('#sm-b2-sav-val');
    var b2SegDots = Array.prototype.slice.call(root.querySelectorAll('#sm-b2-seg-row .sm-seg-dot'));

    var b3ChipAll = root.querySelector('#sm-b3-chip-all');
    var b3ChipYes = root.querySelector('#sm-b3-chip-yes');
    var b3Buffet = root.querySelector('#sm-b3-buffet');
    var b3Stall = root.querySelector('#sm-b3-stall');
    var b3Rows = Array.prototype.slice.call(root.querySelectorAll('[data-sm-rd-row]'));

    var POS_CLASSES = ['is-active', 'is-prev', 'is-next', 'is-far-left', 'is-far-right'];

    function setScenePos(el, posClass) {
      POS_CLASSES.forEach(function (cls) {
        el.classList.remove(cls);
      });
      el.classList.add(posClass);
      el.setAttribute('aria-hidden', posClass === 'is-active' ? 'false' : 'true');
    }

    // Pure deterministic frame renderer: takes (beatIndex, u in [0, 1])
    function renderBeatFrame(beatIdx, u) {
      var t = prefersReduced ? 1 : clamp01(u);

      if (beatIdx === 0) {
        var filterActive = t >= 0.16;
        if (b0CityAll) b0CityAll.classList.toggle('is-active', !filterActive);
        if (b0CityJkt) b0CityJkt.classList.toggle('is-active', filterActive);

        // Pointer glides smoothly onto "+ Shortlist" button, presses (90-140ms), then recedes
        var clicked = t >= 0.45;
        if (b0Row1) b0Row1.classList.toggle('is-selected', clicked);
        if (b0Btn1) {
          b0Btn1.classList.toggle('is-added', clicked);
          b0Btn1.textContent = clicked ? '✓ Di Shortlist' : '+ Shortlist';
        }
        if (b0Count) b0Count.textContent = clicked ? '2' : '1';

        if (b0Ptr && !prefersReduced) {
          var moveU = easeCamera(seg(t, 0.24, 0.19));
          var pressU = seg(t, 0.43, 0.04) * (1 - seg(t, 0.47, 0.05));
          var fadeIn = easeOutCubic(seg(t, 0.20, 0.08));
          var fadeOut = 1 - easeOutCubic(seg(t, 0.70, 0.10));
          var ptrOpacity = clamp01(fadeIn * fadeOut);
          var px = -46 * (1 - moveU);
          var py = 26 * (1 - moveU);
          var sc = 1 - 0.14 * pressU;
          b0Ptr.style.opacity = ptrOpacity.toFixed(3);
          b0Ptr.style.transform = 'translate3d(' + px.toFixed(1) + 'px,' + py.toFixed(1) + 'px,0) scale(' + sc.toFixed(3) + ')';
        } else if (b0Ptr) {
          b0Ptr.style.opacity = '0';
        }

        if (b0Ring && !prefersReduced) {
          var rU = seg(t, 0.44, 0.18);
          var rOp = rU > 0 && rU < 1 ? (1 - rU) * 0.85 : 0;
          var rSc = 0.45 + rU * 1.35;
          b0Ring.style.opacity = rOp.toFixed(3);
          b0Ring.style.transform = 'scale(' + rSc.toFixed(3) + ')';
        }
      } else if (beatIdx === 1) {
        // 4 staggered diagonal-hatched bars + ticking score 64 -> 96 + Booked lock
        b1Bars.forEach(function (b) {
          if (!b.el) return;
          var w = 18 + easeCamera(seg(t, b.t0, 0.24)) * (b.target - 18);
          b.el.style.width = w.toFixed(1) + '%';
        });
        var scU = easeCamera(seg(t, 0.16, 0.36));
        var scoreVal = Math.round(64 + (96 - 64) * scU);
        if (b1Score) b1Score.textContent = String(scoreVal);
        if (b1TotalBar) b1TotalBar.style.width = scoreVal + '%';

        var locked = t >= 0.58;
        if (b1Status) {
          b1Status.classList.toggle('is-booked', locked);
          b1Status.textContent = locked ? '● Booked' : '● Shortlist';
        }
        if (b1Strip) {
          b1Strip.classList.toggle('is-open', locked);
        }
      } else if (beatIdx === 2) {
        // Staggered Sankey ribbons + Tabungan Privat live progress (composed resting frame at u=0)
        b2Flows.forEach(function (flow, idx) {
          var fU = easeCamera(seg(t, 0.12 + idx * 0.08, 0.24));
          flow.style.opacity = (0.38 + 0.62 * fU).toFixed(3);
          flow.style.transform = 'scaleX(' + (0.46 + 0.54 * fU).toFixed(3) + ')';
        });
        var savU = easeCamera(seg(t, 0.14, 0.36));
        if (b2SavBar) b2SavBar.style.width = (22 + savU * 47).toFixed(1) + '%';
        if (b2SegDots.length) {
          var filledCount = Math.round(2 + savU * 5);
          b2SegDots.forEach(function (dot, i) {
            dot.classList.toggle('is-filled', i < filledCount);
          });
        }
        if (b2SavVal) {
          var jt = (42.0 + 82.5 * savU).toFixed(1).replace('.', ',');
          b2SavVal.textContent = 'Rp ' + jt + ' jt';
        }
      } else if (beatIdx === 3) {
        // RSVP filter -> catering numbers settle -> rundown rows stagger in
        var filterYes = t >= 0.16;
        if (b3ChipAll) b3ChipAll.classList.toggle('is-active', !filterYes);
        if (b3ChipYes) b3ChipYes.classList.toggle('is-active', filterYes);

        var cU = easeCamera(seg(t, 0.18, 0.34));
        if (b3Buffet) b3Buffet.textContent = String(Math.round(310 + (525 - 310) * cU));
        if (b3Stall) b3Stall.textContent = String(Math.round(180 + (320 - 180) * cU));

        b3Rows.forEach(function (row, idx) {
          var rU = easeOutCubic(seg(t, 0.24 + idx * 0.09, 0.22));
          row.style.opacity = (0.42 + 0.58 * rU).toFixed(3);
          row.style.transform = 'translate3d(0,' + ((1 - rU) * 6).toFixed(1) + 'px,0)';
        });
      }
    }

    function syncDotsUI(progress) {
      tabs.forEach(function (tab, i) {
        var active = i === state.beat;
        tab.classList.toggle('is-active', active);
        tab.setAttribute('aria-selected', active ? 'true' : 'false');
        var fill = tab.querySelector('.sm-hero-dot-fill');
        if (fill) {
          var frac = active ? (state.autoPlay ? clamp01(progress) : 1) : 0;
          fill.style.transform = 'scaleX(' + frac.toFixed(3) + ')';
        }
      });
    }

    // Position all 4 scenes in a seamless circular horizontal queue (left <- center -> right)
    // dir: +1 means advancing forward (content slides left), -1 means going backward (content slides right)
    function applyScenePositions(targetBeat, dir, instant) {
      var prevIdx = (targetBeat - 1 + BEAT_COUNT) % BEAT_COUNT;
      var nextIdx = (targetBeat + 1) % BEAT_COUNT;
      var farIdx = (targetBeat + 2) % BEAT_COUNT;
      var farClass = dir >= 0 ? 'is-far-left' : 'is-far-right';

      if (instant || prefersReduced) {
        scenes.forEach(function (sc, i) {
          sc.classList.add('is-no-transition');
          if (i === targetBeat) setScenePos(sc, 'is-active');
          else if (i === prevIdx) setScenePos(sc, 'is-prev');
          else if (i === nextIdx) setScenePos(sc, 'is-next');
          else setScenePos(sc, 'is-far-right');
        });
        if (stage) void stage.offsetWidth;
        scenes.forEach(function (sc) {
          sc.classList.remove('is-no-transition');
        });
        return;
      }

      // Snap any currently invisible card to the proper entry edge before sliding so nothing flies across
      var snapped = [];
      scenes.forEach(function (sc, i) {
        var isHidden = sc.classList.contains('is-far-left') || sc.classList.contains('is-far-right');
        if (!isHidden) return;

        if (dir >= 0 && (i === nextIdx || i === targetBeat)) {
          if (!sc.classList.contains('is-far-right')) {
            sc.classList.add('is-no-transition');
            setScenePos(sc, 'is-far-right');
            snapped.push(sc);
          }
          // Reset upcoming right-side card to ready state while invisible
          renderBeatFrame(i, 0);
        } else if (dir < 0 && (i === prevIdx || i === targetBeat)) {
          if (!sc.classList.contains('is-far-left')) {
            sc.classList.add('is-no-transition');
            setScenePos(sc, 'is-far-left');
            snapped.push(sc);
          }
          renderBeatFrame(i, i === targetBeat ? 0 : 1);
        }
      });

      if (snapped.length && stage) {
        void stage.offsetWidth;
        snapped.forEach(function (sc) {
          sc.classList.remove('is-no-transition');
        });
      }

      scenes.forEach(function (sc, i) {
        if (i === targetBeat) setScenePos(sc, 'is-active');
        else if (i === prevIdx) setScenePos(sc, 'is-prev');
        else if (i === nextIdx) setScenePos(sc, 'is-next');
        else if (i === farIdx) setScenePos(sc, farClass);
      });
    }

    function goToBeat(idx, forcedDir) {
      var target = ((idx % BEAT_COUNT) + BEAT_COUNT) % BEAT_COUNT;
      if (target === state.beat && forcedDir === undefined) {
        state.beatElapsed = 0;
        renderBeatFrame(state.beat, prefersReduced ? 1 : 0);
        syncDotsUI(0);
        ensureLoop();
        return;
      }

      var dir = forcedDir;
      if (dir === undefined) {
        var fwd = (target - state.beat + BEAT_COUNT) % BEAT_COUNT;
        var bwd = (state.beat - target + BEAT_COUNT) % BEAT_COUNT;
        dir = fwd <= bwd ? 1 : -1;
      }

      state.beat = target;
      state.beatElapsed = 0;
      applyScenePositions(state.beat, dir, false);
      renderBeatFrame(state.beat, prefersReduced ? 1 : 0);
      syncDotsUI(0);
      ensureLoop();
    }

    function tick(ts) {
      if (!state.lastTs) state.lastTs = ts;
      var dt = Math.min(80, ts - state.lastTs);
      state.lastTs = ts;

      if (state.inView && state.autoPlay) {
        state.beatElapsed += dt;
        var u = clamp01(state.beatElapsed / BEAT_MS);
        renderBeatFrame(state.beat, u);
        syncDotsUI(u);

        if (state.beatElapsed >= BEAT_MS) {
          // Settle outgoing card cleanly at its completed frame before sliding left
          renderBeatFrame(state.beat, 1);
          var nextBeat = (state.beat + 1) % BEAT_COUNT;
          state.beat = nextBeat;
          state.beatElapsed = 0;
          applyScenePositions(nextBeat, 1, false);
          renderBeatFrame(nextBeat, 0);
          syncDotsUI(0);
        }
        state.rafId = window.requestAnimationFrame(tick);
      } else {
        state.rafId = 0;
        state.lastTs = 0;
      }
    }

    function ensureLoop() {
      if (prefersReduced) {
        renderBeatFrame(state.beat, 1);
        syncDotsUI(1);
        return;
      }
      if (!state.rafId && state.inView && state.autoPlay) {
        state.lastTs = 0;
        state.rafId = window.requestAnimationFrame(tick);
      }
    }

    // Minimalist dot legend clicks & keyboard navigation
    tabs.forEach(function (tab, i) {
      tab.addEventListener('click', function () {
        goToBeat(i);
      });
      tab.addEventListener('keydown', function (evt) {
        if (evt.key === 'ArrowRight') {
          evt.preventDefault();
          var next = (i + 1) % BEAT_COUNT;
          tabs[next].focus();
          goToBeat(next, 1);
        } else if (evt.key === 'ArrowLeft') {
          evt.preventDefault();
          var prev = (i - 1 + BEAT_COUNT) % BEAT_COUNT;
          tabs[prev].focus();
          goToBeat(prev, -1);
        }
      });
    });

    // Clicking queued left/right neighbor cards slides directly to them
    scenes.forEach(function (sc, i) {
      sc.addEventListener('click', function () {
        if (sc.classList.contains('is-next')) {
          goToBeat(i, 1);
        } else if (sc.classList.contains('is-prev')) {
          goToBeat(i, -1);
        }
      });
    });

    // Touch swipe support on the Hero stage
    if (stage) {
      var touchStartX = 0;
      var touchStartY = 0;
      stage.addEventListener('touchstart', function (evt) {
        if (!evt.changedTouches || !evt.changedTouches.length) return;
        touchStartX = evt.changedTouches[0].clientX;
        touchStartY = evt.changedTouches[0].clientY;
      }, { passive: true });
      stage.addEventListener('touchend', function (evt) {
        if (!evt.changedTouches || !evt.changedTouches.length) return;
        var dx = evt.changedTouches[0].clientX - touchStartX;
        var dy = evt.changedTouches[0].clientY - touchStartY;
        if (Math.abs(dx) > 42 && Math.abs(dx) > Math.abs(dy) * 1.2) {
          if (dx < 0) {
            goToBeat((state.beat + 1) % BEAT_COUNT, 1);
          } else {
            goToBeat((state.beat - 1 + BEAT_COUNT) % BEAT_COUNT, -1);
          }
        }
      }, { passive: true });
    }

    if ('IntersectionObserver' in window) {
      var io = new IntersectionObserver(function (entries) {
        var visible = entries.some(function (e) { return e.isIntersecting; });
        state.inView = visible;
        if (visible) {
          ensureLoop();
        }
      }, { threshold: 0.15 });
      io.observe(root);
    }

    // Immediate readable initial state across all queued scenes
    renderBeatFrame(1, prefersReduced ? 1 : 0);
    renderBeatFrame(2, prefersReduced ? 1 : 0);
    renderBeatFrame(3, 1);
    applyScenePositions(0, 1, true);
    renderBeatFrame(0, prefersReduced ? 1 : 0.12);
    syncDotsUI(0);
    ensureLoop();
  }

  /* ========================================================================
     SPOT B: #FITUR CHOREOGRAPHED REAL-SCREEN SHOWCASE (Auto-Play & Manual)
     ======================================================================== */
  function initFiturShowcase() {
    var root = document.getElementById('sm-fitur-showcase');
    if (!root) return;

    var SLIDE_MS = 5200;
    var inView = false;
    var autoPlay = !prefersReduced;
    var elapsed = 0;
    var lastTs = 0;
    var rafId = 0;

    function getAlpineScope() {
      var pageEl = document.querySelector('.lp-page');
      if (pageEl && window.Alpine && typeof window.Alpine.$data === 'function') {
        try { return window.Alpine.$data(pageEl); } catch (e) {}
      }
      if (pageEl && pageEl._x_dataStack && pageEl._x_dataStack.length) {
        return pageEl._x_dataStack[0];
      }
      return null;
    }

    function updateProgressBar(u) {
      root.style.setProperty('--sm-fitur-progress', clamp01(u).toFixed(3));
    }

    function step(ts) {
      if (!lastTs) lastTs = ts;
      var dt = Math.min(80, ts - lastTs);
      lastTs = ts;

      if (inView && autoPlay) {
        elapsed += dt;
        var u = clamp01(elapsed / SLIDE_MS);
        updateProgressBar(u);
        if (elapsed >= SLIDE_MS) {
          elapsed = 0;
          var scope = getAlpineScope();
          if (scope && typeof scope.nextShot === 'function') {
            scope.nextShot();
          }
        }
        rafId = window.requestAnimationFrame(step);
      } else {
        rafId = 0;
        lastTs = 0;
      }
    }

    function ensureLoop() {
      if (prefersReduced) {
        autoPlay = false;
        updateProgressBar(1);
        return;
      }
      if (!rafId && inView && autoPlay) {
        lastTs = 0;
        rafId = window.requestAnimationFrame(step);
      }
    }

    function pauseForManual() {
      autoPlay = false;
      elapsed = 0;
      updateProgressBar(1);
    }

    root.addEventListener('click', function (evt) {
      if (evt.target.closest('[data-sm-fitur-manual]')) {
        pauseForManual();
      }
    });

    root.addEventListener('touchstart', pauseForManual, { passive: true });

    root.addEventListener('keydown', function (evt) {
      var scope = getAlpineScope();
      if (!scope) return;
      if (evt.key === 'ArrowRight') {
        pauseForManual();
        scope.nextShot();
      } else if (evt.key === 'ArrowLeft') {
        pauseForManual();
        scope.prevShot();
      }
    });

    if ('IntersectionObserver' in window) {
      var io = new IntersectionObserver(function (entries) {
        inView = entries.some(function (e) { return e.isIntersecting; });
        if (inView) ensureLoop();
      }, { threshold: 0.25 });
      io.observe(root);
    }

    updateProgressBar(autoPlay ? 0 : 1);
  }

  document.addEventListener('DOMContentLoaded', function () {
    initHeroShowcase();
    initFiturShowcase();
  });
})();
