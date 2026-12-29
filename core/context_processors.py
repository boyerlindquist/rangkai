"""
Context processor to inject workspace, role, privacy flags, and switcher data into all templates.
"""
import json
from django.conf import settings
from core.models import Wedding, WeddingMembership, resolve_wo_brand
from core.tutorial import get_tutorial_context


def workspace_context(request):
    """Add wedding workspace, role, permission flags, and switcher options to template context."""
    wedding = getattr(request, 'wedding', None)
    role = getattr(request, 'wedding_role', None)
    profile = getattr(request, 'account_profile', None)
    is_platform_admin = getattr(request, 'is_platform_admin', False)
    is_wo_account = bool(profile and profile.is_wo_account)

    is_couple = role in ('owner', 'co_owner')
    is_wo_manager = role == 'wo_manager'
    is_crew = role == 'crew'

    can_access_savings = role in ('owner', 'co_owner', 'admin')
    can_access_vendors = role in ('owner', 'co_owner', 'wo_manager', 'admin')
    can_access_finance = (
        role in ('owner', 'co_owner', 'admin')
        or (role == 'wo_manager' and bool(wedding and wedding.allow_wo_budget_access))
    )
    is_finance_locked_for_wo = (role == 'wo_manager' and not can_access_finance)

    user_weddings = []
    show_workspace_switcher = False
    is_htmx = request.headers.get('HX-Request') == 'true'
    is_htmx_boosted = request.headers.get('HX-Boosted') == 'true'
    is_htmx_history_restore = request.headers.get('HX-History-Restore-Request') == 'true'
    is_htmx_main_nav = (
        request.user.is_authenticated
        and is_htmx
        and is_htmx_boosted
        and not is_htmx_history_restore
        and request.method == 'GET'
        and not request.path.startswith((
            '/login/', '/logout/', '/register/', '/onboarding/',
            '/join/', '/redeem/', '/landing/', '/direktori/',
            '/checkout/', '/password-reset/', '/admin/',
            '/privasi/', '/syarat-ketentuan/', '/kebijakan-refund/',
        ))
    )
    if request.user.is_authenticated and not is_htmx:
        if is_platform_admin:
            user_weddings = list(Wedding.objects.all().order_by('-created_at')[:30])
            show_workspace_switcher = True
        else:
            # Reuse memberships already fetched in WorkspaceMiddleware (0 extra queries!)
            memberships = getattr(request, 'user_memberships', None)
            if memberships is None:
                memberships = list(
                    WeddingMembership.objects
                    .filter(user=request.user)
                    .select_related('wedding')
                    .order_by('-wedding__created_at')
                )
            if is_wo_account:
                user_weddings = [m.wedding for m in memberships]
                show_workspace_switcher = True
            elif len(memberships) > 1:
                user_weddings = [m.wedding for m in memberships]
                show_workspace_switcher = True

    pending_track_events = []
    if not is_htmx and hasattr(request, 'session'):
        raw_events = request.session.pop('pending_track_events', None)
        if isinstance(raw_events, list):
            pending_track_events = raw_events

    wo_brand = None
    if request.user.is_authenticated:
        wo_brand = resolve_wo_brand(wedding=wedding, viewer_profile=profile)

    # Determine whether this workspace involves WO/team collaboration (hide role pills for standalone couples)
    has_wo_collaboration = bool(
        is_wo_manager
        or is_wo_account
        or is_crew
        or is_platform_admin
        or (wedding and getattr(wedding, 'managed_by_id', None))
        or wo_brand
    )

    # Build Opsi 3 Interactive Page Visibility metadata for the 52px topbar pill & popover
    page_visibility = None
    if request.user.is_authenticated and has_wo_collaboration:
        path = request.path or ''
        wo_name = (wo_brand.get('name') if wo_brand else None) or 'Tim WO'
        couple_name = str(wedding) if wedding else 'Pengantin'

        if path.startswith('/wo/'):
            page_visibility = {
                'pill_label': 'WO Saja',
                'tone': 'wo',
                'icon': 'wo',
                'rows': [
                    {'role': 'WO Manager', 'who': wo_name, 'access': 'Akses penuh', 'allowed': True},
                    {'role': 'Pengantin', 'who': 'Semua pasangan', 'access': 'Tidak dapat melihat', 'allowed': False},
                    {'role': 'Crew Hari-H', 'who': 'Tim lapangan', 'access': 'Tidak dapat melihat', 'allowed': False},
                ],
                'note': 'Portal WO hanya terlihat oleh akun agensi Anda. Data antar pasangan terisolasi penuh.',
            }
        elif wedding and '/budgets/invoices/' in path:
            page_visibility = {
                'pill_label': 'WO Saja',
                'tone': 'wo',
                'icon': 'wo',
                'rows': [
                    {'role': 'WO Manager', 'who': wo_name, 'access': 'Bisa lihat & edit', 'allowed': True},
                    {'role': 'Pengantin', 'who': couple_name, 'access': 'Tidak dapat melihat', 'allowed': False},
                    {'role': 'Crew Hari-H', 'who': 'Tim lapangan', 'access': 'Tidak dapat melihat', 'allowed': False},
                ],
                'note': 'Draft invoice hanya terlihat oleh WO. Pengantin hanya menerima PDF resmi yang Anda kirim.',
            }
        elif wedding and '/savings/' in path:
            page_visibility = {
                'pill_label': 'Pengantin Saja',
                'tone': 'pg',
                'icon': 'bride',
                'rows': [
                    {'role': 'Pengantin', 'who': couple_name, 'access': 'Akses penuh', 'allowed': True},
                    {'role': 'WO Manager', 'who': wo_name, 'access': 'Tidak dapat melihat', 'allowed': False},
                    {'role': 'Crew Hari-H', 'who': 'Tim lapangan', 'access': 'Tidak dapat melihat', 'allowed': False},
                ],
                'note': 'Catatan tabungan dan kontribusi pribadi sepenuhnya tersembunyi dari tim WO & Crew.',
            }
        elif wedding and '/budgets/tracker/' in path:
            if wedding.allow_wo_budget_access:
                page_visibility = {
                    'pill_label': 'WO + Pengantin',
                    'tone': 'mix',
                    'icon': 'users',
                    'rows': [
                        {'role': 'Pengantin', 'who': couple_name, 'access': 'Bisa lihat & edit', 'allowed': True},
                        {'role': 'WO Manager', 'who': wo_name, 'access': 'Bisa lihat & catat DP', 'allowed': True},
                        {'role': 'Crew Hari-H', 'who': 'Tim lapangan', 'access': 'Tidak dapat akses', 'allowed': False},
                    ],
                    'note': 'Realisasi vendor & DP otomatis sinkron dengan Anggaran & Pagu Pengantin. Item Privat Pengantin tetap tersembunyi dari WO.',
                }
            else:
                page_visibility = {
                    'pill_label': 'Pengantin Saja',
                    'tone': 'pg',
                    'icon': 'bride',
                    'rows': [
                        {'role': 'Pengantin', 'who': couple_name, 'access': 'Akses penuh', 'allowed': True},
                        {'role': 'WO Manager', 'who': wo_name, 'access': 'Dikunci oleh Pengantin', 'allowed': False},
                        {'role': 'Crew Hari-H', 'who': 'Tim lapangan', 'access': 'Tidak dapat akses', 'allowed': False},
                    ],
                    'note': 'Pengantin mengunci akses keuangan dari WO melalui menu Pengaturan.',
                }
        elif wedding and '/budgets/' in path:
            page_visibility = {
                'pill_label': 'Pengantin Saja',
                'tone': 'pg',
                'icon': 'bride',
                'rows': [
                    {'role': 'Pengantin', 'who': couple_name, 'access': 'Akses penuh (Pagu & Sankey)', 'allowed': True},
                    {'role': 'WO Manager', 'who': wo_name, 'access': 'Tidak dapat melihat', 'allowed': False},
                    {'role': 'Crew Hari-H', 'who': 'Tim lapangan', 'access': 'Tidak dapat melihat', 'allowed': False},
                ],
                'note': 'Plafon total, alokasi kategori, diagram Sankey, dan sumber dana sepenuhnya privat untuk Pengantin.',
            }
        elif wedding and ('/vendors/' in path):
            page_visibility = {
                'pill_label': 'WO + Pengantin',
                'tone': 'mix',
                'icon': 'users',
                'rows': [
                    {'role': 'WO Manager', 'who': wo_name, 'access': 'Bisa lihat & edit', 'allowed': True},
                    {'role': 'Pengantin', 'who': couple_name, 'access': 'Bisa lihat & edit', 'allowed': True},
                    {'role': 'Crew Hari-H', 'who': 'Tim lapangan', 'access': 'Tidak dapat akses', 'allowed': False},
                ],
                'note': 'Kandidat vendor, foto pricelist, dan evaluasi langsung tersinkronisasi antara WO & Pengantin.',
            }
        elif wedding and '/notes/' in path:
            if wedding.allow_wo_notes_access:
                page_visibility = {
                    'pill_label': 'Semua Tim',
                    'tone': 'all',
                    'icon': 'globe',
                    'rows': [
                        {'role': 'Pengantin', 'who': couple_name, 'access': 'Akses penuh', 'allowed': True},
                        {'role': 'WO Manager', 'who': wo_name, 'access': 'Bisa lihat & edit', 'allowed': True},
                        {'role': 'Crew Hari-H', 'who': 'Tim lapangan', 'access': 'Bisa lihat & edit', 'allowed': True},
                    ],
                    'note': 'Pengantin membuka akses catatan untuk tim WO & Crew agar koordinasi rapat tetap sinkron.',
                }
            else:
                page_visibility = {
                    'pill_label': 'Catatan Tim',
                    'tone': 'mix',
                    'icon': 'users',
                    'rows': [
                        {'role': 'Pengantin', 'who': couple_name, 'access': 'Lihat semua catatan', 'allowed': True},
                        {'role': 'WO Manager', 'who': wo_name, 'access': 'Hanya yang dibagikan', 'allowed': True},
                        {'role': 'Crew Hari-H', 'who': 'Tim lapangan', 'access': 'Hanya yang dibagikan', 'allowed': True},
                    ],
                    'note': 'Catatan pribadi Pengantin tersembunyi dari WO & Crew kecuali ditandai Bagikan ke Tim.',
                }
        elif wedding and any(seg in path for seg in ('/checklist/', '/calendar/', '/guests/', '/documents/', '/operations/')):
            page_visibility = {
                'pill_label': 'Semua Tim',
                'tone': 'all',
                'icon': 'globe',
                'rows': [
                    {'role': 'WO Manager', 'who': wo_name, 'access': 'Bisa lihat & edit', 'allowed': True},
                    {'role': 'Pengantin', 'who': couple_name, 'access': 'Bisa lihat & edit', 'allowed': True},
                    {'role': 'Crew Hari-H', 'who': 'Tim lapangan', 'access': 'Bisa lihat & update', 'allowed': True},
                ],
                'note': 'Halaman kolaborasi tim penuh. Perubahan langsung terlihat oleh Pengantin, WO, dan Crew.',
            }
        elif wedding and path in ('/', '/dashboard/'):
            page_visibility = {
                'pill_label': 'Semua Tim',
                'tone': 'all',
                'icon': 'globe',
                'rows': [
                    {'role': 'Pengantin', 'who': couple_name, 'access': 'Ringkasan lengkap + Tabungan', 'allowed': True},
                    {'role': 'WO Manager', 'who': wo_name, 'access': 'Operasional (tanpa Tabungan)', 'allowed': True},
                    {'role': 'Crew Hari-H', 'who': 'Tim lapangan', 'access': 'Ringkasan tugas & acara', 'allowed': True},
                ],
                'note': 'Setiap peran otomatis hanya melihat ringkasan metrik sesuai hak aksesnya.',
            }

    ctx = {
        'is_htmx_main_nav': is_htmx_main_nav,
        'wedding': wedding,
        'wedding_role': role,
        'is_workspace_archived': bool(wedding and wedding.status == 'archived'),
        'account_profile': profile,
        'wo_brand': wo_brand,
        'has_wo_collaboration': has_wo_collaboration,
        'page_visibility': page_visibility,
        'is_platform_admin': is_platform_admin,
        'is_wo_account': is_wo_account,
        'is_wo_manager': is_wo_manager,
        'is_crew': is_crew,
        'is_owner': role == 'owner',
        'is_couple': is_couple,
        'can_access_savings': can_access_savings,
        'can_access_vendors': can_access_vendors,
        'can_access_finance': can_access_finance,
        'is_finance_locked_for_wo': is_finance_locked_for_wo,
        'user_weddings': user_weddings,
        'show_workspace_switcher': show_workspace_switcher,
        'meta_pixel_id': getattr(settings, 'META_PIXEL_ID', ''),
        'ga4_measurement_id': getattr(settings, 'GA4_MEASUREMENT_ID', ''),
        'tiktok_pixel_id': getattr(settings, 'TIKTOK_PIXEL_ID', ''),
        'support_whatsapp_number': getattr(settings, 'SUPPORT_WHATSAPP_NUMBER', ''),
        'pending_track_events_json': json.dumps(pending_track_events),
    }
    if wedding:
        ctx['days_remaining'] = wedding.days_remaining
        tutorial_ctx = get_tutorial_context(request)
        ctx['tutorial_ctx'] = tutorial_ctx
    else:
        ctx['tutorial_ctx'] = None
    return ctx
