/**
 * Rangkai Native-App Fast Navigation Engine
 * -----------------------------------------
 * Makes workspace tab & menu transitions feel instantaneous like a native mobile app:
 *   1. Pointerdown / Hover-Intent Prefetch (~80-150ms head start before click fires)
 *   2. Warm In-Memory Tab Cache + Silent Background SWR (0ms instant swap on revisits)
 *   3. Next-Frame (~16ms) Instant Route-Specific Skeleton on cold routes (zero 420ms wait)
 *   4. Slim HTMX Partial Payload (uses HX-Request + HX-Boosted so Django skips full shell)
 *   5. Automatic Cache Invalidation on every mutation (POST/PUT/PATCH/DELETE)
 */
(function () {
  'use strict';

  if (window.__rangkaiFastNavInit) return;
  window.__rangkaiFastNavInit = true;

  var CACHE_TTL_MS = 90000;        // 90s warm cache (always background-revalidated on revisit)
  var PREFETCH_FRESH_MS = 12000;   // Avoid redundant prefetches within 12s
  var MAX_CACHE_ENTRIES = 10;      // Bounded LRU memory footprint
  var HOVER_DEBOUNCE_MS = 65;      // Desktop hover-intent threshold

  var EXCLUDED_PREFIXES = [
    '/login/', '/logout/', '/register/', '/onboarding/', '/join/', '/redeem/',
    '/landing/', '/untuk-wo/', '/direktori/', '/checkout/', '/switch-workspace/', '/exit-workspace/',
    '/admin/', '/password-reset/', '/privasi/', '/syarat-ketentuan/', '/kebijakan-refund/',
    '/static/', '/media/'
  ];
  var EXCLUDED_SUBSTRINGS = ['/export', '/pdf', '/print', '/download'];

  var tabCache = new Map();
  var inflightFetches = new Map();
  var loadedScripts = new Set();
  var navSeq = 0;
  var hoverTimer = null;
  var loaderBarTimer = null;
  var lastRouteKey = window.location.pathname + window.location.search;

  // Record already-loaded external scripts on initial full page load
  function scanLoadedScripts() {
    document.querySelectorAll('script[src]').forEach(function (s) {
      try {
        var u = new URL(s.getAttribute('src'), window.location.origin);
        loadedScripts.add(u.pathname);
      } catch (_) { }
    });
  }
  scanLoadedScripts();

  // Fast non-cryptographic hash (FNV-1a 32-bit) to detect unchanged SWR responses with zero overhead
  function fastHash(str) {
    var h = 0x811c9dc5;
    for (var i = 0; i < str.length; i++) {
      h ^= str.charCodeAt(i);
      h = (h + ((h << 1) + (h << 4) + (h << 7) + (h << 8) + (h << 24))) >>> 0;
    }
    return h.toString(36) + ':' + str.length;
  }

  function resolveSkeletonMeta(urlPath) {
    var p = String(urlPath || '').split('?')[0].split('#')[0];
    if (p.indexOf('/savings/') !== -1) return { key: 'savings', crumb: 'Tabungan Bersama' };
    if (p.indexOf('/budgets/') !== -1) return { key: 'budgets', crumb: 'Anggaran & Kas' };
    if (p.indexOf('/vendors/explore/') !== -1) return { key: 'vendors', crumb: 'Direktori Vendor' };
    if (p.indexOf('/vendors/') !== -1) return { key: 'vendors', crumb: 'Vendor' };
    if (p.indexOf('/details/') !== -1) return { key: 'details', crumb: 'Berkas & Seserahan' };
    if (p.indexOf('/checklist/') !== -1) return { key: 'checklist', crumb: 'Timeline & Tugas' };
    if (p.indexOf('/guests/') !== -1) return { key: 'guests', crumb: 'Tamu & Katering' };
    if (p.indexOf('/operations/') !== -1) return { key: 'operations', crumb: 'Logistik Hari-H' };
    if (p.indexOf('/settings/') !== -1) return { key: 'settings', crumb: 'Pengaturan' };
    if (p.indexOf('/guide/') !== -1) return { key: 'guide', crumb: 'Panduan' };
    if (p.indexOf('/wo/') !== -1) return { key: 'portal', crumb: 'Portal WO', portalTitle: 'Portal WO Manager' };
    if (p.indexOf('/platform-admin/') !== -1) return { key: 'portal', crumb: 'Admin Console', portalTitle: 'Platform Admin Console' };
    return { key: 'dashboard', crumb: 'Ringkasan' };
  }

  function isExcludedPath(pathname) {
    if (!pathname) return true;
    for (var i = 0; i < EXCLUDED_PREFIXES.length; i++) {
      if (pathname.indexOf(EXCLUDED_PREFIXES[i]) === 0) return true;
    }
    for (var j = 0; j < EXCLUDED_SUBSTRINGS.length; j++) {
      if (pathname.indexOf(EXCLUDED_SUBSTRINGS[j]) !== -1) return true;
    }
    return false;
  }

  function getEligibleLinkAndKey(target) {
    if (!target || !target.closest) return null;
    var link = target.closest('a[href]');
    if (!link) return null;

    // Must belong to a main-content boosted nav container
    var inMainNav = Boolean(
      link.closest('.bottom-nav[data-slot="bottom-nav"]')
      || link.closest('.sidebar-nav')
      || link.closest('.ui-rail-flyout')
      || link.closest('[hx-boost="true"][hx-target=".main-content"]')
    );
    if (!inMainNav) return null;

    // Respect opt-outs and non-main targets
    if (link.closest('[hx-boost="false"]')) return null;
    if (link.hasAttribute('download')) return null;
    var targetAttr = link.getAttribute('target');
    if (targetAttr && targetAttr !== '_self') return null;
    if (
      link.hasAttribute('hx-post')
      || link.hasAttribute('hx-put')
      || link.hasAttribute('hx-patch')
      || link.hasAttribute('hx-delete')
    ) return null;

    var ownHxTarget = link.getAttribute('hx-target');
    if (ownHxTarget && ownHxTarget !== '.main-content') return null;

    var rawHref = link.getAttribute('href') || '';
    if (!rawHref || rawHref.charAt(0) === '#' || rawHref.indexOf('javascript:') === 0 || rawHref.indexOf('mailto:') === 0 || rawHref.indexOf('tel:') === 0) {
      return null;
    }

    var parsed;
    try {
      parsed = new URL(rawHref, window.location.origin);
    } catch (_) {
      return null;
    }
    if (parsed.origin !== window.location.origin) return null;
    if (isExcludedPath(parsed.pathname)) return null;

    return {
      link: link,
      key: parsed.pathname + parsed.search,
      pathname: parsed.pathname,
      hash: parsed.hash || ''
    };
  }

  function getCurrentKey() {
    return window.location.pathname + window.location.search;
  }

  function setCacheEntry(key, entry) {
    if (tabCache.has(key)) tabCache.delete(key);
    tabCache.set(key, entry);
    while (tabCache.size > MAX_CACHE_ENTRIES) {
      var oldest = tabCache.keys().next().value;
      tabCache.delete(oldest);
    }
  }

  function getWarmCache(key) {
    var entry = tabCache.get(key);
    if (!entry) return null;
    if (Date.now() - entry.ts > CACHE_TTL_MS) {
      tabCache.delete(key);
      return null;
    }
    return entry;
  }

  function clearCache() {
    tabCache.clear();
    inflightFetches.clear();
  }

  function startTopBar() {
    var el = document.getElementById('htmx-global-loader');
    if (!el) return;
    clearTimeout(loaderBarTimer);
    el.style.opacity = '1';
    el.style.width = '38%';
    loaderBarTimer = setTimeout(function () {
      if (el) el.style.width = '80%';
    }, 180);
  }

  function stopTopBar() {
    var el = document.getElementById('htmx-global-loader');
    if (!el) return;
    clearTimeout(loaderBarTimer);
    el.style.width = '100%';
    setTimeout(function () {
      if (el) {
        el.style.opacity = '0';
        setTimeout(function () {
          if (el && el.style.opacity === '0') el.style.width = '0%';
        }, 200);
      }
    }, 90);
  }

  function showInstantSkeleton(key) {
    var inset = document.getElementById('wp-sidebar-inset');
    var skelRoot = document.getElementById('wp-page-skeleton');
    if (!inset || !skelRoot) return;
    var meta = resolveSkeletonMeta(key);
    skelRoot.querySelectorAll('.wp-skel-view').forEach(function (v) {
      v.classList.toggle('is-visible', v.getAttribute('data-skel-view') === meta.key);
    });
    var crumbEl = document.getElementById('wp-skel-breadcrumb');
    if (crumbEl) crumbEl.textContent = meta.crumb;
    if (meta.portalTitle) {
      var pTitle = document.getElementById('wp-skel-portal-title');
      if (pTitle) pTitle.textContent = meta.portalTitle;
    }
    inset.classList.remove('is-nav-pending');
    inset.classList.add('is-nav-loading');
  }

  function hideSkeleton() {
    var inset = document.getElementById('wp-sidebar-inset');
    if (!inset) return;
    inset.classList.remove('is-nav-pending');
    inset.classList.remove('is-nav-loading');
  }

  function syncNavChromeForPath(key, triggerEl) {
    document.body.classList.remove('kbd-open');

    window.dispatchEvent(new Event('close-drawer'));

    var targetPath = String(key || '').split('?')[0];

    // Sync bottom-nav active tab immediately
    var bNav = document.querySelector('.bottom-nav[data-slot="bottom-nav"]');
    if (bNav) {
      var bLinks = Array.from(bNav.querySelectorAll('a[href]'));
      var matchedBottom = null;
      if (triggerEl && triggerEl.closest && triggerEl.closest('.bottom-nav[data-slot="bottom-nav"]')) {
        matchedBottom = triggerEl;
      } else {
        for (var i = 0; i < bLinks.length; i++) {
          var href = bLinks[i].getAttribute('href') || '';
          if (href === targetPath || (href !== '/' && href !== '/dashboard/' && targetPath.indexOf(href) === 0)) {
            matchedBottom = bLinks[i];
            break;
          }
        }
        if (!matchedBottom && (targetPath === '/' || targetPath === '/dashboard/')) {
          matchedBottom = bNav.querySelector('a[href="/"]') || bNav.querySelector('a[href="/dashboard/"]');
        }
      }
      bLinks.forEach(function (a) { a.classList.toggle('active', a === matchedBottom); });
      if (typeof window.syncBottomNavBulge === 'function') {
        window.syncBottomNavBulge(true);
      }
    }

    // Sync sidebar active link immediately
    var sLinks = Array.from(document.querySelectorAll('.sidebar-nav a[href]'));
    if (sLinks.length) {
      var sorted = sLinks.slice().sort(function (a, b) {
        return (b.getAttribute('href') || '').length - (a.getAttribute('href') || '').length;
      });
      var matchedSide = null;
      for (var j = 0; j < sorted.length; j++) {
        var sh = sorted[j].getAttribute('href') || '';
        if (sh === targetPath || (sh !== '/' && sh !== '/dashboard/' && targetPath.indexOf(sh) === 0)) {
          matchedSide = sorted[j];
          break;
        }
      }
      if (!matchedSide && (targetPath === '/' || targetPath === '/dashboard/')) {
        matchedSide = document.querySelector('.sidebar-nav a[href="/"]') || document.querySelector('.sidebar-nav a[href="/dashboard/"]');
      }
      sLinks.forEach(function (a) { a.classList.toggle('active', a === matchedSide); });
      if (typeof window.syncSidebarGlide === 'function') {
        requestAnimationFrame(function () { window.syncSidebarGlide(true); });
      }
    }
  }

  function isUserEditingOrInModal() {
    var ae = document.activeElement;
    if (ae && ae !== document.body && ae !== document.documentElement) {
      var tag = (ae.tagName || '').toUpperCase();
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || ae.isContentEditable) {
        return true;
      }
    }
    if (document.querySelector('[aria-modal="true"]:not([hidden]), .modal-backdrop.open, .wp-modal.is-open, dialog[open]')) {
      return true;
    }
    return false;
  }

  function fetchSlim(key, options) {
    options = options || {};
    if (!options.force && inflightFetches.has(key)) {
      return inflightFetches.get(key);
    }

    var p = fetch(key, {
      method: 'GET',
      credentials: 'same-origin',
      headers: {
        'HX-Request': 'true',
        'HX-Boosted': 'true',
        'X-Requested-With': 'XMLHttpRequest'
      }
    }).then(function (resp) {
      var hxRedirect = resp.headers.get('HX-Redirect');
      if (hxRedirect) {
        return { redirectUrl: hxRedirect };
      }

      if (resp.redirected && resp.url) {
        try {
          var rUrl = new URL(resp.url, window.location.origin);
          if (rUrl.origin !== window.location.origin || isExcludedPath(rUrl.pathname)) {
            return { redirectUrl: resp.url };
          }
        } catch (_) {
          return { redirectUrl: resp.url };
        }
      }

      if (!resp.ok) {
        var err = new Error('HTTP ' + resp.status);
        err.status = resp.status;
        err.toast = resp.headers.get('X-Rangkai-Toast') || '';
        throw err;
      }

      return resp.text().then(function (html) {
        if (!html || html.indexOf('main-content') === -1) {
          return { redirectUrl: key };
        }
        var doc = new DOMParser().parseFromString(html, 'text/html');
        var mainEl = doc.querySelector('main.main-content');
        if (!mainEl) {
          return { redirectUrl: key };
        }
        var titleEl = doc.querySelector('title');
        var title = titleEl ? titleEl.textContent.trim() : document.title;
        var mainHtml = mainEl.outerHTML;
        var entry = {
          mainHtml: mainHtml,
          title: title,
          rawHash: fastHash(mainHtml),
          ts: Date.now()
        };
        setCacheEntry(key, entry);
        return entry;
      });
    }).finally(function () {
      if (inflightFetches.get(key) === p) {
        inflightFetches.delete(key);
      }
    });

    inflightFetches.set(key, p);
    return p;
  }

  function executeSwappedScripts(container) {
    var scripts = Array.from(container.querySelectorAll('script'));
    scripts.forEach(function (oldScript) {
      var type = (oldScript.getAttribute('type') || '').trim().toLowerCase();
      if (type && type !== 'text/javascript' && type !== 'application/javascript' && type !== 'module') {
        // Keep application/json (json_script) data islands untouched
        return;
      }

      var srcAttr = oldScript.getAttribute('src');
      if (srcAttr) {
        var normPath = srcAttr;
        try {
          normPath = new URL(srcAttr, window.location.origin).pathname;
        } catch (_) { }
        if (loadedScripts.has(normPath)) {
          // Already loaded globally; its htmx:afterSwap listener will mount the new DOM
          oldScript.remove();
          return;
        }
        loadedScripts.add(normPath);
      }

      var fresh = document.createElement('script');
      for (var i = 0; i < oldScript.attributes.length; i++) {
        var attr = oldScript.attributes[i];
        fresh.setAttribute(attr.name, attr.value);
      }
      if (!srcAttr) {
        fresh.textContent = oldScript.textContent;
      }
      oldScript.parentNode.replaceChild(fresh, oldScript);
    });
  }

  function applySwap(entry, key, opts) {
    opts = opts || {};
    var currentMain = document.querySelector('main.main-content');
    if (!currentMain) {
      window.location.href = key;
      return;
    }

    var tpl = document.createElement('template');
    tpl.innerHTML = entry.mainHtml.trim();
    var newMain = tpl.content.firstElementChild;
    if (!newMain) {
      window.location.href = key;
      return;
    }

    // Update browser history & title BEFORE scripts run so window.location.pathname is accurate
    if (opts.pushHistory) {
      var fullUrl = key + (opts.hash || '');
      if (fullUrl !== window.location.pathname + window.location.search + window.location.hash) {
        window.history.pushState(
          { rangkaiFastNav: true, url: key },
          entry.title || document.title,
          fullUrl
        );
      }
    }
    if (entry.title) {
      document.title = entry.title;
    }

    // Hide skeleton & swap DOM
    hideSkeleton();
    currentMain.replaceWith(newMain);

    // Scroll handling
    if (opts.preserveScroll !== undefined) {
      window.scrollTo(0, opts.preserveScroll);
    } else if (opts.scrollTop !== false) {
      try {
        window.scrollTo({ top: 0, behavior: 'instant' });
      } catch (_) {
        window.scrollTo(0, 0);
      }
    }

    // Subtle crisp reveal animation on cold swaps
    if (opts.animateReveal) {
      newMain.classList.add('is-just-swapped');
      setTimeout(function () { newMain.classList.remove('is-just-swapped'); }, 170);
    }

    // Process HTMX attributes inside the new main-content
    if (window.htmx && typeof window.htmx.process === 'function') {
      try {
        window.htmx.process(newMain);
      } catch (e) {
        console.warn('[FastNav] htmx.process:', e);
      }
    }

    // Execute inline/new external scripts cleanly
    executeSwappedScripts(newMain);

    // Emit standard HTMX lifecycle events so Alpine, Lucide, Sankey, Showcase Motion, Tutorial, Sidebar & BottomNav all stay 100% synced
    var detail = {
      target: newMain,
      elt: opts.triggerEl || newMain,
      pathInfo: { requestPath: key },
      rangkaiFastNav: true
    };
    if (opts.pushHistory) {
      document.body.dispatchEvent(new CustomEvent('htmx:pushedIntoHistory', { bubbles: true, detail: detail }));
    }
    document.body.dispatchEvent(new CustomEvent('htmx:afterSwap', { bubbles: true, detail: detail }));
    requestAnimationFrame(function () {
      document.body.dispatchEvent(new CustomEvent('htmx:afterSettle', { bubbles: true, detail: detail }));
    });
  }

  function handleNavError(err) {
    stopTopBar();
    hideSkeleton();
    syncNavChromeForPath(getCurrentKey(), null);
    if (typeof window.showWpToast === 'function') {
      if (err && err.status === 403) {
        window.showWpToast(err.toast || 'Akses terbatas untuk peran akun Anda.', 'error');
      } else if (err && err.status === 404) {
        window.showWpToast('Halaman tidak ditemukan. Muat ulang halaman untuk menyinkronkan.', 'error');
      } else if (err && err.status) {
        window.showWpToast('Gagal memuat halaman (kode ' + err.status + '). Silakan coba lagi.', 'error');
      } else {
        window.showWpToast('Koneksi terputus. Periksa jaringan internet Anda lalu coba lagi.', 'error');
      }
    }
  }

  function navigate(key, opts) {
    opts = opts || {};
    var mySeq = ++navSeq;

    syncNavChromeForPath(key, opts.triggerEl);

    var cached = getWarmCache(key);
    if (cached && !opts.bypassCache) {
      // 0ms INSTANT SWAP from warm cache!
      applySwap(cached, key, {
        pushHistory: opts.pushHistory !== false,
        hash: opts.hash || '',
        triggerEl: opts.triggerEl,
        scrollTop: opts.scrollTop !== false,
        animateReveal: false
      });

      // Silent background Stale-While-Revalidate refresh
      fetchSlim(key, { force: true }).then(function (fresh) {
        if (!fresh) return;
        if (fresh.redirectUrl) {
          if (mySeq === navSeq) window.location.href = fresh.redirectUrl;
          return;
        }
        // Only patch DOM if data actually changed AND user is still on this route & idle
        if (mySeq === navSeq && fresh.rawHash !== cached.rawHash && !isUserEditingOrInModal()) {
          applySwap(fresh, key, {
            pushHistory: false,
            triggerEl: null,
            preserveScroll: window.scrollY,
            animateReveal: false
          });
        }
      }).catch(function () {
        // Silent fail on background SWR; cached view stays intact
      });
      return;
    }

    // COLD ROUTE: reuse in-flight pointerdown/hover prefetch or kick off slim fetch
    var resolved = false;
    var promise = fetchSlim(key);
    startTopBar();

    // Next animation frame (~16ms): instant route-specific skeleton (no 420ms sluggish wait!)
    // Gives bottom-nav Liquid Gel Glide a clean uninterrupted first GPU frame
    requestAnimationFrame(function () {
      if (resolved || mySeq !== navSeq) return;
      showInstantSkeleton(key);
      try {
        window.scrollTo({ top: 0, behavior: 'instant' });
      } catch (_) {
        window.scrollTo(0, 0);
      }
    });

    promise.then(function (entry) {
      resolved = true;
      if (mySeq !== navSeq) return;
      stopTopBar();
      if (!entry || entry.redirectUrl) {
        window.location.href = (entry && entry.redirectUrl) || key;
        return;
      }
      applySwap(entry, key, {
        pushHistory: opts.pushHistory !== false,
        hash: opts.hash || '',
        triggerEl: opts.triggerEl,
        scrollTop: opts.scrollTop !== false,
        animateReveal: true
      });
    }).catch(function (err) {
      resolved = true;
      if (mySeq !== navSeq) return;
      handleNavError(err);
    });
  }

  function prefetch(key) {
    if (!key || key === getCurrentKey()) return;
    var existing = tabCache.get(key);
    if (existing && (Date.now() - existing.ts < PREFETCH_FRESH_MS)) return;
    if (inflightFetches.has(key)) return;
    fetchSlim(key).catch(function () { /* ignore silent prefetch error */ });
  }

  // 1. Pointerdown prefetch (steals ~80-150ms head start on mobile tap & desktop click!)
  document.addEventListener('pointerdown', function (e) {
    if (e.button && e.button !== 0) return;
    var info = getEligibleLinkAndKey(e.target);
    if (!info) return;
    prefetch(info.key);
  }, { passive: true, capture: true });

  // 2. Desktop hover-intent prefetch (65ms debounce)
  if (window.matchMedia && window.matchMedia('(hover: hover)').matches) {
    document.addEventListener('pointerenter', function (e) {
      var info = getEligibleLinkAndKey(e.target);
      if (!info) return;
      clearTimeout(hoverTimer);
      hoverTimer = setTimeout(function () {
        prefetch(info.key);
      }, HOVER_DEBOUNCE_MS);
    }, { passive: true, capture: true });

    document.addEventListener('pointerleave', function (e) {
      if (e.target && e.target.tagName === 'A') {
        clearTimeout(hoverTimer);
      }
    }, { passive: true, capture: true });
  }

  // 3. Intercept clicks in capture phase (before HTMX) for instant native-app transitions
  document.addEventListener('click', function (e) {
    if (e.defaultPrevented) return;
    if (e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;

    var info = getEligibleLinkAndKey(e.target);
    if (!info) return;

    // Tapping current active route: smooth scroll to top without reload
    if (info.key === getCurrentKey() && !info.hash) {
      e.preventDefault();
      e.stopImmediatePropagation();
      window.scrollTo({ top: 0, behavior: 'smooth' });
      syncNavChromeForPath(info.key, info.link);
      return;
    }

    e.preventDefault();
    e.stopImmediatePropagation();
    lastRouteKey = info.key;
    navigate(info.key, {
      triggerEl: info.link,
      pushHistory: true,
      hash: info.hash
    });
  }, true);

  // 4. Browser Back / Forward support (strictly ignores same-page #hash jumps and public pages)
  window.addEventListener('popstate', function () {
    if (!document.querySelector('.main-content[data-slot="main-content"]')) {
      return;
    }
    var key = getCurrentKey();
    if (key === lastRouteKey) {
      return;
    }
    lastRouteKey = key;
    if (isExcludedPath(window.location.pathname)) {
      window.location.reload();
      return;
    }
    navigate(key, { pushHistory: false, scrollTop: false });
  });

  // 5. Automatic cache invalidation on ANY mutation so data is never stale
  document.body.addEventListener('htmx:afterRequest', function (evt) {
    var verb = evt && evt.detail && evt.detail.requestConfig && evt.detail.requestConfig.verb;
    if (verb && verb.toLowerCase() !== 'get') {
      clearCache();
    }
  });
  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (form && form.tagName === 'FORM') {
      var method = (form.getAttribute('method') || 'get').toLowerCase();
      if (method !== 'get') clearCache();
    }
  }, true);
  window.addEventListener('rangkai:invalidate-nav-cache', clearCache);

  // Tag initial history entry cleanly
  try {
    window.history.replaceState(
      Object.assign({}, window.history.state || {}, { rangkaiFastNav: true, url: getCurrentKey() }),
      document.title,
      window.location.href
    );
  } catch (_) { }

  // Expose public API for debugging & manual invalidation
  window.RangkaiFastNav = {
    navigate: navigate,
    prefetch: prefetch,
    clearCache: clearCache,
    isCached: function (key) { return Boolean(getWarmCache(key)); },
    cacheSize: function () { return tabCache.size; }
  };
})();
