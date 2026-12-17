import csv
import os
from django.core.management.base import BaseCommand, CommandError
from core.views import _import_outreach_csv_rows


class Command(BaseCommand):
    help = 'Import Wedding Organizer outreach prospects from a CSV file into OutreachLead (idempotent).'

    def add_arguments(self, parser):
        parser.add_argument(
            'csv_path',
            nargs='?',
            default=os.path.join('promo_videos', 'b2b_wo_outreach', 'master_wedding_planner_ig_tiktok.csv'),
            help='Path to CSV file (default: promo_videos/b2b_wo_outreach/master_wedding_planner_ig_tiktok.csv)',
        )

    def handle(self, *args, **options):
        csv_path = options['csv_path']
        if not os.path.exists(csv_path):
            raise CommandError(f'File CSV tidak ditemukan: {csv_path}')
        with open(csv_path, encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f)
            added, skipped = _import_outreach_csv_rows(reader)
        self.stdout.write(self.style.SUCCESS(
            f'Import Outreach selesai: {added} prospek ditambahkan, {skipped} duplikat/kosong dilewati.'
        ))
