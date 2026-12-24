"""
Lightweight Progressive Web App (PWA) endpoints for Rangkai.click:
- /manifest.webmanifest
- /sw.js (multi-tenant safe: caches ONLY static assets + offline fallback, never private HTML/API)
- /offline/
"""
import json
from django.http import HttpResponse
from django.shortcuts import render
from django.templatetags.static import static


def pwa_manifest(request):
    manifest = {
        'id': '/?source=pwa',
        'name': 'Rangkai.click — Wedding Planner',
        'short_name': 'Rangkai',
        'description': 'Workspace persiapan nikah terpadu untuk pasangan dan WO di Indonesia.',
        'start_url': '/?source=pwa',
        'scope': '/',
        'display': 'standalone',
        'orientation': 'portrait-primary',
        'background_color': '#F5F7F6',
        'theme_color': '#F5F7F6',
        'lang': 'id',
        'categories': ['lifestyle', 'productivity'],
        'icons': [
            {
                'src': static('img/pwa/icon-192.png') + '?v=3',
                'sizes': '192x192',
                'type': 'image/png',
                'purpose': 'any',
            },
            {
                'src': static('img/pwa/icon-512.png') + '?v=3',
                'sizes': '512x512',
                'type': 'image/png',
                'purpose': 'any',
            },
            {
                'src': static('img/pwa/icon-maskable-512.png') + '?v=3',
                'sizes': '512x512',
                'type': 'image/png',
                'purpose': 'maskable',
            },
        ],
        'shortcuts': [
            {
                'name': 'Direktori Vendor',
                'short_name': 'Direktori',
                'url': '/vendors/directory/',
                'icons': [{'src': static('img/pwa/icon-192.png') + '?v=3', 'sizes': '192x192', 'type': 'image/png'}],
            },
            {
                'name': 'Anggaran & Kas',
                'short_name': 'Anggaran',
                'url': '/budgets/',
                'icons': [{'src': static('img/pwa/icon-192.png') + '?v=3', 'sizes': '192x192', 'type': 'image/png'}],
            },
            {
                'name': 'Daftar Tugas',
                'short_name': 'Tugas',
                'url': '/checklist/',
                'icons': [{'src': static('img/pwa/icon-192.png') + '?v=3', 'sizes': '192x192', 'type': 'image/png'}],
            },
        ],
    }
    resp = HttpResponse(
        json.dumps(manifest, ensure_ascii=False, indent=2),
        content_type='application/manifest+json; charset=utf-8',
    )
    resp['Cache-Control'] = 'no-cache, must-revalidate'
    return resp


def pwa_service_worker(request):
    precache_urls = [
        '/offline/',
        static('img/logo.svg'),
        static('img/pwa/icon-192.png') + '?v=3',
    ]
    precache_json = json.dumps(precache_urls)

    sw_code = f"""/* Rangkai.click Lightweight PWA Service Worker (Multi-Tenant Safe) */
const CACHE_VERSION = 'rangkai-static-v3';
const OFFLINE_URL = '/offline/';
const PRECACHE_URLS = {precache_json};

const CACHEABLE_CDN_HOSTS = new Set([
  'fonts.googleapis.com',
  'fonts.gstatic.com',
  'unpkg.com',
  'cdn.jsdelivr.net'
]);

self.addEventListener('install', (event) => {{
  event.waitUntil(
    caches.open(CACHE_VERSION)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting())
      .catch(() => self.skipWaiting())
  );
}});

self.addEventListener('activate', (event) => {{
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(
        keys
          .filter((key) => key.startsWith('rangkai-') && key !== CACHE_VERSION)
          .map((key) => caches.delete(key))
      )
    ).then(() => self.clients.claim())
  );
}});

function isCacheableStaticAsset(url) {{
  if (url.origin === self.location.origin) {{
    return url.pathname.startsWith('/static/');
  }}
  return CACHEABLE_CDN_HOSTS.has(url.hostname);
}}

self.addEventListener('fetch', (event) => {{
  const req = event.request;
  if (req.method !== 'GET') return;

  // Never intercept HTMX partial requests (always live server state + CSRF safe)
  if (req.headers.get('HX-Request')) return;

  const url = new URL(req.url);
  if (url.protocol !== 'http:' && url.protocol !== 'https:') return;

  // 1. Static Assets (CSS, JS, Fonts, Images): Stale-While-Revalidate for instant mobile loads
  if (isCacheableStaticAsset(url)) {{
    event.respondWith(
      caches.open(CACHE_VERSION).then(async (cache) => {{
        const cached = await cache.match(req);
        const networkPromise = fetch(req)
          .then((resp) => {{
            if (resp && (resp.status === 200 || resp.type === 'opaque')) {{
              cache.put(req, resp.clone()).catch(() => {{}});
            }}
            return resp;
          }})
          .catch(() => null);
        return cached || networkPromise || Response.error();
      }})
    );
    return;
  }}

  // 2. Top-Level Navigation: Network-First (never cache private workspace HTML), offline fallback only
  if (req.mode === 'navigate') {{
    event.respondWith(
      fetch(req).catch(async () => {{
        const cache = await caches.open(CACHE_VERSION);
        const fallback = await cache.match(OFFLINE_URL);
        return fallback || new Response('Offline — periksa koneksi internet Anda.', {{
          status: 503,
          headers: {{ 'Content-Type': 'text/plain; charset=utf-8' }}
        }});
      }})
    );
  }}
}});
"""
    resp = HttpResponse(sw_code, content_type='application/javascript; charset=utf-8')
    resp['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    resp['Service-Worker-Allowed'] = '/'
    return resp


def pwa_offline(request):
    resp = render(request, 'core/offline.html')
    resp['Cache-Control'] = 'public, max-age=3600'
    return resp
