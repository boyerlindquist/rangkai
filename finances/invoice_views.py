"""
Official WO Invoice Generator & Branded A4 Print Views (WO Manager & Platform Admin only).
"""
import json
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.models import get_or_create_profile, resolve_wo_brand
from finances.models import (
    BudgetItem,
    DEFAULT_WO_INVOICE_TNC,
    WOInvoice,
    WOInvoiceItem,
    WOInvoicePaymentTerm,
    WOInvoicePreset,
)


def _require_wo_invoice_access(request):
    """Only WO Manager (for this workspace) or Platform Admin may access WO Invoice tools."""
    role = getattr(request, 'wedding_role', None)
    is_admin = getattr(request, 'is_platform_admin', False)
    return is_admin or role == 'wo_manager'


def _parse_decimal(val, default=Decimal('0')):
    if val is None or val == '':
        return default
    try:
        cleaned = str(val).replace('.', '').replace(',', '').strip()
        if not cleaned:
            return default
        return Decimal(cleaned)
    except (InvalidOperation, ValueError):
        try:
            return Decimal(str(val))
        except Exception:
            return default


def _parse_date(val):
    if not val:
        return None
    if isinstance(val, date):
        return val
    try:
        return date.fromisoformat(str(val).strip()[:10])
    except ValueError:
        return None


def _next_invoice_number(wedding, brand_dict, user=None):
    """Generate sequential WO invoice numbers globally per agency per year so numbers never collide across clients."""
    import re
    from django.db.models import Q
    from core.models import Wedding

    prefix = 'INV'
    if brand_dict and brand_dict.get('initials'):
        prefix = f"{brand_dict['initials']}/INV"
    year = timezone.localdate().year
    year_prefix = f"{prefix}/{year}/"

    # Scope across all weddings managed by this WO (or the wedding's WO manager)
    owner_user = getattr(wedding, 'managed_by', None) or user
    if owner_user:
        agency_weddings = Wedding.objects.filter(
            Q(managed_by=owner_user) | Q(memberships__user=owner_user, memberships__role='wo_manager')
        ).distinct()
        existing_qs = WOInvoice.objects.filter(
            Q(wedding__in=agency_weddings) | Q(created_by=owner_user),
            issue_date__year=year,
        ).distinct()
    else:
        existing_qs = WOInvoice.objects.filter(wedding=wedding, issue_date__year=year)

    max_seq = 0
    for num in existing_qs.values_list('invoice_number', flat=True):
        if not num:
            continue
        m = re.search(r'(\d+)\s*$', num.strip())
        if m:
            max_seq = max(max_seq, int(m.group(1)))
    next_seq = max(existing_qs.count() + 1, max_seq + 1)
    return f"{year_prefix}{next_seq:03d}"


def _serialize_invoice(inv):
    return {
        'id': inv.pk,
        'invoice_number': inv.invoice_number,
        'client_name': inv.client_name,
        'event_name': inv.event_name,
        'event_date': inv.event_date.isoformat() if inv.event_date else '',
        'event_venue': inv.event_venue,
        'issue_date': inv.issue_date.isoformat() if inv.issue_date else '',
        'due_date': inv.due_date.isoformat() if inv.due_date else '',
        'pricing_mode': inv.pricing_mode,
        'bundled_total': int(inv.bundled_total or 0),
        'discount_label': inv.discount_label or 'Diskon',
        'discount_amount': int(inv.discount_amount or 0),
        'bank_info_text': inv.bank_info_text or '',
        'terms_and_conditions': inv.terms_and_conditions or '',
        'signer_name': inv.signer_name or '',
        'notes': inv.notes or '',
        'subtotal': int(inv.subtotal),
        'grand_total': int(inv.grand_total),
        'total_paid': int(inv.total_paid),
        'remaining_balance': int(inv.remaining_balance),
        'is_lunas': inv.is_lunas,
        'payment_status_label': inv.payment_status_label,
        'payment_status_key': inv.payment_status_key,
        'items': [
            {
                'title': it.title,
                'description': it.description,
                'qty_label': it.qty_label,
                'duration_label': it.duration_label,
                'original_price': int(it.original_price) if it.original_price else '',
                'price': int(it.price or 0),
            }
            for it in inv.items.all()
        ],
        'payment_terms': [
            {
                'label': t.label,
                'amount': int(t.amount or 0),
                'status_note': t.status_note,
                'is_paid': bool(t.is_paid),
            }
            for t in inv.payment_terms.all()
        ],
    }


@login_required
def wo_invoices_view(request):
    """WO Official Invoice Studio: list, create, edit, preset packages & print A4 PDF."""
    wedding = getattr(request, 'wedding', None)
    if not wedding:
        return redirect('core:wo_portal')
    if not _require_wo_invoice_access(request):
        messages.warning(request, 'Fitur Invoice Klien khusus untuk akun Wedding Organizer.')
        return redirect('finances:dashboard')

    profile = get_or_create_profile(request.user)
    wo_brand = resolve_wo_brand(wedding=wedding, viewer_profile=profile) or {}

    invoices = list(
        WOInvoice.objects
        .filter(wedding=wedding)
        .prefetch_related('items', 'payment_terms')
        .order_by('-issue_date', '-created_at')
    )
    presets = list(WOInvoicePreset.objects.filter(owner=request.user).order_by('name'))

    # Non-private operational budget items available for 1-click import into invoice
    importable_items = list(
        BudgetItem.objects
        .filter(wedding=wedding, is_private_to_couple=False)
        .select_related('category')
        .order_by('category__sort_order', 'name')
    )

    total_billed = sum((inv.grand_total for inv in invoices), Decimal('0'))
    total_collected = sum((inv.total_paid for inv in invoices), Decimal('0'))
    total_outstanding = sum((inv.remaining_balance for inv in invoices), Decimal('0'))
    lunas_count = sum(1 for inv in invoices if inv.is_lunas)
    collected_pct = min(100, int(round((total_collected / total_billed) * 100))) if total_billed > 0 else 0
    lunas_pct = min(100, int(round((lunas_count / len(invoices)) * 100))) if invoices else 0

    default_bank = wo_brand.get('formatted_bank_info') or ''
    default_tnc = wo_brand.get('default_tnc') or DEFAULT_WO_INVOICE_TNC
    default_signer = wo_brand.get('signer_name') or ''

    defaults_payload = {
        'invoice_number': _next_invoice_number(wedding, wo_brand, user=request.user),
        'client_name': str(wedding),
        'event_name': 'Akad & Resepsi',
        'event_date': wedding.wedding_date.isoformat() if wedding.wedding_date else '',
        'event_venue': getattr(wedding, 'venue_name', '') or '',
        'issue_date': timezone.localdate().isoformat(),
        'due_date': '',
        'pricing_mode': 'itemized',
        'bundled_total': 0,
        'discount_label': 'Diskon',
        'discount_amount': 0,
        'bank_info_text': default_bank,
        'terms_and_conditions': default_tnc,
        'default_brand_tnc': default_tnc,
        'standard_tnc': DEFAULT_WO_INVOICE_TNC,
        'signer_name': default_signer,
        'notes': 'Terima kasih atas kepercayaan dan kerja samanya. Penawaran & ketentuan berlaku sesuai kesepakatan.',
    }

    invoices_json = json.dumps([_serialize_invoice(inv) for inv in invoices])
    presets_json = json.dumps([
        {
            'id': p.pk,
            'name': p.name,
            'description': p.description,
            'original_price': int(p.original_price) if p.original_price else '',
            'default_price': int(p.default_price or 0),
        }
        for p in presets
    ])
    budget_items_json = json.dumps([
        {
            'id': bi.pk,
            'name': bi.name,
            'vendor_name': bi.vendor_name or '',
            'title': f"{bi.name}" + (f" ({bi.vendor_name})" if bi.vendor_name else ''),
            'category': bi.category.name if bi.category_id else '',
            'description': bi.notes or '',
            'price': int(bi.actual_cost or 0),
            'paid_amount': int(bi.paid_amount or 0),
            'remaining': max(0, int(bi.actual_cost or 0) - int(bi.paid_amount or 0)),
            'payment_status': bi.payment_status,
            'payment_status_label': bi.get_payment_status_display(),
            'due_date': bi.due_date.strftime('%d %b %Y') if bi.due_date else '',
        }
        for bi in importable_items
    ])

    raw_import_ids = (request.GET.get('import_ids') or '').strip()
    auto_import_ids = [int(x) for x in raw_import_ids.split(',') if x.strip().isdigit()]
    auto_import_all = request.GET.get('import_all') in ('1', 'true', 'yes')
    raw_edit_id = (request.GET.get('edit') or '').strip()
    auto_edit_id = int(raw_edit_id) if raw_edit_id.isdigit() else None
    auto_new = request.GET.get('new') in ('1', 'true', 'yes')

    return render(request, 'finances/wo_invoices.html', {
        'invoices': invoices,
        'presets': presets,
        'total_billed': total_billed,
        'total_collected': total_collected,
        'total_outstanding': total_outstanding,
        'lunas_count': lunas_count,
        'collected_pct': collected_pct,
        'lunas_pct': lunas_pct,
        'wo_brand': wo_brand,
        'defaults_json': json.dumps(defaults_payload),
        'invoices_json': invoices_json,
        'presets_json': presets_json,
        'budget_items_json': budget_items_json,
        'auto_import_ids_json': json.dumps(auto_import_ids),
        'auto_import_all': auto_import_all,
        'auto_edit_id': auto_edit_id,
        'auto_new': auto_new,
        'has_brand_bank': bool(default_bank),
    })


@login_required
@require_POST
def wo_invoice_save_view(request, pk=None):
    """Create or update a WOInvoice with all items & payment terms atomically."""
    wedding = getattr(request, 'wedding', None)
    if not wedding or not _require_wo_invoice_access(request):
        return HttpResponseForbidden('Akses ditolak.')
    if wedding.status == 'archived' and not getattr(request, 'is_platform_admin', False):
        return JsonResponse({'ok': False, 'error': 'Workspace berstatus arsip (lihat saja).'}, status=403)

    try:
        payload = json.loads(request.body.decode('utf-8'))
    except Exception:
        return JsonResponse({'ok': False, 'error': 'Payload JSON tidak valid.'}, status=400)

    if pk:
        invoice = get_object_or_404(WOInvoice, pk=pk, wedding=wedding)
    else:
        invoice = WOInvoice(wedding=wedding, created_by=request.user)

    profile = get_or_create_profile(request.user)
    wo_brand = resolve_wo_brand(wedding=wedding, viewer_profile=profile) or {}

    invoice.invoice_number = (payload.get('invoice_number') or '').strip() or _next_invoice_number(wedding, wo_brand, user=request.user)
    invoice.client_name = (payload.get('client_name') or '').strip() or str(wedding)
    invoice.event_name = (payload.get('event_name') or '').strip() or 'Akad & Resepsi'
    invoice.event_date = _parse_date(payload.get('event_date'))
    invoice.event_venue = (payload.get('event_venue') or '').strip()
    invoice.issue_date = _parse_date(payload.get('issue_date')) or timezone.localdate()
    invoice.due_date = _parse_date(payload.get('due_date'))
    pricing_mode = payload.get('pricing_mode')
    invoice.pricing_mode = pricing_mode if pricing_mode in ('itemized', 'bundled') else 'itemized'
    invoice.bundled_total = max(Decimal('0'), _parse_decimal(payload.get('bundled_total')))
    invoice.discount_label = (payload.get('discount_label') or 'Diskon').strip()[:80]
    invoice.discount_amount = max(Decimal('0'), _parse_decimal(payload.get('discount_amount')))
    invoice.bank_info_text = (payload.get('bank_info_text') or '').strip()
    invoice.terms_and_conditions = (payload.get('terms_and_conditions') or '').strip()
    invoice.signer_name = (payload.get('signer_name') or '').strip()
    invoice.notes = (payload.get('notes') or '').strip()
    invoice.save()

    # Replace line items cleanly
    raw_items = payload.get('items') or []
    invoice.items.all().delete()
    for idx, row in enumerate(raw_items):
        title = (row.get('title') or '').strip()
        desc = (row.get('description') or '').strip('\r\n')
        if not title and not desc:
            continue
        orig_raw = row.get('original_price')
        orig_val = _parse_decimal(orig_raw, default=None) if (orig_raw is not None and str(orig_raw).strip() != '') else None
        if orig_val is not None and orig_val <= 0:
            orig_val = None
        WOInvoiceItem.objects.create(
            invoice=invoice,
            title=title or 'Paket Layanan',
            description=desc,
            qty_label=(row.get('qty_label') or '').strip()[:40],
            duration_label=(row.get('duration_label') or '').strip()[:40],
            original_price=orig_val,
            price=max(Decimal('0'), _parse_decimal(row.get('price'))),
            sort_order=idx,
        )

    # Replace payment terms cleanly
    raw_terms = payload.get('payment_terms') or []
    invoice.payment_terms.all().delete()
    for idx, t in enumerate(raw_terms):
        lbl = (t.get('label') or '').strip()
        note = (t.get('status_note') or '').strip()
        amt = max(Decimal('0'), _parse_decimal(t.get('amount')))
        if not lbl and amt == 0 and not note:
            continue
        WOInvoicePaymentTerm.objects.create(
            invoice=invoice,
            label=lbl or f'Termin {idx + 1}',
            amount=amt,
            status_note=note[:200],
            is_paid=bool(t.get('is_paid')),
            sort_order=idx,
        )

    invoice = WOInvoice.objects.prefetch_related('items', 'payment_terms').get(pk=invoice.pk)
    return JsonResponse({
        'ok': True,
        'invoice': _serialize_invoice(invoice),
        'print_url': f'/budgets/invoices/{invoice.pk}/print/',
    })


@login_required
@require_POST
def wo_invoice_delete_view(request, pk):
    wedding = getattr(request, 'wedding', None)
    if not wedding or not _require_wo_invoice_access(request):
        return HttpResponseForbidden('Akses ditolak.')
    invoice = get_object_or_404(WOInvoice, pk=pk, wedding=wedding)
    num = invoice.invoice_number
    invoice.delete()
    messages.success(request, f'Invoice {num} berhasil dihapus.')
    return redirect('finances:wo_invoices')


@login_required
@require_POST
def wo_invoice_preset_save_view(request):
    """Save reusable package/item preset for the WO user."""
    if not _require_wo_invoice_access(request):
        return HttpResponseForbidden('Akses ditolak.')
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except Exception:
        return JsonResponse({'ok': False, 'error': 'Payload tidak valid.'}, status=400)

    name = (payload.get('name') or '').strip()
    if not name:
        return JsonResponse({'ok': False, 'error': 'Nama template wajib diisi.'}, status=400)

    orig_raw = payload.get('original_price')
    orig_val = _parse_decimal(orig_raw, default=None) if (orig_raw is not None and str(orig_raw).strip() != '') else None
    preset = WOInvoicePreset.objects.create(
        owner=request.user,
        name=name[:160],
        description=(payload.get('description') or '').strip('\r\n'),
        original_price=orig_val if (orig_val and orig_val > 0) else None,
        default_price=max(Decimal('0'), _parse_decimal(payload.get('default_price'))),
    )
    return JsonResponse({
        'ok': True,
        'preset': {
            'id': preset.pk,
            'name': preset.name,
            'description': preset.description,
            'original_price': int(preset.original_price) if preset.original_price else '',
            'default_price': int(preset.default_price or 0),
        },
    })


@login_required
@require_POST
def wo_invoice_preset_delete_view(request, pk):
    if not _require_wo_invoice_access(request):
        return HttpResponseForbidden('Akses ditolak.')
    preset = get_object_or_404(WOInvoicePreset, pk=pk, owner=request.user)
    preset.delete()
    return JsonResponse({'ok': True})


class _PreviewQueryList(list):
    """Mimics Django RelatedManager.all() for unsaved in-memory preview objects."""
    def all(self):
        return self


class _PreviewInvoiceProxy:
    """Unsaved in-memory invoice wrapper compatible with wo_invoice_print.html."""
    def __init__(self, base, items_list, terms_list):
        self._base = base
        self.items = _PreviewQueryList(items_list)
        self.payment_terms = _PreviewQueryList(terms_list)

    def __getattr__(self, name):
        return getattr(self._base, name)

    @property
    def subtotal(self):
        if self._base.pricing_mode == 'bundled':
            return int(self._base.bundled_total or 0)
        return sum(int(it.price or 0) for it in self.items)

    @property
    def grand_total(self):
        return max(0, self.subtotal - int(self._base.discount_amount or 0))

    @property
    def total_paid(self):
        return sum(int(t.amount or 0) for t in self.payment_terms if t.is_paid)

    @property
    def remaining_balance(self):
        return max(0, self.grand_total - self.total_paid)

    @property
    def is_lunas(self):
        return self.grand_total > 0 and self.remaining_balance == 0


def _render_invoice_print_response(request, wedding, invoice, is_preview=False):
    import re
    profile = get_or_create_profile(request.user)
    wo_brand = resolve_wo_brand(wedding=wedding, viewer_profile=profile) or {}

    accent_hex_map = {
        'emerald': '#107a57',
        'sage': '#4f7a65',
        'teal': '#0d7490',
        'navy': '#1e4b85',
        'indigo': '#4348a8',
        'plum': '#73388c',
        'rose': '#b54865',
        'burgundy': '#7c1d2e',
        'terracotta': '#b85535',
        'gold': '#9e6e1b',
        'mocha': '#7a543e',
        'slate': '#334155',
    }
    accent_hex = accent_hex_map.get(wo_brand.get('accent') or 'emerald', '#107a57')

    items_list = list(invoice.items.all())
    has_qty_or_dur = any((it.qty_label or it.duration_label) for it in items_list)
    tnc_lines = [ln for ln in (invoice.terms_and_conditions or '').splitlines()]
    tnc_entries = []
    for raw_ln in tnc_lines:
        s = raw_ln.strip()
        if not s:
            tnc_entries.append({'kind': 'spacer', 'text': ''})
        elif re.match(r'^(I|II|III|IV|V|VI|VII|VIII|IX|X)\.\s+', s):
            tnc_entries.append({'kind': 'heading', 'text': s})
        elif s.startswith(('• ', '- ', '* ')):
            tnc_entries.append({'kind': 'bullet', 'text': s[2:].strip()})
        elif s.startswith('•'):
            tnc_entries.append({'kind': 'bullet', 'text': s[1:].strip()})
        else:
            tnc_entries.append({'kind': 'text', 'text': s})

    return render(request, 'finances/wo_invoice_print.html', {
        'invoice': invoice,
        'wedding': wedding,
        'wo_brand': wo_brand,
        'accent_hex': accent_hex,
        'has_qty_or_dur': has_qty_or_dur,
        'tnc_lines': tnc_lines,
        'tnc_entries': tnc_entries,
        'is_preview': is_preview,
        'printed_at': timezone.localtime(timezone.now()),
    })


@login_required
@require_POST
def wo_invoice_preview_view(request):
    """Live in-memory A4 PDF preview of unsaved invoice form data (zero DB writes)."""
    if not _require_wo_invoice_access(request):
        return HttpResponseForbidden('Akses ditolak.')

    wedding = getattr(request, 'wedding', None)
    if not wedding:
        return HttpResponseForbidden('Workspace pernikahan tidak ditemukan.')

    raw_payload = request.POST.get('payload')
    try:
        if raw_payload:
            payload = json.loads(raw_payload)
        else:
            payload = json.loads(request.body.decode('utf-8') or '{}')
    except (ValueError, UnicodeDecodeError):
        return HttpResponseForbidden('Format preview invoice tidak valid.')

    pricing_mode = payload.get('pricing_mode', 'itemized')
    if pricing_mode not in ('itemized', 'bundled'):
        pricing_mode = 'itemized'

    base_inv = WOInvoice(
        wedding=wedding,
        created_by=request.user,
        invoice_number=(payload.get('invoice_number') or 'DRAFT-PREVIEW').strip()[:60],
        client_name=(payload.get('client_name') or wedding.couple_name or 'Klien').strip()[:160],
        event_name=(payload.get('event_name') or 'Wedding Event').strip()[:160],
        event_date=_parse_date(payload.get('event_date')) or wedding.wedding_date,
        event_venue=(payload.get('event_venue') or '').strip()[:220],
        issue_date=_parse_date(payload.get('issue_date')) or timezone.localdate(),
        due_date=_parse_date(payload.get('due_date')),
        pricing_mode=pricing_mode,
        bundled_total=int(_parse_decimal(payload.get('bundled_total'))),
        discount_label=(payload.get('discount_label') or 'Diskon').strip()[:120],
        discount_amount=int(_parse_decimal(payload.get('discount_amount'))),
        bank_info_text=(payload.get('bank_info_text') or '').strip()[:255],
        terms_and_conditions=(payload.get('terms_and_conditions') or '').strip(),
        signer_name=(payload.get('signer_name') or '').strip()[:120],
        notes=(payload.get('notes') or '').strip(),
    )

    items_list = []
    for idx, row in enumerate(payload.get('items') or []):
        title = (row.get('title') or '').strip()
        desc = (row.get('description') or '').strip('\r\n')
        price = int(_parse_decimal(row.get('price')))
        if not title and not desc and price == 0:
            continue
        orig_raw = row.get('original_price')
        orig_val = int(_parse_decimal(orig_raw)) if orig_raw not in (None, '', 0, '0') else None
        items_list.append(WOInvoiceItem(
            title=(title or 'Item Layanan')[:200],
            description=desc,
            qty_label=(row.get('qty_label') or '').strip()[:40],
            duration_label=(row.get('duration_label') or '').strip()[:60],
            original_price=orig_val,
            price=price,
            sort_order=idx,
        ))

    terms_list = []
    for idx, trow in enumerate(payload.get('payment_terms') or []):
        label = (trow.get('label') or '').strip()
        amt = int(_parse_decimal(trow.get('amount')))
        note = (trow.get('status_note') or '').strip()
        if not label and amt == 0 and not note:
            continue
        terms_list.append(WOInvoicePaymentTerm(
            label=(label or f'Termin {idx + 1}')[:60],
            amount=amt,
            status_note=note[:200],
            is_paid=bool(trow.get('is_paid', False)),
            sort_order=idx,
        ))

    preview_inv = _PreviewInvoiceProxy(base_inv, items_list, terms_list)
    return _render_invoice_print_response(request, wedding, preview_inv, is_preview=True)


@login_required
def wo_invoice_print_view(request, pk):
    """Official A4 Print / Save-as-PDF WO Invoice with running WO Kop Surat & LUNAS stamp."""
    from core.models import WeddingMembership

    invoice = get_object_or_404(
        WOInvoice.objects.select_related('wedding').prefetch_related('items', 'payment_terms'),
        pk=pk,
    )
    wedding = invoice.wedding
    is_admin = getattr(request, 'is_platform_admin', False)
    is_wo_of_wedding = (
        is_admin
        or wedding.managed_by_id == request.user.id
        or WeddingMembership.objects.filter(user=request.user, wedding=wedding, role='wo_manager').exists()
    )
    if not is_wo_of_wedding:
        return HttpResponseForbidden('Akses ditolak.')

    return _render_invoice_print_response(request, wedding, invoice, is_preview=False)
