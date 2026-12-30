"""
Core views: Landing, Checkout (Sumopod QRIS + Dev Simulation), Webhooks, Auth,
WO Portal, Admin Console, Workspace Switcher, Dashboard, Join Workspace,
Settings, and Role-Bound Invitations.
"""
import base64
import json
import logging
from datetime import date, timedelta

from django.shortcuts import render, redirect, get_object_or_404
from django.conf import settings
from django.urls import reverse
from django.http import JsonResponse, HttpResponse, Http404
from django.contrib.auth import login, logout
from django.contrib.auth.models import User
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Sum, Count, Q
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from core.services import sumopod

logger = logging.getLogger(__name__)

from core.models import (
    AccountProfile,
    Wedding,
    WeddingMembership,
    WorkspaceInvitation,
    Order,
    ActivationCode,
    OutreachLead,
    generate_activation_code,
    get_or_create_profile,
    resolve_wo_brand,
)
from core.forms import (
    RegisterForm,
    CheckoutForm,
    WOProjectCreateForm,
    WOBrandingForm,
    WO_ACCENT_SWATCHES,
    LoginForm,
    JoinWorkspaceForm,
    RedeemCodeForm,
    WeddingSettingsForm,
    resolve_invite_code,
)
from core.decorators import (
    workspace_required,
    owner_required,
    couple_only_required,
    wo_portal_required,
    platform_admin_required,
)


PRICING_PLANS = {
    'wedding_owner': {
        'slug': 'wedding_owner',
        'name': 'Paket Wedding Owner',
        'badge': 'Untuk Calon Pengantin',
        'price': 99000,
        'price_display': 'Rp 99.000',
        'original_price_display': 'Rp 149.000',
        'promo_label': 'Early Bird',
        'period': 'sekali bayar sampai hari-H',
        'quota': 1,
        'account_type': 'couple',
        'summary': '1 workspace pernikahan lengkap untuk pasangan bersama keluarga dan tim operasional.',
        'features': [
            '1 Workspace Pernikahan aktif penuh sampai hari-H',
            'Akses penuh Data 5.500+ Vendor di 10 kota (peta interaktif, WA 1-klik & simpan ke shortlist)',
            'Undang 1 Co-Owner (pasangan) dan Crew Operasional tanpa batas',
            'Tabungan Pribadi terkunci khusus pengantin',
            'Budget & Cash-Flow Sankey, Vendor Scoring, Tamu, Checklist & Rundown',
        ],
    },
    'wo_manager': {
        'slug': 'wo_manager',
        'name': 'Paket WO Manager',
        'badge': 'Untuk Wedding Organizer',
        'price': 299000,
        'price_display': 'Rp 299.000',
        'original_price_display': 'Rp 499.000',
        'promo_label': 'Early Bird',
        'period': 'sekali bayar · 10 kredit project (tanpa biaya bulanan)',
        'quota': 10,
        'account_type': 'wo_manager',
        'summary': 'Kelola banyak project pernikahan klien sekaligus dari satu Portal WO berlogo brand sendiri, tanpa tagihan bulanan.',
        'features': [
            '10 Kredit Project pernikahan (aktif penuh sampai hari-H selesai, kredit tidak hangus)',
            'Akses penuh Data 5.500+ Vendor di 10 kota lengkap peta interaktif & kontak WA 1-klik',
            'Whitelabel Portal Klien: logo, nama WO, 12 warna tema, & cetak PDF Rundown berlogo WO',
            'Top-Up kredit tambahan khusus akun WO aktif mulai Rp 29.900/project kapan saja',
            'Portal WO Dashboard, Workspace Switcher instan & arsip project klien tersimpan rapi',
            'Link undangan privat Pengantin berlogo WO (data Tabungan klien tetap privat) & kelola Crew',
        ],
    },
}

# Early Bird WO Top-Up packs (credit per wedding project, never expires, no monthly fee)
# Normal rate anchored to Rp 499.000 / 10 projects = Rp 49.900 / project
WO_TOPUP_PACKS = {
    'slot_1': {
        'key': 'slot_1',
        'name': '+1 Kredit Project',
        'badge': 'Fleksibel',
        'slots': 1,
        'price': 29900,
        'price_display': 'Rp 29.900',
        'original_price_display': 'Rp 49.900',
        'promo_label': 'Promo Early Bird',
        'unit_display': 'Rp 29.900 / project',
        'summary': 'Tambahan 1 kredit pernikahan aktif sampai hari-H. Kredit tidak hangus & tanpa biaya bulanan.',
    },
    'slot_5': {
        'key': 'slot_5',
        'name': '+5 Kredit Project',
        'badge': 'Paling Populer',
        'slots': 5,
        'price': 149000,
        'price_display': 'Rp 149.000',
        'original_price_display': 'Rp 249.000',
        'promo_label': 'Promo Early Bird',
        'unit_display': 'Rp 29.800 / project',
        'summary': 'Ideal untuk musim ramai nikahan, tambah 5 kredit project klien yang bebas dipakai kapan saja.',
    },
    'slot_10': {
        'key': 'slot_10',
        'name': '+10 Kredit Project',
        'badge': 'Skala Agency',
        'slots': 10,
        'price': 299000,
        'price_display': 'Rp 299.000',
        'original_price_display': 'Rp 499.000',
        'promo_label': 'Promo Early Bird',
        'unit_display': 'Rp 29.900 / project',
        'summary': 'Stok 10 kredit project untuk agency WO, aktif penuh sampai hari-H tanpa tagihan bulanan.',
    },
}


DEFAULT_BUDGET_CATEGORIES = [
    {'name': 'Catering & F&B', 'icon': '<i data-lucide="utensils"></i>', 'allocation': {'foodie': 45, 'aesthetic': 30, 'balanced': 38}},
    {'name': 'Venue & Gedung', 'icon': '<i data-lucide="building"></i>', 'allocation': {'foodie': 10, 'aesthetic': 20, 'balanced': 12}},
    {'name': 'Dekorasi', 'icon': '<i data-lucide="sparkles"></i>', 'allocation': {'foodie': 10, 'aesthetic': 15, 'balanced': 10}},
    {'name': 'Attire & MUA', 'icon': '<i data-lucide="scissors"></i>', 'allocation': {'foodie': 10, 'aesthetic': 15, 'balanced': 12}},
    {'name': 'Dokumentasi', 'icon': '<i data-lucide="camera"></i>', 'allocation': {'foodie': 10, 'aesthetic': 10, 'balanced': 10}},
    {'name': 'Entertainment & MC', 'icon': '<i data-lucide="mic"></i>', 'allocation': {'foodie': 3, 'aesthetic': 3, 'balanced': 5}},
    {'name': 'Admin & Legalitas', 'icon': '<i data-lucide="file-text"></i>', 'allocation': {'foodie': 5, 'aesthetic': 3, 'balanced': 5}},
    {'name': 'Seserahan & Cincin', 'icon': '<i data-lucide="gem"></i>', 'allocation': {'foodie': 2, 'aesthetic': 2, 'balanced': 3}},
    {'name': 'Buffer / Darurat', 'icon': '<i data-lucide="shield"></i>', 'allocation': {'foodie': 5, 'aesthetic': 2, 'balanced': 5}},
]

DEFAULT_TASKS = [
    # Persiapan Awal
    {'phase': 'd360', 'category': 'other', 'title': 'Pertemuan keluarga (Perkenalan & Silaturahmi)', 'assignee': 'both', 'is_critical': True},
    {'phase': 'd360', 'category': 'rundown', 'title': 'Menentukan tanggal pernikahan', 'assignee': 'both', 'is_critical': True},
    {'phase': 'd360', 'category': 'other', 'title': 'Menentukan tema & konsep pernikahan', 'assignee': 'both'},
    {'phase': 'd360', 'category': 'rundown', 'title': 'Menentukan tanggal lamaran (jika ada)', 'assignee': 'both'},
    {'phase': 'd360', 'category': 'finance', 'title': 'Menentukan target total budget & skema split-bill', 'assignee': 'both', 'linked_tool': 'Top-Down Allocator', 'is_critical': True},
    {'phase': 'd360', 'category': 'guest', 'title': 'Menentukan estimasi jumlah tamu', 'assignee': 'both'},
    
    # Tempat, Dekorasi, Vendor Utama
    {'phase': 'd360', 'category': 'venue', 'title': 'Survey & booking venue (Akad & Resepsi)', 'assignee': 'both', 'linked_tool': 'Vendor Scoring', 'is_critical': True},
    {'phase': 'd360', 'category': 'vendor', 'title': 'Riset & shortlist vendor Catering', 'assignee': 'both', 'linked_tool': 'Vendor Scoring'},
    {'phase': 'd360', 'category': 'vendor', 'title': 'Riset & shortlist vendor Dekorasi', 'assignee': 'both', 'linked_tool': 'Vendor Scoring'},
    {'phase': 'd360', 'category': 'vendor', 'title': 'Riset & shortlist vendor MUA & Busana', 'assignee': 'bride', 'linked_tool': 'Vendor Scoring'},
    {'phase': 'd360', 'category': 'vendor', 'title': 'Riset & shortlist vendor Dokumentasi (Foto/Video)', 'assignee': 'both', 'linked_tool': 'Vendor Scoring'},
    
    # Administrasi Persiapan Pernikahan
    {'phase': 'd180', 'category': 'legal', 'title': 'Siapkan Surat Pengantar dari RT/RW', 'assignee': 'both'},
    {'phase': 'd180', 'category': 'legal', 'title': 'Siapkan Fotocopy KTP & KK (CPP dan CPW)', 'assignee': 'both'},
    {'phase': 'd180', 'category': 'legal', 'title': 'Siapkan Fotocopy Akta kelahiran & Ijazah (CPP dan CPW)', 'assignee': 'both'},
    {'phase': 'd180', 'category': 'legal', 'title': 'Siapkan Pas Foto 3x2 latar biru 5 lembar (CPP dan CPW)', 'assignee': 'both'},
    {'phase': 'd180', 'category': 'legal', 'title': 'Pengurusan berkas N1-N4 di Kelurahan & Numpang Nikah', 'assignee': 'both', 'is_critical': True},
    {'phase': 'd180', 'category': 'legal', 'title': 'Siapkan Fotocopy KTP Wali Nikah & 2 Orang Saksi', 'assignee': 'both'},
    {'phase': 'd180', 'category': 'legal', 'title': 'Suntik TT / Keterangan Vaksin TT (CPW)', 'assignee': 'bride'},
    {'phase': 'd180', 'category': 'legal', 'title': 'Daftar nikah ke KUA', 'assignee': 'both', 'is_critical': True},
    {'phase': 'd180', 'category': 'legal', 'title': 'Mengikuti bimbingan pra-nikah', 'assignee': 'both'},

    # Mahar, Seserahan & Cincin
    {'phase': 'd180', 'category': 'other', 'title': 'Beli cincin couple / kawin', 'assignee': 'both'},
    {'phase': 'd180', 'category': 'other', 'title': 'Pesan mahar & kotak cincin nikah', 'assignee': 'groom'},
    {'phase': 'd180', 'category': 'other', 'title': 'Beli & hias barang seserahan', 'assignee': 'both'},
    
    # Vendor Lanjutan
    {'phase': 'd180', 'category': 'vendor', 'title': 'Lock DP Katering, MUA, Dekor, dan Dokumentasi', 'assignee': 'both', 'linked_tool': 'Cash Flow Forecaster', 'is_critical': True},
    {'phase': 'd180', 'category': 'vendor', 'title': 'Pesan Baju pengantin akad & resepsi (CPP & CPW)', 'assignee': 'both'},
    {'phase': 'd180', 'category': 'vendor', 'title': 'Fitting baju pengantin & seragam keluarga', 'assignee': 'both'},
    {'phase': 'd180', 'category': 'vendor', 'title': 'Sesi prewedding foto/video', 'assignee': 'both'},
    
    # Undangan, Souvenir, & Tamu
    {'phase': 'd180', 'category': 'logistic', 'title': 'Pesan & cetak buku tamu', 'assignee': 'both'},
    {'phase': 'd180', 'category': 'logistic', 'title': 'Pesan Souvenir pernikahan', 'assignee': 'both'},
    {'phase': 'd90', 'category': 'guest', 'title': 'Finalisasi database tamu & alokasi kuota keluarga', 'assignee': 'both', 'linked_tool': 'Quota Tug-of-War', 'is_critical': True},
    {'phase': 'd90', 'category': 'logistic', 'title': 'Desain & cetak undangan digital/fisik', 'assignee': 'both'},
    {'phase': 'd90', 'category': 'logistic', 'title': 'Kirim undangan fisik & digital', 'assignee': 'both'},
    {'phase': 'd90', 'category': 'logistic', 'title': 'Beli kain seragam keluarga & bridesmaid', 'assignee': 'bride', 'linked_tool': 'Yardage Calculator'},
    
    # Acara & Hiburan
    {'phase': 'd90', 'category': 'vendor', 'title': 'Booking MC, Hiburan (Band/Penyanyi) & Photobooth', 'assignee': 'both'},
    {'phase': 'd90', 'category': 'rundown', 'title': 'Pesan jasa qori / tilawah (jika ada)', 'assignee': 'both'},
    {'phase': 'd90', 'category': 'rundown', 'title': 'Tentukan petugas sambutan dari perwakilan keluarga/tokoh', 'assignee': 'both'},
    {'phase': 'd90', 'category': 'rundown', 'title': 'Persiapan & booking alat Acara Adat (jika ada)', 'assignee': 'family'},

    # Technical Meeting & Persiapan Mendekati Hari H
    {'phase': 'd90', 'category': 'vendor', 'title': 'Technical Meeting tahap 1 dengan semua vendor', 'assignee': 'both'},
    {'phase': 'd30', 'category': 'fb', 'title': 'Finalisasi menu test food & fixasi rasio buffet/stall', 'assignee': 'both', 'linked_tool': 'Catering Simulator', 'is_critical': True},
    {'phase': 'd30', 'category': 'finance', 'title': 'Pelunasan seluruh vendor (H-7 to H-3)', 'assignee': 'both', 'linked_tool': 'Cash-Out Calendar', 'is_critical': True},
    {'phase': 'd30', 'category': 'guest', 'title': 'Final RSVP & konfirmasi kehadiran tamu', 'assignee': 'both'},
    {'phase': 'd30', 'category': 'logistic', 'title': 'Packing logistik souvenir & seserahan', 'assignee': 'family'},
    
    # Panitia & Petugas Hari H
    {'phase': 'd30', 'category': 'rundown', 'title': 'Menyusun susunan panitia keluarga', 'assignee': 'both'},
    {'phase': 'd30', 'category': 'rundown', 'title': 'Menunjuk pengiring pengantin wanita / bridesmaid', 'assignee': 'bride'},
    {'phase': 'd30', 'category': 'rundown', 'title': 'Menunjuk penjaga buku tamu & souvenir', 'assignee': 'family'},
    {'phase': 'd30', 'category': 'finance', 'title': 'Menunjuk penjaga & pemegang kunci kotak amplop', 'assignee': 'family', 'is_critical': True},
    {'phase': 'd30', 'category': 'fb', 'title': 'Menunjuk PIC penjaga makanan/prasmanan keluarga', 'assignee': 'family'},
    {'phase': 'd30', 'category': 'other', 'title': 'Koordinasi Tim Kebersihan & Keamanan (Parkir, dll)', 'assignee': 'both'},
    {'phase': 'd30', 'category': 'logistic', 'title': 'Booking / atur Transportasi Calon Pengantin & Keluarga', 'assignee': 'both'},
    
    # Finalisasi
    {'phase': 'd30', 'category': 'rundown', 'title': 'Briefing / rapat panitia keluarga', 'assignee': 'both', 'is_critical': True},
    {'phase': 'd30', 'category': 'rundown', 'title': 'Final Technical Meeting (TM) & validasi rundown WO', 'assignee': 'both', 'linked_tool': 'Rundown Sanity', 'is_critical': True},
    {'phase': 'd30', 'category': 'logistic', 'title': 'Gladi bersih / rehearsal di venue', 'assignee': 'both'},
    {'phase': 'd30', 'category': 'other', 'title': 'Booking & perawatan kuku (Nail art)', 'assignee': 'bride'},
    {'phase': 'd30', 'category': 'legal', 'title': 'Ajukan izin cuti menikah di tempat kerja', 'assignee': 'both'},
    {'phase': 'd30', 'category': 'other', 'title': 'Jaga kesehatan & konsumsi vitamin', 'assignee': 'both'},

    # Hari H & Pasca Acara
    {'phase': 'dday', 'category': 'asset', 'title': 'Logistik: pastikan semua barang dibawa ke venue', 'assignee': 'family', 'linked_tool': 'Asset Custodian', 'is_critical': True},
    {'phase': 'dday', 'category': 'asset', 'title': 'Serah terima barang berharga ke PIC', 'assignee': 'both', 'linked_tool': 'Asset Custodian', 'is_critical': True},
    {'phase': 'dday', 'category': 'post', 'title': 'Pengembalian kotak seserahan sewa & busana adat', 'assignee': 'family'},
    {'phase': 'dday', 'category': 'post', 'title': 'Rekap amplop / angpao & hitung total', 'assignee': 'both'},
]


def _create_default_data(wedding):
    """Populate default budget categories and task milestones for a new workspace."""
    from finances.models import BudgetCategory
    from operations.models import TaskMilestone
    from guests.models import CateringConfig

    style = wedding.budget_style or 'balanced'

    # Create budget categories
    for i, cat in enumerate(DEFAULT_BUDGET_CATEGORIES):
        BudgetCategory.objects.create(
            wedding=wedding,
            name=cat['name'],
            icon=cat['icon'],
            allocation_percentage=cat['allocation'].get(style, 0),
            sort_order=i,
        )

    # Create default task milestones
    for i, task in enumerate(DEFAULT_TASKS):
        TaskMilestone.objects.create(
            wedding=wedding,
            phase=task['phase'],
            category=task.get('category', 'other'),
            title=task['title'],
            assignee=task.get('assignee', 'both'),
            linked_tool=task.get('linked_tool', ''),
            is_critical=task.get('is_critical', False),
            sort_order=i,
        )

    # Create default catering config
    CateringConfig.objects.create(wedding=wedding)


def _ensure_default_invitations(wedding, created_by=None, include_owner=False):
    """Ensure starter WorkspaceInvitation codes exist for a newly created wedding."""
    if include_owner and not wedding.invitations.filter(role='owner', is_active=True).exists():
        WorkspaceInvitation.objects.create(
            wedding=wedding,
            role='owner',
            max_uses=2,
            created_by=created_by,
        )
    if not include_owner and not wedding.invitations.filter(role='co_owner', is_active=True).exists():
        WorkspaceInvitation.objects.create(
            wedding=wedding,
            role='co_owner',
            max_uses=1,
            created_by=created_by,
        )
    if not wedding.invitations.filter(role='crew', is_active=True).exists():
        WorkspaceInvitation.objects.create(
            wedding=wedding,
            role='crew',
            max_uses=None,
            created_by=created_by,
        )


def _get_landing_directory_showcase():
    """
    Build lightweight, anti-leak vendor directory teaser payload for the landing page.
    Only exposes the top 2 real vendors per (city, category) plus aggregate counts and
    normalized coordinate dots (no raw phone numbers, emails, or hidden rows in DOM/JSON).
    """
    from django.core.cache import cache
    from vendors.models import DirectoryVendor
    from vendors.directory_views import CITY_META, CATEGORY_NAV_LIST, CLICKY_STORE_URL

    def _fmt_id(n):
        return f"{int(n or 0):,}".replace(",", ".")

    def _round_floor(n, step):
        n = int(n or 0)
        return (n // step) * step if n >= step else n

    base_qs = DirectoryVendor.objects.filter(is_active=True)
    total_vendors = base_qs.count()
    cache_key = f"lp_dir_showcase_v6_{total_vendors}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    if total_vendors == 0:
        return {
            'total_vendors': 0,
            'total_vendors_display': '5.500',
            'total_wa': 0,
            'total_wa_display': '4.100',
            'total_pins': 0,
            'total_pins_display': '4.100',
            'city_count': len(CITY_META),
            'cities': [],
            'categories': [{'code': 'all', 'slug': '', 'label': 'Semua Kategori'}] + CATEGORY_NAV_LIST,
            'payload_json': json.dumps({'cities': [], 'categories': []}),
        }

    total_wa = base_qs.filter(wa_digits__startswith='628').count()
    total_pins = base_qs.filter(latitude__isnull=False, longitude__isnull=False).count()

    city_rows = (
        base_qs.values('city_slug', 'city_name')
        .annotate(
            total=Count('id'),
            wa_count=Count('id', filter=Q(wa_digits__startswith='628')),
            pin_count=Count('id', filter=Q(latitude__isnull=False, longitude__isnull=False)),
            venue_count=Count('id', filter=Q(category='venue')),
        )
        .order_by('-total', 'city_name')
    )

    cat_count_rows = (
        base_qs.values('city_slug', 'category')
        .annotate(cnt=Count('id'))
    )
    cat_counts_map = {}
    for cr in cat_count_rows:
        cat_counts_map.setdefault(cr['city_slug'], {})[cr['category']] = cr['cnt']

    # Fetch ordered lightweight tuples once to pick top 2 per (city, category) + pin cloud
    cat_labels = dict(DirectoryVendor.CATEGORY_CHOICES)
    ordered_vendors = list(
        base_qs.order_by('city_slug', 'rank_order', '-rating', '-review_count', 'name')
        .values(
            'city_slug', 'category', 'name', 'subsegment',
            'rating', 'review_count', 'address', 'wa_digits', 'instagram_handle',
            'latitude', 'longitude',
        )
    )

    top_by_city_cat = {}
    top_by_city_all = {}
    raw_coords_by_city = {}

    def _short_area(addr, fallback_city):
        if not addr:
            return fallback_city
        parts = [p.strip() for p in str(addr).split(',') if p.strip()]
        # Skip RT/RW fragments and bare postal codes to pick a clean neighborhood/kecamatan
        for p in parts[1:]:
            pl = p.lower()
            if pl.startswith(('rt.', 'rt ', 'rw.', 'rw ')) or p.replace(' ', '').isdigit():
                continue
            if len(p) <= 38:
                return p
        return parts[0][:38] if parts else fallback_city

    def _serialize_teaser(v, fallback_city):
        return {
            'name': (v['name'] or '').strip()[:46],
            'category': cat_labels.get(v['category'], v['category']),
            'subsegment': (v['subsegment'] or cat_labels.get(v['category'], '')).strip()[:32],
            'rating': float(v['rating']) if v['rating'] is not None else None,
            'reviews': int(v['review_count'] or 0),
            'area': _short_area(v['address'], fallback_city),
            'has_wa': bool((v['wa_digits'] or '').startswith('628')),
            'has_ig': bool((v['instagram_handle'] or '').strip()),
            'has_pin': bool(v['latitude'] is not None and v['longitude'] is not None),
        }

    for v in ordered_vendors:
        cs = v['city_slug']
        meta_name = CITY_META.get(cs, {}).get('name', cs.title())
        cat = v['category']

        # Prioritize well-reviewed vendors with WA/pin for the 2 unlocked showcase rows
        bucket = top_by_city_cat.setdefault((cs, cat), [])
        if len(bucket) < 2:
            bucket.append(_serialize_teaser(v, meta_name))

        all_bucket = top_by_city_all.setdefault(cs, [])
        if len(all_bucket) < 2:
            # Prefer venue / high-review flagship vendors for "Semua Kategori"
            if cat == 'venue' or (v['review_count'] or 0) >= 20:
                all_bucket.append(_serialize_teaser(v, meta_name))

        if v['latitude'] is not None and v['longitude'] is not None:
            raw_coords_by_city.setdefault(cs, []).append((float(v['latitude']), float(v['longitude'])))

    # Fallback if a city had < 2 flagship vendors in all_bucket
    for v in ordered_vendors:
        cs = v['city_slug']
        all_bucket = top_by_city_all.setdefault(cs, [])
        if len(all_bucket) < 2:
            meta_name = CITY_META.get(cs, {}).get('name', cs.title())
            entry = _serialize_teaser(v, meta_name)
            if not any(x['name'] == entry['name'] for x in all_bucket):
                all_bucket.append(entry)

    def _sample_real_coords(pts, center_lat, center_lng, limit=55):
        """Return up to `limit` real [lng, lat] coordinates filtered near the city core."""
        if not pts:
            return []
        valid = [
            (lat, lng) for (lat, lng) in pts
            if abs(lat - center_lat) <= 0.32 and abs(lng - center_lng) <= 0.35
        ]
        if len(valid) < 8:
            valid = list(pts)
        # Evenly sample across the city's full list so pin cloud looks geographically rich
        if len(valid) > limit:
            step = len(valid) / float(limit)
            picked = [valid[int(i * step)] for i in range(limit)]
        else:
            picked = valid
        return [[round(lng, 5), round(lat, 5)] for (lat, lng) in picked]

    categories_meta = [{'code': 'all', 'slug': '', 'label': 'Semua'}] + [
        {'code': c['code'], 'slug': c['slug'], 'label': c['label']}
        for c in CATEGORY_NAV_LIST
    ]

    cities_payload = []
    for r in city_rows:
        slug = r['city_slug']
        meta = CITY_META.get(slug, {})
        c_name = meta.get('name') or r['city_name']
        c_lat = float(meta.get('lat', -6.2088))
        c_lng = float(meta.get('lng', 106.8456))
        c_counts = cat_counts_map.get(slug, {})
        cat_data = {
            'all': {
                'count': r['total'],
                'vendors': top_by_city_all.get(slug, []),
            }
        }
        for cinfo in CATEGORY_NAV_LIST:
            ccode = cinfo['code']
            cat_data[ccode] = {
                'count': c_counts.get(ccode, 0),
                'vendors': top_by_city_cat.get((slug, ccode), []),
            }
        cities_payload.append({
            'slug': slug,
            'name': c_name,
            'area': meta.get('area') or c_name,
            'tagline': meta.get('tagline') or f'Vendor Wedding Terkurasi {c_name}',
            'market_tip': meta.get('market_tip') or '',
            'total': r['total'],
            'total_display': _fmt_id(_round_floor(r['total'], 10)),
            'wa_count': r['wa_count'],
            'wa_display': _fmt_id(_round_floor(r['wa_count'], 10)),
            'pin_count': r['pin_count'],
            'pin_display': _fmt_id(_round_floor(r['pin_count'], 10)),
            'venue_count': r['venue_count'],
            'url': reverse('public_directory_city', kwargs={'city_slug': slug}),
            'clicky_url': meta.get('clicky_url') or CLICKY_STORE_URL,
            'center': [round(c_lng, 5), round(c_lat, 5)],
            'categories': cat_data,
            'pins': _sample_real_coords(raw_coords_by_city.get(slug, []), c_lat, c_lng, limit=55),
        })

    result = {
        'total_vendors': total_vendors,
        'total_vendors_display': _fmt_id(_round_floor(total_vendors, 500)),
        'total_wa': total_wa,
        'total_wa_display': _fmt_id(_round_floor(total_wa, 100)),
        'total_pins': total_pins,
        'total_pins_display': _fmt_id(_round_floor(total_pins, 100)),
        'city_count': len(cities_payload),
        'cities': cities_payload,
        'categories': categories_meta,
        'payload_json': json.dumps({
            'cities': cities_payload,
            'categories': categories_meta,
        }, ensure_ascii=False),
    }
    cache.set(cache_key, result, 300)
    return result


def landing_view(request):
    """Public landing page for Rangkai with pricing packages and live vendor directory teaser."""
    dir_showcase = _get_landing_directory_showcase()
    return render(request, 'core/landing.html', {
        'plans': PRICING_PLANS,
        'dir_showcase': dir_showcase,
    })


def landing_wo_view(request):
    """Dedicated public landing page tailored specifically for Wedding Organizers (B2B)."""
    dir_showcase = _get_landing_directory_showcase()
    return render(request, 'core/landing_wo.html', {
        'plans': PRICING_PLANS,
        'topup_packs': list(WO_TOPUP_PACKS.values()),
        'dir_showcase': dir_showcase,
    })


def privacy_policy_view(request):
    """Public Privacy Policy page."""
    return render(request, 'core/legal_page.html', {
        'active_doc': 'privacy',
        'page_title': 'Kebijakan Privasi',
        'last_updated': 'Desember 2026',
    })


def terms_view(request):
    """Public Terms & Conditions page."""
    return render(request, 'core/legal_page.html', {
        'active_doc': 'terms',
        'page_title': 'Syarat & Ketentuan',
        'last_updated': 'Desember 2026',
    })


def refund_policy_view(request):
    """Public Payment & Refund Policy page."""
    return render(request, 'core/legal_page.html', {
        'active_doc': 'refund',
        'page_title': 'Kebijakan Pembayaran & Refund',
        'last_updated': 'Desember 2026',
    })


def _get_effective_plans():
    """Return PRICING_PLANS with optional SUMOPOD_TEST_AMOUNT override for local testing."""
    test_amount = getattr(settings, 'SUMOPOD_TEST_AMOUNT', 0) or 0
    if test_amount > 0:
        formatted_test = f'Rp {test_amount:,}'.replace(',', '.')
        effective = {
            k: {**v, 'price': test_amount, 'price_display': formatted_test}
            for k, v in PRICING_PLANS.items()
        }
        return effective, test_amount
    return PRICING_PLANS, 0


def _get_active_pending_order(user):
    """Return latest non-expired pending Order with payment_link_url for user, or None."""
    pending_order = (
        Order.objects.filter(user=user, status='pending')
        .order_by('-created_at')
        .first()
    )
    if pending_order and pending_order.expires_at and timezone.now() > pending_order.expires_at:
        pending_order.status = 'expired'
        pending_order.save(update_fields=['status'])
        return None
    if pending_order and not pending_order.payment_link_url:
        return None
    return pending_order


def _extract_invite_preview(request, next_url=''):
    """
    Extract optional invite or activation-code preview dict from ?code= or ?next=...
    Distinguishes single-use ActivationCode (/redeem/?code=RNK-...) from 8-char
    WorkspaceInvitation / Wedding.invite_code (/join/?code=XXXX).
    """
    from urllib.parse import urlparse, parse_qs

    is_redeem_target = False
    code = (request.GET.get('code') or '').strip().upper()
    if next_url:
        parsed = urlparse(next_url)
        if parsed.path.startswith('/redeem'):
            is_redeem_target = True
        if not code:
            qs = parse_qs(parsed.query)
            raw_codes = qs.get('code') or []
            if raw_codes:
                code = raw_codes[0].strip().upper()
    if not code:
        return None

    norm_ac = ActivationCode.normalize_code(code)
    if is_redeem_target or norm_ac.startswith('RNK-'):
        ac = ActivationCode.objects.filter(code=norm_ac).first()
        if not ac:
            return {
                'is_activation': True,
                'code': norm_ac,
                'error': 'Kode aktivasi tidak ditemukan. Periksa kembali penulisan kode dari admin.',
            }
        if ac.status == 'redeemed':
            return {
                'is_activation': True,
                'code': ac.code,
                'error': 'Kode aktivasi ini sudah pernah digunakan.',
            }
        if ac.status == 'revoked':
            return {
                'is_activation': True,
                'code': ac.code,
                'error': 'Kode aktivasi ini sudah dicabut dan tidak dapat digunakan.',
            }
        plan_info = PRICING_PLANS.get(ac.plan_type, PRICING_PLANS['wedding_owner'])
        return {
            'is_activation': True,
            'code': ac.code,
            'plan_name': plan_info['name'],
            'channel_label': ac.get_channel_display(),
        }

    p_wedding, p_role, _, p_err = resolve_invite_code(code)
    if p_err:
        return {'code': code, 'error': p_err}
    if p_wedding:
        return {
            'code': code,
            'wedding': p_wedding,
            'role_label': dict(WeddingMembership.ROLE_CHOICES).get(p_role, p_role),
            'wo_brand': resolve_wo_brand(wedding=p_wedding),
        }
    return None


def home_view(request):
    """Show public landing page to guests, or appropriate home to authenticated users."""
    if request.user.is_authenticated:
        if getattr(request, 'wedding', None):
            return dashboard_view(request)
        if getattr(request, 'is_platform_admin', False):
            return redirect('core:admin_console')
        profile = getattr(request, 'account_profile', None) or get_or_create_profile(request.user)
        if profile.plan_status != 'active':
            return redirect('core:onboarding')
        if profile.is_wo_account:
            return redirect('core:wo_portal')
        return redirect('core:onboarding')
    if request.GET.get('source') == 'pwa':
        return redirect('core:login')
    return landing_view(request)


@login_required
def onboarding_view(request):
    """
    Layer-2 Onboarding Hub for authenticated users who don't yet have active workspace access.
    Presents two equal paths side by side:
      A) Purchase a package (Wedding Owner or WO Manager) -> /checkout/
      B) Join an existing workspace via 8-char invite code (free) -> /join/
    """
    profile = get_or_create_profile(request.user)
    if profile.is_platform_admin:
        return redirect('core:admin_console')
    if profile.plan_status == 'active':
        if profile.is_wo_account:
            return redirect('core:wo_portal')
        if WeddingMembership.objects.filter(user=request.user).exists():
            return redirect('core:dashboard')

    effective_plans, test_amount = _get_effective_plans()
    active_pending_order = _get_active_pending_order(request.user)

    return render(request, 'core/onboarding.html', {
        'plans': effective_plans,
        'active_pending_order': active_pending_order,
        'join_form': JoinWorkspaceForm(),
        'test_amount': test_amount,
    })


def _fulfill_paid_order(order, paid_at=None, fee=None, net_amount=None):
    """
    Idempotently mark an Order as paid, activate the user's AccountProfile,
    and provision the Wedding workspace (if wedding_owner plan).
    Returns (order, wedding_or_none, newly_fulfilled_bool).
    """
    with transaction.atomic():
        locked_order = Order.objects.select_for_update().get(pk=order.pk)
        user = locked_order.user
        plan_info = PRICING_PLANS.get(locked_order.plan_type, PRICING_PLANS['wedding_owner'])

        if locked_order.status == 'paid':
            existing_wedding = None
            if user and locked_order.plan_type == 'wedding_owner':
                membership = WeddingMembership.objects.filter(
                    user=user,
                    role__in=('owner', 'co_owner'),
                ).select_related('wedding').first()
                existing_wedding = membership.wedding if membership else None
            return locked_order, existing_wedding, False

        locked_order.status = 'paid'
        locked_order.paid_at = paid_at or timezone.now()
        update_fields = ['status', 'paid_at']
        if fee is not None:
            locked_order.gateway_fee = fee
            update_fields.append('gateway_fee')
        if net_amount is not None:
            locked_order.net_amount = net_amount
            update_fields.append('net_amount')
        locked_order.save(update_fields=update_fields)

        wedding = None
        if user:
            if not user.is_active:
                user.is_active = True
                user.save(update_fields=['is_active'])

            profile = get_or_create_profile(user)
            meta = locked_order.metadata or {}
            if locked_order.plan_type == 'wo_topup':
                try:
                    added_slots = max(1, int(meta.get('topup_slots') or 1))
                except (TypeError, ValueError):
                    added_slots = 1
                if not profile.is_platform_admin and profile.account_type != 'wo_manager':
                    profile.account_type = 'wo_manager'
                if profile.project_quota > 0:
                    profile.project_quota += added_slots
                elif not profile.is_platform_admin and profile.plan_status != 'active':
                    profile.project_quota = added_slots
                profile.plan_status = 'active'
                profile.save(update_fields=['account_type', 'project_quota', 'plan_status'])
            else:
                profile.account_type = plan_info['account_type']
                custom_quota = meta.get('project_quota')
                if custom_quota is not None:
                    try:
                        profile.project_quota = max(0, int(custom_quota))
                    except (TypeError, ValueError):
                        profile.project_quota = plan_info['quota']
                else:
                    profile.project_quota = plan_info['quota']
                profile.plan_status = 'active'
                if meta.get('organization_name') and not profile.organization_name:
                    profile.organization_name = meta['organization_name']
                profile.save(update_fields=['account_type', 'project_quota', 'plan_status', 'organization_name'])

            if locked_order.plan_type == 'wedding_owner':
                existing_membership = WeddingMembership.objects.filter(
                    user=user,
                    role__in=('owner', 'co_owner'),
                ).select_related('wedding').first()
                if existing_membership:
                    wedding = existing_membership.wedding
                else:
                    raw_date = meta.get('wedding_date')
                    parsed_date = None
                    if raw_date:
                        try:
                            parsed_date = date.fromisoformat(str(raw_date))
                        except ValueError:
                            parsed_date = None
                    wedding = Wedding.objects.create(
                        groom_name=(meta.get('groom_name') or 'Pengantin Pria').strip(),
                        bride_name=(meta.get('bride_name') or 'Pengantin Wanita').strip(),
                        wedding_date=parsed_date,
                    )
                    WeddingMembership.objects.create(
                        user=user,
                        wedding=wedding,
                        role='owner',
                    )
                    _create_default_data(wedding)
                    _ensure_default_invitations(wedding, created_by=user, include_owner=False)

        return locked_order, wedding, True


def _queue_track_event(request, event_name, params=None):
    """Queue a one-shot client-side conversion event (Meta Pixel / GA4 / TikTok) across redirects."""
    if not hasattr(request, 'session'):
        return
    events = list(request.session.get('pending_track_events') or [])
    events.append({'name': event_name, 'params': params or {}})
    request.session['pending_track_events'] = events


def _queue_purchase_once(request, order):
    """Queue a Purchase conversion event once per order_code to prevent duplicate firing on reload."""
    if not hasattr(request, 'session') or not order:
        return
    tracked = list(request.session.get('tracked_purchase_orders') or [])
    if order.order_code in tracked:
        return
    tracked.append(order.order_code)
    request.session['tracked_purchase_orders'] = tracked[-20:]
    plan_info = PRICING_PLANS.get(order.plan_type, {})
    _queue_track_event(request, 'Purchase', {
        'value': int(order.amount),
        'currency': 'IDR',
        'content_name': plan_info.get('name', order.plan_type),
        'content_ids': [order.plan_type],
        'content_type': 'product',
        'event_id': order.order_code,
    })


def _sync_order_with_sumopod(order):
    """
    Query Sumopod GET /api/v1/payments/{payment_id} to verify latest payment status.
    Returns (updated_order, error_message_or_none).
    """
    if order.status != 'pending' or not order.gateway_ref or not sumopod.is_configured():
        return order, None

    try:
        remote = sumopod.get_payment_status(order.gateway_ref)
    except sumopod.SumopodError as exc:
        # Sumopod Managed Payment is webhook-driven and returns 404 on GET /payments/{id}.
        # Silently rely on local DB status (updated via webhook) without surfacing an error.
        if exc.status_code == 404:
            return order, None
        logger.warning('Failed to sync order %s with Sumopod: %s', order.order_code, exc)
        return order, str(exc)

    remote_status = remote.get('status', 'pending')
    if remote_status in ('completed', 'paid', 'settled'):
        order, _, _ = _fulfill_paid_order(
            order,
            paid_at=remote.get('paid_at'),
            fee=remote.get('fee'),
            net_amount=remote.get('net_amount'),
        )
    elif remote_status == 'expired':
        order.status = 'expired'
        order.save(update_fields=['status'])
    elif remote_status in ('failed', 'cancelled'):
        order.status = 'failed'
        order.save(update_fields=['status'])

    return order, None


def _can_access_order(request, order):
    """Allow order buyer (via session or authenticated account) or Platform Admin."""
    if request.session.get('pending_order_code') == order.order_code:
        return True
    if request.user.is_authenticated:
        if order.user_id == request.user.id or getattr(request, 'is_platform_admin', False):
            return True
    return False


def checkout_view(request):
    """
    Layer-2 Package Checkout (for authenticated users without an active paid plan).
    Guests are redirected to /register/?next=/checkout/... so account creation stays clean and separate.
    """
    if not request.user.is_authenticated:
        from urllib.parse import quote
        next_target = quote(request.get_full_path(), safe='')
        return redirect(f"{reverse('core:register')}?next={next_target}")

    profile = get_or_create_profile(request.user)
    if profile.is_platform_admin:
        return redirect('core:admin_console')
    if profile.plan_status == 'active':
        if profile.is_wo_account:
            return redirect('core:wo_portal')
        if WeddingMembership.objects.filter(user=request.user).exists():
            return redirect('core:dashboard')

    selected_plan = request.GET.get('plan') or request.POST.get('plan_type') or 'wedding_owner'
    if selected_plan not in PRICING_PLANS:
        selected_plan = 'wedding_owner'

    sumopod_enabled = sumopod.is_configured()
    effective_plans, test_amount = _get_effective_plans()
    active_pending_order = _get_active_pending_order(request.user)

    if request.method == 'POST':
        form = CheckoutForm(request.POST)
        if form.is_valid():
            if not profile.terms_accepted_at:
                profile.terms_accepted_at = timezone.now()
                profile.save(update_fields=['terms_accepted_at'])
            plan_key = form.cleaned_data['plan_type']
            plan_info = effective_plans[plan_key]
            wedding_date_val = form.cleaned_data.get('wedding_date')
            onboarding_meta = {
                'groom_name': (form.cleaned_data.get('groom_name') or '').strip(),
                'bride_name': (form.cleaned_data.get('bride_name') or '').strip(),
                'wedding_date': wedding_date_val.isoformat() if wedding_date_val else '',
                'organization_name': (form.cleaned_data.get('organization_name') or '').strip(),
            }

            user = request.user
            Order.objects.filter(user=user, status='pending').update(status='cancelled')
            order = Order.objects.create(
                user=user,
                customer_email=user.email,
                plan_type=plan_key,
                amount=plan_info['price'],
                payment_method=form.cleaned_data.get('payment_method') or 'qris',
                status='pending',
                metadata=onboarding_meta,
            )

            if sumopod_enabled:
                pay_path = reverse('core:checkout_pay', kwargs={'order_code': order.order_code})
                success_url = request.build_absolute_uri(f'{pay_path}?returned=1')
                cancel_url = request.build_absolute_uri(f'{pay_path}?cancelled=1')

                try:
                    payment = sumopod.create_payment(
                        order_id=order.order_code,
                        amount=int(order.amount),
                        success_return_url=success_url,
                        cancel_return_url=cancel_url,
                        payment_method_type_code='QRIS',
                    )
                except sumopod.SumopodError as exc:
                    order.delete()
                    messages.error(
                        request,
                        f'Gagal membuat tagihan QRIS di Sumopod: {exc}. Silakan coba lagi.',
                    )
                    return render(request, 'core/checkout.html', {
                        'form': form,
                        'plans': effective_plans,
                        'selected_plan': plan_key,
                        'active_plan': plan_info,
                        'sumopod_enabled': sumopod_enabled,
                        'active_pending_order': active_pending_order,
                        'test_amount': test_amount,
                    })

                order.gateway_ref = payment['payment_id']
                order.payment_link_url = payment['payment_link_url']
                order.expires_at = payment['expires_at']
                order.gateway_fee = payment['fee']
                order.net_amount = payment['net_amount']
                order.save(update_fields=[
                    'gateway_ref', 'payment_link_url', 'expires_at', 'gateway_fee', 'net_amount',
                ])

                request.session['pending_order_code'] = order.order_code
                return redirect('core:checkout_pay', order_code=order.order_code)

            # Local dev fallback (simulated payment when SUMOPOD_API_KEY is empty)
            order.gateway_ref = f'SIM-{timezone.now().strftime("%H%M%S")}'
            order.save(update_fields=['gateway_ref'])
            order, wedding, _ = _fulfill_paid_order(order)
            _queue_purchase_once(request, order)
            if plan_key == 'wedding_owner' and wedding:
                request.session['active_wedding_id'] = wedding.pk
                messages.success(
                    request,
                    f'Pembayaran simulasi {order.order_code} berhasil! Workspace {wedding} siap digunakan.',
                )
                return redirect('core:dashboard')

            messages.success(
                request,
                f'Pembayaran simulasi {order.order_code} berhasil! Selamat datang di Portal WO {onboarding_meta["organization_name"]}.',
            )
            return redirect('core:wo_portal')
    else:
        latest_order = Order.objects.filter(user=request.user).order_by('-created_at').first()
        prev_meta = (latest_order.metadata if latest_order and isinstance(latest_order.metadata, dict) else {}) or {}
        form = CheckoutForm(initial={
            'plan_type': selected_plan,
            'payment_method': 'qris',
            'groom_name': prev_meta.get('groom_name', ''),
            'bride_name': prev_meta.get('bride_name', ''),
            'wedding_date': prev_meta.get('wedding_date', ''),
            'organization_name': prev_meta.get('organization_name') or profile.organization_name or '',
        })

    return render(request, 'core/checkout.html', {
        'form': form,
        'plans': effective_plans,
        'selected_plan': selected_plan,
        'active_plan': effective_plans[selected_plan],
        'sumopod_enabled': sumopod_enabled,
        'active_pending_order': active_pending_order,
        'test_amount': test_amount,
    })


def checkout_select_plan_view(request):
    """Legacy URL alias redirecting cleanly to the Layer-2 Onboarding Hub."""
    if request.user.is_authenticated:
        return redirect('core:onboarding')
    return redirect('core:login')


def checkout_pay_view(request, order_code):
    """
    Native Rangkai payment page displaying embedded Sumopod QRIS payment frame,
    direct fallback link, countdown, and automatic status verification.
    """
    order = get_object_or_404(Order.objects.select_related('user'), order_code=order_code)
    if not _can_access_order(request, order):
        messages.info(request, 'Silakan masuk ke akun Anda untuk melihat status transaksi.')
        return redirect('core:login')

    sync_error = None
    if order.status == 'pending' and (request.GET.get('returned') == '1' or request.GET.get('check') == '1'):
        order, sync_error = _sync_order_with_sumopod(order)

    if order.status == 'paid':
        user = order.user
        if user and not request.user.is_authenticated and request.session.get('pending_order_code') == order.order_code:
            login(request, user)
            request.session.pop('pending_order_code', None)
            request.session.pop('unpaid_user_id', None)
        _queue_purchase_once(request, order)
        if user and order.plan_type == 'wedding_owner':
            membership = WeddingMembership.objects.filter(
                user=user,
                role__in=('owner', 'co_owner'),
            ).select_related('wedding').first()
            if membership:
                request.session['active_wedding_id'] = membership.wedding_id
            messages.success(
                request,
                f'Pembayaran QRIS {order.order_code} terkonfirmasi! Selamat datang di workspace Rangkai.click.',
            )
            return redirect('core:dashboard')
        if order.plan_type == 'wo_topup':
            meta = order.metadata or {}
            slots = int(meta.get('topup_slots') or 1)
            prof = get_or_create_profile(user) if user else None
            quota_now = f' (sisa kredit sekarang: {prof.remaining_quota} project)' if (prof and prof.remaining_quota is not None) else ''
            messages.success(
                request,
                f'Top-Up +{slots} kredit project ({order.order_code}) berhasil!{quota_now}',
            )
            return redirect('core:wo_portal')
        messages.success(
            request,
            f'Pembayaran QRIS {order.order_code} terkonfirmasi! Selamat datang di Portal WO Rangkai.click.',
        )
        return redirect('core:wo_portal')

    if order.plan_type == 'wo_topup':
        meta = order.metadata or {}
        slots = int(meta.get('topup_slots') or 1)
        pack_ref = WO_TOPUP_PACKS.get(meta.get('pack_key') or '', {})
        plan_info = {
            'slug': 'wo_topup',
            'name': f'Top-Up +{slots} Kredit Project WO',
            'badge': 'Promo Early Bird',
            'promo_label': 'Promo Early Bird',
            'price': int(order.amount),
            'price_display': f'Rp {int(order.amount):,}'.replace(',', '.'),
            'original_price_display': pack_ref.get('original_price_display', ''),
            'period': 'sekali bayar · kredit tidak hangus (tanpa biaya bulanan)',
            'summary': f'Menambahkan +{slots} kredit project pernikahan ke Portal WO Anda secara otomatis setelah QRIS terkonfirmasi.',
            'features': [
                f'Tambahan +{slots} kredit project pernikahan (aktif penuh sampai hari-H selesai)',
                'Kredit tidak hangus dan tanpa biaya langganan bulanan',
                'Seluruh fitur Whitelabel WO & PDF Rundown berlaku di setiap project',
            ],
        }
    else:
        plan_info = PRICING_PLANS.get(order.plan_type, PRICING_PLANS['wedding_owner'])
    return render(request, 'core/checkout_pay.html', {
        'order': order,
        'plan_info': plan_info,
        'cancelled': request.GET.get('cancelled') == '1',
        'sync_error': sync_error,
        'status_check_url': reverse('core:checkout_pay_status', kwargs={'order_code': order.order_code}),
        'expires_at_iso': order.expires_at.isoformat() if order.expires_at else '',
    })


def checkout_pay_status_view(request, order_code):
    """
    JSON polling endpoint used by checkout_pay.html every 5s and on manual click.
    Verifies payment status directly against Sumopod API when still pending.
    """
    order = get_object_or_404(Order.objects.select_related('user'), order_code=order_code)
    if not _can_access_order(request, order):
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    sync_error = None
    if order.status == 'pending':
        order, sync_error = _sync_order_with_sumopod(order)

    return JsonResponse({
        'order_code': order.order_code,
        'status': order.status,
        'status_display': order.get_status_display(),
        'paid': order.status == 'paid',
        'redirect_url': reverse('core:checkout_pay', kwargs={'order_code': order.order_code}) if order.status == 'paid' else None,
        'error': sync_error,
    })


@csrf_exempt
@require_POST
def sumopod_webhook_view(request):
    """
    Sumopod Managed Payment webhook receiver.
    Supports both X-Webhook-Token (whtok_...) and Svix HMAC-SHA256 (whsec_...).
    Safely ignores non-RNK orders when sharing a Sumopod project with another app.
    """
    if not sumopod.verify_webhook_request(request.headers, request.body):
        logger.warning('Rejected Sumopod webhook with invalid token/signature.')
        return JsonResponse({'error': 'Invalid webhook authentication'}, status=401)

    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return JsonResponse({'error': 'Invalid JSON payload'}, status=400)

    event_type = str(payload.get('event_type') or payload.get('event') or '').strip().lower()
    data = payload.get('data') if isinstance(payload.get('data'), dict) else {}

    self_url = request.build_absolute_uri(request.path).rstrip('/')

    if event_type == 'payment.test':
        forward_url = getattr(settings, 'SUMOPOD_FORWARD_WEBHOOK_URL', '').strip()
        if forward_url and forward_url.rstrip('/') != self_url:
            sumopod.forward_webhook(forward_url, request.headers, request.body)
        return JsonResponse({'ok': True, 'event': 'payment.test'})

    order_id = str(data.get('order_id') or '').strip()
    payment_id = str(data.get('payment_id') or '').strip()

    # Shared-project routing: forward non-RNK events (e.g. TickerWatch) if configured,
    # otherwise safely acknowledge and ignore. Guard against accidental self-forwarding loop.
    if not order_id.startswith('RNK-'):
        forward_url = getattr(settings, 'SUMOPOD_FORWARD_WEBHOOK_URL', '').strip()
        if forward_url and forward_url.rstrip('/') != self_url:
            fwd_status, _ = sumopod.forward_webhook(forward_url, request.headers, request.body)
            return JsonResponse(
                {'ok': 200 <= fwd_status < 300, 'forwarded': True, 'downstream_status': fwd_status},
                status=fwd_status if 200 <= fwd_status < 600 else 502,
            )
        return JsonResponse({'ok': True, 'ignored': True, 'reason': 'non_rangkai_order'})

    order = Order.objects.filter(order_code=order_id).first()
    if not order and payment_id:
        order = Order.objects.filter(gateway_ref=payment_id).first()
    if not order:
        logger.info('Sumopod webhook order not found: %s', order_id)
        return JsonResponse({'ok': True, 'ignored': True, 'reason': 'order_not_found'})

    if event_type == 'payment.completed':
        paid_at = sumopod.parse_iso_datetime(data.get('paid_at') or data.get('completed_at'))
        _fulfill_paid_order(
            order,
            paid_at=paid_at,
            fee=data.get('fee'),
            net_amount=data.get('net_amount'),
        )
        return JsonResponse({'ok': True, 'order_code': order.order_code, 'status': 'paid'})

    if event_type == 'payment.expired':
        if order.status == 'pending':
            order.status = 'expired'
            order.save(update_fields=['status'])
        return JsonResponse({'ok': True, 'order_code': order.order_code, 'status': order.status})

    if event_type == 'payment.failed':
        if order.status == 'pending':
            order.status = 'failed'
            order.save(update_fields=['status'])
        return JsonResponse({'ok': True, 'order_code': order.order_code, 'status': order.status})

    return JsonResponse({'ok': True, 'ignored': True, 'event': event_type})


def register_view(request):
    """
    Layer-1 Pure Identity Registration (username, email, password only).
    Creates a pending account, logs the user in, and routes them either to ?next=
    (e.g. /checkout/?plan=... or /join/?code=...) or to the Layer-2 Onboarding Hub (/onboarding/).
    """
    from django.utils.http import url_has_allowed_host_and_scheme
    from urllib.parse import quote

    next_url = (request.POST.get('next') or request.GET.get('next') or '').strip()
    if not next_url:
        legacy_code = (request.GET.get('code') or '').strip().upper()
        if legacy_code:
            if ActivationCode.normalize_code(legacy_code).startswith('RNK-'):
                next_url = f"{reverse('core:redeem_code')}?code={quote(ActivationCode.normalize_code(legacy_code))}"
            else:
                next_url = f"{reverse('core:join_workspace')}?code={quote(legacy_code)}"
    if request.user.is_authenticated:
        if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
            return redirect(next_url)
        return redirect('core:dashboard')

    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            with transaction.atomic():
                user = form.save(commit=False)
                user.set_password(form.cleaned_data['password'])
                user.save()
                AccountProfile.objects.create(
                    user=user,
                    account_type='couple',
                    project_quota=0,
                    plan_status='pending',
                    terms_accepted_at=timezone.now(),
                )
            login(request, user)
            _queue_track_event(request, 'CompleteRegistration', {'method': 'email'})
            if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                return redirect(next_url)
            messages.success(
                request,
                f'Akun {user.username} berhasil dibuat! Pilih paket atau masukkan kode undangan untuk mulai.',
            )
            return redirect('core:onboarding')
    else:
        form = RegisterForm()

    invite_preview = _extract_invite_preview(request, next_url)
    invite_brand = invite_preview.get('wo_brand') if isinstance(invite_preview, dict) else None
    return render(request, 'core/register.html', {
        'form': form,
        'next': next_url,
        'invite_preview': invite_preview,
        'wo_brand': invite_brand,
    })


def login_view(request):
    """
    Layer-1 Pure Login.
    Authenticated users without active access (plan_status != 'active') are routed
    to Layer-2 (/onboarding/) and blocked from Layer-3 routes by WorkspaceMiddleware.
    """
    from django.utils.http import url_has_allowed_host_and_scheme
    from urllib.parse import quote

    next_url = (request.POST.get('next') or request.GET.get('next') or '').strip()
    if not next_url:
        legacy_code = (request.GET.get('code') or '').strip().upper()
        if legacy_code:
            if ActivationCode.normalize_code(legacy_code).startswith('RNK-'):
                next_url = f"{reverse('core:redeem_code')}?code={quote(ActivationCode.normalize_code(legacy_code))}"
            else:
                next_url = f"{reverse('core:join_workspace')}?code={quote(legacy_code)}"
    if request.user.is_authenticated:
        if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
            return redirect(next_url)
        return redirect('core:dashboard')

    if request.method == 'POST':
        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            user = form.get_user()
            login(request, user)
            _queue_track_event(request, 'CompleteRegistration', {'method': 'email'})
            if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                return redirect(next_url)
            profile = get_or_create_profile(user)
            if profile.is_platform_admin:
                messages.success(request, f'Selamat datang kembali, {user.username}!')
                return redirect('core:admin_console')
            if profile.plan_status != 'active':
                return redirect('core:onboarding')
            messages.success(request, f'Selamat datang kembali, {user.username}!')
            if profile.is_wo_account:
                if user.username == 'seruni_demo':
                    demo_wedding = (
                        Wedding.objects.filter(managed_by=user, status='active')
                        .order_by('-created_at')
                        .first()
                    )
                    if demo_wedding:
                        request.session['active_wedding_id'] = demo_wedding.pk
                        return redirect('core:dashboard')
                return redirect('core:wo_portal')
            if WeddingMembership.objects.filter(user=user).exists():
                return redirect('core:dashboard')
            return redirect('core:onboarding')
    else:
        form = LoginForm()

    invite_preview = _extract_invite_preview(request, next_url)
    invite_brand = invite_preview.get('wo_brand') if isinstance(invite_preview, dict) else None
    return render(request, 'core/login.html', {
        'form': form,
        'next': next_url,
        'invite_preview': invite_preview,
        'wo_brand': invite_brand,
    })


def logout_view(request):
    """User logout."""
    logout(request)
    messages.info(request, 'Berhasil logout.')
    return redirect('core:login')


@login_required
def change_password_view(request):
    """Allow any authenticated user (Owner, Co-Owner, WO Manager, Crew, Admin) to change their password."""
    from django.contrib.auth import update_session_auth_hash
    from django.contrib.auth.forms import PasswordChangeForm

    if request.method == 'POST':
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            messages.success(request, 'Password berhasil diperbarui!')
            return redirect('core:change_password')
    else:
        form = PasswordChangeForm(request.user)

    for field in form.fields.values():
        field.widget.attrs['class'] = 'wp-input'

    return render(request, 'core/change_password.html', {'form': form})


def join_workspace_view(request):
    """
    Layer-2 Join Workspace via role-bound 8-character invite code (free).
    Guests are redirected to /register/?next=/join/?code=... so account creation
    and invite joining stay cleanly decoupled.
    """
    if not request.user.is_authenticated:
        from urllib.parse import quote
        next_target = quote(request.get_full_path(), safe='')
        return redirect(f"{reverse('core:register')}?next={next_target}")

    prefill_code = (request.GET.get('code') or '').strip().upper()
    has_couple_wedding = WeddingMembership.objects.filter(
        user=request.user,
        role__in=('owner', 'co_owner'),
    ).exists()

    if request.method == 'POST':
        raw_input_code = ActivationCode.normalize_code(request.POST.get('invite_code'))
        if raw_input_code.startswith('RNK-'):
            from urllib.parse import quote
            messages.info(request, 'Kode aktivasi paket terdeteksi. Silakan lanjutkan klaim di halaman Kode Aktivasi.')
            return redirect(f"{reverse('core:redeem_code')}?code={quote(raw_input_code)}")
        form = JoinWorkspaceForm(request.POST)
        if form.is_valid():
            code = form.cleaned_data['invite_code'].strip().upper()
            wedding, target_role, invitation, err = resolve_invite_code(code)
            if err:
                form.add_error('invite_code', err)
            elif WeddingMembership.objects.filter(user=request.user, wedding=wedding).exists():
                profile = get_or_create_profile(request.user)
                if profile.plan_status != 'active':
                    profile.plan_status = 'active'
                    profile.save(update_fields=['plan_status'])
                request.session['active_wedding_id'] = wedding.pk
                messages.info(request, f'Anda sudah tergabung di workspace {wedding}.')
                return redirect('core:dashboard')
            elif target_role in ('owner', 'co_owner') and has_couple_wedding:
                form.add_error(
                    'invite_code',
                    'Akun pengantin hanya bisa memiliki 1 workspace pernikahan. Untuk mengelola banyak acara, gunakan akun WO Manager.',
                )
            else:
                try:
                    WeddingMembership.objects.create(
                        user=request.user,
                        wedding=wedding,
                        role=target_role,
                    )
                except ValidationError as exc:
                    form.add_error('invite_code', exc.messages[0])
                else:
                    if invitation:
                        invitation.uses_count += 1
                        if invitation.max_uses and invitation.uses_count >= invitation.max_uses:
                            invitation.is_active = False
                        invitation.save(update_fields=['uses_count', 'is_active'])

                    # Activate pending accounts joining via valid invite code (free access)
                    profile = get_or_create_profile(request.user)
                    if profile.plan_status != 'active':
                        acc_type = 'couple' if target_role in ('owner', 'co_owner') else (
                            'wo_manager' if target_role == 'wo_manager' else 'crew'
                        )
                        profile.account_type = acc_type
                        profile.project_quota = 1 if acc_type == 'couple' else (10 if acc_type == 'wo_manager' else 0)
                        profile.plan_status = 'active'
                        profile.save(update_fields=['account_type', 'project_quota', 'plan_status'])
                        Order.objects.filter(user=request.user, status='pending').update(status='cancelled')

                    request.session['active_wedding_id'] = wedding.pk
                    role_label = dict(WeddingMembership.ROLE_CHOICES).get(target_role, target_role)
                    messages.success(request, f'Berhasil bergabung ke workspace {wedding} sebagai {role_label}!')
                    return redirect('core:dashboard')
    else:
        form = JoinWorkspaceForm(initial={'invite_code': prefill_code} if prefill_code else None)

    invite_preview = _extract_invite_preview(request)
    invite_brand = invite_preview.get('wo_brand') if isinstance(invite_preview, dict) else None
    return render(request, 'core/join_workspace.html', {
        'form': form,
        'invite_preview': invite_preview,
        'wo_brand': invite_brand,
    })


def _check_redeem_rate_limit(request, bucket_key='redeem_attempts', limit=10, window_seconds=300):
    """Simple session-based sliding-window rate limiter to prevent activation code brute-forcing."""
    import time as _time
    now = int(_time.time())
    cutoff = now - window_seconds
    attempts = [ts for ts in (request.session.get(bucket_key) or []) if isinstance(ts, (int, float)) and ts >= cutoff]
    if len(attempts) >= limit:
        request.session[bucket_key] = attempts
        return False
    attempts.append(now)
    request.session[bucket_key] = attempts
    return True


def redeem_code_preview_api(request):
    """
    Lightweight JSON preview for an activation code so /redeem/ dynamically displays
    the right onboarding fields (Couple vs WO Manager) before submission.
    """
    raw = ActivationCode.normalize_code(request.GET.get('code'))
    if not raw or len(raw) < 6:
        return JsonResponse({'found': False, 'message': ''})

    if not _check_redeem_rate_limit(request, bucket_key='redeem_preview_attempts', limit=25, window_seconds=300):
        return JsonResponse({
            'found': False,
            'rate_limited': True,
            'message': 'Terlalu banyak percobaan. Tunggu beberapa menit lalu coba lagi.',
        }, status=429)

    ac = ActivationCode.objects.filter(code=raw).first()
    if not ac:
        return JsonResponse({'found': False, 'message': 'Kode aktivasi tidak ditemukan.'})

    if ac.status == 'redeemed':
        return JsonResponse({'found': False, 'status': 'redeemed', 'message': 'Kode aktivasi ini sudah pernah digunakan.'})
    if ac.status == 'revoked':
        return JsonResponse({'found': False, 'status': 'revoked', 'message': 'Kode aktivasi ini sudah tidak aktif.'})

    plan_info = PRICING_PLANS.get(ac.plan_type, PRICING_PLANS['wedding_owner'])
    email_locked = bool(ac.locked_email)
    email_matches = True
    if email_locked and request.user.is_authenticated:
        email_matches = (request.user.email or '').strip().lower() == ac.locked_email.lower()

    quota_val = ac.effective_quota
    quota_label = ''
    if ac.plan_type == 'wo_manager':
        quota_label = ' · Kuota Tak Terbatas' if quota_val == 0 else f' · Kuota {quota_val} project aktif'

    return JsonResponse({
        'found': True,
        'status': ac.status,
        'code': ac.code,
        'plan_type': ac.plan_type,
        'plan_name': plan_info['name'],
        'project_quota': quota_val,
        'channel_display': ac.get_channel_display(),
        'email_locked': email_locked,
        'email_matches': email_matches,
        'message': (
            f"Kode valid untuk {plan_info['name']}{quota_label} ({ac.get_channel_display()})."
            if email_matches
            else 'Kode ini dikunci untuk alamat email pembeli yang berbeda. Pastikan Anda login dengan email saat pembelian.'
        ),
    })


def redeem_code_view(request):
    """
    Redeem a single-use activation code (e.g. purchased via Clicky.id / Lynk.id / WhatsApp).
    - Guests see a clean preview with Login / Register buttons preserving ?code=... via ?next=.
    - Authenticated users submit the code + workspace details to atomically activate their plan.
    """
    from urllib.parse import quote

    raw_prefill = ActivationCode.normalize_code(request.GET.get('code') or request.POST.get('code'))
    preview_code = None
    preview_plan = None
    if raw_prefill:
        cand = ActivationCode.objects.filter(code=raw_prefill, status='unused').first()
        if cand:
            preview_code = cand
            preview_plan = PRICING_PLANS.get(cand.plan_type, PRICING_PLANS['wedding_owner'])

    if not request.user.is_authenticated:
        next_target = quote(request.get_full_path(), safe='')
        return render(request, 'core/redeem_code.html', {
            'is_guest': True,
            'prefill_code': raw_prefill,
            'preview_code': preview_code,
            'preview_plan': preview_plan,
            'register_url': f"{reverse('core:register')}?next={next_target}",
            'login_url': f"{reverse('core:login')}?next={next_target}",
        })

    profile = get_or_create_profile(request.user)
    if profile.is_platform_admin:
        messages.info(request, 'Akun Platform Admin sudah memiliki akses penuh. Kelola kode dari Admin Console.')
        return redirect(f"{reverse('core:admin_console')}?tab=codes")

    already_active = (profile.plan_status == 'active')
    already_wo = bool(already_active and profile.is_wo_account)

    if request.method == 'POST':
        form = RedeemCodeForm(request.POST)
        if not _check_redeem_rate_limit(request, bucket_key='redeem_submit_attempts', limit=10, window_seconds=300):
            form.add_error('code', 'Terlalu banyak percobaan penukaran kode. Silakan tunggu 5 menit lalu coba lagi.')
        elif form.is_valid():
            code_val = form.cleaned_data['code']
            groom_name = (form.cleaned_data.get('groom_name') or '').strip()
            bride_name = (form.cleaned_data.get('bride_name') or '').strip()
            wedding_date_val = form.cleaned_data.get('wedding_date')
            org_name = (form.cleaned_data.get('organization_name') or '').strip()

            redeemed_order = None
            redeemed_wedding = None

            with transaction.atomic():
                ac = ActivationCode.objects.select_for_update().filter(code=code_val).first()
                if not ac:
                    form.add_error('code', 'Kode aktivasi tidak ditemukan. Periksa kembali penulisan kode Anda.')
                elif ac.status == 'redeemed':
                    form.add_error('code', 'Kode aktivasi ini sudah pernah digunakan.')
                elif ac.status == 'revoked':
                    form.add_error('code', 'Kode aktivasi ini sudah dicabut dan tidak dapat digunakan.')
                elif ac.locked_email and (request.user.email or '').strip().lower() != ac.locked_email.lower():
                    form.add_error(
                        'code',
                        'Kode aktivasi ini dikunci untuk email pembeli yang berbeda. Masuk menggunakan email yang dipakai saat membeli.',
                    )
                elif already_wo:
                    form.add_error('code', 'Akun Anda sudah berstatus aktif pada Paket WO Manager.')
                elif already_active and ac.plan_type == 'wedding_owner' and WeddingMembership.objects.filter(
                    user=request.user, role__in=('owner', 'co_owner')
                ).exists():
                    form.add_error('code', 'Akun Anda sudah memiliki workspace Paket Wedding Owner yang aktif.')
                else:
                    # Validate plan-specific onboarding fields
                    if ac.plan_type == 'wedding_owner':
                        if not groom_name:
                            form.add_error('groom_name', 'Nama pengantin pria wajib diisi.')
                        if not bride_name:
                            form.add_error('bride_name', 'Nama pengantin wanita wajib diisi.')
                    elif ac.plan_type == 'wo_manager':
                        if not org_name:
                            form.add_error('organization_name', 'Nama WO / brand wajib diisi untuk paket WO Manager.')

                    if not form.errors:
                        onboarding_meta = {
                            'groom_name': groom_name,
                            'bride_name': bride_name,
                            'wedding_date': wedding_date_val.isoformat() if wedding_date_val else '',
                            'organization_name': org_name,
                            'activation_code': ac.code,
                            'channel': ac.channel,
                            'project_quota': ac.effective_quota,
                        }
                        payment_method = 'clicky' if ac.channel == 'clicky' else 'partner'
                        order = Order.objects.create(
                            user=request.user,
                            customer_email=request.user.email,
                            plan_type=ac.plan_type,
                            amount=ac.amount,
                            net_amount=ac.amount,
                            payment_method=payment_method,
                            status='pending',
                            gateway_ref=f'CODE-{ac.code}',
                            metadata=onboarding_meta,
                        )
                        now = timezone.now()
                        ac.status = 'redeemed'
                        ac.redeemed_by = request.user
                        ac.redeemed_at = now
                        ac.order = order
                        ac.save(update_fields=['status', 'redeemed_by', 'redeemed_at', 'order'])
                        OutreachLead.objects.filter(activation_code=ac).exclude(status='activated').update(
                            status='activated',
                            updated_at=now,
                        )

                        redeemed_order, redeemed_wedding, _ = _fulfill_paid_order(order, paid_at=now)

            if redeemed_order:
                _queue_purchase_once(request, redeemed_order)
                if redeemed_order.plan_type == 'wedding_owner' and redeemed_wedding:
                    request.session['active_wedding_id'] = redeemed_wedding.pk
                    messages.success(
                        request,
                        f'Kode aktivasi {code_val} berhasil ditukarkan! Workspace {redeemed_wedding} siap digunakan.',
                    )
                    return redirect('core:dashboard')
                messages.success(
                    request,
                    f'Kode aktivasi {code_val} berhasil ditukarkan! Selamat datang di Portal WO Rangkai.click.',
                )
                return redirect('core:wo_portal')
    else:
        form = RedeemCodeForm(initial={'code': raw_prefill})

    return render(request, 'core/redeem_code.html', {
        'is_guest': False,
        'form': form,
        'prefill_code': raw_prefill,
        'preview_code': preview_code,
        'preview_plan': preview_plan,
        'already_active': already_active,
        'already_wo': already_wo,
    })


@login_required
def switch_workspace_view(request, pk):
    """Switch active Wedding workspace in session (for WO Manager, multi-project Crew, or Platform Admin)."""
    wedding = get_object_or_404(Wedding, pk=pk)
    if not getattr(request, 'is_platform_admin', False):
        has_access = (
            wedding.managed_by_id == request.user.id
            or WeddingMembership.objects.filter(user=request.user, wedding=wedding).exists()
        )
        if not has_access:
            messages.error(request, 'Anda tidak memiliki akses ke workspace tersebut.')
            return redirect('core:dashboard')

    request.session['active_wedding_id'] = wedding.pk
    next_url = (request.GET.get('next') or '').strip()
    if next_url.startswith('/') and not next_url.startswith('//'):
        return redirect(next_url)
    messages.success(request, f'Berpindah ke workspace {wedding}.')
    return redirect('core:dashboard')


@login_required
def exit_workspace_inspect_view(request):
    """Clear active workspace session and return to Admin Console or WO Portal."""
    request.session.pop('active_wedding_id', None)
    if getattr(request, 'is_platform_admin', False):
        return redirect('core:admin_console')
    profile = getattr(request, 'account_profile', None)
    if profile and profile.is_wo_account:
        return redirect('core:wo_portal')
    return redirect('core:dashboard')


@login_required
@wo_portal_required
def wo_portal_view(request):
    """Agency Command Center for WO Manager (and Platform Admin): Projects, All Invoices, and Agency Schedule."""
    from collections import defaultdict
    from datetime import timedelta
    from decimal import Decimal
    from urllib.parse import quote
    from finances.models import WOInvoice
    from operations.models import TaskMilestone

    profile = get_or_create_profile(request.user)
    if profile.is_platform_admin:
        weddings_qs = Wedding.objects.all().prefetch_related('memberships__user', 'invitations')
    else:
        weddings_qs = (
            Wedding.objects
            .filter(Q(managed_by=request.user) | Q(memberships__user=request.user, memberships__role='wo_manager'))
            .distinct()
            .prefetch_related('memberships__user', 'invitations')
        )

    # Auto-archive any active WO-managed weddings past H+30 grace period
    Wedding.auto_archive_past_grace(
        Wedding.objects.filter(pk__in=weddings_qs.values_list('pk', flat=True))
    )

    weddings_list = list(weddings_qs)
    task_counts_map = {
        row['wedding_id']: (row['total'], row['done'])
        for row in (
            TaskMilestone.objects
            .filter(wedding__in=weddings_list)
            .values('wedding_id')
            .annotate(total=Count('id'), done=Count('id', filter=Q(status='done')))
        )
    }

    # Load all agency invoices in 1 query for per-project summaries + Tab 2 (Semua Invoice)
    all_invoices = list(
        WOInvoice.objects
        .filter(wedding__in=weddings_list)
        .select_related('wedding')
        .prefetch_related('items', 'payment_terms')
        .order_by('-issue_date', '-created_at')
    )
    today = timezone.localdate()
    due_soon_cutoff = today + timedelta(days=7)

    invoices_by_wedding = defaultdict(list)
    all_invoices_payload = []
    agency_billed = Decimal('0')
    agency_paid = Decimal('0')
    agency_remaining = Decimal('0')
    agency_lunas_count = 0
    overdue_invoices_count = 0
    overdue_remaining_total = Decimal('0')

    for inv in all_invoices:
        invoices_by_wedding[inv.wedding_id].append(inv)
        gt = inv.grand_total
        tp = inv.total_paid
        rem = inv.remaining_balance
        agency_billed += gt
        agency_paid += tp
        agency_remaining += rem
        if inv.is_lunas:
            agency_lunas_count += 1

        is_overdue = bool(inv.due_date and rem > 0 and inv.due_date < today)
        is_due_soon = bool(inv.due_date and rem > 0 and today <= inv.due_date <= due_soon_cutoff)
        if is_overdue or is_due_soon:
            overdue_invoices_count += 1
            overdue_remaining_total += rem

        status_key = 'overdue' if is_overdue else inv.payment_status_key
        status_label = 'Jatuh Tempo' if is_overdue else (
            'Lunas' if inv.payment_status_key == 'paid' else (
                'DP' if inv.payment_status_key == 'partial' else 'Belum Bayar'
            )
        )
        edit_next = quote(f'/budgets/invoices/?edit={inv.pk}', safe='')
        all_invoices_payload.append({
            'id': inv.pk,
            'invoice_number': inv.invoice_number,
            'wedding_id': inv.wedding_id,
            'wedding_name': str(inv.wedding),
            'client_name': inv.client_name or str(inv.wedding),
            'event_name': inv.event_name or 'Akad & Resepsi',
            'issue_date': inv.issue_date.strftime('%d %b %Y') if inv.issue_date else '',
            'due_date': inv.due_date.strftime('%d %b %Y') if inv.due_date else '',
            'grand_total': int(gt),
            'total_paid': int(tp),
            'remaining_balance': int(rem),
            'payment_status_key': inv.payment_status_key,
            'status_key': status_key,
            'status_label': status_label,
            'is_overdue': is_overdue,
            'is_due_soon': is_due_soon,
            'print_url': reverse('finances:wo_invoice_print', kwargs={'pk': inv.pk}),
            'edit_url': f"{reverse('core:switch_workspace', kwargs={'pk': inv.wedding_id})}?next={edit_next}",
        })

    agency_collected_pct = min(100, int(round((agency_paid / agency_billed) * 100))) if agency_billed > 0 else 0

    projects = []
    archived_projects = []
    nearest_days = None
    nearest_wedding = None
    urgent_projects = []
    pending_couple_count = 0

    for w in weddings_list:
        total_tasks, done_tasks = task_counts_map.get(w.pk, (0, 0))
        progress = round((done_tasks / total_tasks) * 100) if total_tasks else 0

        couple_members = [m for m in w.memberships.all() if m.role in ('owner', 'co_owner')]
        crew_count = sum(1 for m in w.memberships.all() if m.role == 'crew')
        couple_invite = next((inv for inv in w.invitations.all() if inv.role == 'owner' and inv.is_valid), None)
        crew_invite = next((inv for inv in w.invitations.all() if inv.role == 'crew' and inv.is_valid), None)

        w_invs = invoices_by_wedding.get(w.pk, [])
        w_billed = sum((i.grand_total for i in w_invs), Decimal('0'))
        w_paid = sum((i.total_paid for i in w_invs), Decimal('0'))
        w_rem = sum((i.remaining_balance for i in w_invs), Decimal('0'))
        w_overdue = any(bool(i.due_date and i.remaining_balance > 0 and i.due_date < today) for i in w_invs)
        if not w_invs:
            w_inv_status_key, w_inv_status_label = 'none', 'Belum ada invoice'
        elif w_rem == 0 and w_billed > 0:
            w_inv_status_key, w_inv_status_label = 'paid', 'Lunas'
        elif w_overdue:
            w_inv_status_key, w_inv_status_label = 'overdue', 'Jatuh Tempo'
        elif w_paid > 0:
            w_inv_status_key, w_inv_status_label = 'partial', 'DP / Sebagian'
        else:
            w_inv_status_key, w_inv_status_label = 'unpaid', 'Belum Bayar'

        days = w.days_remaining
        if w.status == 'active' and days is not None and not w.days_since_wedding and (nearest_days is None or days < nearest_days):
            nearest_days = days
            nearest_wedding = w

        inv_next = quote('/budgets/invoices/', safe='')
        inv_new_next = quote('/budgets/invoices/?new=1', safe='')
        ops_next = quote('/operations/', safe='')

        item = {
            'wedding': w,
            'progress': progress,
            'done_tasks': done_tasks,
            'total_tasks': total_tasks,
            'couple_members': couple_members,
            'crew_count': crew_count,
            'couple_invite': couple_invite,
            'crew_invite': crew_invite,
            'days_remaining': days,
            'days_since_wedding': w.days_since_wedding,
            'inv_count': len(w_invs),
            'inv_billed': w_billed,
            'inv_paid': w_paid,
            'inv_remaining': w_rem,
            'inv_status_key': w_inv_status_key,
            'inv_status_label': w_inv_status_label,
            'invoice_url': f"{reverse('core:switch_workspace', kwargs={'pk': w.pk})}?next={inv_next}",
            'new_invoice_url': f"{reverse('core:switch_workspace', kwargs={'pk': w.pk})}?next={inv_new_next}",
            'ops_url': f"{reverse('core:switch_workspace', kwargs={'pk': w.pk})}?next={ops_next}",
            'search_blob': f"{w.groom_name} {w.bride_name} {getattr(w, 'venue_name', '') or ''}".lower(),
        }
        if w.status == 'archived':
            archived_projects.append(item)
        else:
            projects.append(item)
            if days is not None and not w.days_since_wedding and 0 <= days <= 14:
                urgent_projects.append(item)
            if not couple_members:
                pending_couple_count += 1

    # Tab 3: Agency Monthly Schedule (Jadwal Hari-H) with automatic back-to-back detection
    MONTH_ID = [
        '', 'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
        'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember',
    ]
    DOW_ID = ['Sen', 'Sel', 'Rab', 'Kam', 'Jum', 'Sab', 'Min']
    dated_active = sorted(
        [p for p in projects if p['wedding'].wedding_date],
        key=lambda p: p['wedding'].wedding_date,
    )
    undated_active = [p for p in projects if not p['wedding'].wedding_date]
    all_dates = [p['wedding'].wedding_date for p in dated_active]
    month_buckets = {}
    for idx_d, p in enumerate(dated_active):
        d = p['wedding'].wedding_date
        is_b2b = any(
            idx_other != idx_d and abs((d - d_other).days) <= 2
            for idx_other, d_other in enumerate(all_dates)
        )
        mkey = (d.year, d.month)
        if mkey not in month_buckets:
            month_buckets[mkey] = {
                'label': f"{MONTH_ID[d.month]} {d.year}",
                'events': [],
            }
        month_buckets[mkey]['events'].append({
            **p,
            'day_num': d.day,
            'dow_label': DOW_ID[d.weekday()],
            'is_back_to_back': is_b2b,
        })
    schedule_months = list(month_buckets.values())

    wo_step1_done = bool(profile.has_brand_logo or (profile.organization_name or '').strip())
    wo_step2_done = bool(projects or archived_projects)
    wo_step3_done = any(bool(p['couple_members']) or p['done_tasks'] > 0 for p in projects) or bool(archived_projects)
    wo_onboarding_done_count = sum([wo_step1_done, wo_step2_done, wo_step3_done])

    has_priority_alerts = bool(overdue_invoices_count or urgent_projects or pending_couple_count)

    return render(request, 'core/wo_portal.html', {
        'profile': profile,
        'projects': projects,
        'archived_projects': archived_projects,
        'active_count': len(projects),
        'nearest_days': nearest_days,
        'nearest_wedding': nearest_wedding,
        'agency_inv_count': len(all_invoices),
        'agency_billed': agency_billed,
        'agency_paid': agency_paid,
        'agency_remaining': agency_remaining,
        'agency_collected_pct': agency_collected_pct,
        'agency_lunas_count': agency_lunas_count,
        'overdue_invoices_count': overdue_invoices_count,
        'overdue_remaining_total': overdue_remaining_total,
        'urgent_projects': urgent_projects,
        'pending_couple_count': pending_couple_count,
        'has_priority_alerts': has_priority_alerts,
        'all_invoices_json': json.dumps(all_invoices_payload),
        'schedule_months': schedule_months,
        'undated_active': undated_active,
        'create_form': WOProjectCreateForm(),
        'branding_form': WOBrandingForm(instance=profile),
        'brand_accent_swatches': WO_ACCENT_SWATCHES,
        'wo_brand': profile.to_brand_dict() if profile.is_wo_account else None,
        'topup_packs': list(WO_TOPUP_PACKS.values()),
        'sumopod_enabled': sumopod.is_configured(),
        'wo_step1_done': wo_step1_done,
        'wo_step2_done': wo_step2_done,
        'wo_step3_done': wo_step3_done,
        'wo_onboarding_done_count': wo_onboarding_done_count,
        'wo_show_onboarding': wo_onboarding_done_count < 3,
    })


@login_required
@wo_portal_required
@require_POST
def wo_topup_checkout_view(request):
    """Create a QRIS Order (or local dev simulation) to top up additional WO project slots."""
    profile = get_or_create_profile(request.user)
    if profile.is_platform_admin or profile.project_quota == 0:
        messages.info(request, 'Akun Anda sudah memiliki kuota Tak Terbatas sehingga tidak perlu top-up slot.')
        return redirect('core:wo_portal')

    pack_key = (request.POST.get('pack_key') or '').strip()
    pack = WO_TOPUP_PACKS.get(pack_key)
    if not pack:
        messages.error(request, 'Pilihan paket top-up kuota tidak valid.')
        return redirect('core:wo_portal')

    test_amount = getattr(settings, 'SUMOPOD_TEST_AMOUNT', 0) or 0
    amount = test_amount if (sumopod.is_configured() and test_amount > 0) else pack['price']

    Order.objects.filter(user=request.user, plan_type='wo_topup', status='pending').update(status='cancelled')
    order = Order.objects.create(
        user=request.user,
        customer_email=request.user.email,
        plan_type='wo_topup',
        amount=amount,
        payment_method='qris',
        status='pending',
        metadata={
            'topup_slots': pack['slots'],
            'pack_key': pack['key'],
            'pack_name': pack['name'],
            'organization_name': profile.organization_name,
        },
    )

    if sumopod.is_configured():
        pay_path = reverse('core:checkout_pay', kwargs={'order_code': order.order_code})
        success_url = request.build_absolute_uri(f'{pay_path}?returned=1')
        cancel_url = request.build_absolute_uri(f'{pay_path}?cancelled=1')
        try:
            payment = sumopod.create_payment(
                order_id=order.order_code,
                amount=int(order.amount),
                success_return_url=success_url,
                cancel_return_url=cancel_url,
                payment_method_type_code='QRIS',
            )
        except sumopod.SumopodError as exc:
            order.delete()
            messages.error(request, f'Gagal membuat tagihan QRIS top-up: {exc}. Silakan coba lagi.')
            return redirect('core:wo_portal')

        order.gateway_ref = payment['payment_id']
        order.payment_link_url = payment['payment_link_url']
        order.expires_at = payment['expires_at']
        order.gateway_fee = payment['fee']
        order.net_amount = payment['net_amount']
        order.save(update_fields=[
            'gateway_ref', 'payment_link_url', 'expires_at', 'gateway_fee', 'net_amount',
        ])
        request.session['pending_order_code'] = order.order_code
        return redirect('core:checkout_pay', order_code=order.order_code)

    # Local dev simulation fallback when SUMOPOD_API_KEY is not configured
    order.gateway_ref = f'SIM-TOPUP-{timezone.now().strftime("%H%M%S")}'
    order.save(update_fields=['gateway_ref'])
    order, _, _ = _fulfill_paid_order(order)
    profile.refresh_from_db()
    messages.success(
        request,
        f'Top-Up simulasi {pack["name"]} ({order.order_code}) berhasil! Sisa kredit Anda sekarang {profile.remaining_quota} project (total {profile.project_quota}).',
    )
    return redirect('core:wo_portal')


def brand_logo_view(request, profile_id):
    """Serve sanitized WO brand logo bytes with long immutable cache (supports public invite pages)."""
    profile = AccountProfile.objects.filter(pk=profile_id).only('brand_logo_data').first()
    if not profile or not profile.has_brand_logo:
        raise Http404('Logo tidak ditemukan.')
    try:
        header, b64_data = profile.brand_logo_data.split(',', 1)
        mime = header.split(';')[0].split(':')[1] if ':' in header else 'image/png'
        if mime not in ('image/png', 'image/jpeg', 'image/webp'):
            mime = 'image/png'
        raw_bytes = base64.b64decode(b64_data)
    except Exception:
        raise Http404('Logo tidak valid.')
    resp = HttpResponse(raw_bytes, content_type=mime)
    resp['Cache-Control'] = 'public, max-age=604800, immutable'
    resp['X-Content-Type-Options'] = 'nosniff'
    return resp


def brand_signature_view(request, profile_id):
    """Serve sanitized WO invoice signature / stamp image bytes with cache."""
    profile = AccountProfile.objects.filter(pk=profile_id).only('invoice_signature_data').first()
    if not profile or not profile.has_invoice_signature:
        raise Http404('Tanda tangan tidak ditemukan.')
    try:
        header, b64_data = profile.invoice_signature_data.split(',', 1)
        mime = header.split(';')[0].split(':')[1] if ':' in header else 'image/png'
        if mime not in ('image/png', 'image/jpeg', 'image/webp'):
            mime = 'image/png'
        raw_bytes = base64.b64decode(b64_data)
    except Exception:
        raise Http404('Tanda tangan tidak valid.')
    resp = HttpResponse(raw_bytes, content_type=mime)
    resp['Cache-Control'] = 'public, max-age=604800, immutable'
    resp['X-Content-Type-Options'] = 'nosniff'
    return resp


@login_required
@wo_portal_required
@require_POST
def wo_update_branding_view(request):
    """Save Whitelabel branding & invoice identity settings for WO Manager."""
    profile = get_or_create_profile(request.user)
    form = WOBrandingForm(request.POST, request.FILES, instance=profile)
    if form.is_valid():
        updated = form.save(commit=False)
        logo_data = form.cleaned_data.get('brand_logo_file')
        if form.cleaned_data.get('remove_logo'):
            updated.brand_logo_data = ''
        elif logo_data:
            updated.brand_logo_data = logo_data
        sig_data = form.cleaned_data.get('invoice_signature_file')
        sig_drawn = form.cleaned_data.get('invoice_signature_drawn')
        if form.cleaned_data.get('remove_signature'):
            updated.invoice_signature_data = ''
        elif sig_drawn:
            updated.invoice_signature_data = sig_drawn
        elif sig_data:
            updated.invoice_signature_data = sig_data
        updated.save()
        messages.success(
            request,
            'Branding WO & info invoice berhasil disimpan! Otomatis tampil di workspace klien, link undangan, Invoice PDF, dan Buku Panduan.',
        )
    else:
        err_msgs = []
        for errs in form.errors.values():
            err_msgs.extend(errs)
        messages.error(request, err_msgs[0] if err_msgs else 'Gagal menyimpan pengaturan branding WO.')
    return redirect('core:wo_portal')


@login_required
@wo_portal_required
@require_POST
def wo_toggle_project_status_view(request, pk):
    """Archive a completed client wedding (one-way for WO; Platform Admin can reactivate)."""
    profile = get_or_create_profile(request.user)
    if profile.is_platform_admin:
        wedding = get_object_or_404(Wedding, pk=pk)
    else:
        wedding = get_object_or_404(Wedding, pk=pk, managed_by=request.user)

    if wedding.status == 'active':
        wedding.status = 'archived'
        wedding.save(update_fields=['status'])
        messages.info(
            request,
            f'Project {wedding} diarsipkan secara permanen (mode Lihat Saja). Hubungi Admin jika tidak sengaja mengarsipkan.',
        )
    else:
        if not profile.is_platform_admin:
            messages.warning(
                request,
                f'Project {wedding} sudah diarsipkan. Hubungi Admin Rangkai jika Anda tidak sengaja mengarsipkan dan perlu mengaktifkan kembali.',
            )
            return redirect('core:wo_portal')
        wedding.status = 'active'
        wedding.save(update_fields=['status'])
        messages.success(request, f'Project {wedding} diaktifkan kembali oleh Admin.')
    return redirect('core:wo_portal')


@login_required
@wo_portal_required
def wo_create_project_view(request):
    """Create a new client Wedding workspace under WO Manager account (consumes 1 project credit)."""
    profile = get_or_create_profile(request.user)
    if request.method == 'POST':
        if not profile.can_create_wo_project:
            messages.error(
                request,
                f'Kredit project Anda ({profile.total_managed_count}/{profile.project_quota}) sudah habis terpakai. Lakukan Top-Up kredit project untuk menambah klien baru.',
            )
            return redirect('core:wo_portal')

        form = WOProjectCreateForm(request.POST)
        if form.is_valid():
            wedding = form.save(commit=False)
            wedding.managed_by = request.user
            wedding.save()

            WeddingMembership.objects.create(
                user=request.user,
                wedding=wedding,
                role='wo_manager',
            )
            _create_default_data(wedding)
            _ensure_default_invitations(wedding, created_by=request.user, include_owner=True)

            messages.success(
                request,
                f'Project klien {wedding} berhasil dibuat! Bagikan kode Pengantin agar klien bisa masuk dengan ruang Tabungan privat.',
            )
        else:
            messages.error(request, 'Gagal membuat project. Periksa kembali data pengantin.')
    return redirect('core:wo_portal')


@login_required
@platform_admin_required
def admin_console_view(request):
    """Platform Admin Console with ALL access across workspaces, users, quotas, and orders."""
    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'update_profile':
            target_user = get_object_or_404(User, pk=request.POST.get('user_id'))
            prof = get_or_create_profile(target_user)
            new_type = request.POST.get('account_type')
            if new_type in dict(AccountProfile.ACCOUNT_TYPE_CHOICES):
                prof.account_type = new_type
                if new_type == 'admin':
                    target_user.is_staff = True
                    target_user.is_superuser = True
                    target_user.save(update_fields=['is_staff', 'is_superuser'])
            try:
                prof.project_quota = max(0, int(request.POST.get('project_quota', prof.project_quota)))
            except (TypeError, ValueError):
                pass
            prof.organization_name = (request.POST.get('organization_name') or '').strip()
            prof.save()
            quota_label = 'Tak Terbatas' if prof.project_quota == 0 else f'{prof.project_quota} project'
            messages.success(request, f'Profil akun {target_user.username} diperbarui (kuota: {quota_label}).')
            return redirect(f"{reverse('core:admin_console')}?tab=users")
        elif action == 'adjust_quota':
            target_user = get_object_or_404(User, pk=request.POST.get('user_id'))
            prof = get_or_create_profile(target_user)
            try:
                delta = int(request.POST.get('delta') or 0)
            except (TypeError, ValueError):
                delta = 0
            if prof.project_quota == 0 and delta != 0:
                messages.info(
                    request,
                    f'Kuota {target_user.username} saat ini Tak Terbatas (0). Isi angka manual lalu klik Update jika ingin membatasi kuota.',
                )
            elif delta < 0 and prof.project_quota + delta < 1:
                prof.project_quota = 1
                prof.save(update_fields=['project_quota'])
                messages.warning(
                    request,
                    f'Kuota terbatas minimum adalah 1 project untuk {target_user.username} (angka 0 = Tak Terbatas). Untuk menonaktifkan akses, gunakan tab Aktivasi Akun.',
                )
            elif delta != 0:
                prof.project_quota = max(1, prof.project_quota + delta)
                prof.save(update_fields=['project_quota'])
                verb = 'ditambah' if delta > 0 else 'dikurangi'
                messages.success(
                    request,
                    f'Kuota {target_user.username} {verb} {abs(delta)} menjadi {prof.project_quota} project.',
                )
            return redirect(f"{reverse('core:admin_console')}?tab=users")
        elif action == 'reset_password':
            target_user = get_object_or_404(User, pk=request.POST.get('user_id'))
            new_pwd = (request.POST.get('new_password') or '').strip()
            if len(new_pwd) < 8:
                messages.error(request, 'Password baru minimal 8 karakter.')
            else:
                target_user.set_password(new_pwd)
                target_user.save(update_fields=['password'])
                messages.success(request, f'Password akun {target_user.username} berhasil di-reset oleh Platform Admin.')
            return redirect(f"{reverse('core:admin_console')}?tab=users")
        elif action == 'create_account':
            uname = (request.POST.get('username') or '').strip()
            email = (request.POST.get('email') or '').strip()
            pwd = request.POST.get('password') or ''
            acc_type = request.POST.get('account_type') or 'wo_manager'
            org_name = (request.POST.get('organization_name') or '').strip()
            try:
                quota = max(0, int(request.POST.get('project_quota') or (0 if acc_type == 'admin' else 10)))
            except (TypeError, ValueError):
                quota = 0 if acc_type == 'admin' else 10

            if not uname or len(pwd) < 8:
                messages.error(request, 'Username wajib diisi dan password minimal 8 karakter.')
            elif User.objects.filter(username=uname).exists():
                messages.error(request, f'Username "{uname}" sudah digunakan.')
            else:
                new_user = User.objects.create_user(username=uname, email=email, password=pwd)
                if acc_type == 'admin':
                    new_user.is_staff = True
                    new_user.is_superuser = True
                    new_user.save(update_fields=['is_staff', 'is_superuser'])
                AccountProfile.objects.create(
                    user=new_user,
                    account_type=acc_type,
                    organization_name=org_name,
                    project_quota=quota,
                )
                messages.success(request, f'Akun {uname} ({acc_type}) berhasil dibuat.')
        elif action == 'mark_order_paid':
            order_id = request.POST.get('order_id')
            target_order = get_object_or_404(Order, pk=order_id)
            if target_order.status == 'paid':
                messages.info(request, f'Order {target_order.order_code} sudah berstatus Lunas.')
            else:
                target_order, wedding, _ = _fulfill_paid_order(target_order)
                extra = f' & workspace {wedding} aktif.' if wedding else '.'
                messages.success(request, f'Order {target_order.order_code} ditandai Lunas secara manual{extra}')
        elif action == 'activate_user':
            target_user = get_object_or_404(User, pk=request.POST.get('user_id'))
            prof = get_or_create_profile(target_user)
            prof.plan_status = 'active'
            if prof.account_type == 'wo_manager' and prof.project_quota < 1:
                prof.project_quota = 10
            elif prof.account_type == 'couple' and prof.project_quota < 1:
                prof.project_quota = 1
            prof.save(update_fields=['plan_status', 'project_quota'])

            created_ws = None
            if prof.account_type == 'couple' and not WeddingMembership.objects.filter(user=target_user).exists():
                created_ws = Wedding.objects.create(
                    groom_name=target_user.username,
                    bride_name='Pasangan',
                )
                WeddingMembership.objects.create(
                    user=target_user,
                    wedding=created_ws,
                    role='owner',
                )
                _create_default_data(created_ws)
                _ensure_default_invitations(created_ws, created_by=target_user, include_owner=False)

            extra = f' & workspace default ({created_ws}) dibuat.' if created_ws else '.'
            messages.success(request, f'Akun {target_user.username} berhasil diaktifkan secara manual{extra}')
            return redirect(f"{reverse('core:admin_console')}?tab=activation")
        elif action == 'deactivate_user':
            target_user = get_object_or_404(User, pk=request.POST.get('user_id'))
            prof = get_or_create_profile(target_user)
            if prof.is_platform_admin:
                messages.error(request, 'Akun Platform Admin tidak dapat dinonaktifkan dari sini.')
            else:
                prof.plan_status = 'pending'
                prof.save(update_fields=['plan_status'])
                messages.warning(request, f'Status aktivasi akun {target_user.username} diubah menjadi Menunggu Pembayaran (belum aktif).')
            return redirect(f"{reverse('core:admin_console')}?tab=activation")
        elif action == 'generate_codes':
            plan_type = request.POST.get('plan_type') or 'wedding_owner'
            if plan_type not in dict(Order.PLAN_CHOICES):
                plan_type = 'wedding_owner'
            channel = request.POST.get('channel') or 'clicky'
            if channel not in dict(ActivationCode.CHANNEL_CHOICES):
                channel = 'clicky'
            try:
                qty = max(1, min(100, int(request.POST.get('quantity') or 1)))
            except (TypeError, ValueError):
                qty = 1
            default_price = PRICING_PLANS[plan_type]['price']
            try:
                raw_amt = (request.POST.get('amount') or '').replace('.', '').replace(',', '').strip()
                amount = max(0, int(raw_amt)) if raw_amt else default_price
            except (TypeError, ValueError):
                amount = default_price
            locked_email = (request.POST.get('locked_email') or '').strip().lower() if qty == 1 else ''
            note = (request.POST.get('note') or '').strip()[:160]
            raw_quota = (request.POST.get('project_quota') or '').strip()
            code_quota = None
            if plan_type == 'wo_manager' and raw_quota != '':
                try:
                    code_quota = max(0, int(raw_quota))
                except (TypeError, ValueError):
                    code_quota = 10
            elif plan_type == 'wo_manager':
                code_quota = 10

            created_codes = []
            for _ in range(qty):
                for _attempt in range(10):
                    candidate = generate_activation_code()
                    if not ActivationCode.objects.filter(code=candidate).exists():
                        created_codes.append(ActivationCode.objects.create(
                            code=candidate,
                            plan_type=plan_type,
                            channel=channel,
                            amount=amount,
                            project_quota=code_quota,
                            locked_email=locked_email,
                            note=note,
                            created_by=request.user,
                        ))
                        break
            quota_note = ''
            if plan_type == 'wo_manager' and code_quota is not None:
                quota_note = ' (Tak Terbatas)' if code_quota == 0 else f' ({code_quota} project/WO)'
            if len(created_codes) == 1:
                messages.success(request, f'Kode aktivasi {created_codes[0].code}{quota_note} berhasil dibuat.')
            else:
                messages.success(request, f'{len(created_codes)} kode aktivasi ({PRICING_PLANS[plan_type]["name"]}{quota_note}) berhasil dibuat.')
            return redirect(f"{reverse('core:admin_console')}?tab=codes")
        elif action == 'update_code':
            target_code = get_object_or_404(ActivationCode, pk=request.POST.get('code_id'))
            if target_code.status != 'unused':
                messages.error(request, f'Kode {target_code.code} sudah tidak berstatus Belum Dipakai.')
            else:
                target_code.locked_email = (request.POST.get('locked_email') or '').strip().lower()
                target_code.note = (request.POST.get('note') or '').strip()[:160]
                update_fields = ['locked_email', 'note']
                if target_code.plan_type == 'wo_manager':
                    raw_q = (request.POST.get('project_quota') or '').strip()
                    if raw_q != '':
                        try:
                            target_code.project_quota = max(0, int(raw_q))
                            update_fields.append('project_quota')
                        except (TypeError, ValueError):
                            pass
                target_code.save(update_fields=update_fields)
                messages.success(request, f'Detail kode {target_code.code} berhasil diperbarui.')
            return redirect(f"{reverse('core:admin_console')}?tab=codes")
        elif action == 'revoke_code':
            target_code = get_object_or_404(ActivationCode, pk=request.POST.get('code_id'))
            if target_code.status == 'redeemed':
                messages.error(request, f'Kode {target_code.code} sudah dipakai dan tidak bisa dicabut.')
            else:
                target_code.status = 'revoked'
                target_code.save(update_fields=['status'])
                messages.warning(request, f'Kode aktivasi {target_code.code} dicabut.')
            return redirect(f"{reverse('core:admin_console')}?tab=codes")
        elif action == 'bulk_users':
            raw_ids = request.POST.getlist('user_ids')
            bulk_op = (request.POST.get('bulk_op') or '').strip()
            return_tab = request.POST.get('return_tab') or 'users'
            if return_tab not in ('users', 'activation'):
                return_tab = 'users'

            try:
                user_ids = [int(x) for x in raw_ids if str(x).isdigit()]
            except (TypeError, ValueError):
                user_ids = []

            if not user_ids:
                messages.warning(request, 'Pilih minimal 1 akun terlebih dahulu.')
                return redirect(f"{reverse('core:admin_console')}?tab={return_tab}")

            targets = list(User.objects.filter(pk__in=user_ids).select_related('profile'))
            if bulk_op == 'quota_delta':
                try:
                    delta = int(request.POST.get('delta') or 0)
                except (TypeError, ValueError):
                    delta = 0
                updated_n = 0
                skipped_unlim = 0
                for u in targets:
                    prof = get_or_create_profile(u)
                    if prof.project_quota == 0:
                        skipped_unlim += 1
                        continue
                    prof.project_quota = max(1, prof.project_quota + delta)
                    prof.save(update_fields=['project_quota'])
                    updated_n += 1
                verb = f'ditambah {delta}' if delta > 0 else f'dikurangi {abs(delta)}'
                extra = f' ({skipped_unlim} akun Tak Terbatas dilewati)' if skipped_unlim else ''
                messages.success(request, f'Kuota {updated_n} akun berhasil {verb}{extra}.')
            elif bulk_op == 'quota_set':
                raw_q = (request.POST.get('quota_value') or '').strip()
                try:
                    new_q = max(0, int(raw_q))
                except (TypeError, ValueError):
                    messages.error(request, 'Masukkan angka kuota yang valid (0 = Tak Terbatas).')
                    return redirect(f"{reverse('core:admin_console')}?tab={return_tab}")
                for u in targets:
                    prof = get_or_create_profile(u)
                    prof.project_quota = new_q
                    prof.save(update_fields=['project_quota'])
                q_label = 'Tak Terbatas' if new_q == 0 else f'{new_q} project'
                messages.success(request, f'Kuota {len(targets)} akun diatur menjadi {q_label}.')
            elif bulk_op == 'activate':
                act_n = 0
                for u in targets:
                    prof = get_or_create_profile(u)
                    if prof.is_platform_admin:
                        continue
                    prof.plan_status = 'active'
                    if prof.account_type == 'wo_manager' and prof.project_quota < 1:
                        prof.project_quota = 10
                    elif prof.account_type == 'couple' and prof.project_quota < 1:
                        prof.project_quota = 1
                    prof.save(update_fields=['plan_status', 'project_quota'])
                    if prof.account_type == 'couple' and not WeddingMembership.objects.filter(user=u).exists():
                        ws = Wedding.objects.create(groom_name=u.username, bride_name='Pasangan')
                        WeddingMembership.objects.create(user=u, wedding=ws, role='owner')
                        _create_default_data(ws)
                        _ensure_default_invitations(ws, created_by=u, include_owner=False)
                    act_n += 1
                messages.success(request, f'{act_n} akun berhasil diaktifkan.')
            elif bulk_op == 'deactivate':
                deact_n = 0
                for u in targets:
                    prof = get_or_create_profile(u)
                    if prof.is_platform_admin:
                        continue
                    prof.plan_status = 'pending'
                    prof.save(update_fields=['plan_status'])
                    deact_n += 1
                messages.warning(request, f'{deact_n} akun dinonaktifkan.')
            elif bulk_op == 'delete':
                del_n = 0
                skipped_admin = 0
                for u in targets:
                    prof = get_or_create_profile(u)
                    if u.pk == request.user.pk or prof.is_platform_admin:
                        skipped_admin += 1
                        continue
                    u.delete()
                    del_n += 1
                extra = f' ({skipped_admin} akun Admin dilindungi)' if skipped_admin else ''
                messages.warning(request, f'{del_n} akun berhasil dihapus{extra}.')
            return redirect(f"{reverse('core:admin_console')}?tab={return_tab}")
        elif action == 'bulk_codes':
            raw_ids = request.POST.getlist('code_ids')
            bulk_op = (request.POST.get('bulk_op') or '').strip()
            try:
                code_ids = [int(x) for x in raw_ids if str(x).isdigit()]
            except (TypeError, ValueError):
                code_ids = []

            if not code_ids:
                messages.warning(request, 'Pilih minimal 1 kode aktivasi terlebih dahulu.')
                return redirect(f"{reverse('core:admin_console')}?tab=codes")

            qs = ActivationCode.objects.filter(pk__in=code_ids)
            if bulk_op == 'revoke':
                revoked_n = qs.filter(status='unused').update(status='revoked')
                messages.warning(request, f'{revoked_n} kode aktivasi belum dipakai berhasil dicabut.')
            elif bulk_op == 'delete':
                skipped_redeemed = qs.filter(status='redeemed').count()
                deleted_n, _ = qs.exclude(status='redeemed').delete()
                extra = f' ({skipped_redeemed} kode terpakai dipertahankan untuk riwayat order)' if skipped_redeemed else ''
                messages.warning(request, f'{deleted_n} kode aktivasi berhasil dihapus{extra}.')
            elif bulk_op == 'set_quota':
                raw_q = (request.POST.get('quota_value') or '').strip()
                try:
                    new_q = max(0, int(raw_q))
                except (TypeError, ValueError):
                    messages.error(request, 'Masukkan angka kuota WO yang valid (0 = Tak Terbatas).')
                    return redirect(f"{reverse('core:admin_console')}?tab=codes")
                upd_n = qs.filter(status='unused', plan_type='wo_manager').update(project_quota=new_q)
                q_label = 'Tak Terbatas' if new_q == 0 else f'{new_q} project'
                messages.success(request, f'Kuota {upd_n} kode WO belum dipakai diatur menjadi {q_label}.')
            return redirect(f"{reverse('core:admin_console')}?tab=codes")
        elif action == 'outreach_add':
            name = (request.POST.get('name') or '').strip()
            city = (request.POST.get('city') or '').strip()
            source_platform = (request.POST.get('source_platform') or 'Manual').strip() or 'Manual'
            raw_phone = (request.POST.get('phone') or '').strip()
            phone, wa_link = OutreachLead.normalize_phone(raw_phone)
            raw_wa = (request.POST.get('wa_link') or '').strip()
            if not wa_link and raw_wa.startswith('http'):
                wa_link = raw_wa
            ig_handle = (request.POST.get('ig_handle') or '').strip()
            if ig_handle and not ig_handle.startswith('@'):
                ig_handle = '@' + ig_handle
            tt_handle = (request.POST.get('tt_handle') or '').strip()
            if tt_handle and not tt_handle.startswith('@'):
                tt_handle = '@' + tt_handle
            notes = (request.POST.get('notes') or '').strip()
            if not name:
                messages.error(request, 'Nama WO wajib diisi.')
            else:
                OutreachLead.objects.create(
                    name=name[:160],
                    city=city[:60],
                    source_platform=source_platform[:60],
                    phone=phone,
                    wa_link=wa_link[:255],
                    ig_handle=ig_handle[:80],
                    tt_handle=tt_handle[:80],
                    notes=notes,
                )
                messages.success(request, f'Prospek "{name}" berhasil ditambahkan ke Outreach WO.')
            return redirect(f"{reverse('core:admin_console')}?tab=outreach")
        elif action == 'outreach_import_csv':
            uploaded = request.FILES.get('csv_file')
            if not uploaded:
                messages.error(request, 'Pilih file CSV terlebih dahulu.')
                return redirect(f"{reverse('core:admin_console')}?tab=outreach")
            try:
                import csv as csv_mod
                import io
                decoded = uploaded.read().decode('utf-8-sig', errors='replace')
                reader = csv_mod.DictReader(io.StringIO(decoded))
                added, skipped = _import_outreach_csv_rows(reader)
                messages.success(
                    request,
                    f'Import CSV selesai: {added} prospek baru ditambahkan ({skipped} duplikat/kosong dilewati).',
                )
            except Exception as exc:
                messages.error(request, f'Gagal membaca CSV: {exc}')
            return redirect(f"{reverse('core:admin_console')}?tab=outreach")
        elif action == 'outreach_generate_code':
            lead = get_object_or_404(OutreachLead, pk=request.POST.get('lead_id'))
            if lead.activation_code and lead.activation_code.status == 'unused':
                messages.info(request, f'Kode gratis untuk {lead.name} sudah tersedia: {lead.activation_code.code}')
            else:
                try:
                    quota = max(1, int(request.POST.get('quota') or 2))
                except (TypeError, ValueError):
                    quota = 2
                ac = None
                for _attempt in range(10):
                    candidate = generate_activation_code()
                    if not ActivationCode.objects.filter(code=candidate).exists():
                        ac = ActivationCode.objects.create(
                            code=candidate,
                            plan_type='wo_manager',
                            channel='partner',
                            amount=0,
                            project_quota=quota,
                            note=f'Early Partner WO - {lead.name}'[:160],
                            created_by=request.user,
                        )
                        break
                if ac:
                    lead.activation_code = ac
                    update_f = ['activation_code', 'updated_at']
                    if lead.status in ('new', 'sent'):
                        lead.status = 'replied'
                        update_f.append('status')
                    lead.save(update_fields=update_f)
                    messages.success(
                        request,
                        f'Kode gratis {quota} project untuk {lead.name} siap: {ac.code} (bisa langsung salin dari baris prospek).',
                    )
            return redirect(f"{reverse('core:admin_console')}?tab=outreach")
        elif action == 'outreach_delete':
            lead = get_object_or_404(OutreachLead, pk=request.POST.get('lead_id'))
            lead_name = lead.name
            lead.delete()
            messages.warning(request, f'Prospek "{lead_name}" dihapus.')
            return redirect(f"{reverse('core:admin_console')}?tab=outreach")
        elif action == 'outreach_bulk':
            raw_ids = request.POST.getlist('lead_ids')
            lead_ids = [int(x) for x in raw_ids if str(x).isdigit()]
            bulk_op = (request.POST.get('bulk_op') or '').strip()
            if not lead_ids:
                messages.warning(request, 'Pilih minimal 1 prospek terlebih dahulu.')
                return redirect(f"{reverse('core:admin_console')}?tab=outreach")
            qs = OutreachLead.objects.filter(pk__in=lead_ids)
            if bulk_op in dict(OutreachLead.STATUS_CHOICES):
                upd_kwargs = {'status': bulk_op}
                if bulk_op == 'sent':
                    upd_kwargs['sent_at'] = timezone.now()
                n = qs.update(**upd_kwargs)
                messages.success(request, f'Status {n} prospek diubah menjadi {dict(OutreachLead.STATUS_CHOICES)[bulk_op]}.')
            elif bulk_op == 'delete':
                n, _ = qs.delete()
                messages.warning(request, f'{n} prospek dihapus permanen.')
            return redirect(f"{reverse('core:admin_console')}?tab=outreach")
        return redirect('core:admin_console')

    weddings = Wedding.objects.all().select_related('managed_by').prefetch_related('memberships__user')
    users = list(User.objects.all().select_related('profile').order_by('-date_joined'))
    ws_counts = dict(
        WeddingMembership.objects.values_list('user_id').annotate(c=Count('id'))
    )
    active_managed_counts = dict(
        Wedding.objects.filter(status='active', managed_by__isnull=False)
        .values_list('managed_by_id')
        .annotate(c=Count('id'))
    )
    total_managed_counts = dict(
        Wedding.objects.filter(managed_by__isnull=False)
        .values_list('managed_by_id')
        .annotate(c=Count('id'))
    )
    pending_users_count = 0
    for u in users:
        if not hasattr(u, 'profile'):
            get_or_create_profile(u)
        u.workspace_count = ws_counts.get(u.pk, 0)
        u.active_managed_count = active_managed_counts.get(u.pk, 0)
        u.total_managed_count = total_managed_counts.get(u.pk, 0)
        if not u.profile.is_platform_admin and u.profile.plan_status != 'active':
            pending_users_count += 1
    orders = Order.objects.all().select_related('user')[:50]
    activation_codes = list(
        ActivationCode.objects.all()
        .select_related('redeemed_by', 'order', 'created_by')[:150]
    )
    unused_codes_count = ActivationCode.objects.filter(status='unused').count()
    redeemed_codes_count = ActivationCode.objects.filter(status='redeemed').count()

    total_revenue = Order.objects.filter(status='paid').aggregate(total=Sum('amount'))['total'] or 0
    # Auto-sync any OutreachLead whose linked ActivationCode has been redeemed
    OutreachLead.objects.filter(
        activation_code__status='redeemed',
    ).exclude(status='activated').update(status='activated', updated_at=timezone.now())

    outreach_qs = list(
        OutreachLead.objects.all()
        .select_related('activation_code', 'activation_code__redeemed_by')
        .order_by('id')
    )
    local_today = timezone.localdate()
    outreach_cities = sorted({l.city for l in outreach_qs if l.city})
    outreach_stats = {
        'total': len(outreach_qs),
        'with_wa': sum(1 for l in outreach_qs if l.has_wa),
        'sent': sum(1 for l in outreach_qs if l.status in ('sent', 'replied', 'pitching', 'activated')),
        'replied': sum(1 for l in outreach_qs if l.status in ('replied', 'pitching', 'activated')),
        'activated': sum(1 for l in outreach_qs if l.status == 'activated'),
    }
    outreach_leads_json = json.dumps([
        {
            'id': l.pk,
            'name': l.name,
            'brand_ref': l.brand_ref,
            'city': l.city,
            'source': l.source_platform,
            'phone': l.phone,
            'wa_digits': l.wa_digits,
            'wa_link': l.wa_link,
            'has_wa': l.has_wa,
            'ig_handle': l.ig_handle,
            'tt_handle': l.tt_handle,
            'web_link': l.web_link,
            'followers': l.followers or 0,
            'status': l.status,
            'notes': l.notes,
            'sent_at': timezone.localtime(l.sent_at).strftime('%d %b %H:%M') if l.sent_at else '',
            'sent_is_today': (timezone.localdate(l.sent_at) == local_today) if l.sent_at else False,
            'sent_days_ago': (local_today - timezone.localdate(l.sent_at)).days if l.sent_at else None,
            'created_at_date': timezone.localtime(l.created_at).strftime('%d %b %Y') if l.created_at else '',
            'created_at_time': timezone.localtime(l.created_at).strftime('%H:%M') if l.created_at else '',
            'created_at_ts': int(l.created_at.timestamp()) if l.created_at else 0,
            'code': l.activation_code.code if l.activation_code else '',
            'code_status': l.activation_code.status if l.activation_code else '',
            'code_redeemed_by': (
                l.activation_code.redeemed_by.username
                if (l.activation_code and l.activation_code.redeemed_by)
                else ''
            ),
            'code_quota': l.activation_code.effective_quota if l.activation_code else 2,
            'update_url': reverse('core:admin_outreach_update', kwargs={'pk': l.pk}),
        }
        for l in outreach_qs
    ])

    from vendors.models import DirectoryVendor
    pending_vendors = list(
        DirectoryVendor.objects.filter(submission_status='pending')
        .select_related('submitted_by')
        .order_by('-created_at')
    )
    approved_community_vendors = list(
        DirectoryVendor.objects.filter(is_community_contributed=True, submission_status='approved')
        .order_by('-created_at')[:30]
    )

    initial_tab = request.GET.get('tab', 'workspaces')
    if initial_tab not in ('workspaces', 'users', 'activation', 'codes', 'orders', 'outreach', 'vendors'):
        initial_tab = 'workspaces'

    return render(request, 'core/admin_console.html', {
        'weddings': weddings,
        'users': users,
        'orders': orders,
        'activation_codes': activation_codes,
        'unused_codes_count': unused_codes_count,
        'redeemed_codes_count': redeemed_codes_count,
        'code_channel_choices': ActivationCode.CHANNEL_CHOICES,
        'plan_choices': [
            ('wedding_owner', 'Paket Wedding Owner'),
            ('wo_manager', 'Paket WO Manager'),
        ],
        'pricing_plans': PRICING_PLANS,
        'total_weddings': weddings.count(),
        'total_users': len(users),
        'pending_users_count': pending_users_count,
        'total_wo': AccountProfile.objects.filter(account_type='wo_manager').count(),
        'total_revenue': total_revenue,
        'account_type_choices': AccountProfile.ACCOUNT_TYPE_CHOICES,
        'outreach_stats': outreach_stats,
        'outreach_cities': outreach_cities,
        'outreach_leads_json': outreach_leads_json,
        'outreach_status_choices': OutreachLead.STATUS_CHOICES,
        'pending_vendors': pending_vendors,
        'pending_vendors_count': len(pending_vendors),
        'approved_community_vendors': approved_community_vendors,
        'initial_tab': initial_tab,
    })


@login_required
@platform_admin_required
@require_POST
def admin_vendor_moderate_view(request, pk):
    """Approve (publish globally) or reject/delete a community-contributed DirectoryVendor."""
    from vendors.models import DirectoryVendor
    dv = get_object_or_404(DirectoryVendor, pk=pk)
    action = (request.POST.get('action') or '').strip()
    if action == 'approve':
        dv.submission_status = 'approved'
        dv.is_active = True
        dv.save(update_fields=['submission_status', 'is_active'])
        messages.success(request, f'Vendor "{dv.name}" ({dv.city_name}) disetujui dan sekarang live global di Direktori!')
    elif action == 'reject':
        vname = dv.name
        dv.delete()
        messages.info(request, f'Kontribusi vendor "{vname}" ditolak dan dihapus dari sistem.')
    return redirect(f"{reverse('core:admin_console')}?tab=vendors")


def _import_outreach_csv_rows(reader):
    """Import OutreachLead rows from a CSV DictReader with phone/handle deduplication."""
    existing_phones = set(
        OutreachLead.objects.exclude(phone='').values_list('phone', flat=True)
    )
    existing_igs = {
        h.lower() for h in OutreachLead.objects.exclude(ig_handle='').values_list('ig_handle', flat=True)
    }
    existing_tts = {
        h.lower() for h in OutreachLead.objects.exclude(tt_handle='').values_list('tt_handle', flat=True)
    }
    existing_keys = {
        (n.lower(), c.lower())
        for n, c in OutreachLead.objects.filter(phone='', ig_handle='', tt_handle='').values_list('name', 'city')
    }
    added = 0
    skipped = 0
    for row in reader:
        if not row:
            continue
        def pick(*keys):
            for k in keys:
                if k in row and row[k] is not None and str(row[k]).strip():
                    return str(row[k]).strip()
            return ''

        name = pick('Nama Wedding Planner', 'Nama WO', 'name', 'Name')
        if not name:
            skipped += 1
            continue
        city = pick('Kota', 'city', 'City')
        source = pick('Sumber Platform', 'Sumber', 'source_platform', 'Platform') or 'Instagram'
        raw_phone = pick('Nomor WA / Telepon', 'Nomor WA', 'phone', 'Phone', 'WA')
        phone, wa_link = OutreachLead.normalize_phone(raw_phone)
        raw_wa_link = pick('Link WA Langsung', 'wa_link', 'Link WA')
        if not wa_link and raw_wa_link.startswith('http'):
            wa_link = raw_wa_link

        ig = pick('Instagram', 'ig_handle', 'IG')
        tt = pick('TikTok', 'tt_handle')
        web = pick('Website / Link Bio', 'Link Bio / Website', 'web_link', 'Website')
        if web and not web.startswith('http'):
            web = ''

        foll_ig = pick('Followers IG', 'followers', 'Followers')
        foll_tt = pick('Followers TikTok')
        followers = None
        for fv in (foll_ig, foll_tt):
            if fv.isdigit():
                followers = max(followers or 0, int(fv))

        bio_note = pick('Bio / Catatan Personalisasi', 'Bio Lengkap', 'Catatan', 'notes')

        is_dup = (
            (phone and phone in existing_phones)
            or (ig and ig.lower() in existing_igs)
            or (tt and tt.lower() in existing_tts)
            or (not phone and not ig and not tt and (name.lower(), city.lower()) in existing_keys)
        )
        if is_dup:
            skipped += 1
            continue

        OutreachLead.objects.create(
            name=name[:160],
            city=city[:60],
            source_platform=source[:60],
            phone=phone,
            wa_link=wa_link[:255],
            ig_handle=ig[:80],
            tt_handle=tt[:80],
            web_link=web[:300],
            followers=followers,
            notes=bio_note[:400],
        )
        if phone:
            existing_phones.add(phone)
        if ig:
            existing_igs.add(ig.lower())
        if tt:
            existing_tts.add(tt.lower())
        if not phone and not ig and not tt:
            existing_keys.add((name.lower(), city.lower()))
        added += 1
    return added, skipped


@login_required
@platform_admin_required
@require_POST
def admin_outreach_update_view(request, pk):
    """Lightweight AJAX endpoint to update OutreachLead status/notes or mark sent without reloading."""
    lead = get_object_or_404(OutreachLead, pk=pk)
    try:
        payload = json.loads(request.body.decode('utf-8')) if request.content_type == 'application/json' else request.POST
    except Exception:
        payload = request.POST

    update_fields = ['updated_at']
    new_status = (payload.get('status') or '').strip()
    if new_status and new_status in dict(OutreachLead.STATUS_CHOICES):
        lead.status = new_status
        update_fields.append('status')
        if new_status == 'sent' and not lead.sent_at:
            lead.sent_at = timezone.now()
            update_fields.append('sent_at')
    elif str(payload.get('mark_sent') or '') in ('1', 'true', 'True'):
        if lead.status == 'new':
            lead.status = 'sent'
            update_fields.append('status')
        if not lead.sent_at:
            lead.sent_at = timezone.now()
            update_fields.append('sent_at')

    if 'notes' in payload:
        lead.notes = str(payload.get('notes') or '').strip()
        update_fields.append('notes')

    lead.save(update_fields=list(dict.fromkeys(update_fields)))
    local_today = timezone.localdate()
    return JsonResponse({
        'ok': True,
        'id': lead.pk,
        'status': lead.status,
        'status_display': lead.get_status_display(),
        'sent_at': timezone.localtime(lead.sent_at).strftime('%d %b %H:%M') if lead.sent_at else '',
        'sent_is_today': (timezone.localdate(lead.sent_at) == local_today) if lead.sent_at else False,
        'sent_days_ago': (local_today - timezone.localdate(lead.sent_at)).days if lead.sent_at else None,
        'notes': lead.notes,
    })


@login_required
@workspace_required
def dashboard_view(request):
    """Overview Hub with 4 KPI cards and active phase snapshot."""
    wedding = request.wedding

    # KPI 1: Days remaining
    days_remaining = wedding.days_remaining

    # KPI 2: Budget summary & Sankey Data — computed from single prefetch (0 duplicate BudgetItem queries)
    from finances.models import BudgetItem, BudgetCategory
    from vendors.models import VendorCandidate
    import json

    categories_with_items = list(
        BudgetCategory.objects.filter(wedding=wedding).prefetch_related('items')
    )

    total_actual = 0
    total_paid = 0
    sankey_data = []
    seen_item_names = {}  # track name usage to avoid Google Sankey node collision
    urgent_cutoff = timezone.now().date() + timedelta(days=7)
    overdue_items = []
    category_totals = []

    is_wo_role = (getattr(request, 'wedding_role', None) == 'wo_manager')
    for cat in categories_with_items:
        cat_items = list(cat.items.all())
        items_with_cost = []
        cat_total = 0.0
        for item in cat_items:
            if is_wo_role and item.is_private_to_couple:
                continue
            total_actual += item.actual_cost or 0
            total_paid += item.paid_amount or 0
            if item.actual_cost and item.actual_cost > 0:
                items_with_cost.append(item)
                cat_total += float(item.actual_cost)
            if item.due_date and item.due_date <= urgent_cutoff and item.payment_status != 'settled':
                overdue_items.append(item)

        if cat_total > 0:
            category_totals.append((cat.name, cat_total))
            if not is_wo_role:
                # Layer 1: Total Budget → Category
                sankey_data.append(['Total Budget', cat.name, cat_total])
                # Layer 2: Category → each Item
                for item in items_with_cost:
                    base_name = item.name
                    count = seen_item_names.get(base_name, 0)
                    item_node = base_name + ('\u200b' * count)
                    seen_item_names[base_name] = count + 1
                    sankey_data.append([cat.name, item_node, float(item.actual_cost)])

    overdue_items.sort(key=lambda i: i.due_date)
    budget_remaining = max(0, total_actual - total_paid) if is_wo_role else (wedding.total_budget - total_actual)
    paid_pct = min(100, round((float(total_paid) / float(total_actual)) * 100)) if total_actual and total_actual > 0 else 0

    # Top 4 budget categories for hatched vertical column widget
    category_totals.sort(key=lambda x: x[1], reverse=True)
    top_cats_raw = category_totals[:4]
    max_cat_val = top_cats_raw[0][1] if top_cats_raw else 1.0
    top_budget_bars = []
    for idx_c, (cname, cval) in enumerate(top_cats_raw):
        short_nm = cname.split('&')[0].split('/')[0].strip()
        if len(short_nm) > 12:
            short_nm = short_nm[:11] + '.'
        if cval >= 1_000_000:
            val_short = f"{cval / 1_000_000:.1f} jt".replace('.0 jt', ' jt')
        elif cval >= 1_000:
            val_short = f"{round(cval / 1_000)} rb"
        else:
            val_short = str(int(cval))
        pct_of_total = round((cval / float(total_actual)) * 100) if total_actual else 0
        bar_h = max(26, round((cval / max_cat_val) * 100))
        top_budget_bars.append({
            'name': cname,
            'short_name': short_nm,
            'amount': int(cval),
            'val_short': val_short,
            'pct': pct_of_total,
            'bar_h': bar_h,
            'is_top': idx_c == 0,
        })

    if not is_wo_role and budget_remaining > 0:
        sankey_data.append(['Total Budget', 'Sisa Budget', float(budget_remaining)])

    sankey_data_json = json.dumps(sankey_data)

    # Booked Vendors
    booked_vendors = list(VendorCandidate.objects.filter(wedding=wedding, status='booked'))
    booked_vendors_total = sum((v.price_estimate or 0) for v in booked_vendors)

    # KPI 3: RSVP stats
    from guests.models import Guest
    guest_stats = Guest.objects.filter(wedding=wedding).aggregate(
        total_guests=Count('id'),
        attending=Count('id', filter=Q(rsvp_status='attending')),
        pending=Count('id', filter=Q(rsvp_status='pending')),
        total_pax=Sum('pax_allocation'),
        attending_pax=Sum('pax_allocation', filter=Q(rsvp_status='attending')),
    )
    total_pax_val = guest_stats.get('total_pax') or 0
    attending_pax_val = guest_stats.get('attending_pax') or 0
    if total_pax_val > 0:
        rsvp_pct = min(100, round((attending_pax_val / total_pax_val) * 100))
    elif guest_stats.get('total_guests'):
        rsvp_pct = min(100, round(((guest_stats.get('attending') or 0) / guest_stats['total_guests']) * 100))
    else:
        rsvp_pct = 0

    # KPI 4: Task progress + smart 3-tier chronological Fokus Persiapan + today's exact TimelinePhase
    from operations.models import TaskMilestone
    from operations.views import _ensure_wedding_phases
    all_wedding_tasks = list(TaskMilestone.objects.filter(wedding=wedding))
    phase_objs = _ensure_wedding_phases(wedding, all_tasks_list=all_wedding_tasks)
    today_local = timezone.localdate()
    days_before_today = (wedding.wedding_date - today_local).days if wedding.wedding_date else None
    current_phase = None
    if days_before_today is not None:
        current_phase = next((p for p in phase_objs if p.contains_days_before(days_before_today)), None)

    # Phase breakdown for dynamic N-phase Readiness Gauge + Fokus Persiapan 5-phase strip
    tasks_by_phase = {}
    for t in all_wedding_tasks:
        tasks_by_phase.setdefault(t.phase, []).append(t)
    phase_meta_by_key = {}
    phase_matrix = []
    gauge_phases = []
    for idx_p, ph in enumerate(phase_objs):
        phase_meta_by_key[ph.key] = {
            'rank': idx_p,
            'short': f"Fase {idx_p + 1}",
            'label': ph.label,
            'obj': ph,
        }
        p_tasks = tasks_by_phase.get(ph.key, [])
        p_tot = len(p_tasks)
        p_done = sum(1 for t in p_tasks if t.status == 'done')
        p_in_prog = sum(1 for t in p_tasks if t.status == 'in_progress')
        p_rem = max(0, p_tot - p_done)
        p_pct = round((p_done / p_tot) * 100) if p_tot else 0
        is_curr_ph = bool(current_phase and current_phase.pk == ph.pk)
        next_t = next((t for t in p_tasks if t.status == 'in_progress'), None) or next((t for t in p_tasks if t.status != 'done'), None)
        clean_title = ph.label.split(':', 1)[1].strip() if ':' in ph.label else ph.label
        gauge_phases.append({
            'num': idx_p + 1,
            'code': f"F{idx_p + 1}",
            'key': ph.key,
            'short_label': f"Fase {idx_p + 1}",
            'label': ph.label,
            'clean_title': clean_title,
            'range_display': getattr(ph, 'range_display', '') or '',
            'done': p_done,
            'in_progress': p_in_prog,
            'remaining': p_rem,
            'total': p_tot,
            'pct': p_pct,
            'is_current': is_curr_ph,
            'next_task': next_t.title if next_t else '',
        })
        if idx_p < 5:
            filled_cells = round((p_pct / 100) * 10)
            cells = [i < filled_cells for i in range(10)]
            phase_matrix.append({
                'num': idx_p + 1,
                'key': ph.key,
                'label': ph.label,
                'short_label': f"Fase {idx_p + 1}",
                'done': p_done,
                'total': p_tot,
                'pct': p_pct,
                'is_current': is_curr_ph,
                'cells': cells,
            })

    active_gauge_phase = (
        next((gp for gp in gauge_phases if gp['is_current']), None)
        or next((gp for gp in gauge_phases if gp['remaining'] > 0), None)
        or (gauge_phases[0] if gauge_phases else None)
    )
    gauge_phases_json = json.dumps(gauge_phases)

    done_count = sum(1 for t in all_wedding_tasks if t.status == 'done')
    in_progress_count = sum(1 for t in all_wedding_tasks if t.status == 'in_progress')
    remaining_task_count = max(0, len(all_wedding_tasks) - done_count)
    task_stats = {
        'total': len(all_wedding_tasks),
        'done': done_count,
        'in_progress': in_progress_count,
        'remaining': remaining_task_count,
    }
    task_total = task_stats['total'] or 1
    task_progress = round((done_count / task_total) * 100)

    # Smart 3-tier chronological priority for Fokus Persiapan:
    # Tier 0: Overdue (due_date <= today OR past phase still incomplete)
    # Tier 1: Active current phase OR due within 14 days (critical & in_progress first)
    # Tier 2: Nearest upcoming phases by TimelinePhase.sort_order (never alphabetical phase key!)
    soon_cutoff = today_local + timedelta(days=14)
    far_date = date(9999, 12, 31)
    scored_focus = []
    for t in all_wedding_tasks:
        if t.status not in ('todo', 'in_progress'):
            continue
        pm = phase_meta_by_key.get(t.phase)
        rank = pm['rank'] if pm else 999
        ph_obj = pm['obj'] if pm else None
        short_lbl = pm['short'] if pm else t.phase

        is_date_past = bool(t.due_date and t.due_date < today_local)
        is_due_today = bool(t.due_date and t.due_date == today_local)
        is_phase_past = bool(days_before_today is not None and ph_obj and ph_obj.end_day_before > days_before_today)
        is_overdue = is_date_past or is_due_today or is_phase_past
        is_curr = bool(current_phase and t.phase == current_phase.key)
        is_due_soon = bool(t.due_date and today_local < t.due_date <= soon_cutoff)

        if is_overdue:
            tier = 0
            sort_key = (
                0,
                0 if is_date_past else (1 if is_due_today else 2),
                t.due_date or far_date,
                rank,
                0 if t.is_critical else 1,
                0 if t.status == 'in_progress' else 1,
                t.sort_order,
                t.title.lower(),
            )
        elif is_curr or is_due_soon:
            tier = 1
            sort_key = (
                1,
                0 if t.is_critical else 1,
                0 if t.status == 'in_progress' else 1,
                t.due_date or far_date,
                rank,
                t.sort_order,
                t.title.lower(),
            )
        else:
            tier = 2
            sort_key = (
                2,
                rank,
                0 if t.is_critical else 1,
                t.due_date or far_date,
                t.sort_order,
                t.title.lower(),
            )

        t.focus_phase_short = short_lbl
        t.focus_is_overdue = is_overdue
        t.focus_is_current = is_curr
        t.focus_tier = tier
        scored_focus.append((sort_key, t))

    scored_focus.sort(key=lambda pair: pair[0])
    active_tasks = [t for _, t in scored_focus[:10]]

    # Workspace members initials for collaboration avatar stack
    member_initials = [
        (m.user.username[:2] or 'U').upper()
        for m in WeddingMembership.objects.filter(wedding=wedding).select_related('user')[:4]
    ]

    # Compact phase label for narrow mobile KPI hero pill (prevents truncation on 390px)
    current_phase_short = ''
    if current_phase:
        pm_cur = phase_meta_by_key.get(current_phase.key)
        short_prefix = pm_cur['short'] if pm_cur else 'Fase'
        lbl_parts = current_phase.label.split(':', 1)
        if len(lbl_parts) == 2:
            short_topic = lbl_parts[1].split('&')[0].split('/')[0].strip()
            first_word = short_topic.split()[0] if short_topic else ''
            current_phase_short = f"{short_prefix} · {first_word}" if first_word else short_prefix
        else:
            current_phase_short = current_phase.label[:15]

    # Joint Savings summary for KPI 4 (10-Step Milestone Blocks + Contributor Split)
    from finances.models import SavingsGoal, SavingsDeposit
    savings_goal = SavingsGoal.objects.filter(wedding=wedding).first()
    savings_saved = int(savings_goal.total_saved) if savings_goal else 0
    savings_target = int(savings_goal.target_amount) if (savings_goal and savings_goal.target_amount > 0) else 0
    if savings_target == 0 and savings_saved > 0 and wedding.total_budget and wedding.total_budget > 0:
        savings_target = int(wedding.total_budget)
    savings_pct = min(100, round((savings_saved / savings_target) * 100)) if savings_target > 0 else 0
    savings_remaining = max(0, savings_target - savings_saved) if savings_target > 0 else 0
    has_savings_kpi = bool(savings_target > 0 or savings_saved > 0)

    def _fmt_short_rp(val):
        val = float(val or 0)
        if val >= 1_000_000_000:
            return f"{val / 1_000_000_000:.1f} M".replace('.0 M', ' M').replace('.', ',')
        if val >= 1_000_000:
            return f"{val / 1_000_000:.1f} jt".replace('.0 jt', ' jt').replace('.', ',')
        if val >= 1_000:
            return f"{round(val / 1_000)} rb"
        return str(int(val))

    filled_exact = savings_pct / 10.0
    full_blocks = int(filled_exact)
    has_partial_block = (filled_exact - full_blocks) >= 0.25 and full_blocks < 10
    savings_blocks = []
    for idx_b in range(10):
        if idx_b < full_blocks:
            op = round(0.62 + (idx_b / max(1, full_blocks)) * 0.38, 2)
            savings_blocks.append({'is_on': True, 'opacity': op})
        elif idx_b == full_blocks and has_partial_block:
            savings_blocks.append({'is_on': True, 'opacity': 0.35})
        else:
            savings_blocks.append({'is_on': False, 'opacity': 1})

    savings_split = []
    if savings_goal:
        dep_totals = {}
        for dep_row in SavingsDeposit.objects.filter(goal=savings_goal).values('depositor').annotate(total=Sum('amount')):
            dep_name = (dep_row['depositor'] or 'Bersama').strip() or 'Bersama'
            dep_totals[dep_name] = dep_totals.get(dep_name, 0) + int(dep_row['total'] or 0)
        # Prefer Pria & Wanita order when both exist; otherwise top 2 depositors
        if 'Pria' in dep_totals and 'Wanita' in dep_totals:
            ordered_deps = [('Pria', dep_totals['Pria']), ('Wanita', dep_totals['Wanita'])]
        else:
            ordered_deps = sorted(dep_totals.items(), key=lambda kv: kv[1], reverse=True)[:2]
        if len(ordered_deps) >= 2 or (len(ordered_deps) == 1 and ordered_deps[0][0] in ('Pria', 'Wanita')):
            for d_name, d_amt in ordered_deps:
                short_dep = d_name if len(d_name) <= 10 else (d_name[:9] + '.')
                savings_split.append({'label': short_dep, 'short_val': _fmt_short_rp(d_amt)})

    overdue_tasks_count = sum(1 for _, t in scored_focus if getattr(t, 'focus_is_overdue', False))
    critical_tasks_count = sum(1 for _, t in scored_focus if getattr(t, 'is_critical', False))

    context = {
        'days_remaining': days_remaining,
        'current_phase': current_phase,
        'current_phase_short': current_phase_short,
        'budget_remaining': budget_remaining,
        'total_actual': total_actual,
        'total_paid': total_paid,
        'paid_pct': paid_pct,
        'top_budget_bars': top_budget_bars,
        'sankey_data_json': sankey_data_json,
        'booked_vendors': booked_vendors,
        'booked_vendors_total': booked_vendors_total,
        'guest_stats': guest_stats,
        'rsvp_pct': rsvp_pct,
        'phase_matrix': phase_matrix,
        'gauge_phases': gauge_phases,
        'gauge_phases_json': gauge_phases_json,
        'active_gauge_phase': active_gauge_phase,
        'task_stats': task_stats,
        'task_progress': task_progress,
        'overdue_items': overdue_items,
        'active_tasks': active_tasks,
        'member_initials': member_initials,
        'savings_saved': savings_saved,
        'savings_target': savings_target,
        'savings_pct': savings_pct,
        'savings_remaining': savings_remaining,
        'has_savings_kpi': has_savings_kpi,
        'savings_blocks': savings_blocks,
        'savings_split': savings_split,
        'overdue_tasks_count': overdue_tasks_count,
        'critical_tasks_count': critical_tasks_count,
    }
    return render(request, 'core/dashboard.html', context)


@login_required
@owner_required
def settings_view(request):
    """Edit wedding workspace settings, role-bound invitations, privacy controls & collaborators."""
    wedding = request.wedding
    hide_budget_fields = (request.wedding_role == 'wo_manager')
    lock_couple_names = (request.wedding_role == 'wo_manager')

    if request.method == 'POST':
        form = WeddingSettingsForm(
            request.POST,
            instance=wedding,
            hide_budget_fields=hide_budget_fields,
            lock_couple_names=lock_couple_names,
        )
        if form.is_valid():
            form.save()
            messages.success(request, 'Pengaturan berhasil disimpan.')
            if request.htmx:
                return render(request, 'core/partials/settings_form.html', {'form': form})
            return redirect('core:settings')
    else:
        form = WeddingSettingsForm(
            instance=wedding,
            hide_budget_fields=hide_budget_fields,
            lock_couple_names=lock_couple_names,
        )

    memberships = (
        WeddingMembership.objects
        .filter(wedding=wedding)
        .select_related('user')
        .order_by('joined_at')
    )
    invitations = (
        WorkspaceInvitation.objects
        .filter(wedding=wedding, is_active=True)
        .order_by('-created_at')
    )

    role = request.wedding_role
    if role in ('owner', 'admin'):
        allowed_invite_roles = [
            ('co_owner', 'Co-Owner (Pasangan)'),
            ('wo_manager', 'WO Manager'),
            ('crew', 'Crew / Operasional'),
        ]
    elif role == 'wo_manager':
        allowed_invite_roles = [
            ('owner', 'Wedding Owner (Pengantin, maks. 2 orang)'),
            ('crew', 'Crew / Operasional'),
        ]
    else:
        allowed_invite_roles = [
            ('crew', 'Crew / Operasional'),
        ]

    return render(request, 'core/settings.html', {
        'form': form,
        'memberships': memberships,
        'invitations': invitations,
        'allowed_invite_roles': allowed_invite_roles,
    })


@login_required
@owner_required
def regenerate_invite_code_view(request):
    """Generate a fresh 8-character legacy invite code."""
    if request.method == 'POST':
        request.wedding.regenerate_invite_code()
        messages.success(request, f'Kode undangan baru dibuat: {request.wedding.invite_code}')
    return redirect('core:settings')


@login_required
@owner_required
def create_invitation_view(request):
    """Create a role-bound WorkspaceInvitation code."""
    if request.method == 'POST':
        role_req = request.POST.get('role', 'crew')
        actor_role = request.wedding_role

        allowed = {'crew'}
        if actor_role in ('owner', 'admin'):
            allowed = {'co_owner', 'wo_manager', 'crew', 'owner'}
        elif actor_role == 'wo_manager':
            allowed = {'owner', 'crew'}

        if role_req not in allowed:
            messages.error(request, 'Anda tidak memiliki izin membuat undangan untuk peran tersebut.')
            return redirect('core:settings')

        max_uses = 2 if role_req == 'owner' else (1 if role_req == 'co_owner' else None)
        inv = WorkspaceInvitation.objects.create(
            wedding=request.wedding,
            role=role_req,
            max_uses=max_uses,
            created_by=request.user,
        )
        messages.success(request, f'Kode undangan {inv.get_role_display()} dibuat: {inv.code}')
    return redirect('core:settings')


@login_required
@owner_required
def revoke_invitation_view(request, pk):
    """Deactivate a WorkspaceInvitation."""
    if request.method == 'POST':
        inv = get_object_or_404(WorkspaceInvitation, pk=pk, wedding=request.wedding)
        inv.is_active = False
        inv.save(update_fields=['is_active'])
        messages.info(request, f'Kode undangan {inv.code} dinonaktifkan.')
    return redirect('core:settings')


@login_required
@couple_only_required
def toggle_wo_privacy_view(request):
    """Allow Wedding Owner / Co-Owner (or Admin) to toggle WO Manager access to Anggaran & Kas."""
    if request.method == 'POST':
        wedding = request.wedding
        wedding.allow_wo_budget_access = not wedding.allow_wo_budget_access
        wedding.save(update_fields=['allow_wo_budget_access'])
        state_text = 'diizinkan' if wedding.allow_wo_budget_access else 'dikunci (privat)'
        messages.success(request, f'Akses WO Manager ke Anggaran & Kas sekarang {state_text}. Tabungan tetap privat.')
    return redirect('core:settings')


@login_required
@owner_required
def manage_member_view(request, pk):
    """Update role or remove a workspace member (Owner/Admin full; WO Manager can remove crew)."""
    actor_role = request.wedding_role
    if actor_role not in ('owner', 'admin', 'wo_manager'):
        messages.error(request, 'Anda tidak memiliki izin untuk mengelola anggota.')
        return redirect('core:settings')

    if request.method == 'POST':
        member = get_object_or_404(WeddingMembership, pk=pk, wedding=request.wedding)
        if member.user_id == request.user.id or (member.role == 'owner' and actor_role != 'admin'):
            messages.error(request, 'Tidak dapat mengubah atau menghapus Owner utama workspace.')
            return redirect('core:settings')

        if actor_role == 'wo_manager' and member.role != 'crew':
            messages.error(request, 'WO Manager hanya dapat mengelola anggota dengan peran Crew.')
            return redirect('core:settings')

        action = request.POST.get('action')
        if action == 'remove':
            # Prevent owner from kicking the managing WO on an agency-managed project
            if actor_role == 'owner' and member.role == 'wo_manager' and request.wedding.managed_by_id == member.user_id:
                messages.error(request, 'WO pengelola utama tidak dapat dihapus dari project yang dikelola WO.')
                return redirect('core:settings')
            username = member.user.username
            member.delete()
            messages.success(request, f'{username} telah dihapus dari workspace.')
        elif action == 'set_role' and actor_role in ('owner', 'admin'):
            new_role = request.POST.get('role')
            if new_role in ('co_owner', 'wo_manager', 'crew'):
                try:
                    member.role = new_role
                    member.save()
                except ValidationError as exc:
                    messages.error(request, exc.messages[0])
                else:
                    messages.success(request, f'Peran {member.user.username} diperbarui menjadi {member.get_role_display()}.')
    return redirect('core:settings')

@login_required
@workspace_required
def guide_view(request):
    return render(request, 'core/guide.html')


@login_required
@workspace_required
def tutorial_state_api(request):
    """JSON endpoint to read or update the user's interactive tutorial state."""
    from core.tutorial import get_tutorial_context, get_tutorial_membership, save_tutorial_membership_state

    if request.method == 'POST':
        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except (ValueError, UnicodeDecodeError):
            payload = request.POST.dict()

        valid_statuses = dict(WeddingMembership.TUTORIAL_STATUS_CHOICES)
        new_status = payload.get('status')
        if new_status not in valid_statuses:
            new_status = None

        new_step = payload.get('step')
        if new_step is not None:
            try:
                new_step = max(0, int(new_step))
            except (TypeError, ValueError):
                new_step = None

        membership = get_tutorial_membership(request)
        if membership:
            current_state = dict(membership.tutorial_state or {})
        else:
            sess = request.session.get(f'admin_tutorial_{request.wedding.pk}') or {}
            current_state = dict(sess.get('state') or {})

        state_changed = False
        if payload.get('reset'):
            current_state['completed_missions'] = []
            state_changed = True
            new_status = 'in_progress'
            new_step = 0

        if 'completed_mission' in payload and payload['completed_mission']:
            completed = list(current_state.get('completed_missions') or [])
            mk = str(payload['completed_mission'])
            if mk not in completed:
                completed.append(mk)
                current_state['completed_missions'] = completed
                state_changed = True

        if 'phase' in payload:
            current_state['phase'] = str(payload['phase'])
            state_changed = True

        save_tutorial_membership_state(
            request,
            status=new_status,
            step=new_step,
            state=current_state if state_changed else None,
        )

    return JsonResponse({'ok': True, 'tutorial': get_tutorial_context(request)})


@login_required
@workspace_required
def tutorial_sample_api(request):
    """JSON endpoint to insert safe, clearly-labeled sample data for a tutorial mission."""
    from core.tutorial import create_sample_data_for_mission, get_tutorial_context

    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'Method not allowed'}, status=405)

    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        payload = request.POST.dict()

    mission_key = str(payload.get('mission') or '').strip()
    ok, msg = create_sample_data_for_mission(request, mission_key)
    status_code = 200 if ok else 400
    return JsonResponse({
        'ok': ok,
        'mission': mission_key,
        'message': msg,
        'tutorial': get_tutorial_context(request),
    }, status=status_code)


@login_required
@workspace_required
def tutorial_cleanup_api(request):
    """
    JSON endpoint to surgically delete/revert all sample data created during the tutorial.
    Optionally accepts `finish_status` ('completed' or 'dismissed') to finalize the tour atomically.
    """
    from core.tutorial import cleanup_sample_data, get_tutorial_context, get_tutorial_membership, save_tutorial_membership_state

    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'Method not allowed'}, status=405)

    try:
        payload = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        payload = request.POST.dict()

    deleted_count = cleanup_sample_data(request)

    finish_status = payload.get('finish_status')
    if finish_status in ('completed', 'dismissed'):
        membership = get_tutorial_membership(request)
        if membership:
            state = dict(membership.tutorial_state or {})
        else:
            sess = request.session.get(f'admin_tutorial_{request.wedding.pk}') or {}
            state = dict(sess.get('state') or {})
        state['phase'] = 'action'
        save_tutorial_membership_state(request, status=finish_status, step=0, state=state)

    return JsonResponse({
        'ok': True,
        'deleted_count': deleted_count,
        'message': 'Semua data contoh Tur Praktik telah dibersihkan — workspace kamu siap dipakai!',
        'tutorial': get_tutorial_context(request),
    })
