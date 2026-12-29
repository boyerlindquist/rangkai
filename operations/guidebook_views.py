"""
Guidebook & Multi-Session Rundown views (Buku Panduan Acara Pernikahan).
"""
import base64
import datetime
from collections import OrderedDict
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.forms import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.decorators import owner_required, workspace_required
from operations.models import (
    AttireLookPhoto,
    EventCommitteeMember,
    MakeupScheduleEntry,
    RundownEvent,
    RundownSession,
    VendorMealEntry,
    WeddingGuideProfile,
)
from vendors.forms import process_vendor_photo_upload
from vendors.models import VendorCandidate


DEFAULT_AKAD_PHOTO_LIST = "\n".join([
    "1. Kedua Mempelai (Beauty Shot + Buku Nikah & Cincin)",
    "2. Kedua Mempelai + Kedua Orang Tua CPW & CPP",
    "3. Kedua Mempelai + Orang Tua CPW + Saudara Kandung CPW",
    "4. Kedua Mempelai + Orang Tua CPP + Saudara Kandung CPP",
    "5. Kedua Mempelai + Wali Nikah, Saksi & Penghulu",
    "6. Kedua Mempelai + Keluarga Besar CPW",
    "7. Kedua Mempelai + Keluarga Besar CPP",
    "8. Kedua Mempelai + Bridesmaid & Groomsmen",
])

DEFAULT_RESEPSI_PHOTO_LIST = "\n".join([
    "1. Kedua Mempelai + Kedua Orang Tua Lengkap",
    "2. Kedua Mempelai + Keluarga Inti CPW",
    "3. Kedua Mempelai + Keluarga Inti CPP",
    "4. Kedua Mempelai + Tamu VIP / Pejabat / Pimpinan",
    "5. Kedua Mempelai + Keluarga Besar CPW",
    "6. Kedua Mempelai + Keluarga Besar CPP",
    "7. Kedua Mempelai + Bridesmaid & Groomsmen",
    "8. Kedua Mempelai + Sahabat Sekolah / Kuliah / Kantor",
])


def _build_session_gantt(events):
    """Build precomputed Gantt / timeline chart geometry for a list of RundownEvent objects."""
    if not events:
        return None

    parsed = []
    min_start = None
    max_end = None

    for ev in events:
        if not ev.start_time:
            continue
        start_min = ev.start_time.hour * 60 + ev.start_time.minute
        is_milestone = False
        if ev.end_time and ev.end_time != ev.start_time:
            end_min = ev.end_time.hour * 60 + ev.end_time.minute
            if end_min < start_min:
                end_min += 1440
            dur = end_min - start_min
        else:
            is_milestone = True
            dur = 15
            end_min = start_min + dur

        if min_start is None or start_min < min_start:
            min_start = start_min
        if max_end is None or end_min > max_end:
            max_end = end_min

        parsed.append((ev, start_min, end_min, dur, is_milestone))

    if not parsed:
        return None

    axis_start_hour = min_start // 60
    axis_end_hour = (max_end + 59) // 60
    if axis_end_hour <= axis_start_hour:
        axis_end_hour = axis_start_hour + 1
    if axis_end_hour - axis_start_hour < 2:
        axis_end_hour = axis_start_hour + 2

    axis_start_min = axis_start_hour * 60
    axis_end_min = axis_end_hour * 60
    span_min = max(60, axis_end_min - axis_start_min)
    total_hours = axis_end_hour - axis_start_hour

    hour_cols = [
        {
            'hour': h % 24,
            'label': f'{h % 24:02d}:00',
            'pct': round(((h - axis_start_hour) / total_hours) * 100.0, 4),
        }
        for h in range(axis_start_hour, axis_end_hour)
    ]

    rows = []
    for ev, start_min, end_min, dur, is_milestone in parsed:
        left_pct = ((start_min - axis_start_min) / span_min) * 100.0
        raw_width_pct = ((end_min - start_min) / span_min) * 100.0
        width_pct = max(2.2, min(100.0 - left_pct, raw_width_pct))
        rows.append({
            'id': ev.pk,
            'activity': ev.activity,
            'time_display': ev.time_display,
            'duration_minutes': ev.duration_minutes,
            'pic': ev.pic,
            'vendor_name': ev.vendor_name,
            'location': ev.location,
            'left_pct': f'{left_pct:.3f}',
            'width_pct': f'{width_pct:.3f}',
            'bar_label': f'{ev.duration_minutes}m' if ev.duration_minutes else ev.start_time.strftime('%H:%M'),
            'show_inline_label': width_pct >= 8.5,
            'is_milestone': is_milestone,
        })

    return {
        'hour_cols': hour_cols,
        'total_hours': total_hours,
        'span_label': f'{axis_start_hour % 24:02d}:00 - {axis_end_hour % 24:02d}:00',
        'end_label': f'{axis_end_hour % 24:02d}:00',
        'rows': rows,
    }


def get_guidebook_context(wedding):
    """Gather all Multi-Session Rundown & Buku Panduan data in minimal queries."""
    sessions = list(
        RundownSession.objects.filter(wedding=wedding)
        .prefetch_related('events')
        .order_by('sort_order', 'session_date', 'id')
    )
    all_events = list(RundownEvent.objects.filter(wedding=wedding).select_related('session'))
    unassigned_events = sorted(
        [e for e in all_events if e.session_id is None],
        key=lambda x: (x.start_time, x.sort_order, x.pk),
    )

    session_blocks = []
    for s in sessions:
        evs = sorted(
            [e for e in all_events if e.session_id == s.pk],
            key=lambda x: (x.start_time, x.sort_order, x.pk),
        )
        session_blocks.append({
            'session': s,
            'events': evs,
            'gantt': _build_session_gantt(evs),
        })

    guide_profile, _ = WeddingGuideProfile.objects.get_or_create(wedding=wedding)
    committee_all = list(EventCommitteeMember.objects.filter(wedding=wedding))
    makeup_entries = list(MakeupScheduleEntry.objects.filter(wedding=wedding))
    attire_photos = list(AttireLookPhoto.objects.filter(wedding=wedding))
    vendor_meals = list(VendorMealEntry.objects.filter(wedding=wedding))

    meal_totals_by_group = OrderedDict()
    total_meal_pax = 0
    for m in vendor_meals:
        lbl = (m.group_label or 'Meal Crew Vendor').strip()
        meal_totals_by_group[lbl] = meal_totals_by_group.get(lbl, 0) + int(m.crew_count or 0)
        total_meal_pax += int(m.crew_count or 0)

    booked_vendors = list(VendorCandidate.objects.filter(wedding=wedding, status='booked').order_by('category', 'name'))

    return {
        'rundown_sessions': sessions,
        'session_blocks': session_blocks,
        'unassigned_events': unassigned_events,
        'unassigned_gantt': _build_session_gantt(unassigned_events),
        'guide_profile': guide_profile,
        'committee_all': committee_all,
        'committee_section_choices': EventCommitteeMember.SECTION_CHOICES,
        'makeup_entries': makeup_entries,
        'makeup_session_choices': MakeupScheduleEntry.SESSION_CHOICES,
        'attire_photos': attire_photos,
        'vendor_meals': vendor_meals,
        'meal_totals_by_group': list(meal_totals_by_group.items()),
        'total_meal_pax': total_meal_pax,
        'booked_vendors': booked_vendors,
    }


def _ops_redirect(tab='guidebook'):
    return redirect(f"{reverse('operations-hub:operations_hub')}?tab={tab}")


# ---- MULTI-SESSION RUNDOWN CRUD ----

@login_required
@owner_required
@require_POST
def add_rundown_session(request):
    title = (request.POST.get('title') or '').strip()[:160]
    if not title:
        messages.error(request, 'Judul sesi acara wajib diisi.')
        return _ops_redirect('rundown')

    s_date = None
    raw_date = (request.POST.get('session_date') or '').strip()
    if raw_date:
        try:
            s_date = datetime.date.fromisoformat(raw_date)
        except ValueError:
            s_date = None

    time_label = (request.POST.get('time_label') or '').strip()[:80]
    venue_name = (request.POST.get('venue_name') or '').strip()[:220]
    guest_info = (request.POST.get('guest_info') or '').strip()[:120]
    next_order = RundownSession.objects.filter(wedding=request.wedding).count()

    RundownSession.objects.create(
        wedding=request.wedding,
        title=title,
        session_date=s_date,
        time_label=time_label,
        venue_name=venue_name,
        guest_info=guest_info,
        sort_order=next_order,
    )
    messages.success(request, f'Sesi "{title}" berhasil ditambahkan.')
    return _ops_redirect('rundown')


@login_required
@owner_required
@require_POST
def update_rundown_session(request, pk):
    sess = get_object_or_404(RundownSession, pk=pk, wedding=request.wedding)
    title = (request.POST.get('title') or '').strip()[:160]
    if title:
        sess.title = title
    raw_date = (request.POST.get('session_date') or '').strip()
    if raw_date:
        try:
            sess.session_date = datetime.date.fromisoformat(raw_date)
        except ValueError:
            pass
    else:
        sess.session_date = None
    sess.time_label = (request.POST.get('time_label') or '').strip()[:80]
    sess.venue_name = (request.POST.get('venue_name') or '').strip()[:220]
    sess.guest_info = (request.POST.get('guest_info') or '').strip()[:120]
    sess.save()
    messages.success(request, f'Sesi "{sess.title}" diperbarui.')
    return _ops_redirect('rundown')


@login_required
@owner_required
@require_POST
def delete_rundown_session(request, pk):
    sess = get_object_or_404(RundownSession, pk=pk, wedding=request.wedding)
    title = sess.title
    sess.delete()
    messages.info(request, f'Sesi "{title}" dihapus (agenda di dalamnya tetap tersimpan di Jadwal Utama).')
    return _ops_redirect('rundown')


# ---- BUKU PANDUAN: PROFIL MEMPELAI & LIST FOTO ----

@login_required
@owner_required
@require_POST
def save_guide_profile(request):
    profile, _ = WeddingGuideProfile.objects.get_or_create(wedding=request.wedding)
    section = request.POST.get('section', 'all')

    if request.POST.get('fill_default_photos') == '1':
        if not profile.photo_list_akad.strip():
            profile.photo_list_akad = DEFAULT_AKAD_PHOTO_LIST
        if not profile.photo_list_resepsi.strip():
            profile.photo_list_resepsi = DEFAULT_RESEPSI_PHOTO_LIST
        profile.save(update_fields=['photo_list_akad', 'photo_list_resepsi', 'updated_at'])
        messages.success(request, 'Template standar List Foto Prioritas Akad & Resepsi berhasil diisi.')
        return _ops_redirect('guidebook')

    if section in ('all', 'profile'):
        field_limits = {
            'groom_full_name': 160,
            'groom_nickname': 60,
            'groom_child_order': 80,
            'groom_birth_info': 120,
            'groom_father': 140,
            'groom_father_rep': 140,
            'groom_mother': 140,
            'groom_address': 240,
            'groom_siblings': 1000,
            'groom_instagram': 80,
            'bride_full_name': 160,
            'bride_nickname': 60,
            'bride_child_order': 80,
            'bride_birth_info': 120,
            'bride_father': 140,
            'bride_father_rep': 140,
            'bride_mother': 140,
            'bride_address': 240,
            'bride_siblings': 1000,
            'bride_instagram': 80,
        }
        for fname, max_len in field_limits.items():
            if fname in request.POST:
                setattr(profile, fname, (request.POST.get(fname) or '').strip()[:max_len])

    if section in ('all', 'photos'):
        profile.photo_list_akad = (request.POST.get('photo_list_akad') or '').strip()
        profile.photo_list_resepsi = (request.POST.get('photo_list_resepsi') or '').strip()

    profile.save()
    messages.success(request, 'Data Buku Panduan Acara berhasil disimpan.')
    return _ops_redirect('guidebook')


# ---- BUKU PANDUAN: SUSUNAN PANITIA & KONTAK VENDOR ----

@login_required
@owner_required
@require_POST
def add_committee_member(request):
    person_name = (request.POST.get('person_name') or '').strip()[:200]
    role_title = (request.POST.get('role_title') or '').strip()[:160]
    if not person_name or not role_title:
        messages.error(request, 'Nama dan Jabatan/Peran panitia wajib diisi.')
        return _ops_redirect('guidebook')

    sec = request.POST.get('section') or 'vendor'
    if sec not in dict(EventCommitteeMember.SECTION_CHOICES):
        sec = 'vendor'

    EventCommitteeMember.objects.create(
        wedding=request.wedding,
        section=sec,
        role_title=role_title,
        person_name=person_name,
        phone=(request.POST.get('phone') or '').strip()[:60],
        notes=(request.POST.get('notes') or '').strip()[:200],
        sort_order=EventCommitteeMember.objects.filter(wedding=request.wedding, section=sec).count(),
    )
    messages.success(request, f'"{person_name}" ditambahkan ke Susunan Panitia & Vendor.')
    return _ops_redirect('guidebook')


@login_required
@owner_required
@require_POST
def delete_committee_member(request, pk):
    member = get_object_or_404(EventCommitteeMember, pk=pk, wedding=request.wedding)
    member.delete()
    return _ops_redirect('guidebook')


@login_required
@owner_required
@require_POST
def import_booked_vendors_committee(request):
    """1-click sync all Booked VendorCandidate entries into EventCommitteeMember(section='vendor')."""
    booked = list(VendorCandidate.objects.filter(wedding=request.wedding, status='booked'))
    if not booked:
        messages.info(request, 'Belum ada vendor berstatus Booked di halaman Evaluasi Vendor.')
        return _ops_redirect('guidebook')

    existing_names = {
        (c.person_name or '').strip().lower()
        for c in EventCommitteeMember.objects.filter(wedding=request.wedding, section='vendor')
    }
    added = 0
    order = EventCommitteeMember.objects.filter(wedding=request.wedding, section='vendor').count()
    for v in booked:
        if v.name.strip().lower() in existing_names:
            continue
        notes = f'PIC: {v.contact_pic}' if v.contact_pic else ''
        EventCommitteeMember.objects.create(
            wedding=request.wedding,
            section='vendor',
            role_title=v.get_category_display()[:160],
            person_name=v.name[:200],
            phone=(v.phone or '')[:60],
            notes=notes[:200],
            sort_order=order,
        )
        existing_names.add(v.name.strip().lower())
        order += 1
        added += 1

    if added:
        messages.success(request, f'{added} vendor Booked berhasil ditarik ke daftar Kontak Vendor Buku Panduan.')
    else:
        messages.info(request, 'Semua vendor Booked sudah ada di daftar Kontak Vendor.')
    return _ops_redirect('guidebook')


# ---- BUKU PANDUAN: JADWAL MAKEUP & ATTIRE ----

@login_required
@owner_required
@require_POST
def add_makeup_entry(request):
    person_name = (request.POST.get('person_name') or '').strip()[:160]
    if not person_name:
        messages.error(request, 'Nama / Peran untuk jadwal makeup wajib diisi.')
        return _ops_redirect('guidebook')

    s_type = request.POST.get('session_type') or 'akad'
    if s_type not in dict(MakeupScheduleEntry.SESSION_CHOICES):
        s_type = 'akad'

    MakeupScheduleEntry.objects.create(
        wedding=request.wedding,
        session_type=s_type,
        person_name=person_name,
        phone=(request.POST.get('phone') or '').strip()[:40],
        mua_name=(request.POST.get('mua_name') or '').strip()[:160],
        style_type=(request.POST.get('style_type') or '').strip()[:100],
        time_label=(request.POST.get('time_label') or '').strip()[:40],
        location=(request.POST.get('location') or '').strip()[:160],
        sort_order=MakeupScheduleEntry.objects.filter(wedding=request.wedding).count(),
    )
    messages.success(request, f'Jadwal makeup "{person_name}" ditambahkan.')
    return _ops_redirect('guidebook')


@login_required
@owner_required
@require_POST
def delete_makeup_entry(request, pk):
    entry = get_object_or_404(MakeupScheduleEntry, pk=pk, wedding=request.wedding)
    entry.delete()
    return _ops_redirect('guidebook')


# ---- BUKU PANDUAN: FOTO LOOK BUSANA ----

@login_required
@owner_required
@require_POST
def add_attire_photo(request):
    title = (request.POST.get('title') or '').strip()[:200]
    f = request.FILES.get('photo_file')
    if not title or not f:
        messages.error(request, 'Judul busana dan file foto wajib diisi.')
        return _ops_redirect('guidebook')

    try:
        data_uri = process_vendor_photo_upload(f)
    except ValidationError as exc:
        messages.error(request, exc.messages[0])
        return _ops_redirect('guidebook')

    AttireLookPhoto.objects.create(
        wedding=request.wedding,
        title=title,
        vendor_name=(request.POST.get('vendor_name') or '').strip()[:140],
        photo_data=data_uri,
        sort_order=AttireLookPhoto.objects.filter(wedding=request.wedding).count(),
    )
    messages.success(request, f'Foto look busana "{title}" berhasil diunggah.')
    return _ops_redirect('guidebook')


@login_required
@owner_required
@require_POST
def delete_attire_photo(request, pk):
    photo = get_object_or_404(AttireLookPhoto, pk=pk, wedding=request.wedding)
    photo.delete()
    return _ops_redirect('guidebook')


@login_required
@workspace_required
def attire_photo_view(request, pk):
    """Serve tenant-isolated attire look photo bytes."""
    photo = AttireLookPhoto.objects.filter(pk=pk, wedding=request.wedding).only('photo_data').first()
    if not photo or not photo.photo_data:
        raise Http404('Foto busana tidak ditemukan.')
    try:
        header, b64_data = photo.photo_data.split(',', 1)
        mime = header.split(';')[0].split(':')[1] if ':' in header else 'image/webp'
        if mime not in ('image/webp', 'image/jpeg', 'image/png'):
            mime = 'image/webp'
        raw_bytes = base64.b64decode(b64_data)
    except Exception:
        raise Http404('Foto busana tidak valid.')
    resp = HttpResponse(raw_bytes, content_type=mime)
    resp['Cache-Control'] = 'private, max-age=604800, immutable'
    resp['X-Content-Type-Options'] = 'nosniff'
    return resp


# ---- BUKU PANDUAN: KONSUMSI / MEAL CREW VENDOR ----

@login_required
@owner_required
@require_POST
def add_vendor_meal(request):
    vendor_name = (request.POST.get('vendor_name') or '').strip()[:160]
    if not vendor_name:
        messages.error(request, 'Nama vendor / tim wajib diisi.')
        return _ops_redirect('guidebook')

    try:
        crew_count = max(1, int(request.POST.get('crew_count') or 1))
    except (ValueError, TypeError):
        crew_count = 1

    VendorMealEntry.objects.create(
        wedding=request.wedding,
        group_label=(request.POST.get('group_label') or 'Meal Crew Vendor').strip()[:120],
        vendor_name=vendor_name,
        crew_count=crew_count,
        notes=(request.POST.get('notes') or '').strip()[:160],
        sort_order=VendorMealEntry.objects.filter(wedding=request.wedding).count(),
    )
    messages.success(request, f'Meal crew "{vendor_name}" ({crew_count} pax) ditambahkan.')
    return _ops_redirect('guidebook')


@login_required
@owner_required
@require_POST
def delete_vendor_meal(request, pk):
    meal = get_object_or_404(VendorMealEntry, pk=pk, wedding=request.wedding)
    meal.delete()
    return _ops_redirect('guidebook')
