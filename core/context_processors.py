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

    ctx = {
        'is_htmx_main_nav': is_htmx_main_nav,
        'wedding': wedding,
        'wedding_role': role,
        'is_workspace_archived': bool(wedding and wedding.status == 'archived'),
        'account_profile': profile,
        'wo_brand': wo_brand,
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
