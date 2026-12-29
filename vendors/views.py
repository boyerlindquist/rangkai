"""
Vendor views: Vendor Comparator & Scoring Matrix, HTMX endpoints.
"""
import base64
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.views.decorators.http import require_POST
from django.forms import ValidationError

from core.decorators import owner_required
from vendors.models import VendorCandidate, VendorPricelistImage, VendorWeightConfig
from vendors.forms import VendorCandidateForm, process_pricelist_image_upload


def _get_workspace_weights(wedding):
    """Return workspace-level VendorWeightConfig, seeding from existing vendor if present."""
    cfg, created = VendorWeightConfig.objects.get_or_create(wedding=wedding)
    if created:
        first_v = VendorCandidate.objects.filter(wedding=wedding).first()
        if first_v:
            cfg.weight_price = first_v.weight_price
            cfg.weight_quality = first_v.weight_quality
            cfg.weight_facility = first_v.weight_facility
            cfg.weight_reputation = first_v.weight_reputation
            cfg.save()
    return cfg


@login_required
@owner_required
def vendor_compare(request):
    """Vendor Comparator & Scoring hub."""
    wedding = request.wedding
    vendors = VendorCandidate.objects.filter(wedding=wedding).prefetch_related('pricelist_images')

    # Load all workspace vendors once so category tabs switch instantaneously client-side
    category_filter = request.GET.get('category', '')
    vendors_list = list(vendors)

    # Group for comparison view & sort by weighted_total_score descending
    vendor_groups = {}
    groups_by_key = {}
    for v in vendors_list:
        cat_label = v.get_category_display()
        if cat_label not in vendor_groups:
            vendor_groups[cat_label] = []
        vendor_groups[cat_label].append(v)
        if v.category not in groups_by_key:
            groups_by_key[v.category] = {'key': v.category, 'label': cat_label, 'vendors': []}
        groups_by_key[v.category]['vendors'].append(v)

    for cat in vendor_groups:
        vendor_groups[cat].sort(key=lambda x: x.weighted_total_score, reverse=True)
    for grp in groups_by_key.values():
        grp['vendors'].sort(key=lambda x: x.weighted_total_score, reverse=True)

    # Order groups consistently with CATEGORY_CHOICES
    vendor_group_list = []
    for key, _label in VendorCandidate.CATEGORY_CHOICES:
        if key in groups_by_key:
            vendor_group_list.append(groups_by_key[key])

    weight_cfg = _get_workspace_weights(wedding)
    weights = {
        'price': weight_cfg.weight_price,
        'quality': weight_cfg.weight_quality,
        'facility': weight_cfg.weight_facility,
        'reputation': weight_cfg.weight_reputation,
    }

    initial_data = {
        'weight_price': weights['price'],
        'weight_quality': weights['quality'],
        'weight_facility': weights['facility'],
        'weight_reputation': weights['reputation'],
    }
    if category_filter:
        initial_data['category'] = category_filter

    booked_vendors = [v for v in vendors_list if v.status == 'booked']
    shortlist_vendors = [v for v in vendors_list if v.status == 'shortlist']
    total_vendor_count = len(vendors_list)
    booked_count = len(booked_vendors)
    booked_pct = min(100, round((booked_count / total_vendor_count) * 100)) if total_vendor_count else 0
    booked_total_price = sum((v.price_estimate or 0) for v in booked_vendors)

    from vendors.models import DirectoryVendor
    from vendors.directory_views import is_wo_client_workspace
    hide_wo_directory = is_wo_client_workspace(request)
    dir_qs = DirectoryVendor.objects.filter(is_active=True, submission_status='approved')
    if hide_wo_directory:
        dir_qs = dir_qs.exclude(category='wo_package')
    directory_total_count = dir_qs.count()

    context = {
        'vendors': vendors_list,
        'vendor_groups': vendor_groups,
        'vendor_group_list': vendor_group_list,
        'form': VendorCandidateForm(initial=initial_data),
        'weights': weights,
        'category_filter': category_filter,
        'categories': VendorCandidate.CATEGORY_CHOICES,
        'directory_total_count': directory_total_count,
        'hide_wo_directory': hide_wo_directory,
        'vendor_summary': {
            'total_count': total_vendor_count,
            'booked_count': booked_count,
            'shortlist_count': len(shortlist_vendors),
            'booked_pct': booked_pct,
            'booked_total_price': booked_total_price,
            'categories_count': len(vendor_groups),
        },
    }
    return render(request, 'vendors/vendor_compare.html', context)


@login_required
@owner_required
def update_vendor_weights(request):
    """Update scoring weights at workspace level and sync across all vendor candidates."""
    if request.method == 'POST':
        try:
            w_price = max(0, min(100, int(request.POST.get('weight_price', 30))))
            w_quality = max(0, min(100, int(request.POST.get('weight_quality', 30))))
            w_facility = max(0, min(100, int(request.POST.get('weight_facility', 20))))
            w_reputation = max(0, min(100, int(request.POST.get('weight_reputation', 20))))

            cfg = _get_workspace_weights(request.wedding)
            cfg.weight_price = w_price
            cfg.weight_quality = w_quality
            cfg.weight_facility = w_facility
            cfg.weight_reputation = w_reputation
            cfg.save()

            # Sync weights & recompute stored weighted score on all existing candidates
            candidates = list(VendorCandidate.objects.filter(wedding=request.wedding))
            for cand in candidates:
                cand.weight_price = w_price
                cand.weight_quality = w_quality
                cand.weight_facility = w_facility
                cand.weight_reputation = w_reputation
                cand.weighted_total_score_db = cand.weighted_total_score
            if candidates:
                VendorCandidate.objects.bulk_update(
                    candidates,
                    ['weight_price', 'weight_quality', 'weight_facility', 'weight_reputation', 'weighted_total_score_db'],
                )

            messages.success(request, f'Bobot evaluasi diperbarui ({w_price}% / {w_quality}% / {w_facility}% / {w_reputation}%).')
            from core.tutorial import emit_tutorial_event
            return emit_tutorial_event(request, redirect('vendors:compare'), 'vendor_saved')
        except (ValueError, TypeError):
            pass
    return redirect('vendors:compare')


@login_required
@owner_required
def add_vendor(request):
    """HTMX endpoint: Add vendor candidate with inline drawer validation feedback."""
    if request.method == 'POST':
        form = VendorCandidateForm(request.POST, request.FILES)
        if form.is_valid():
            vendor = form.save(commit=False)
            vendor.wedding = request.wedding
            cfg = _get_workspace_weights(request.wedding)
            vendor.weight_price = cfg.weight_price
            vendor.weight_quality = cfg.weight_quality
            vendor.weight_facility = cfg.weight_facility
            vendor.weight_reputation = cfg.weight_reputation
            photo_data = form.cleaned_data.get('photo_file')
            if photo_data:
                vendor.photo_data = photo_data
            vendor.save()
            _attach_pricelist_files(request, vendor, request.FILES.getlist('pricelist_files'))
            messages.success(request, f'Kandidat vendor "{vendor.name}" berhasil ditambahkan.')
            from core.tutorial import emit_tutorial_event
            return emit_tutorial_event(request, redirect('vendors:compare'), 'vendor_saved')
        if request.htmx:
            weights = {
                'price': int(request.POST.get('weight_price') or 30),
                'quality': int(request.POST.get('weight_quality') or 30),
                'facility': int(request.POST.get('weight_facility') or 20),
                'reputation': int(request.POST.get('weight_reputation') or 20),
            }
            response = render(request, 'vendors/partials/vendor_form.html', {
                'form': form,
                'is_edit': False,
                'weights': weights,
            })
            response['HX-Retarget'] = '#vendor-sheet-add'
            response['HX-Reswap'] = 'innerHTML'
            return response
        err_msgs = []
        for field, errs in form.errors.items():
            label = form.fields[field].label if field in form.fields else field
            err_msgs.append(f'{label}: {", ".join(errs)}')
        messages.error(request, 'Gagal menambah vendor. ' + ' | '.join(err_msgs))
    return redirect('vendors:compare')


@login_required
@owner_required
def update_vendor(request, pk):
    """HTMX endpoint: Update vendor candidate inside the slide-over sheet."""
    vendor = get_object_or_404(VendorCandidate, pk=pk, wedding=request.wedding)
    if request.GET.get('cancel') == '1':
        return render(request, 'vendors/partials/vendor_card.html', {'vendor': vendor})
    weights = {
        'price': vendor.weight_price,
        'quality': vendor.weight_quality,
        'facility': vendor.weight_facility,
        'reputation': vendor.weight_reputation,
    }
    if request.method == 'POST':
        form = VendorCandidateForm(request.POST, request.FILES, instance=vendor)
        if form.is_valid():
            updated = form.save(commit=False)
            photo_data = form.cleaned_data.get('photo_file')
            if form.cleaned_data.get('remove_photo'):
                updated.photo_data = ''
            elif photo_data:
                updated.photo_data = photo_data
            updated.save()
            delete_ids = [
                int(x) for x in request.POST.getlist('delete_pricelist_ids')
                if str(x).isdigit()
            ]
            if delete_ids:
                VendorPricelistImage.objects.filter(candidate=updated, pk__in=delete_ids).delete()
            _attach_pricelist_files(request, updated, request.FILES.getlist('pricelist_files'))
            messages.success(request, f'Perubahan vendor "{vendor.name}" berhasil disimpan.')
            return redirect('vendors:compare')
        response = render(request, 'vendors/partials/vendor_form.html', {
            'form': form,
            'vendor': vendor,
            'is_edit': True,
            'weights': weights,
        })
        response['HX-Retarget'] = '#vendor-sheet-edit'
        response['HX-Reswap'] = 'innerHTML'
        return response
    else:
        form = VendorCandidateForm(instance=vendor)
    return render(request, 'vendors/partials/vendor_form.html', {
        'form': form,
        'vendor': vendor,
        'is_edit': True,
        'weights': weights,
    })


@login_required
@owner_required
def delete_vendor(request, pk):
    """HTMX endpoint: Delete vendor candidate."""
    vendor = get_object_or_404(VendorCandidate, pk=pk, wedding=request.wedding)
    vendor.delete()
    return redirect('vendors:compare')


@login_required
@owner_required
def update_vendor_status(request, pk):
    """HTMX endpoint: Select or cycle vendor status."""
    vendor = get_object_or_404(VendorCandidate, pk=pk, wedding=request.wedding)
    new_status = request.POST.get('status') or request.GET.get('status')
    valid_statuses = dict(VendorCandidate.STATUS_CHOICES)
    if new_status and new_status in valid_statuses:
        vendor.status = new_status
    else:
        cycle = ['shortlist', 'booked', 'rejected']
        idx = cycle.index(vendor.status) if vendor.status in cycle else 0
        vendor.status = cycle[(idx + 1) % len(cycle)]
    vendor.save(update_fields=['status'])
    if request.htmx:
        return render(request, 'vendors/partials/vendor_card.html', {'vendor': vendor})
    return redirect('vendors:compare')


@login_required
@owner_required
def vendor_photo_view(request, pk):
    """Serve tenant-isolated vendor candidate photo bytes with private immutable cache."""
    vendor = VendorCandidate.objects.filter(pk=pk, wedding=request.wedding).only('photo_data').first()
    if not vendor or not vendor.has_photo:
        raise Http404('Foto vendor tidak ditemukan.')
    try:
        header, b64_data = vendor.photo_data.split(',', 1)
        mime = header.split(';')[0].split(':')[1] if ':' in header else 'image/webp'
        if mime not in ('image/webp', 'image/jpeg', 'image/png'):
            mime = 'image/webp'
        raw_bytes = base64.b64decode(b64_data)
    except Exception:
        raise Http404('Foto vendor tidak valid.')
    resp = HttpResponse(raw_bytes, content_type=mime)
    resp['Cache-Control'] = 'private, max-age=604800, immutable'
    resp['X-Content-Type-Options'] = 'nosniff'
    return resp


def _attach_pricelist_files(request, vendor, files):
    """Attach up to VendorPricelistImage.MAX_PER_VENDOR compressed pricelist images."""
    if not files:
        return 0
    existing_count = vendor.pricelist_images.count()
    remaining_slots = max(0, VendorPricelistImage.MAX_PER_VENDOR - existing_count)
    if remaining_slots == 0:
        messages.warning(request, f'Maksimal {VendorPricelistImage.MAX_PER_VENDOR} gambar pricelist per vendor sudah tercapai.')
        return 0
    added = 0
    skipped = 0
    for idx, f in enumerate(files):
        if added >= remaining_slots:
            skipped += 1
            continue
        try:
            data_uri = process_pricelist_image_upload(f)
            if data_uri:
                VendorPricelistImage.objects.create(
                    candidate=vendor,
                    image_data=data_uri,
                    caption=(getattr(f, 'name', '') or '')[:120],
                    sort_order=existing_count + added,
                )
                added += 1
        except ValidationError as exc:
            messages.warning(request, f'File "{getattr(f, "name", "")}": {exc.messages[0]}')
    if skipped:
        messages.info(request, f'{skipped} gambar dilewati karena batas maksimal {VendorPricelistImage.MAX_PER_VENDOR} gambar pricelist per vendor.')
    return added


@login_required
@owner_required
@require_POST
def upload_pricelist_images(request, pk):
    """Upload 1..5 pricelist images to an existing vendor candidate."""
    vendor = get_object_or_404(VendorCandidate, pk=pk, wedding=request.wedding)
    files = request.FILES.getlist('pricelist_files')
    added = _attach_pricelist_files(request, vendor, files)
    if added:
        messages.success(request, f'{added} gambar pricelist ditambahkan untuk "{vendor.name}".')
    return redirect('vendors:compare')


@login_required
@owner_required
def pricelist_image_view(request, pk):
    """Serve tenant-isolated pricelist image bytes with immutable private cache."""
    img_obj = (
        VendorPricelistImage.objects
        .filter(pk=pk, candidate__wedding=request.wedding)
        .only('image_data')
        .first()
    )
    if not img_obj or not img_obj.image_data:
        raise Http404('Gambar pricelist tidak ditemukan.')
    try:
        header, b64_data = img_obj.image_data.split(',', 1)
        mime = header.split(';')[0].split(':')[1] if ':' in header else 'image/webp'
        if mime not in ('image/webp', 'image/jpeg', 'image/png'):
            mime = 'image/webp'
        raw_bytes = base64.b64decode(b64_data)
    except Exception:
        raise Http404('Gambar pricelist tidak valid.')
    resp = HttpResponse(raw_bytes, content_type=mime)
    resp['Cache-Control'] = 'private, max-age=604800, immutable'
    resp['X-Content-Type-Options'] = 'nosniff'
    return resp


@login_required
@owner_required
@require_POST
def delete_pricelist_image(request, pk):
    """Delete a single pricelist image belonging to the active wedding."""
    img_obj = get_object_or_404(VendorPricelistImage, pk=pk, candidate__wedding=request.wedding)
    img_obj.delete()
    if 'application/json' in (request.headers.get('Accept') or ''):
        return JsonResponse({'ok': True, 'deleted_id': pk})
    messages.info(request, 'Gambar pricelist dihapus.')
    return redirect('vendors:compare')
