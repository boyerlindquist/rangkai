"""
Curated Wedding Vendor Directory views:
1. Inside-app HTMX Directory Picker & 1-Click Shortlist (with B2B WO whitelabel protection).
2. Public SEO Directory (/direktori/, /direktori/<city>/, /direktori/<city>/<category>/).
3. Inbound B2B Vendor Claim / Correction / Removal endpoint (/direktori/claim/).
4. Dynamic sitemap.xml & robots.txt for Google indexing.
"""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
import json

from core.decorators import owner_required
from core.models import WeddingMembership
from vendors.models import DirectoryClaimRequest, DirectoryVendor, VendorCandidate
from vendors.views import _get_workspace_weights


CLICKY_STORE_URL = 'https://clicky.id/eigenstudio'
PUBLIC_TEASER_LIMIT = 6

CITY_META = {
    'bandung': {
        'name': 'Bandung',
        'area': 'Kota Bandung, Lembang, Dago & Cimahi',
        'tagline': 'Outdoor Villa Lembang, Resto Intimate, Hotel & Gedung',
        'market_tip': 'Cek Plan B hujan untuk venue outdoor Lembang/Dago & jam curfew sound system malam.',
        'lat': -6.9175,
        'lng': 107.6191,
        'clicky_url': 'https://clicky.id/eigenstudio/data-vendor-bandung',
    },
    'jakarta': {
        'name': 'Jakarta',
        'area': 'Jakarta Selatan, Pusat, Barat, Timur & Utara',
        'tagline': 'Gedung Favorit, Resto Intimate Jaksel & Ballroom 4-5*',
        'market_tip': 'Pastikan kebijakan biaya rekanan (corkage) gedung Rp 5-15 jt sebelum DP.',
        'lat': -6.2088,
        'lng': 106.8456,
        'clicky_url': 'https://clicky.id/eigenstudio/data-vendor-jakarta',
    },
    'surabaya': {
        'name': 'Surabaya',
        'area': 'Surabaya & Sidoarjo',
        'tagline': 'Ballroom Hotel, Outdoor Garden & Gedung Serbaguna',
        'market_tip': 'Untuk acara siang semi-outdoor, pastikan tersedia AC standing atau jadwal sore-malam.',
        'lat': -7.2575,
        'lng': 112.7521,
        'clicky_url': 'https://clicky.id/eigenstudio/data-vendor-surabaya',
    },
    'yogyakarta': {
        'name': 'Yogyakarta',
        'area': 'Kota Yogyakarta, Sleman, Kaliurang & Bantul',
        'tagline': 'Joglo Heritage, Villa Sleman, Hotel & Pendopo',
        'market_tip': 'Cek kapasitas parkir bus tamu luar kota & genset cadangan untuk venue Joglo/Kaliurang.',
        'lat': -7.7956,
        'lng': 110.3695,
        'clicky_url': 'https://clicky.id/eigenstudio/data-vendor-yogyakarta',
    },
    'bali': {
        'name': 'Bali',
        'area': 'Uluwatu, Ubud, Canggu, Seminyak, Nusa Dua & Denpasar',
        'tagline': 'Villa Cliffside, Beachfront Resort & Intimate Destination',
        'market_tip': 'Wajib tanyakan Biaya Banjar (Rp 3-10 jt), pajak ++21%, curfew musik WITA & min. stay villa.',
        'lat': -8.6705,
        'lng': 115.2126,
        'clicky_url': 'https://clicky.id/eigenstudio/data-vendor-bali',
    },
    'pekanbaru': {
        'name': 'Pekanbaru',
        'area': 'Kota Pekanbaru & sekitarnya (Riau)',
        'tagline': 'Resto Intimate, Outdoor Villa, Hotel & Gedung Riau',
        'market_tip': 'Cek Plan B hujan untuk venue taman/outdoor & konfirmasi katering luar (corkage).',
        'lat': 0.5071,
        'lng': 101.4478,
        'clicky_url': 'https://clicky.id/eigenstudio/data-vendor-pekanbaru',
    },
    'bogor': {
        'name': 'Bogor',
        'area': 'Kota Bogor, Sentul, Puncak, Cibinong & Ciawi',
        'tagline': 'Villa & Resort Outdoor Sentul-Puncak, Resto Garden & Hotel',
        'market_tip': 'Bogor & Puncak rawan hujan sore: siapkan Plan B tenda transparan/semi-indoor & cek jadwal ganjil-genap Puncak akhir pekan.',
        'lat': -6.5971,
        'lng': 106.8060,
        'clicky_url': 'https://clicky.id/eigenstudio/data-vendor-bogor',
    },
    'bekasi': {
        'name': 'Bekasi',
        'area': 'Kota Bekasi, Summarecon, Harapan Indah, Grand Galaxy & Cikarang',
        'tagline': 'Gedung Favorit, Clubhouse Outdoor, Resto Intimate & Hotel 4*',
        'market_tip': 'Cek akses tol & kapasitas parkir di koridor Summarecon/Kalimalang/Jatiasih serta biaya rekanan katering (corkage) sebelum DP.',
        'lat': -6.2383,
        'lng': 106.9756,
        'clicky_url': 'https://clicky.id/eigenstudio/data-vendor-bekasi',
    },
    'tangerang': {
        'name': 'Tangerang',
        'area': 'Tangerang, Tangsel, BSD City, Gading Serpong, Alam Sutera & Bintaro',
        'tagline': 'Glasshouse & Outdoor BSD-Bintaro, Hotel 4-5* Serpong & Gedung',
        'market_tip': 'Koridor BSD, Serpong & Bintaro kaya opsi glasshouse dan hotel 4-5*: wajib tanya biaya charge vendor non-rekanan & pajak ++21%.',
        'lat': -6.2442,
        'lng': 106.6525,
        'clicky_url': 'https://clicky.id/eigenstudio/data-vendor-tangerang',
    },
    'depok': {
        'name': 'Depok',
        'area': 'Margonda, Cinere, Sawangan, Beji, Cimanggis & Grand Depok City',
        'tagline': 'Outdoor Pendopo Sawangan-Cinere, Resto Intimate & Hotel Margonda',
        'market_tip': 'Sawangan & Cinere banyak venue taman/pendopo asri berharga ramah; untuk koridor Margonda perhatikan kemacetan akhir pekan & slot parkir.',
        'lat': -6.4025,
        'lng': 106.7942,
        'clicky_url': 'https://clicky.id/eigenstudio/data-vendor-depok',
    },
}

CATEGORY_SLUG_TO_CODE = {
    'venue': 'venue',
    'catering': 'catering',
    'dekorasi': 'decoration',
    'mua-attire': 'mua_attire',
    'dokumentasi': 'documentation',
    'wo': 'wo_package',
    'mc-hiburan': 'entertainment',
    'undangan-souvenir': 'invitation_souvenir',
}
CATEGORY_CODE_TO_SLUG = {v: k for k, v in CATEGORY_SLUG_TO_CODE.items()}
CATEGORY_LABELS = dict(DirectoryVendor.CATEGORY_CHOICES)

CATEGORY_NAV_LIST = [
    {'code': code, 'slug': CATEGORY_CODE_TO_SLUG[code], 'label': label}
    for code, label in DirectoryVendor.CATEGORY_CHOICES
]


def is_wo_client_workspace(request):
    """
    True when the viewer is a Couple (owner/co_owner) inside a WO-managed whitelabel workspace.
    Used to hide competing WO listings from a WO agency's clients.
    """
    wedding = getattr(request, 'wedding', None)
    if not wedding:
        return False
    role = getattr(request, 'wedding_role', None)
    if role not in ('owner', 'co_owner'):
        return False
    if getattr(wedding, 'managed_by_id', None):
        return True
    return WeddingMembership.objects.filter(wedding=wedding, role='wo_manager').exists()


def _visible_directory_qs(request=None):
    """
    Hybrid instant-use directory queryset:
    - Public/guests see only approved active listings.
    - Logged-in contributors immediately see their own pending submissions (so WO can use them right away)
      while other users only see approved listings. Contributor identity is never exposed publicly.
    """
    base = DirectoryVendor.objects.filter(is_active=True)
    if request is not None and getattr(request, 'user', None) and request.user.is_authenticated:
        return base.filter(
            Q(submission_status='approved')
            | Q(submission_status='pending', submitted_by=request.user)
        )
    return base.filter(submission_status='approved')


def _get_available_cities():
    rows = (
        DirectoryVendor.objects.filter(is_active=True, submission_status='approved')
        .values('city_slug', 'city_name')
        .annotate(
            total=Count('id'),
            venue_count=Count('id', filter=Q(category='venue')),
            wa_count=Count('id', filter=Q(wa_digits__startswith='628')),
        )
        .order_by('-total', 'city_name')
    )
    out = []
    for r in rows:
        meta = CITY_META.get(r['city_slug'], {})
        out.append({
            'slug': r['city_slug'],
            'name': meta.get('name') or r['city_name'],
            'area': meta.get('area') or r['city_name'],
            'tagline': meta.get('tagline') or f"Vendor Wedding Terkurasi {r['city_name']}",
            'market_tip': meta.get('market_tip') or '',
            'total': r['total'],
            'venue_count': r['venue_count'],
            'wa_count': r['wa_count'],
        })
    return out


def _apply_directory_filters(qs, q='', city='', category='', subsegment='', sort='curated', wa_only=False):
    if city:
        qs = qs.filter(city_slug=city)
    if category:
        qs = qs.filter(category=category)
    if subsegment:
        qs = qs.filter(subsegment=subsegment)
    if wa_only:
        qs = qs.filter(wa_digits__startswith='628')
    if q:
        qs = qs.filter(
            Q(name__icontains=q)
            | Q(subsegment__icontains=q)
            | Q(address__icontains=q)
            | Q(description__icontains=q)
            | Q(instagram_handle__icontains=q)
        )
    if sort == 'rating':
        qs = qs.order_by('-rating', '-review_count', 'rank_order')
    elif sort == 'reviews':
        qs = qs.order_by('-review_count', '-rating', 'rank_order')
    else:
        qs = qs.order_by('-is_featured', 'rank_order', '-rating')
    return qs


def _serialize_directory_vendor(dv, shortlisted_ids):
    city_meta = CITY_META.get(dv.city_slug, {})
    return {
        'id': dv.pk,
        'name': dv.name,
        'city_slug': dv.city_slug,
        'city_name': dv.city_name,
        'category': dv.category,
        'category_label': dv.get_category_display(),
        'subsegment': dv.subsegment or '',
        'rating': f'{dv.rating:.1f}' if dv.rating is not None else '',
        'review_count': dv.review_count or 0,
        'followers_label': dv.followers_label or '',
        'phone': dv.phone or '',
        'has_wa': dv.has_wa_mobile,
        'wa_chat_url': dv.wa_chat_url,
        'instagram_handle': dv.instagram_handle or '',
        'instagram_url': dv.instagram_url or '',
        'external_url': dv.external_url or '',
        'external_label': dv.external_label or '',
        'description': dv.description or '',
        'address': dv.address or '',
        'has_coordinates': dv.has_coordinates,
        'lat': dv.latitude,
        'lng': dv.longitude,
        'city_lat': city_meta.get('lat', -6.2088),
        'city_lng': city_meta.get('lng', 106.8456),
        'maps_embed_url': dv.maps_embed_url,
        'maps_open_url': dv.maps_open_url,
        'is_shortlisted': dv.pk in shortlisted_ids,
        'is_pending': dv.submission_status == 'pending',
        'shortlist_url': reverse('vendors:directory_shortlist', kwargs={'pk': dv.pk}),
    }


@login_required
@owner_required
def directory_explore(request):
    """
    Dedicated inside-app Direktori Vendor page (/vendors/explore/):
    Google Search-style horizontal rows on the left + sticky live Google Maps
    Knowledge Panel iframe on the right (single iframe, zero lag).
    """
    wedding = request.wedding
    hide_wo = is_wo_client_workspace(request)

    q = (request.GET.get('q') or '').strip()
    city = (request.GET.get('city') or '').strip().lower()
    category = (request.GET.get('category') or '').strip()
    subsegment = (request.GET.get('subsegment') or '').strip()
    sort = (request.GET.get('sort') or 'curated').strip()
    wa_only = request.GET.get('wa') in ('1', 'true', 'on')
    page_num = request.GET.get('page', '1')

    base_qs = _visible_directory_qs(request)
    if hide_wo:
        base_qs = base_qs.exclude(category='wo_package')
        if category == 'wo_package':
            category = ''

    # Subsegments for the selected city & category
    sub_qs = base_qs
    if city:
        sub_qs = sub_qs.filter(city_slug=city)
    if category:
        sub_qs = sub_qs.filter(category=category)
    subsegments = list(
        sub_qs.exclude(subsegment='')
        .order_by()
        .values('subsegment')
        .annotate(c=Count('id'))
        .order_by('-c', 'subsegment')[:12]
    )

    qs = _apply_directory_filters(
        base_qs,
        q=q,
        city=city,
        category=category,
        subsegment=subsegment,
        sort=sort,
        wa_only=wa_only,
    )
    paginator = Paginator(qs, 20)
    page_obj = paginator.get_page(page_num)

    shortlisted_ids = set(
        VendorCandidate.objects.filter(wedding=wedding, directory_vendor_id__isnull=False)
        .values_list('directory_vendor_id', flat=True)
    )
    workspace_shortlist_count = VendorCandidate.objects.filter(wedding=wedding).count()

    cities = _get_available_cities()
    total_catalog_count = base_qs.count()
    cats = [c for c in DirectoryVendor.CATEGORY_CHOICES if not (hide_wo and c[0] == 'wo_package')]

    vendors_payload = [_serialize_directory_vendor(dv, shortlisted_ids) for dv in page_obj.object_list]
    has_active_filters = bool(q or city or category or subsegment or wa_only or (sort and sort != 'curated'))

    context = {
        'page_obj': page_obj,
        'cities': cities,
        'dir_categories': cats,
        'subsegments': subsegments,
        'shortlisted_ids': shortlisted_ids,
        'shortlisted_ids_list': list(shortlisted_ids),
        'workspace_shortlist_count': workspace_shortlist_count,
        'selected_city': city,
        'selected_category': category,
        'selected_subsegment': subsegment,
        'selected_sort': sort,
        'wa_only': wa_only,
        'search_q': q,
        'total_matches': paginator.count,
        'total_catalog_count': total_catalog_count,
        'hide_wo': hide_wo,
        'has_active_filters': has_active_filters,
        'vendors_payload': vendors_payload,
        'first_vendor': vendors_payload[0] if vendors_payload else None,
        'city_meta': CITY_META.get(city, {}) if city else {},
    }

    if request.htmx and request.headers.get('HX-Target') == 'dir-results-shell':
        return render(request, 'vendors/partials/directory_explore_results.html', context)

    return render(request, 'vendors/directory_explore.html', context)


# =============================================================================
# TAHAP 1: INSIDE-APP DIRECTORY PICKER & 1-CLICK SHORTLIST
# =============================================================================

@login_required
@owner_required
def directory_picker(request):
    """HTMX endpoint: Search & browse curated DirectoryVendor inside the Vendor workspace drawer."""
    wedding = request.wedding
    hide_wo = is_wo_client_workspace(request)

    q = (request.GET.get('q') or '').strip()
    city = (request.GET.get('city') or '').strip().lower()
    category = (request.GET.get('category') or '').strip()
    subsegment = (request.GET.get('subsegment') or '').strip()
    page_num = request.GET.get('page', '1')

    qs = _visible_directory_qs(request)
    if hide_wo:
        qs = qs.exclude(category='wo_package')
        if category == 'wo_package':
            category = ''

    # Subsegments for the selected category/city
    sub_qs = qs
    if city:
        sub_qs = sub_qs.filter(city_slug=city)
    if category:
        sub_qs = sub_qs.filter(category=category)
    subsegments = list(
        sub_qs.exclude(subsegment='')
        .values_list('subsegment', flat=True)
        .distinct()
        .order_by('subsegment')[:12]
    )

    qs = _apply_directory_filters(qs, q=q, city=city, category=category, subsegment=subsegment)
    paginator = Paginator(qs, 18)
    page_obj = paginator.get_page(page_num)

    shortlisted_ids = set(
        VendorCandidate.objects.filter(wedding=wedding, directory_vendor_id__isnull=False)
        .values_list('directory_vendor_id', flat=True)
    )

    cats = [c for c in DirectoryVendor.CATEGORY_CHOICES if not (hide_wo and c[0] == 'wo_package')]

    context = {
        'page_obj': page_obj,
        'cities': _get_available_cities(),
        'dir_categories': cats,
        'subsegments': subsegments,
        'shortlisted_ids': shortlisted_ids,
        'selected_city': city,
        'selected_category': category,
        'selected_subsegment': subsegment,
        'search_q': q,
        'total_matches': paginator.count,
        'hide_wo': hide_wo,
    }
    return render(request, 'vendors/partials/directory_picker.html', context)


@login_required
@owner_required
@require_POST
def shortlist_directory_vendor(request, pk):
    """1-click copy a DirectoryVendor into the active workspace's VendorCandidate shortlist."""
    wedding = request.wedding
    hide_wo = is_wo_client_workspace(request)

    dv = get_object_or_404(_visible_directory_qs(request), pk=pk)
    if hide_wo and dv.category == 'wo_package':
        raise Http404('Kategori tidak tersedia untuk workspace ini.')

    existing = VendorCandidate.objects.filter(wedding=wedding, directory_vendor=dv).first()
    created = False
    if not existing:
        cfg = _get_workspace_weights(wedding)
        notes_parts = []
        if dv.subsegment:
            notes_parts.append(dv.subsegment)
        if dv.rating:
            notes_parts.append(f'Google Maps {dv.rating} ({dv.review_count} ulasan)')
        if dv.address:
            notes_parts.append(f'Alamat: {dv.address}')
        if dv.description:
            notes_parts.append(dv.description)

        VendorCandidate.objects.create(
            wedding=wedding,
            directory_vendor=dv,
            name=dv.name[:200],
            category=dv.candidate_category,
            contact_pic=(f'@{dv.instagram_handle}' if dv.instagram_handle else '')[:200],
            phone=(dv.phone or '')[:20],
            price_estimate=0,
            offer_link=(dv.instagram_url or dv.external_url or '')[:200],
            status='shortlist',
            score_price=3,
            score_quality=4 if (dv.rating and dv.rating >= 4.6) else 3,
            score_facility=3,
            score_reputation=4 if (dv.rating and dv.rating >= 4.5) else 3,
            weight_price=cfg.weight_price,
            weight_quality=cfg.weight_quality,
            weight_facility=cfg.weight_facility,
            weight_reputation=cfg.weight_reputation,
            notes='\n'.join(notes_parts),
        )
        created = True

    if 'application/json' in (request.headers.get('Accept') or ''):
        return JsonResponse({
            'ok': True,
            'created': created,
            'vendor_id': dv.pk,
            'vendor_name': dv.name,
            'shortlist_count': VendorCandidate.objects.filter(wedding=wedding).count(),
        })

    if request.htmx:
        resp = render(request, 'vendors/partials/directory_shortlist_btn.html', {
            'dv': dv,
            'is_shortlisted': True,
            'just_added': created,
        })
        resp['HX-Trigger'] = 'vendor-directory-added'
        return resp

    if created:
        messages.success(request, f'"{dv.name}" berhasil ditambahkan ke Shortlist Vendor!')
    else:
        messages.info(request, f'"{dv.name}" sudah ada di Shortlist Vendor kamu.')
    next_url = request.POST.get('next')
    if next_url and next_url.startswith('/'):
        return redirect(next_url)
    return redirect('vendors:compare')


# =============================================================================
# TAHAP 2: PUBLIC SEO DIRECTORY (/direktori/)
# =============================================================================

def _public_viewer_context(request):
    """Determine if public directory visitor has unlocked contact access & active wedding shortlist."""
    can_view_contacts = bool(request.user.is_authenticated)
    has_workspace = bool(request.user.is_authenticated and getattr(request, 'wedding', None) and getattr(request, 'wedding_role', None) in ('owner', 'co_owner', 'wo_manager', 'admin'))
    shortlisted_ids = set()
    if has_workspace:
        shortlisted_ids = set(
            VendorCandidate.objects.filter(wedding=request.wedding, directory_vendor_id__isnull=False)
            .values_list('directory_vendor_id', flat=True)
        )
    return {
        'can_view_contacts': can_view_contacts,
        'has_workspace': has_workspace,
        'shortlisted_ids': shortlisted_ids,
    }


def public_directory_home(request):
    """Public SEO Hub: /direktori/ — 6 Cities + Search + Featured Venues."""
    q = (request.GET.get('q') or '').strip()
    city = (request.GET.get('city') or '').strip().lower()
    if city and city in CITY_META:
        target = reverse('public_directory_city', kwargs={'city_slug': city})
        if q:
            return redirect(f'{target}?q={q}')
        return redirect(target)

    cities = _get_available_cities()
    total_vendors = sum(c['total'] for c in cities)
    total_wa = sum(c['wa_count'] for c in cities)
    viewer = _public_viewer_context(request)
    is_teaser_locked = not viewer['can_view_contacts']

    search_results = None
    search_total_count = 0
    if q:
        qs = _apply_directory_filters(DirectoryVendor.objects.filter(is_active=True, submission_status='approved'), q=q)
        search_total_count = qs.count()
        if is_teaser_locked:
            paginator = Paginator(list(qs[:PUBLIC_TEASER_LIMIT]), PUBLIC_TEASER_LIMIT)
            search_results = paginator.get_page(1)
        else:
            paginator = Paginator(qs, 24)
            search_results = paginator.get_page(request.GET.get('page', '1'))

    featured_venues = list(
        DirectoryVendor.objects.filter(is_active=True, submission_status='approved', category='venue', is_featured=True)
        .order_by('-rating', '-review_count')[:6 if is_teaser_locked else 12]
    )

    ctx = {
        'cities': cities,
        'categories_nav': CATEGORY_NAV_LIST,
        'total_vendors': total_vendors,
        'total_wa': total_wa,
        'search_q': q,
        'search_results': search_results,
        'search_total_count': search_total_count,
        'search_locked_remaining': max(0, search_total_count - PUBLIC_TEASER_LIMIT) if is_teaser_locked else 0,
        'is_teaser_locked': is_teaser_locked,
        'clicky_store_url': CLICKY_STORE_URL,
        'featured_venues': featured_venues,
        'seo_title': f'Data {total_vendors:,}+ Vendor Wedding Indonesia 2026 | Rangkai.click',
        'seo_desc': (
            f'Cari {total_vendors:,}+ vendor pernikahan terkurasi di Jabodetabek (Jakarta, Bogor, Depok, Tangerang, Bekasi), '
            'Bandung, Surabaya, Yogyakarta, Bali & Pekanbaru. Venue, catering, dekorasi, MUA, foto/video & WO.'
        ),
        'canonical_path': '/direktori/',
        **viewer,
    }
    return render(request, 'vendors/public_directory_home.html', ctx)


def public_directory_listing(request, city_slug, category_slug=''):
    """Public SEO City & City+Category Directory pages."""
    city_slug = city_slug.lower().strip()
    base_city_qs = DirectoryVendor.objects.filter(is_active=True, submission_status='approved', city_slug=city_slug)
    if not base_city_qs.exists():
        raise Http404('Kota belum tersedia di direktori.')

    cat_code = ''
    cat_label = ''
    if category_slug:
        cat_code = CATEGORY_SLUG_TO_CODE.get(category_slug.lower().strip(), '')
        if not cat_code:
            raise Http404('Kategori tidak ditemukan.')
        cat_label = CATEGORY_LABELS.get(cat_code, '')

    meta = CITY_META.get(city_slug, {})
    first_row = base_city_qs.first()
    city_name = meta.get('name') or (first_row.city_name if first_row else city_slug.title())

    q = (request.GET.get('q') or '').strip()
    subsegment = (request.GET.get('segmen') or '').strip()
    sort = (request.GET.get('sort') or 'curated').strip()

    # Category counts for tabs in this city
    cat_counts_raw = dict(
        base_city_qs.values_list('category').annotate(c=Count('id'))
    )
    city_cat_tabs = []
    for item in CATEGORY_NAV_LIST:
        cnt = cat_counts_raw.get(item['code'], 0)
        if cnt > 0:
            city_cat_tabs.append({**item, 'count': cnt})

    # Subsegment chips for active scope
    sub_qs = base_city_qs.filter(category=cat_code) if cat_code else base_city_qs
    subsegments = list(
        sub_qs.exclude(subsegment='')
        .values('subsegment')
        .annotate(c=Count('id'))
        .order_by('-c')[:10]
    )

    viewer = _public_viewer_context(request)
    is_teaser_locked = not viewer['can_view_contacts']

    qs = _apply_directory_filters(
        base_city_qs,
        q=q,
        category=cat_code,
        subsegment=subsegment,
        sort=sort,
    )
    total_matching_count = qs.count()
    if is_teaser_locked:
        # Anti-leak SEO teaser: show max 6 top sample vendors & disable pagination for guests
        paginator = Paginator(list(qs[:PUBLIC_TEASER_LIMIT]), PUBLIC_TEASER_LIMIT)
        page_obj = paginator.get_page(1)
        locked_remaining_count = max(0, total_matching_count - len(page_obj.object_list))
    else:
        paginator = Paginator(qs, 24)
        page_obj = paginator.get_page(request.GET.get('page', '1'))
        locked_remaining_count = 0

    city_total = base_city_qs.count()
    city_clicky_url = meta.get('clicky_url') or CLICKY_STORE_URL
    if cat_label:
        seo_title = f'{total_matching_count} {cat_label} Wedding {city_name} 2026 | Rangkai.click'
        seo_desc = (
            f'Daftar {total_matching_count} vendor {cat_label} pernikahan terkurasi di {meta.get("area", city_name)}. '
            'Lengkap dengan rating Google Maps, segmen layanan, kontak aktif & simpan shortlist.'
        )
        canonical_path = f'/direktori/{city_slug}/{category_slug}/'
    else:
        seo_title = f'{city_total}+ Vendor Wedding {city_name} 2026 (Venue, Catering, Dekor, MUA, WO) | Rangkai.click'
        seo_desc = (
            f'Data {city_total}+ vendor pernikahan terkurasi di {meta.get("area", city_name)}. '
            f'{meta.get("tagline", "")}. Akses lengkap di Rangkai.click atau versi Excel.'
        )
        canonical_path = f'/direktori/{city_slug}/'

    ctx = {
        'city_slug': city_slug,
        'city_name': city_name,
        'city_area': meta.get('area', city_name),
        'city_tagline': meta.get('tagline', ''),
        'city_tip': meta.get('market_tip', ''),
        'city_total': city_total,
        'city_clicky_url': city_clicky_url,
        'clicky_store_url': CLICKY_STORE_URL,
        'is_teaser_locked': is_teaser_locked,
        'total_matching_count': total_matching_count,
        'locked_remaining_count': locked_remaining_count,
        'active_cat_code': cat_code,
        'active_cat_slug': category_slug,
        'active_cat_label': cat_label,
        'city_cat_tabs': city_cat_tabs,
        'subsegments': subsegments,
        'active_subsegment': subsegment,
        'search_q': q,
        'active_sort': sort,
        'page_obj': page_obj,
        'cities': _get_available_cities(),
        'seo_title': seo_title,
        'seo_desc': seo_desc,
        'canonical_path': canonical_path,
        **viewer,
    }
    return render(request, 'vendors/public_directory_city.html', ctx)


@require_POST
def public_directory_claim(request):
    """Inbound B2B vendor profile claim / correction / removal endpoint."""
    vendor_id = request.POST.get('vendor_id')
    req_type = request.POST.get('request_type', 'claim')
    if req_type not in dict(DirectoryClaimRequest.REQUEST_TYPES):
        req_type = 'claim'
    requester_name = (request.POST.get('requester_name') or '').strip()[:120]
    requester_phone = (request.POST.get('requester_phone') or '').strip()[:32]
    requester_email = (request.POST.get('requester_email') or '').strip()[:120]
    message = (request.POST.get('message') or '').strip()[:1500]
    vendor_name_input = (request.POST.get('vendor_name') or '').strip()[:255]

    if not requester_name or not requester_phone:
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return JsonResponse({'ok': False, 'error': 'Nama dan nomor WhatsApp wajib diisi.'}, status=400)
        messages.error(request, 'Nama dan nomor WhatsApp wajib diisi.')
        return redirect(request.POST.get('next') or 'public_directory_home')

    vendor = None
    if vendor_id and str(vendor_id).isdigit():
        vendor = DirectoryVendor.objects.filter(pk=int(vendor_id)).first()

    DirectoryClaimRequest.objects.create(
        vendor=vendor,
        vendor_name_snapshot=(vendor.name if vendor else vendor_name_input)[:255],
        request_type=req_type,
        requester_name=requester_name,
        requester_phone=requester_phone,
        requester_email=requester_email,
        message=message,
    )

    if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
        return JsonResponse({
            'ok': True,
            'message': 'Permintaan kamu sudah masuk! Tim Rangkai.click akan menghubungi via WhatsApp dalam 1x24 jam.',
        })

    messages.success(request, 'Terima kasih! Permintaan klaim/koreksi profil vendor berhasil dikirim.')
    next_url = request.POST.get('next')
    if next_url and next_url.startswith('/'):
        return redirect(next_url)
    return redirect('public_directory_home')


@login_required
@owner_required
@require_POST
def contribute_directory_vendor(request):
    """
    Allow WO / Couple to anonymously contribute a missing vendor to the directory.
    - Immediately visible to the submitting user (submission_status='pending') so they can
      use & shortlist it right away.
    - Enters Platform Admin 'Kurasi Vendor' queue before becoming visible globally.
    """
    import re
    from django.utils.text import slugify

    name = (request.POST.get('name') or '').strip()[:255]
    raw_city = (request.POST.get('city_slug') or '').strip().lower()
    custom_city = (request.POST.get('custom_city') or '').strip()[:80]
    category = (request.POST.get('category') or 'venue').strip()
    subsegment = (request.POST.get('subsegment') or '').strip()[:120]
    phone = (request.POST.get('phone') or '').strip()[:40]
    ig_raw = (request.POST.get('instagram_handle') or '').strip().lstrip('@').replace('https://instagram.com/', '').replace('https://www.instagram.com/', '').strip('/')[:120]
    address = (request.POST.get('address') or '').strip()[:300]
    description = (request.POST.get('description') or '').strip()[:1000]
    also_shortlist = request.POST.get('also_shortlist') in ('1', 'true', 'on', 'yes')

    lat_val = None
    lng_val = None
    raw_lat = (request.POST.get('latitude') or '').strip()
    raw_lng = (request.POST.get('longitude') or '').strip()
    if raw_lat and raw_lng:
        try:
            parsed_lat = float(raw_lat)
            parsed_lng = float(raw_lng)
            if -90.0 <= parsed_lat <= 90.0 and -180.0 <= parsed_lng <= 180.0:
                lat_val = round(parsed_lat, 6)
                lng_val = round(parsed_lng, 6)
        except (ValueError, TypeError):
            pass

    if not name:
        messages.error(request, 'Nama vendor wajib diisi.')
        return redirect('vendors:directory_explore')

    valid_cats = dict(DirectoryVendor.CATEGORY_CHOICES)
    if category not in valid_cats:
        category = 'venue'

    if raw_city == '__custom__' and custom_city:
        city_name = custom_city
        city_slug = slugify(custom_city)[:40] or 'lainnya'
    elif raw_city in CITY_META:
        city_slug = raw_city
        city_name = CITY_META[raw_city]['name']
    else:
        city_slug = slugify(raw_city or custom_city or 'jakarta')[:40] or 'jakarta'
        city_name = (CITY_META.get(city_slug, {}).get('name') or custom_city or raw_city or 'Jakarta').title()

    digits = re.sub(r'\D', '', phone)
    if digits.startswith('0'):
        wa_digits = '62' + digits[1:]
    elif digits.startswith('62'):
        wa_digits = digits
    elif digits.startswith('8'):
        wa_digits = '62' + digits
    else:
        wa_digits = digits

    ig_url = f'https://www.instagram.com/{ig_raw}/' if ig_raw else ''

    # Auto-approve if submitted by Platform Admin
    is_admin = bool(getattr(request, 'is_platform_admin', False))
    dv = DirectoryVendor.objects.create(
        name=name,
        city_slug=city_slug,
        city_name=city_name,
        category=category,
        subsegment=subsegment,
        phone=phone,
        wa_digits=wa_digits[:30],
        instagram_handle=ig_raw,
        instagram_url=ig_url[:255],
        address=address,
        description=description,
        latitude=lat_val,
        longitude=lng_val,
        is_active=True,
        submission_status='approved' if is_admin else 'pending',
        submitted_by=request.user,
        is_community_contributed=True,
    )

    if also_shortlist and getattr(request, 'wedding', None):
        cfg = _get_workspace_weights(request.wedding)
        notes_parts = [p for p in [subsegment, f'Alamat: {address}' if address else '', description] if p]
        VendorCandidate.objects.create(
            wedding=request.wedding,
            directory_vendor=dv,
            name=dv.name[:200],
            category=dv.candidate_category,
            contact_pic=(f'@{dv.instagram_handle}' if dv.instagram_handle else '')[:200],
            phone=(dv.phone or '')[:20],
            price_estimate=0,
            offer_link=(dv.instagram_url or '')[:200],
            status='shortlist',
            score_price=3,
            score_quality=3,
            score_facility=3,
            score_reputation=3,
            weight_price=cfg.weight_price,
            weight_quality=cfg.weight_quality,
            weight_facility=cfg.weight_facility,
            weight_reputation=cfg.weight_reputation,
            notes='\n'.join(notes_parts),
        )
        messages.success(
            request,
            f'Vendor "{dv.name}" berhasil ditambahkan & langsung masuk Shortlist Evaluasi Vendor! Data juga telah masuk antrean kurasi direktori secara anonim.',
        )
    else:
        messages.success(
            request,
            f'Terima kasih! Vendor "{dv.name}" sudah bisa langsung kamu pakai sekarang, dan sedang menunggu kurasi untuk tampil secara global (anonim).',
        )

    return redirect(f"{reverse('vendors:directory_explore')}?q={dv.name}")


def sitemap_xml(request):
    """Dynamic XML Sitemap for Google indexing of landing + all public directory city/category URLs."""
    scheme = 'https' if not request.get_host().startswith(('127.0.0.1', 'localhost')) else request.scheme
    base = f'{scheme}://{request.get_host()}'

    urls = [
        (f'{base}/', '1.0', 'weekly'),
        (f'{base}/direktori/', '0.9', 'weekly'),
    ]
    cities = _get_available_cities()
    for c in cities:
        urls.append((f"{base}/direktori/{c['slug']}/", '0.8', 'weekly'))
        present_cats = (
            DirectoryVendor.objects.filter(is_active=True, submission_status='approved', city_slug=c['slug'])
            .order_by()
            .values_list('category', flat=True)
            .distinct()
        )
        for cat_code in present_cats:
            cslug = CATEGORY_CODE_TO_SLUG.get(cat_code)
            if cslug:
                urls.append((f"{base}/direktori/{c['slug']}/{cslug}/", '0.7', 'weekly'))

    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, prio, freq in urls:
        lines.append(f'  <url><loc>{loc}</loc><changefreq>{freq}</changefreq><priority>{prio}</priority></url>')
    lines.append('</urlset>')
    return HttpResponse('\n'.join(lines), content_type='application/xml; charset=utf-8')


def robots_txt(request):
    """Public robots.txt advertising sitemap.xml and protecting private app/admin routes."""
    scheme = 'https' if not request.get_host().startswith(('127.0.0.1', 'localhost')) else request.scheme
    base = f'{scheme}://{request.get_host()}'
    body = '\n'.join([
        'User-agent: *',
        'Allow: /',
        'Allow: /direktori/',
        'Disallow: /admin/',
        'Disallow: /platform-admin/',
        'Disallow: /wo/',
        'Disallow: /vendors/',
        'Disallow: /budgets/',
        'Disallow: /guests/',
        'Disallow: /checklist/',
        'Disallow: /operations/',
        f'Sitemap: {base}/sitemap.xml',
    ])
    return HttpResponse(body, content_type='text/plain; charset=utf-8')
