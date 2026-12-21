"""
Idempotent management command to import curated wedding vendor Excel kits into DirectoryVendor.
Usage:
    python manage.py import_directory_vendors
    python manage.py import_directory_vendors --dir personal_wedding_research/clicky
"""
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils.text import slugify

from vendors.models import DirectoryVendor


SHEET_TO_CATEGORY = {
    '4. Venue & Gedung': 'venue',
    '5. Catering & F&B': 'catering',
    '6. Dekorasi & Pelaminan': 'decoration',
    '7. Attire & MUA': 'mua_attire',
    '8. Dokumentasi': 'documentation',
    '9. Paket Wedding & WO': 'wo_package',
    '10. MC, Sound & Hiburan': 'entertainment',
    '11. Undangan & Souvenir': 'invitation_souvenir',
}


def _extract_wa_digits(wa_url, phone_disp):
    if wa_url:
        m = re.search(r'wa\.me/(\d{10,15})', str(wa_url))
        if m:
            return m.group(1)
    if phone_disp:
        digits = re.sub(r'\D', '', str(phone_disp))
        if digits.startswith('08'):
            digits = '62' + digits[1:]
        if digits.startswith('628') and 10 <= len(digits) <= 15:
            return digits
    return ''


def _parse_rating(val):
    if val in (None, '', '-'):
        return None
    try:
        d = Decimal(str(val).strip())
        if Decimal('0') < d <= Decimal('5'):
            return d.quantize(Decimal('0.1'))
    except (InvalidOperation, ValueError):
        pass
    return None


def _parse_int(val):
    if val in (None, '', '-'):
        return 0
    try:
        return max(0, int(float(str(val).replace(',', '').strip())))
    except (ValueError, TypeError):
        return 0


def _clean_str(val, max_len=255):
    if val is None:
        return ''
    s = str(val).strip()
    if s == '-':
        return ''
    return s[:max_len]


class Command(BaseCommand):
    help = 'Import curated city wedding vendor Excel kits into DirectoryVendor (idempotent).'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dir',
            default=str(Path(settings.BASE_DIR) / 'personal_wedding_research' / 'clicky'),
            help='Folder containing Kit_Riset_Vendor_Wedding_*_2026_Rangkai.xlsx files',
        )
        parser.add_argument(
            '--file',
            default='',
            help='Optional single .xlsx file to import',
        )

    def handle(self, *args, **options):
        import openpyxl

        files = []
        if options['file']:
            p = Path(options['file'])
            if not p.exists():
                self.stderr.write(self.style.ERROR(f'File tidak ditemukan: {p}'))
                return
            files = [p]
        else:
            src_dir = Path(options['dir'])
            if not src_dir.exists():
                self.stderr.write(self.style.ERROR(f'Folder tidak ditemukan: {src_dir}'))
                return
            files = sorted(src_dir.glob('Kit_Riset_Vendor_Wedding_*_2026_Rangkai.xlsx'))

        if not files:
            self.stderr.write(self.style.WARNING('Tidak ada file Kit_Riset_Vendor_Wedding_*.xlsx ditemukan.'))
            return

        total_created = 0
        total_updated = 0

        for xfile in files:
            m = re.search(r'Kit_Riset_Vendor_Wedding_([A-Za-z0-9_]+?)_2026_Rangkai\.xlsx$', xfile.name)
            if not m:
                continue
            city_raw = m.group(1).replace('_', ' ').strip()
            city_name = city_raw
            city_slug = slugify(city_name)

            wb = openpyxl.load_workbook(xfile, data_only=False)

            # Collect featured venue names from Sheet 3
            featured_names = set()
            if '3. Peta Venue per Konsep' in wb.sheetnames:
                ws3 = wb['3. Peta Venue per Konsep']
                for r in range(5, ws3.max_row + 1):
                    nm = _clean_str(ws3.cell(r, 2).value, 255)
                    if nm:
                        featured_names.add(nm.lower())

            existing_by_slug = {
                dv.slug: dv
                for dv in DirectoryVendor.objects.filter(city_slug=city_slug)
            }
            to_create = []
            to_update = []
            seen_slugs = set()
            rank_counter = 0

            for sname, cat_code in SHEET_TO_CATEGORY.items():
                if sname not in wb.sheetnames:
                    continue
                ws = wb[sname]
                for r in range(5, ws.max_row + 1):
                    name = _clean_str(ws.cell(r, 2).value, 255)
                    if not name:
                        continue
                    rank_counter += 1

                    base_slug = slugify(f'{city_slug}-{name}')[:250] or f'{city_slug}-vendor-{rank_counter}'
                    slug = base_slug
                    suffix = 2
                    while slug in seen_slugs:
                        slug = f'{base_slug[:242]}-{suffix}'
                        suffix += 1
                    seen_slugs.add(slug)

                    subsegment = _clean_str(ws.cell(r, 3).value, 120)
                    rating = _parse_rating(ws.cell(r, 4).value)
                    review_count = _parse_int(ws.cell(r, 5).value)
                    followers_label = _clean_str(ws.cell(r, 6).value, 40)
                    phone = _clean_str(ws.cell(r, 7).value, 32)

                    c_wa = ws.cell(r, 8)
                    wa_url = c_wa.hyperlink.target if (c_wa.hyperlink and c_wa.hyperlink.target) else ''
                    wa_digits = _extract_wa_digits(wa_url, phone)

                    c_ig = ws.cell(r, 9)
                    ig_disp = _clean_str(c_ig.value, 80).lstrip('@')
                    ig_url = (c_ig.hyperlink.target if (c_ig.hyperlink and c_ig.hyperlink.target) else '')[:300]
                    if not ig_url and ig_disp:
                        ig_url = f'https://instagram.com/{ig_disp}'[:300]

                    c_ext = ws.cell(r, 10)
                    ext_label = _clean_str(c_ext.value, 40).replace('↗', '').strip()
                    ext_url = (c_ext.hyperlink.target if (c_ext.hyperlink and c_ext.hyperlink.target) else '')[:500]

                    description = _clean_str(ws.cell(r, 11).value, 1000)
                    address = _clean_str(ws.cell(r, 12).value, 320)
                    is_featured = name.lower() in featured_names

                    fields_data = {
                        'city_slug': city_slug,
                        'city_name': city_name,
                        'name': name,
                        'category': cat_code,
                        'subsegment': subsegment,
                        'rating': rating,
                        'review_count': review_count,
                        'followers_label': followers_label,
                        'phone': phone,
                        'wa_digits': wa_digits,
                        'instagram_handle': ig_disp,
                        'instagram_url': ig_url,
                        'external_url': ext_url,
                        'external_label': ext_label,
                        'description': description,
                        'address': address,
                        'is_featured': is_featured,
                        'is_active': True,
                        'rank_order': rank_counter,
                    }

                    if slug in existing_by_slug:
                        obj = existing_by_slug[slug]
                        for k, v in fields_data.items():
                            setattr(obj, k, v)
                        to_update.append(obj)
                    else:
                        to_create.append(DirectoryVendor(slug=slug, **fields_data))

            with transaction.atomic():
                if to_create:
                    DirectoryVendor.objects.bulk_create(to_create, batch_size=500)
                if to_update:
                    DirectoryVendor.objects.bulk_update(
                        to_update,
                        [
                            'city_slug', 'city_name', 'name', 'category', 'subsegment',
                            'rating', 'review_count', 'followers_label', 'phone', 'wa_digits',
                            'instagram_handle', 'instagram_url', 'external_url', 'external_label',
                            'description', 'address', 'is_featured', 'is_active', 'rank_order',
                        ],
                        batch_size=500,
                    )

            total_created += len(to_create)
            total_updated += len(to_update)
            self.stdout.write(
                f'  [{city_name}] +{len(to_create)} baru, {len(to_update)} diupdate (featured: {len(featured_names)})'
            )

        self.stdout.write(
            self.style.SUCCESS(
                f'Import Direktori selesai: {total_created} baru, {total_updated} diupdate '
                f'(Total di DB: {DirectoryVendor.objects.count()} vendor).'
            )
        )
