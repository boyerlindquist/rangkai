"""
Finance views: Budget Dashboard, HTMX endpoints for CRUD.
"""
import calendar
import math
import datetime
import json
from collections import defaultdict
from django.db import transaction
from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import HttpResponse, Http404
from django.db.models import Sum
from django.views.decorators.http import require_POST

from core.decorators import couple_only_required, finance_access_required
from finances.models import BudgetCategory, BudgetItem, ContributionShare, SavingsGoal, SavingsDeposit
from finances.forms import BudgetItemForm, BudgetCategoryForm, BudgetCategoryConfigForm, SavingsGoalForm, SavingsDepositForm
from django.forms import modelformset_factory


def _compute_financial_state(wedding):
    """
    Central financial engine connecting:
    1. SavingsGoal (Dana Terkumpul & Rate Tabungan Bulanan)
    2. BudgetCategory (Rencana Pagu Nominal & Persentase)
    3. BudgetItem (Realisasi Kesepakatan Vendor & Dana Sudah Terpakai/Dibayar)
    """
    goal, _ = SavingsGoal.objects.get_or_create(wedding=wedding)

    # Auto-initialize total_budget & savings target so they stay static even if categories are later deleted
    if not wedding.total_budget and goal.target_amount and goal.target_amount > 0:
        wedding.total_budget = goal.target_amount
        wedding.save(update_fields=['total_budget'])
    elif not goal.target_amount and wedding.total_budget and wedding.total_budget > 0:
        goal.target_amount = wedding.total_budget
        goal.save(update_fields=['target_amount'])

    categories = list(BudgetCategory.objects.filter(wedding=wedding).prefetch_related('items'))
    for cat in categories:
        cat.wedding = wedding
    # Derive flat items list from prefetched categories (0 extra BudgetItem queries)
    items = []
    for cat in categories:
        for it in cat.items.all():
            it.category = cat
            items.append(it)
    items.sort(key=lambda i: (i.due_date is None, i.due_date or datetime.date.max, (i.name or '').lower()))

    total_cat_planned = int(sum(int(c.allocated_amount or 0) for c in categories))
    if not wedding.total_budget and not goal.target_amount and total_cat_planned > 0:
        wedding.total_budget = total_cat_planned
        wedding.save(update_fields=['total_budget'])
        goal.target_amount = total_cat_planned
        goal.save(update_fields=['target_amount'])

    total_saved = int(goal.total_saved or 0)
    monthly_saving_rate = int(goal.monthly_deposit or 0)
    savings_target = int(goal.target_amount or wedding.total_budget or 0)
    total_allocated = int(goal.target_amount or wedding.total_budget or total_cat_planned or 0)
    total_actual = int(sum(int(i.actual_cost or 0) for i in items))
    total_paid = int(sum(int(i.paid_amount or 0) for i in items))
    total_remaining = max(0, total_actual - total_paid)

    # Cash pool math (using Dana Terkumpul from Tabungan)
    available_cash = total_saved - total_paid
    available_cash_positive = max(0, available_cash)
    is_cash_deficit = available_cash < 0
    cash_deficit_amount = abs(available_cash) if is_cash_deficit else 0

    # Overall budget requirement & shortfall against Dana Terkumpul
    effective_total_need = max(total_allocated, total_actual, total_cat_planned)
    shortfall_from_saved = max(0, effective_total_need - total_saved)
    shortfall_vs_plan = max(0, total_allocated - total_saved)
    shortfall_vs_actual = max(0, total_actual - total_saved)
    surplus_from_saved = max(0, total_saved - effective_total_need)

    saved_vs_need_pct = min(100, round((total_saved / effective_total_need) * 100, 1)) if effective_total_need > 0 else (100 if total_saved > 0 else 0)
    paid_of_saved_pct = min(100, round((total_paid / total_saved) * 100, 1)) if total_saved > 0 else 0
    free_of_saved_pct = max(0, round(100 - paid_of_saved_pct, 1)) if total_saved > 0 else 0

    # Time-to-complete estimation based on monthly_saving_rate from Tabungan
    months_needed = 0
    estimated_finish_date = None
    if shortfall_from_saved > 0 and monthly_saving_rate > 0:
        months_needed = math.ceil(shortfall_from_saved / monthly_saving_rate)
        estimated_finish_date = datetime.date.today() + datetime.timedelta(days=months_needed * 30)

    days_remaining = wedding.days_remaining
    months_until_wedding = round(days_remaining / 30, 1) if (days_remaining and days_remaining > 0) else None
    required_monthly_for_dday = None
    is_saving_on_track = True
    if shortfall_from_saved > 0 and days_remaining and days_remaining > 0:
        eff_months = max(1.0, days_remaining / 30.0)
        required_monthly_for_dday = int(math.ceil(shortfall_from_saved / eff_months))
        if monthly_saving_rate > 0 and (months_needed * 30) > days_remaining:
            is_saving_on_track = False

    # Waterfall coverage check across categories using available_cash_positive
    running_free_cash = available_cash_positive
    ready_categories_count = 0
    partial_categories_count = 0
    shortfall_categories_count = 0

    for cat in categories:
        cat_planned = int(cat.allocated_amount or 0)
        cat_actual = int(cat.total_actual or 0)
        cat_paid = int(cat.total_paid or 0)
        cat_need = max(cat_planned, cat_actual)
        cat_unpaid_need = max(0, cat_need - cat_paid)

        covered_by_free_cash = min(running_free_cash, cat_unpaid_need)
        running_free_cash -= covered_by_free_cash

        cat_total_covered = cat_paid + covered_by_free_cash
        cat_shortfall = max(0, cat_need - cat_total_covered)
        cat_coverage_pct = min(100, round((cat_total_covered / cat_need) * 100)) if cat_need > 0 else 100
        cat_months_needed = math.ceil(cat_shortfall / monthly_saving_rate) if (cat_shortfall > 0 and monthly_saving_rate > 0) else 0

        if cat_need == 0:
            coverage_status = 'empty'
        elif cat_paid >= cat_need:
            coverage_status = 'settled'
            ready_categories_count += 1
        elif cat_shortfall == 0:
            coverage_status = 'ready'
            ready_categories_count += 1
        elif cat_total_covered > 0:
            coverage_status = 'partial'
            partial_categories_count += 1
        else:
            coverage_status = 'shortfall'
            shortfall_categories_count += 1

        cat.cat_planned = cat_planned
        cat.cat_actual = cat_actual
        cat.cat_paid = cat_paid
        cat.cat_need = cat_need
        cat.cat_unpaid_need = cat_unpaid_need
        cat.covered_by_free_cash = covered_by_free_cash
        cat.cat_total_covered = cat_total_covered
        cat.cat_shortfall = cat_shortfall
        cat.cat_coverage_pct = cat_coverage_pct
        cat.cat_months_needed = cat_months_needed
        cat.coverage_status = coverage_status

        # Honest category-level budget utilization vs planned pagu
        cat_paid_pct = min(100, round((cat_paid / cat_actual) * 100)) if cat_actual > 0 else 0
        if cat_planned > 0:
            cat_used_pct = round((cat_actual / cat_planned) * 100)
        elif cat_actual > 0:
            cat_used_pct = 100
        else:
            cat_used_pct = 0

        if cat_planned > 0 and cat_actual > cat_planned:
            realization_status = 'overbudget'
        elif cat_used_pct >= 90 and cat_actual > 0:
            realization_status = 'near_limit'
        elif cat_actual > 0:
            realization_status = 'used'
        else:
            realization_status = 'empty'

        cat.cat_paid_pct = cat_paid_pct
        cat.cat_used_pct = cat_used_pct
        cat.realization_status = realization_status

    paid_items = sorted([i for i in items if (i.paid_amount or 0) > 0], key=lambda x: x.paid_amount, reverse=True)
    unpaid_items = sorted([i for i in items if (x_rem := (x.actual_cost if (x := i) else 0) - (i.paid_amount or 0)) > 0], key=lambda x: (x.due_date or datetime.date.max))

    is_over_allocated = (total_cat_planned > total_allocated) and (total_allocated > 0)
    over_allocated_amount = (total_cat_planned - total_allocated) if is_over_allocated else 0
    over_allocated_pct = round((total_cat_planned / total_allocated) * 100, 1) if (is_over_allocated and total_allocated > 0) else 0

    is_under_allocated = (total_cat_planned < total_allocated) and (total_cat_planned > 0)
    under_allocated_amount = (total_allocated - total_cat_planned) if is_under_allocated else 0

    return {
        'goal': goal,
        'categories': categories,
        'items': items,
        'total_saved': total_saved,
        'monthly_saving_rate': monthly_saving_rate,
        'savings_target': savings_target,
        'total_cat_planned': total_cat_planned,
        'unallocated_plan': total_allocated - total_cat_planned,
        'total_allocated': total_allocated,
        'is_over_allocated': is_over_allocated,
        'over_allocated_amount': over_allocated_amount,
        'over_allocated_pct': over_allocated_pct,
        'is_under_allocated': is_under_allocated,
        'under_allocated_amount': under_allocated_amount,
        'total_actual': total_actual,
        'total_paid': total_paid,
        'total_remaining': total_remaining,
        'variance': total_allocated - total_actual,
        'available_cash': available_cash,
        'available_cash_positive': available_cash_positive,
        'is_cash_deficit': is_cash_deficit,
        'cash_deficit_amount': cash_deficit_amount,
        'effective_total_need': effective_total_need,
        'shortfall_from_saved': shortfall_from_saved,
        'shortfall_vs_plan': shortfall_vs_plan,
        'shortfall_vs_actual': shortfall_vs_actual,
        'surplus_from_saved': surplus_from_saved,
        'saved_vs_need_pct': saved_vs_need_pct,
        'paid_of_saved_pct': paid_of_saved_pct,
        'free_of_saved_pct': free_of_saved_pct,
        'months_needed': months_needed,
        'estimated_finish_date': estimated_finish_date,
        'months_until_wedding': months_until_wedding,
        'required_monthly_for_dday': required_monthly_for_dday,
        'is_saving_on_track': is_saving_on_track,
        'ready_categories_count': ready_categories_count,
        'partial_categories_count': partial_categories_count,
        'shortfall_categories_count': shortfall_categories_count,
        'paid_items': paid_items,
        'unpaid_items': unpaid_items,
    }


def _render_operational_budget(request, wedding, is_wo_view):
    """
    Operational Payment Tracker view (Tracker Pembayaran):
    - Default & exclusive view for WO Manager (hides Sankey, total_budget, payer, savings, and couple-private items).
    - Optional operational table view for Couple via ?view=operational.
    """
    today = datetime.date.today()
    categories = list(BudgetCategory.objects.filter(wedding=wedding).prefetch_related('items').order_by('sort_order', 'name'))

    all_items = []
    op_categories = []
    for cat in categories:
        cat_items = []
        for it in cat.items.all():
            if is_wo_view and it.is_private_to_couple:
                continue
            it.category = cat
            deal = int(it.actual_cost or 0)
            paid = int(it.paid_amount or 0)
            rem = max(0, deal - paid)
            is_ov = bool(it.due_date and it.due_date < today and it.payment_status != 'settled')
            it.op_deal = deal
            it.op_paid = paid
            it.op_remaining = rem
            it.op_is_overdue = is_ov
            it.op_paid_pct = min(100, round((paid / deal) * 100)) if deal > 0 else (100 if it.payment_status == 'settled' else 0)
            cat_items.append(it)
            all_items.append(it)

        cat_items.sort(key=lambda x: (
            0 if x.op_is_overdue else (1 if x.payment_status != 'settled' else 2),
            x.due_date is None,
            x.due_date or datetime.date.max,
            (x.name or '').lower(),
        ))
        cat_deal = sum(x.op_deal for x in cat_items)
        cat_paid = sum(x.op_paid for x in cat_items)
        cat_rem = sum(x.op_remaining for x in cat_items)
        cat_overdue = sum(1 for x in cat_items if x.op_is_overdue)
        cat_settled = sum(1 for x in cat_items if x.payment_status == 'settled')
        op_categories.append({
            'cat': cat,
            'items': cat_items,
            'count': len(cat_items),
            'deal': cat_deal,
            'paid': cat_paid,
            'remaining': cat_rem,
            'paid_pct': min(100, round((cat_paid / cat_deal) * 100)) if cat_deal > 0 else 0,
            'overdue_count': cat_overdue,
            'settled_count': cat_settled,
        })

    all_items.sort(key=lambda x: (
        0 if x.op_is_overdue else (1 if x.payment_status != 'settled' else 2),
        x.due_date is None,
        x.due_date or datetime.date.max,
        (x.name or '').lower(),
    ))

    total_deal = sum(x.op_deal for x in all_items)
    total_paid = sum(x.op_paid for x in all_items)
    total_remaining = sum(x.op_remaining for x in all_items)
    paid_pct = min(100, round((total_paid / total_deal) * 100)) if total_deal > 0 else 0

    overdue_items = [x for x in all_items if x.op_is_overdue]
    upcoming_items = [
        x for x in all_items
        if x.due_date and not x.op_is_overdue and x.payment_status != 'settled'
        and x.due_date <= (today + datetime.timedelta(days=14))
    ]
    unpaid_items = [x for x in all_items if x.payment_status != 'settled']
    settled_items = [x for x in all_items if x.payment_status == 'settled']
    overdue_amount = sum(x.op_remaining for x in overdue_items)

    focus_cat_pk = None
    raw_cat = request.GET.get('cat')
    if raw_cat:
        try:
            c_val = int(raw_cat)
            if any(c.pk == c_val for c in categories):
                focus_cat_pk = c_val
        except (ValueError, TypeError):
            pass

    focus_item_pk = None
    raw_item = request.GET.get('item')
    if raw_item:
        try:
            i_val = int(raw_item)
            if any(x.pk == i_val for x in all_items):
                focus_item_pk = i_val
        except (ValueError, TypeError):
            pass

    auto_open_add = (request.GET.get('add') == '1')

    return render(request, 'finances/wo_budget_operational.html', {
        'is_wo_view': is_wo_view,
        'categories': categories,
        'op_categories': op_categories,
        'all_items': all_items,
        'total_deal': total_deal,
        'total_paid': total_paid,
        'total_remaining': total_remaining,
        'paid_pct': paid_pct,
        'overdue_count': len(overdue_items),
        'overdue_amount': overdue_amount,
        'upcoming_count': len(upcoming_items),
        'unpaid_count': len(unpaid_items),
        'settled_count': len(settled_items),
        'total_items_count': len(all_items),
        'payment_status_choices': BudgetItem.PAYMENT_STATUS_CHOICES,
        'payer_choices': BudgetItem.PAYER_CHOICES,
        'focus_cat_pk': focus_cat_pk,
        'focus_item_pk': focus_item_pk,
        'auto_open_add': auto_open_add,
        'today': today,
    })


@login_required
@finance_access_required
def payment_tracker_view(request):
    """Operational Payment Tracker (Tracker Pembayaran): shared Deal/DP/Sisa/Deadline table for WO & Pengantin."""
    wedding = request.wedding
    is_wo_role = (getattr(request, 'wedding_role', None) == 'wo_manager')
    return _render_operational_budget(request, wedding, is_wo_view=is_wo_role)


def _format_rp_compact(amount):
    """Format rupiah compactly for tight chart labels (e.g. Rp23jt, Rp16,5jt, Rp850rb)."""
    val = int(round(amount or 0))
    sign = '-' if val < 0 else ''
    av = abs(val)
    if av >= 1_000_000_000:
        num = f'{av / 1_000_000_000:.1f}'.rstrip('0').rstrip('.').replace('.', ',')
        return f'{sign}Rp{num}M'
    if av >= 1_000_000:
        num = f'{av / 1_000_000:.1f}'.rstrip('0').rstrip('.').replace('.', ',')
        return f'{sign}Rp{num}jt'
    if av >= 1_000:
        num = f'{av / 1_000:.0f}'
        return f'{sign}Rp{num}rb'
    return f'{sign}Rp{av}'


@login_required
@finance_access_required
def budget_dashboard(request):
    """Anggaran & Pagu (Sankey + Plafon + Sumber Dana): private planning view for Pengantin; redirects WO to Tracker Pembayaran."""
    wedding = request.wedding
    is_wo_role = (getattr(request, 'wedding_role', None) == 'wo_manager')
    if is_wo_role or request.GET.get('view') == 'operational':
        return redirect('finances:payment_tracker')

    state = _compute_financial_state(wedding)
    categories = state['categories']
    items = state['items']

    # Cash-out by month (reuses already-loaded sorted items — 0 extra queries)
    cash_out_by_month = {}
    for item in items:
        if not item.due_date:
            continue
        rem = max(0, int((item.actual_cost or 0) - (item.paid_amount or 0)))
        if rem <= 0:
            continue
        month_key = item.due_date.strftime('%Y-%m')
        month_label = item.due_date.strftime('%b %Y')
        if month_key not in cash_out_by_month:
            cash_out_by_month[month_key] = {'label': month_label, 'amount': 0}
        cash_out_by_month[month_key]['amount'] += rem

    cash_out_list = []
    for _, entry in sorted(cash_out_by_month.items()):
        entry['short_amount'] = _format_rp_compact(entry['amount'])
        cash_out_list.append(entry)

    # Split-bill shares
    shares = ContributionShare.objects.filter(wedding=wedding)

    # Payment status breakdown by payer
    payer_breakdown = {}
    for item in items:
        payer = item.get_payer_display()
        if payer not in payer_breakdown:
            payer_breakdown[payer] = {'actual': 0, 'paid': 0}
        payer_breakdown[payer]['actual'] += int(item.actual_cost)
        payer_breakdown[payer]['paid'] += int(item.paid_amount)

    for payer in payer_breakdown:
        payer_breakdown[payer]['remaining'] = payer_breakdown[payer]['actual'] - payer_breakdown[payer]['paid']

    # 3-Layer Sankey:
    # Layer 1: Total Tabungan (Target) [Static Target Amount] (+Belum Ada Sumber Dana if over-allocated)
    # Layer 2: Kategori Anggaran + Belum Dialokasikan (Unused)
    # Layer 3: Rincian Item Pengeluaran
    SOURCE_NODE_NAME = 'Total Tabungan (Target)'
    UNUSED_NODE_NAME = 'Belum Dialokasikan (Unused)'
    OVER_NODE_NAME = 'Belum Ada Sumber Dana'

    static_target = int(state.get('savings_target') or wedding.total_budget or 0)
    remaining_target = static_target
    total_unfunded = 0

    cat_item_links = []
    sankey_raw_data = []
    seen_nodes = {SOURCE_NODE_NAME, UNUSED_NODE_NAME, OVER_NODE_NAME}
    seen_nodes.update(c.name for c in categories)
    item_id_to_label = {}

    for cat in categories:
        cat_alloc = int(cat.allocated_amount or 0)
        cat_items = list(cat.items.all())
        valid_items = [
            i for i in cat_items
            if (i.actual_cost and i.actual_cost > 0) or (i.allocated_amount and i.allocated_amount > 0)
        ]

        total_items_cost = sum(
            int(i.actual_cost if i.actual_cost and i.actual_cost > 0 else i.allocated_amount)
            for i in valid_items
        )

        # Layer 2 -> Layer 3: Category -> Items
        for item in valid_items:
            amount = int(item.actual_cost if item.actual_cost and item.actual_cost > 0 else item.allocated_amount)
            payer = item.get_payer_display()

            # Disambiguate item name if it collides with another node
            item_label = item.name.strip() or f"Item #{item.id}"
            while item_label in seen_nodes:
                item_label += '\u200b'
            seen_nodes.add(item_label)
            item_id_to_label[item.pk] = item_label

            cat_item_links.append({
                'from': cat.name,
                'to': item_label,
                'weight': amount,
                'payer': payer,
                'layer': 2,
                'item_pk': item.pk,
                'cat_pk': cat.pk,
            })

        # Category effective weight in Layer 2
        cat_effective = max(cat_alloc, total_items_cost)
        if cat_effective > 0:
            if static_target > 0:
                funded = min(cat_effective, remaining_target)
                unfunded = cat_effective - funded
                remaining_target -= funded
            else:
                funded = cat_effective
                unfunded = 0

            if funded > 0:
                sankey_raw_data.append({
                    'from': SOURCE_NODE_NAME,
                    'to': cat.name,
                    'weight': funded,
                    'payer': 'Tabungan Bersama',
                    'layer': 1,
                    'kind': 'category',
                    'cat_pk': cat.pk,
                })
            if unfunded > 0:
                total_unfunded += unfunded
                sankey_raw_data.append({
                    'from': OVER_NODE_NAME,
                    'to': cat.name,
                    'weight': unfunded,
                    'payer': OVER_NODE_NAME,
                    'layer': 1,
                    'kind': 'over',
                    'cat_pk': cat.pk,
                })

    # If remaining_target > 0 (e.g. a category was deleted or total category pagu < static target),
    # flow the remaining balance into the Layer 2 'Belum Dialokasikan (Unused)' branch so it never disappears!
    if remaining_target > 0:
        sankey_raw_data.append({
            'from': SOURCE_NODE_NAME,
            'to': UNUSED_NODE_NAME,
            'weight': remaining_target,
            'payer': 'Tabungan Bersama',
            'layer': 1,
            'kind': 'unused',
        })

    sankey_raw_data.extend(cat_item_links)
    has_sankey_data = len(sankey_raw_data) > 0 or static_target > 0 or len(categories) > 0
    sankey_data_json = json.dumps(sankey_raw_data)

    active_cat_pk = None
    explicit_cat_pk = None
    raw_cat = request.GET.get('cat')
    if raw_cat:
        try:
            val = int(raw_cat)
            if any(c.pk == val for c in categories):
                active_cat_pk = val
                explicit_cat_pk = val
        except (ValueError, TypeError):
            pass
    if not active_cat_pk and categories:
        active_cat_pk = categories[0].pk

    # Rich metadata for full interactive CRUD inside the Sankey panel
    sankey_categories_meta = []
    sankey_items_meta = []
    for cat in categories:
        cat_items_list = []
        for item in cat.items.all():
            item_amount = int(item.actual_cost if item.actual_cost and item.actual_cost > 0 else (item.allocated_amount or 0))
            item_label = item_id_to_label.get(item.pk, item.name.strip() or f"Item #{item.pk}")
            item_meta = {
                'pk': item.pk,
                'label': item_label,
                'name': item.name,
                'category_pk': cat.pk,
                'category_name': cat.name,
                'vendor_name': item.vendor_name or '',
                'allocated_amount': int(item.allocated_amount or 0),
                'actual_cost': int(item.actual_cost or 0),
                'paid_amount': int(item.paid_amount or 0),
                'remaining': max(0, int(item.actual_cost or 0) - int(item.paid_amount or 0)),
                'amount': item_amount,
                'payment_status': item.payment_status,
                'payment_status_display': item.get_payment_status_display(),
                'payer': item.payer,
                'payer_display': item.get_payer_display(),
                'is_private_to_couple': bool(item.is_private_to_couple),
                'due_date': item.due_date.strftime('%Y-%m-%d') if item.due_date else '',
                'due_date_display': item.due_date.strftime('%d %b %Y') if item.due_date else '-',
                'notes': item.notes or '',
                'update_url': reverse('finances:update_item', args=[item.pk]),
                'delete_url': reverse('finances:delete_item', args=[item.pk]),
                'toggle_status_url': reverse('finances:toggle_status', args=[item.pk]),
            }
            cat_items_list.append(item_meta)
            sankey_items_meta.append(item_meta)

        sankey_categories_meta.append({
            'pk': cat.pk,
            'name': cat.name,
            'allocated_budget': int(cat.allocated_budget or 0),
            'allocated_amount': int(cat.allocated_amount or 0),
            'allocation_percentage': float(cat.allocation_percentage or 0),
            'total_actual': int(cat.total_actual or 0),
            'total_paid': int(cat.total_paid or 0),
            'variance': int(cat.variance or 0),
            'coverage_status': cat.coverage_status,
            'update_url': reverse('finances:update_category', args=[cat.pk]),
            'delete_url': reverse('finances:delete_category', args=[cat.pk]),
            'add_item_url': reverse('finances:add_item_to_category', args=[cat.pk]),
            'items': cat_items_list,
        })

    sankey_meta_json = json.dumps({
        'source_node': SOURCE_NODE_NAME,
        'unused_node': UNUSED_NODE_NAME,
        'over_node': OVER_NODE_NAME,
        'target_budget': static_target,
        'total_saved': int(state.get('total_saved', 0)),
        'total_cat_planned': int(state.get('total_cat_planned', 0)),
        'unused_amount': remaining_target,
        'over_amount': total_unfunded,
        'active_cat_pk': active_cat_pk,
        'update_total_budget_url': reverse('finances:update_total_budget'),
        'add_category_url': reverse('finances:add_category'),
        'add_item_url': reverse('finances:add_item'),
        'categories': sankey_categories_meta,
        'items': sankey_items_meta,
    })

    category_forms = {cat.pk: BudgetItemForm(wedding=wedding, initial={'category': cat.pk}) for cat in categories}

    context = {
        **state,
        'cash_out_data': cash_out_list,
        'shares': shares,
        'payer_breakdown': payer_breakdown,
        'sankey_data_json': sankey_data_json,
        'sankey_meta_json': sankey_meta_json,
        'unused_budget_amount': remaining_target,
        'has_sankey_data': has_sankey_data,
        'form': BudgetItemForm(wedding=wedding),
        'category_forms': category_forms,
        'active_cat_pk': active_cat_pk,
        'explicit_cat_pk': explicit_cat_pk,
    }
    return render(request, 'finances/budget_dashboard.html', context)


@login_required
@finance_access_required
def add_budget_item(request):
    """HTMX endpoint: Add a new budget item."""
    wedding = request.wedding
    is_wo_role = (getattr(request, 'wedding_role', None) == 'wo_manager')
    from_op = (request.POST.get('from_operational') == '1') or is_wo_role
    if request.method == 'POST':
        form = BudgetItemForm(request.POST, wedding=wedding)
        if form.is_valid():
            item = form.save(commit=False)
            item.wedding = wedding
            if is_wo_role:
                item.is_private_to_couple = False
                item.payer = 'joint'
            else:
                item.is_private_to_couple = (request.POST.get('is_private_to_couple') == '1')
            if item.payment_status == 'settled' and item.paid_amount == 0 and item.actual_cost > 0:
                item.paid_amount = item.actual_cost
            elif item.paid_amount >= item.actual_cost > 0:
                item.payment_status = 'settled'
            elif item.paid_amount > 0 and item.payment_status == 'unpaid':
                item.payment_status = 'dp_paid'
            item.save()
            from core.tutorial import emit_tutorial_event
            if from_op:
                target = reverse('finances:payment_tracker')
                return emit_tutorial_event(request, redirect(target), 'budget_saved')
            cat_pk = item.category.pk if item.category else None
            if cat_pk:
                return emit_tutorial_event(request, redirect(f"{reverse('finances:dashboard')}?cat={cat_pk}"), 'budget_saved')
            return emit_tutorial_event(request, redirect('finances:dashboard'), 'budget_saved')
        else:
            if from_op:
                messages.error(request, 'Gagal menambahkan item tagihan. Pastikan kategori dan nama item diisi.')
                return redirect('finances:payment_tracker')
            return render(request, 'finances/partials/budget_item_form.html', {
                'form': form,
            })
    return redirect('finances:dashboard')


@login_required
@finance_access_required
def add_item_to_category(request, category_pk):
    """HTMX endpoint: Add a budget item pre-scoped to a specific category."""
    wedding = request.wedding
    category = get_object_or_404(BudgetCategory, pk=category_pk, wedding=wedding)
    if request.method == 'POST':
        form = BudgetItemForm(request.POST, wedding=wedding)
        if form.is_valid():
            item = form.save(commit=False)
            item.wedding = wedding
            item.save()
            from core.tutorial import emit_tutorial_event
            return emit_tutorial_event(request, redirect(f"{reverse('finances:dashboard')}?cat={category.pk}"), 'budget_saved')
        # On validation error, re-render the inline form
        return render(request, 'finances/partials/inline_item_form.html', {
            'form': form,
            'category': category,
        })
    return redirect(f"{reverse('finances:dashboard')}?cat={category.pk}")


@login_required
@finance_access_required
def update_budget_item(request, pk):
    """HTMX endpoint: Update a budget item."""
    item = get_object_or_404(BudgetItem, pk=pk, wedding=request.wedding)
    is_wo_role = (getattr(request, 'wedding_role', None) == 'wo_manager')
    if is_wo_role and item.is_private_to_couple:
        raise Http404('Item tidak ditemukan.')
    from_op = (request.POST.get('from_operational') == '1') or is_wo_role
    if request.GET.get('cancel') == '1':
        return render(request, 'finances/partials/budget_item_row.html', {'item': item})
    if request.method == 'POST':
        orig_payer = item.payer
        orig_private = item.is_private_to_couple
        form = BudgetItemForm(request.POST, instance=item, wedding=request.wedding)
        if form.is_valid():
            updated = form.save(commit=False)
            if is_wo_role:
                updated.payer = orig_payer
                updated.is_private_to_couple = orig_private
            if updated.payment_status == 'settled' and updated.paid_amount == 0 and updated.actual_cost > 0:
                updated.paid_amount = updated.actual_cost
            elif updated.paid_amount >= updated.actual_cost > 0:
                updated.payment_status = 'settled'
            updated.save()
            if from_op:
                return redirect('finances:payment_tracker')
            cat_pk = updated.category.pk if updated.category else None
            if cat_pk:
                return redirect(f"{reverse('finances:dashboard')}?cat={cat_pk}")
            return redirect('finances:dashboard')
        response = render(request, 'finances/partials/budget_item_form.html', {'form': form, 'item': item})
        response['HX-Retarget'] = f'#edit-budget-item-{item.pk}'
        response['HX-Reselect'] = f'#edit-budget-item-{item.pk}'
        response['HX-Reswap'] = 'outerHTML'
        return response
    else:
        form = BudgetItemForm(instance=item, wedding=request.wedding)
    return render(request, 'finances/partials/budget_item_form.html', {'form': form, 'item': item})


@login_required
@finance_access_required
def delete_budget_item(request, pk):
    """HTMX endpoint: Delete a budget item."""
    item = get_object_or_404(BudgetItem, pk=pk, wedding=request.wedding)
    is_wo_role = (getattr(request, 'wedding_role', None) == 'wo_manager')
    if is_wo_role and item.is_private_to_couple:
        raise Http404('Item tidak ditemukan.')
    from_op = (request.POST.get('from_operational') == '1' or request.GET.get('from_operational') == '1') or is_wo_role
    cat_pk = item.category.pk if item.category else None
    item.delete()
    if from_op:
        return redirect('finances:payment_tracker')
    if cat_pk:
        return redirect(f"{reverse('finances:dashboard')}?cat={cat_pk}")
    return redirect('finances:dashboard')


@login_required
@finance_access_required
def toggle_payment_status(request, pk):
    """HTMX endpoint: Quick update or toggle payment status / payer & sync paid_amount."""
    item = get_object_or_404(BudgetItem, pk=pk, wedding=request.wedding)
    is_wo_role = (getattr(request, 'wedding_role', None) == 'wo_manager')
    if is_wo_role and item.is_private_to_couple:
        raise Http404('Item tidak ditemukan.')
    from_op = (request.POST.get('from_operational') == '1' or request.GET.get('from_operational') == '1') or is_wo_role
    new_status = request.POST.get('payment_status') or request.GET.get('payment_status')
    new_payer = (request.POST.get('payer') or request.GET.get('payer')) if not is_wo_role else None
    update_fields = []

    if new_status and new_status in dict(BudgetItem.PAYMENT_STATUS_CHOICES):
        item.payment_status = new_status
        update_fields.append('payment_status')
        if new_status == 'settled' and item.actual_cost > 0:
            item.paid_amount = item.actual_cost
            update_fields.append('paid_amount')
        elif new_status == 'unpaid':
            item.paid_amount = 0
            update_fields.append('paid_amount')

    if new_payer and new_payer in dict(BudgetItem.PAYER_CHOICES):
        item.payer = new_payer
        update_fields.append('payer')

    if not new_status and not new_payer:
        if request.GET.get('settle') == '1' or request.POST.get('settle') == '1':
            item.payment_status = 'settled'
            if item.actual_cost > 0:
                item.paid_amount = item.actual_cost
            update_fields.extend(['payment_status', 'paid_amount'])
        else:
            status_cycle = ['unpaid', 'dp_paid', 'partial', 'settled']
            current_idx = status_cycle.index(item.payment_status) if item.payment_status in status_cycle else 0
            next_status = status_cycle[(current_idx + 1) % len(status_cycle)]
            item.payment_status = next_status
            if next_status == 'settled' and item.actual_cost > 0:
                item.paid_amount = item.actual_cost
            elif next_status == 'unpaid':
                item.paid_amount = 0
            update_fields.extend(['payment_status', 'paid_amount'])

    if update_fields:
        item.save(update_fields=list(set(update_fields)))

    if request.GET.get('from') == 'dashboard':
        return redirect('core:dashboard')
    if from_op:
        return redirect('finances:payment_tracker')
    cat_pk = item.category.pk if item.category else None
    if cat_pk:
        return redirect(f"{reverse('finances:dashboard')}?cat={cat_pk}")
    return redirect('finances:dashboard')


@login_required
@finance_access_required
@require_POST
def record_payment(request, pk):
    """Operational quick payment update: update deal price, add/set paid amount, due date, status & notes."""
    item = get_object_or_404(BudgetItem, pk=pk, wedding=request.wedding)
    is_wo_role = (getattr(request, 'wedding_role', None) == 'wo_manager')
    if is_wo_role and item.is_private_to_couple:
        raise Http404('Item tidak ditemukan.')

    def _clean_int(val, default=0):
        raw = str(val or '').strip().replace('.', '').replace(',', '').replace('Rp', '').replace(' ', '')
        try:
            return max(0, int(float(raw))) if raw else default
        except (ValueError, TypeError):
            return default

    if 'name' in request.POST and request.POST.get('name', '').strip():
        item.name = request.POST.get('name', '').strip()[:150]
    if 'vendor_name' in request.POST:
        item.vendor_name = request.POST.get('vendor_name', '').strip()[:150]
    if 'category' in request.POST and request.POST.get('category'):
        cat = BudgetCategory.objects.filter(pk=request.POST.get('category'), wedding=request.wedding).first()
        if cat:
            item.category = cat
    if 'actual_cost' in request.POST:
        item.actual_cost = _clean_int(request.POST.get('actual_cost'), int(item.actual_cost or 0))

    mode = request.POST.get('pay_mode', 'set')
    if mode == 'add':
        add_val = _clean_int(request.POST.get('add_payment'), 0)
        item.paid_amount = int(item.paid_amount or 0) + add_val
    elif 'paid_amount' in request.POST:
        item.paid_amount = _clean_int(request.POST.get('paid_amount'), int(item.paid_amount or 0))

    due_raw = (request.POST.get('due_date') or '').strip()
    if 'due_date' in request.POST:
        if due_raw:
            try:
                item.due_date = datetime.date.fromisoformat(due_raw)
            except ValueError:
                pass
        else:
            item.due_date = None

    if 'notes' in request.POST:
        item.notes = (request.POST.get('notes') or '').strip()

    if not is_wo_role:
        req_payer = (request.POST.get('payer') or '').strip()
        if req_payer in dict(BudgetItem.PAYER_CHOICES):
            item.payer = req_payer
        if request.POST.get('is_private_to_couple_present') == '1':
            item.is_private_to_couple = (request.POST.get('is_private_to_couple') == '1')

    req_status = (request.POST.get('payment_status') or '').strip()
    if item.actual_cost > 0 and item.paid_amount >= item.actual_cost:
        item.payment_status = 'settled'
    elif req_status in dict(BudgetItem.PAYMENT_STATUS_CHOICES):
        item.payment_status = req_status
        if req_status == 'settled' and item.actual_cost > 0:
            item.paid_amount = item.actual_cost
        elif req_status == 'unpaid':
            item.paid_amount = 0
    elif item.paid_amount > 0:
        item.payment_status = 'dp_paid' if item.payment_status == 'unpaid' else item.payment_status
    else:
        item.payment_status = 'unpaid'

    item.save()
    messages.success(request, f'Pembayaran "{item.name}" berhasil diperbarui.')
    return redirect('finances:payment_tracker')


@login_required
@couple_only_required
@require_POST
def toggle_item_privacy(request, pk):
    """Couple-only toggle: hide or reveal a personal BudgetItem (e.g. Mahar/Cincin) from WO Manager."""
    item = get_object_or_404(BudgetItem, pk=pk, wedding=request.wedding)
    item.is_private_to_couple = not item.is_private_to_couple
    item.save(update_fields=['is_private_to_couple'])
    if request.POST.get('from_operational') == '1' or request.GET.get('from_operational') == '1':
        return redirect('finances:payment_tracker')
    cat_pk = item.category.pk if item.category else None
    if cat_pk:
        return redirect(f"{reverse('finances:dashboard')}?cat={cat_pk}")
    return redirect('finances:dashboard')


def _sync_category_nominal_and_pct(cat, wedding):
    """Keep allocated_budget (Rp) and allocation_percentage (%) synchronized with wedding.total_budget."""
    total_budget = int(wedding.total_budget or 0)
    nominal = int(cat.allocated_budget or 0)
    pct = float(cat.allocation_percentage or 0)

    if nominal > 0 and total_budget > 0:
        cat.allocation_percentage = min(100, round((nominal / total_budget) * 100, 2))
    elif nominal == 0 and pct > 0 and total_budget > 0:
        cat.allocated_budget = int(round((total_budget * pct) / 100))
    elif nominal > 0 and total_budget == 0:
        # If total_budget was 0, initialize total_budget after saving
        pass


@login_required
@finance_access_required
def add_budget_category(request):
    """HTMX/POST endpoint: Create a new budget category. WO may add category names only (pagu stays 0)."""
    is_wo_role = (getattr(request, 'wedding_role', None) == 'wo_manager')
    from_op = (request.POST.get('from_operational') == '1') or is_wo_role
    if request.method == 'POST':
        form = BudgetCategoryForm(request.POST)
        if form.is_valid():
            cat = form.save(commit=False)
            cat.wedding = request.wedding
            if is_wo_role:
                cat.allocated_budget = 0
                cat.allocation_percentage = 0
            else:
                _sync_category_nominal_and_pct(cat, request.wedding)
            from django.db.models import Max
            max_order = (
                BudgetCategory.objects.filter(wedding=request.wedding)
                .aggregate(m=Max('sort_order'))['m'] or 0
            )
            cat.sort_order = max_order + 1
            cat.save()
            if not is_wo_role and not request.wedding.total_budget and cat.allocated_budget > 0:
                request.wedding.total_budget = sum(c.allocated_amount for c in BudgetCategory.objects.filter(wedding=request.wedding))
                request.wedding.save(update_fields=['total_budget'])
            if from_op:
                messages.success(request, f'Kategori "{cat.name}" berhasil ditambahkan.')
                return redirect(f"{reverse('finances:payment_tracker')}?cat={cat.pk}")
            return redirect(f"{reverse('finances:dashboard')}?cat={cat.pk}")
        elif from_op:
            messages.error(request, 'Nama kategori wajib diisi.')
            return redirect('finances:payment_tracker')
    return redirect('finances:payment_tracker' if from_op else 'finances:dashboard')


@login_required
@couple_only_required
def update_budget_category(request, pk):
    """HTMX endpoint: Update budget category allocation (by Nominal Rp or Percentage %)."""
    category = get_object_or_404(BudgetCategory, pk=pk, wedding=request.wedding)
    if request.GET.get('cancel') == '1':
        state = _compute_financial_state(request.wedding)
        annotated_cat = next((c for c in state['categories'] if c.pk == category.pk), category)
        return render(request, 'finances/partials/budget_category_row.html', {'cat': annotated_cat})
    if request.method == 'POST':
        form = BudgetCategoryForm(request.POST, instance=category)
        if form.is_valid():
            cat = form.save(commit=False)
            _sync_category_nominal_and_pct(cat, request.wedding)
            cat.save()
            if not request.wedding.total_budget and cat.allocated_budget > 0:
                request.wedding.total_budget = sum(c.allocated_amount for c in BudgetCategory.objects.filter(wedding=request.wedding))
                request.wedding.save(update_fields=['total_budget'])
            return redirect(f"{reverse('finances:dashboard')}?cat={cat.pk}")
        response = render(request, 'finances/partials/budget_category_form.html', {'form': form, 'cat': category})
        response['HX-Retarget'] = f'#category-header-{category.pk}'
        response['HX-Reselect'] = f'#category-header-{category.pk}'
        response['HX-Reswap'] = 'outerHTML'
        return response
    else:
        form = BudgetCategoryForm(instance=category)
    return render(request, 'finances/partials/budget_category_form.html', {'form': form, 'cat': category})


@login_required
@couple_only_required
def delete_budget_category(request, pk):
    """HTMX endpoint: Delete a budget category."""
    category = get_object_or_404(BudgetCategory, pk=pk, wedding=request.wedding)
    category.delete()
    return redirect('finances:dashboard')


@login_required
@couple_only_required
def update_total_budget(request):
    """HTMX/POST endpoint: Quickly update wedding.total_budget & recalculate category nominals/percentages."""
    if request.method == 'POST':
        raw_val = request.POST.get('total_budget', '').strip().replace('.', '').replace(',', '')
        try:
            val = max(0, int(raw_val or 0))
            request.wedding.total_budget = val
            request.wedding.save(update_fields=['total_budget'])
            
            # Keep SavingsGoal target_amount synchronized
            goal, _ = SavingsGoal.objects.get_or_create(wedding=request.wedding)
            if goal.target_amount != val:
                goal.target_amount = val
                goal.save(update_fields=['target_amount'])

            categories = list(BudgetCategory.objects.filter(wedding=request.wedding))
            if val > 0:
                for cat in categories:
                    nom = int(cat.allocated_budget or 0)
                    pct = float(cat.allocation_percentage or 0)
                    if nom > 0:
                        # Recalculate percentage to reflect new total budget
                        cat.allocation_percentage = min(100, round((nom / val) * 100, 2))
                        cat.save(update_fields=['allocation_percentage'])
                    elif nom == 0 and pct > 0:
                        cat.allocated_budget = int(round((val * pct) / 100))
                        cat.save(update_fields=['allocated_budget'])
        except (ValueError, TypeError):
            pass
    return redirect('finances:dashboard')


@login_required
@couple_only_required
def config_allocations(request):
    """HTMX endpoint: Configure all category allocations (Nominal Rp & Percentage %) and total_budget at once."""
    CategoryFormSet = modelformset_factory(
        BudgetCategory, 
        form=BudgetCategoryConfigForm,
        extra=0,
        can_delete=False
    )
    queryset = BudgetCategory.objects.filter(wedding=request.wedding).order_by('sort_order', 'name')
    goal, _ = SavingsGoal.objects.get_or_create(wedding=request.wedding)
    
    if request.method == 'POST':
        raw_budget = request.POST.get('total_budget', '').strip().replace('.', '').replace(',', '')
        if raw_budget != '':
            try:
                tb_val = max(0, int(float(raw_budget)))
                request.wedding.total_budget = tb_val
                request.wedding.save(update_fields=['total_budget'])
                if goal.target_amount != tb_val:
                    goal.target_amount = tb_val
                    goal.save(update_fields=['target_amount'])
            except (ValueError, TypeError):
                pass
        formset = CategoryFormSet(request.POST, queryset=queryset)
        if formset.is_valid():
            instances = formset.save(commit=False)
            total_b = int(request.wedding.total_budget or 0)
            for inst in instances:
                nom = int(inst.allocated_budget or 0)
                pct = float(inst.allocation_percentage or 0)
                if nom > 0 and total_b > 0:
                    inst.allocation_percentage = min(100, round((nom / total_b) * 100, 2))
                elif nom == 0 and pct > 0 and total_b > 0:
                    inst.allocated_budget = int(round((total_b * pct) / 100))
                inst.save()

            # Create any inline newly-added categories from the Atur Pagu panel
            new_names = request.POST.getlist('new_cat_name[]')
            new_pcts = request.POST.getlist('new_cat_pct[]')
            new_noms = request.POST.getlist('new_cat_nominal[]')
            if new_names:
                from django.db.models import Max
                max_order = (
                    BudgetCategory.objects.filter(wedding=request.wedding)
                    .aggregate(m=Max('sort_order'))['m'] or 0
                )
                for idx, raw_name in enumerate(new_names):
                    cname = (raw_name or '').strip()
                    if not cname:
                        continue
                    try:
                        pct = max(0.0, min(100.0, float(new_pcts[idx] or 0))) if idx < len(new_pcts) else 0.0
                    except (ValueError, TypeError):
                        pct = 0.0
                    try:
                        nom = max(0, int(float(str(new_noms[idx] or '0').replace('.', '').replace(',', '')))) if idx < len(new_noms) else 0
                    except (ValueError, TypeError):
                        nom = 0
                    if nom > 0 and total_b > 0:
                        pct = min(100.0, round((nom / total_b) * 100, 2))
                    elif nom == 0 and pct > 0 and total_b > 0:
                        nom = int(round((total_b * pct) / 100))
                    max_order += 1
                    BudgetCategory.objects.create(
                        wedding=request.wedding,
                        name=cname[:100],
                        allocation_percentage=pct,
                        allocated_budget=nom,
                        sort_order=max_order,
                    )

            if total_b == 0:
                sum_nom = sum(int(c.allocated_budget or 0) for c in BudgetCategory.objects.filter(wedding=request.wedding))
                if sum_nom > 0:
                    request.wedding.total_budget = sum_nom
                    request.wedding.save(update_fields=['total_budget'])
                    goal.target_amount = sum_nom
                    goal.save(update_fields=['target_amount'])
            return redirect('finances:dashboard')
    else:
        formset = CategoryFormSet(queryset=queryset)
        
    return render(request, 'finances/partials/config_allocations_form.html', {
        'formset': formset,
        'total_budget': int(request.wedding.total_budget or goal.target_amount or 0),
        'total_saved': int(goal.total_saved or 0),
        'savings_target': int(goal.target_amount or 0),
    })

@login_required
@couple_only_required
def savings_tracker_view(request):
    """Joint Savings Tracker dashboard."""
    wedding = request.wedding
    goal, created = SavingsGoal.objects.get_or_create(wedding=wedding)

    # Fetch deposits ONCE (Meta ordering: -date, -created_at) and cache total_saved on goal
    deposits_desc = list(goal.deposits.all())
    goal._cached_total_saved = sum((d.amount or 0) for d in deposits_desc)

    # Calculate estimations
    estimated_months = 0
    estimated_completion_date = None
    
    if goal.remaining > 0 and goal.monthly_deposit > 0:
        estimated_months = int(goal.remaining / goal.monthly_deposit)
        if goal.remaining % goal.monthly_deposit > 0:
            estimated_months += 1
            
        today = datetime.date.today()
        # rough estimation adding 30 days per month
        estimated_completion_date = today + datetime.timedelta(days=estimated_months * 30)

    progress_percentage = 0
    if goal.target_amount > 0:
        progress_percentage = min(100, (goal.total_saved / goal.target_amount) * 100)

    # Prepare cumulative line chart data per depositor & total vs target (reuse deposits in memory)
    deposits_asc = sorted(deposits_desc, key=lambda d: (d.date, d.created_at, d.id))
    
    # Distinct depositors preserving order
    depositors = []
    for d in deposits_asc:
        dep_name = (d.depositor or 'Bersama').strip() or 'Bersama'
        if dep_name not in depositors:
            depositors.append(dep_name)

    # Group deposits by date and depositor
    date_deposits = defaultdict(lambda: defaultdict(int))
    for d in deposits_asc:
        dep_name = (d.depositor or 'Bersama').strip() or 'Bersama'
        date_key = d.date.strftime('%Y-%m-%d')
        date_deposits[date_key][dep_name] += int(d.amount)

    sorted_dates = sorted(date_deposits.keys())

    chart_labels = []
    total_series = []
    depositor_series = {dep: [] for dep in depositors}
    target_val = int(goal.target_amount or 0)
    target_series = []

    running_total = 0
    running_per_depositor = {dep: 0 for dep in depositors}

    if sorted_dates:
        # Initial starting point at 0
        chart_labels.append('Mulai')
        total_series.append(0)
        for dep in depositors:
            depositor_series[dep].append(0)
        target_series.append(target_val)

        for dt_str in sorted_dates:
            dt_obj = datetime.datetime.strptime(dt_str, '%Y-%m-%d').date()
            chart_labels.append(dt_obj.strftime('%d %b %Y'))

            for dep in depositors:
                amt = date_deposits[dt_str].get(dep, 0)
                running_per_depositor[dep] += amt
                depositor_series[dep].append(running_per_depositor[dep])
                running_total += amt

            total_series.append(running_total)
            target_series.append(target_val)

    chart_data = {
        'has_data': len(sorted_dates) > 0,
        'labels': chart_labels,
        'target_amount': target_val,
        'target_series': target_series,
        'total_series': total_series,
        'depositors': depositors,
        'depositor_series': depositor_series,
        'depositor_totals': {dep: running_per_depositor[dep] for dep in depositors},
    }

    today = datetime.date.today()
    # Default bulk range: last 6 months up to current month (inclusive)
    start_total_m = (today.year * 12 + (today.month - 1)) - 5
    default_start_y, default_start_m0 = divmod(start_total_m, 12)
    default_bulk_start = f'{default_start_y:04d}-{default_start_m0 + 1:02d}'
    default_bulk_end = f'{today.year:04d}-{today.month:02d}'

    remaining_percentage = max(0, 100 - round(progress_percentage)) if goal.target_amount > 0 else 0

    context = {
        'goal': goal,
        'deposits': deposits_desc,
        'goal_form': SavingsGoalForm(instance=goal),
        'deposit_form': SavingsDepositForm(),
        'progress_percentage': progress_percentage,
        'remaining_percentage': remaining_percentage,
        'estimated_months': estimated_months,
        'estimated_completion_date': estimated_completion_date,
        'chart_data_json': json.dumps(chart_data),
        'chart_data': chart_data,
        'default_bulk_start': default_bulk_start,
        'default_bulk_end': default_bulk_end,
        'today_iso': today.isoformat(),
    }
    return render(request, 'finances/savings_tracker.html', context)


@login_required
@couple_only_required
def update_savings_goal(request):
    """HTMX endpoint to update savings target & monthly capability."""
    wedding = request.wedding
    goal = SavingsGoal.objects.get(wedding=wedding)
    if request.method == 'POST':
        form = SavingsGoalForm(request.POST, instance=goal)
        if form.is_valid():
            goal = form.save()
            # Keep wedding.total_budget synchronized if target_amount changed
            if goal.target_amount and int(goal.target_amount) > 0:
                if wedding.total_budget != int(goal.target_amount):
                    wedding.total_budget = int(goal.target_amount)
                    wedding.save(update_fields=['total_budget'])
            from core.tutorial import emit_tutorial_event
            return emit_tutorial_event(request, redirect('finances:savings_tracker'), 'savings_saved')
    return redirect('finances:savings_tracker')


@login_required
@couple_only_required
def add_savings_deposit(request):
    """HTMX endpoint to add a new deposit."""
    wedding = request.wedding
    goal, _ = SavingsGoal.objects.get_or_create(wedding=wedding)
    if request.method == 'POST':
        form = SavingsDepositForm(request.POST)
        if form.is_valid():
            deposit = form.save(commit=False)
            deposit.goal = goal
            deposit.save()
            from core.tutorial import emit_tutorial_event
            return emit_tutorial_event(request, redirect('finances:savings_tracker'), 'savings_saved')
    return redirect('finances:savings_tracker')


_ID_MONTHS_SHORT = [
    '', 'Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun',
    'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des',
]


def _parse_ym(val):
    """Parse 'YYYY-MM' into (year, month) tuple or return None."""
    if not val or not isinstance(val, str):
        return None
    parts = val.strip().split('-')
    if len(parts) != 2:
        return None
    try:
        y, m = int(parts[0]), int(parts[1])
        if 1990 <= y <= 2100 and 1 <= m <= 12:
            return (y, m)
    except (ValueError, TypeError):
        return None
    return None


def _parse_rp_int(raw):
    """Sanitize a Rupiah string or number into a non-negative integer."""
    if raw is None:
        return 0
    cleaned = str(raw).strip().replace('.', '').replace(',', '').replace(' ', '')
    try:
        return max(0, int(float(cleaned)))
    except (ValueError, TypeError):
        return 0


def _build_month_sequence(start_ym, end_ym):
    """Return inclusive list of (year, month) tuples from start_ym to end_ym."""
    sy, sm = start_ym
    ey, em = end_ym
    start_idx = sy * 12 + (sm - 1)
    end_idx = ey * 12 + (em - 1)
    if end_idx < start_idx:
        return []
    result = []
    for idx in range(start_idx, end_idx + 1):
        y, m0 = divmod(idx, 12)
        result.append((y, m0 + 1))
    return result


@login_required
@couple_only_required
def add_savings_deposits_bulk(request):
    """Bulk-create recurring historical monthly savings deposits from Month A to Month B."""
    if request.method != 'POST':
        return redirect('finances:savings_tracker')

    wedding = request.wedding
    goal, _ = SavingsGoal.objects.get_or_create(wedding=wedding)

    mode = (request.POST.get('mode') or 'per_month').strip()
    if mode not in ('per_month', 'split_total'):
        mode = 'per_month'

    depositor = (request.POST.get('depositor') or 'Bersama').strip()[:50] or 'Bersama'
    base_notes = (request.POST.get('notes') or '').strip()
    include_month_label = request.POST.get('include_month_label', '1') in ('1', 'true', 'on', 'yes')

    try:
        deposit_day = int(request.POST.get('deposit_day') or 25)
    except (ValueError, TypeError):
        deposit_day = 25
    deposit_day = max(1, min(31, deposit_day))

    max_months = 60
    entries_to_create = []
    custom_raw = (request.POST.get('custom_entries') or '').strip()

    if custom_raw:
        try:
            parsed_custom = json.loads(custom_raw)
        except (ValueError, TypeError):
            parsed_custom = None
        if not isinstance(parsed_custom, list) or len(parsed_custom) == 0:
            messages.error(request, 'Daftar bulan tidak valid atau kosong.')
            return redirect('finances:savings_tracker')
        if len(parsed_custom) > max_months:
            messages.error(request, f'Maksimal {max_months} bulan dalam sekali input rutin.')
            return redirect('finances:savings_tracker')

        for row in parsed_custom:
            if not isinstance(row, dict) or not row.get('enabled', True):
                continue
            ym = _parse_ym(row.get('ym'))
            amt = _parse_rp_int(row.get('amount'))
            if not ym or amt <= 0:
                continue
            y, m = ym
            last_day = calendar.monthrange(y, m)[1]
            dt = datetime.date(y, m, min(deposit_day, last_day))
            month_label = f'{_ID_MONTHS_SHORT[m]} {y}'
            if base_notes:
                note_text = f'{base_notes} · {month_label}' if include_month_label else base_notes
            else:
                note_text = f'Tabungan rutin {month_label}'
            entries_to_create.append((dt, amt, note_text))
    else:
        start_ym = _parse_ym(request.POST.get('start_month'))
        end_ym = _parse_ym(request.POST.get('end_month'))
        amount_val = _parse_rp_int(request.POST.get('amount'))

        if not start_ym or not end_ym:
            messages.error(request, 'Pilih bulan awal dan bulan akhir yang valid.')
            return redirect('finances:savings_tracker')

        months = _build_month_sequence(start_ym, end_ym)
        if not months:
            messages.error(request, 'Bulan akhir tidak boleh lebih awal dari bulan awal.')
            return redirect('finances:savings_tracker')
        if len(months) > max_months:
            messages.error(request, f'Rentang maksimal {max_months} bulan (5 tahun) dalam sekali input.')
            return redirect('finances:savings_tracker')
        if amount_val <= 0:
            messages.error(request, 'Masukkan nominal setoran lebih dari Rp 0.')
            return redirect('finances:savings_tracker')

        count = len(months)
        if mode == 'split_total':
            base_amt = amount_val // count
            remainder = amount_val - (base_amt * count)
            per_month_amounts = [base_amt] * count
            per_month_amounts[-1] += remainder
        else:
            per_month_amounts = [amount_val] * count

        for idx, (y, m) in enumerate(months):
            amt = per_month_amounts[idx]
            if amt <= 0:
                continue
            last_day = calendar.monthrange(y, m)[1]
            dt = datetime.date(y, m, min(deposit_day, last_day))
            month_label = f'{_ID_MONTHS_SHORT[m]} {y}'
            if base_notes:
                note_text = f'{base_notes} · {month_label}' if include_month_label else base_notes
            else:
                note_text = f'Tabungan rutin {month_label}'
            entries_to_create.append((dt, amt, note_text))

    if not entries_to_create:
        messages.error(request, 'Tidak ada bulan aktif dengan nominal lebih dari Rp 0 untuk disimpan.')
        return redirect('finances:savings_tracker')

    deposits = [
        SavingsDeposit(
            goal=goal,
            amount=amt,
            date=dt,
            depositor=depositor,
            notes=note_text,
        )
        for dt, amt, note_text in entries_to_create
    ]

    with transaction.atomic():
        SavingsDeposit.objects.bulk_create(deposits)

    entries_to_create.sort(key=lambda item: item[0])
    first_dt = entries_to_create[0][0]
    last_dt = entries_to_create[-1][0]
    total_added = sum(item[1] for item in entries_to_create)
    first_lbl = f'{_ID_MONTHS_SHORT[first_dt.month]} {first_dt.year}'
    last_lbl = f'{_ID_MONTHS_SHORT[last_dt.month]} {last_dt.year}'
    range_lbl = first_lbl if first_lbl == last_lbl else f'{first_lbl} – {last_lbl}'
    total_fmt = f'{total_added:,}'.replace(',', '.')

    messages.success(
        request,
        f'Berhasil mencatat {len(deposits)} setoran rutin ({range_lbl}) senilai total Rp {total_fmt}.',
    )
    from core.tutorial import emit_tutorial_event
    return emit_tutorial_event(request, redirect('finances:savings_tracker'), 'savings_saved')


@login_required
@couple_only_required
def update_savings_deposit(request, pk):
    """Endpoint to update an existing savings deposit."""
    deposit = get_object_or_404(SavingsDeposit, pk=pk, goal__wedding=request.wedding)
    if request.method == 'POST':
        form = SavingsDepositForm(request.POST, instance=deposit)
        if form.is_valid():
            form.save()
    return redirect('finances:savings_tracker')


@login_required
@couple_only_required
def delete_savings_deposit(request, pk):
    """HTMX/Standard endpoint to delete a deposit."""
    deposit = get_object_or_404(SavingsDeposit, pk=pk, goal__wedding=request.wedding)
    deposit.delete()
    return redirect('finances:savings_tracker')
