"""
Vendor models: VendorCandidate for multi-factor scoring & DirectoryVendor curated catalog.
"""
import urllib.parse
from django.conf import settings
from django.db import models
from core.models import Wedding


class DirectoryVendor(models.Model):
    """Global curated Indonesian wedding vendor directory (shared catalog, separate from tenant data)."""
    CATEGORY_CHOICES = [
        ('venue', 'Venue & Gedung'),
        ('catering', 'Catering & F&B'),
        ('decoration', 'Dekorasi & Pelaminan'),
        ('mua_attire', 'Attire & MUA'),
        ('documentation', 'Dokumentasi'),
        ('wo_package', 'Paket Wedding & WO'),
        ('entertainment', 'MC, Sound & Hiburan'),
        ('invitation_souvenir', 'Undangan & Souvenir'),
    ]

    CANDIDATE_CATEGORY_MAP = {
        'venue': 'venue',
        'catering': 'catering',
        'decoration': 'decoration',
        'mua_attire': 'mua_attire',
        'documentation': 'documentation',
        'wo_package': 'other',
        'entertainment': 'entertainment',
        'invitation_souvenir': 'other',
    }

    city_slug = models.SlugField('Slug Kota', max_length=60, db_index=True)
    city_name = models.CharField('Kota', max_length=80, db_index=True)
    name = models.CharField('Nama Vendor', max_length=255, db_index=True)
    slug = models.SlugField('Slug Vendor', max_length=280, unique=True)
    category = models.CharField('Kategori', max_length=25, choices=CATEGORY_CHOICES, db_index=True)
    subsegment = models.CharField('Tipe / Segmen', max_length=120, blank=True, db_index=True)

    rating = models.DecimalField('Rating Maps', max_digits=3, decimal_places=1, null=True, blank=True)
    review_count = models.PositiveIntegerField('Jumlah Ulasan', default=0)
    followers_label = models.CharField('Followers', max_length=40, blank=True)

    phone = models.CharField('No. HP / WA', max_length=32, blank=True)
    wa_digits = models.CharField('Nomor WA (62...)', max_length=24, blank=True)
    instagram_handle = models.CharField('Handle Instagram', max_length=80, blank=True)
    instagram_url = models.URLField('URL Instagram', max_length=300, blank=True)
    external_url = models.URLField('URL Maps / Web', max_length=500, blank=True)
    external_label = models.CharField('Label Tautan', max_length=40, blank=True)

    description = models.TextField('Info Harga & Layanan', blank=True)
    address = models.CharField('Alamat / Area', max_length=320, blank=True)
    latitude = models.FloatField('Latitude', null=True, blank=True)
    longitude = models.FloatField('Longitude', null=True, blank=True)

    is_featured = models.BooleanField('Unggulan', default=False, db_index=True)
    is_active = models.BooleanField('Aktif', default=True, db_index=True)
    SUBMISSION_STATUS_CHOICES = [
        ('approved', 'Disetujui'),
        ('pending', 'Menunggu Review Admin'),
        ('rejected', 'Ditolak'),
    ]
    submission_status = models.CharField(
        'Status Moderasi',
        max_length=15,
        choices=SUBMISSION_STATUS_CHOICES,
        default='approved',
        db_index=True,
    )
    submitted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='submitted_directory_vendors',
    )
    is_community_contributed = models.BooleanField('Kontribusi WO', default=False)
    rank_order = models.PositiveIntegerField('Urutan Kurasi', default=9999)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['rank_order', '-rating', '-review_count', 'name']
        verbose_name = 'Directory Vendor'
        verbose_name_plural = 'Directory Vendors'
        indexes = [
            models.Index(fields=['city_slug', 'category', 'is_active', 'rank_order']),
            models.Index(fields=['city_slug', 'is_active', 'is_featured']),
        ]

    def __str__(self):
        return f"{self.name} ({self.city_name} - {self.get_category_display()})"

    @property
    def candidate_category(self):
        return self.CANDIDATE_CATEGORY_MAP.get(self.category, 'other')

    @property
    def has_wa_mobile(self):
        return bool(self.wa_digits and self.wa_digits.startswith('628'))

    @property
    def wa_chat_url(self):
        if not self.has_wa_mobile:
            return ''
        msg = urllib.parse.quote(
            f"Halo kak tim {self.name}, izin tanya pricelist & paket wedding untuk acara di {self.city_name} ya kak. Terima kasih!"
        )
        return f"https://wa.me/{self.wa_digits}?text={msg}"

    @property
    def masked_phone(self):
        if not self.phone:
            return ''
        s = self.phone.strip()
        if len(s) <= 6:
            return s[:2] + '••••'
        return f"{s[:4]}-••••-{s[-2:]}"

    @property
    def masked_instagram(self):
        if not self.instagram_handle:
            return ''
        h = self.instagram_handle.lstrip('@')
        if len(h) <= 4:
            return '@' + h[:2] + '•••'
        return '@' + h[:4] + '••••'

    @property
    def public_description(self):
        """Description with inline phone numbers / @handles masked for anonymous SEO visitors."""
        if not self.description:
            return ''
        import re
        s = re.sub(r'(?:\+62|62|0)[\s\-]*(?:8[1-9][0-9]|[2-9]\d{1,2})[\s.\-()0-9]{5,14}', '[kontak di Rangkai]', self.description)
        s = re.sub(r'@[A-Za-z0-9._]{3,30}', '@••••', s)
        return s

    @property
    def has_coordinates(self):
        return self.latitude is not None and self.longitude is not None

    @property
    def maps_embed_url(self):
        """Free Google Maps iframe embed URL (no API key required)."""
        q_parts = [self.name]
        if self.city_name and self.city_name.lower() not in self.name.lower():
            q_parts.append(self.city_name)
        q = urllib.parse.quote(', '.join(q_parts))
        if self.has_coordinates:
            return f"https://maps.google.com/maps?q={q}&ll={self.latitude:.6f},{self.longitude:.6f}&hl=id&z=15&output=embed"
        return f"https://maps.google.com/maps?q={q}&hl=id&z=14&output=embed"

    @property
    def maps_open_url(self):
        """Direct Google Maps link for opening in a new tab / Google Maps app."""
        url = (self.external_url or '').strip()
        if url and any(h in url.lower() for h in ('google.com/maps', 'maps.google.', 'goo.gl/maps', 'maps.app.goo.gl')):
            return url
        if self.has_coordinates:
            q = urllib.parse.quote(f"{self.name}, {self.city_name}")
            return f"https://www.google.com/maps/search/?api=1&query={q}"
        q = urllib.parse.quote(f"{self.name}, {self.city_name}")
        return f"https://www.google.com/maps/search/?api=1&query={q}"


class DirectoryClaimRequest(models.Model):
    """Inbound B2B vendor profile claim, info correction, or removal request."""
    REQUEST_TYPES = [
        ('claim', 'Klaim Profil & Update Pricelist'),
        ('correction', 'Koreksi Kontak / Informasi'),
        ('removal', 'Ajukan Penghapusan Listing'),
    ]
    STATUS_CHOICES = [
        ('new', 'Baru'),
        ('reviewed', 'Ditinjau'),
        ('done', 'Selesai'),
    ]

    vendor = models.ForeignKey(
        DirectoryVendor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='claim_requests',
    )
    vendor_name_snapshot = models.CharField('Nama Vendor', max_length=255, blank=True)
    request_type = models.CharField('Jenis Permintaan', max_length=20, choices=REQUEST_TYPES, default='claim')
    requester_name = models.CharField('Nama Pemohon', max_length=120)
    requester_phone = models.CharField('No. WA / HP', max_length=32)
    requester_email = models.EmailField('Email', blank=True)
    message = models.TextField('Detail / Pricelist / Koreksi', blank=True)
    status = models.CharField('Status', max_length=15, choices=STATUS_CHOICES, default='new')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        verbose_name = 'Permintaan Klaim / Koreksi Direktori'
        verbose_name_plural = 'Permintaan Klaim / Koreksi Direktori'

    def __str__(self):
        return f"[{self.get_request_type_display()}] {self.vendor_name_snapshot or self.vendor} - {self.requester_name}"


class VendorWeightConfig(models.Model):
    """Workspace-level scoring weights persisted even when no vendor candidates exist yet."""
    wedding = models.OneToOneField(
        Wedding,
        on_delete=models.CASCADE,
        related_name='vendor_weight_config',
    )
    weight_price = models.PositiveIntegerField(default=30)
    weight_quality = models.PositiveIntegerField(default=30)
    weight_facility = models.PositiveIntegerField(default=20)
    weight_reputation = models.PositiveIntegerField(default=20)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Vendor Weight Config'

    def __str__(self):
        return f"Weights for {self.wedding} ({self.weight_price}/{self.weight_quality}/{self.weight_facility}/{self.weight_reputation})"


class VendorCandidate(models.Model):
    """Vendor comparison entry with weighted scoring parameters."""
    CATEGORY_CHOICES = [
        ('venue', 'Venue'),
        ('catering', 'Catering'),
        ('mua_attire', 'MUA & Attire'),
        ('decoration', 'Dekorasi'),
        ('documentation', 'Foto / Video'),
        ('entertainment', 'Entertainment / MC'),
        ('other', 'Lainnya'),
    ]

    STATUS_CHOICES = [
        ('shortlist', 'Shortlist'),
        ('booked', 'Booked'),
        ('rejected', 'Rejected'),
    ]

    wedding = models.ForeignKey(
        Wedding,
        on_delete=models.CASCADE,
        related_name='vendor_candidates',
    )
    directory_vendor = models.ForeignKey(
        DirectoryVendor,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='shortlisted_candidates',
    )
    name = models.CharField('Nama Vendor', max_length=200)
    category = models.CharField(
        'Kategori',
        max_length=15,
        choices=CATEGORY_CHOICES,
    )
    contact_pic = models.CharField('PIC / Kontak', max_length=200, blank=True)
    phone = models.CharField('No. HP / WhatsApp', max_length=20, blank=True)
    price_estimate = models.DecimalField(
        'Estimasi Harga / Min (Rp)',
        max_digits=15,
        decimal_places=0,
        default=0,
    )
    price_max = models.DecimalField(
        'Estimasi Harga Maksimal (Rp)',
        max_digits=15,
        decimal_places=0,
        null=True,
        blank=True,
    )
    offer_link = models.URLField('Link Penawaran', blank=True)
    status = models.CharField(
        'Status Keputusan',
        max_length=10,
        choices=STATUS_CHOICES,
        default='shortlist',
    )
    # Scoring parameters (Scale 1-5)
    score_price = models.PositiveIntegerField(
        'Skor Harga / Value',
        default=3,
        help_text='Skala 1–5. Bobot default: 35%',
    )
    score_quality = models.PositiveIntegerField(
        'Skor Kualitas / Portfolio',
        default=3,
        help_text='Skala 1–5. Bobot default: 30%',
    )
    score_facility = models.PositiveIntegerField(
        'Skor Fasilitas / Bonus',
        default=3,
        help_text='Skala 1–5. Bobot default: 20%',
    )
    score_reputation = models.PositiveIntegerField(
        'Skor Fleksibilitas & Reputasi',
        default=3,
        help_text='Skala 1–5. Bobot default: 15%',
    )
    # Custom weights (default from blueprint)
    weight_price = models.PositiveIntegerField(default=35)
    weight_quality = models.PositiveIntegerField(default=30)
    weight_facility = models.PositiveIntegerField(default=20)
    weight_reputation = models.PositiveIntegerField(default=15)

    notes = models.TextField('Catatan', blank=True)
    photo_data = models.TextField('Foto Vendor (Data URI)', blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Store computed score for ordering
    weighted_total_score_db = models.DecimalField(
        max_digits=5,
        decimal_places=1,
        default=60.0,
        editable=False,
    )

    class Meta:
        ordering = ['category', '-weighted_total_score_db']
        verbose_name = 'Vendor Candidate'

    def __str__(self):
        return f"{self.name} ({self.get_category_display()})"

    @property
    def has_photo(self):
        return bool(self.photo_data and self.photo_data.startswith('data:image/'))

    @property
    def photo_url(self):
        if not self.has_photo or not self.pk:
            return ''
        ts = int(self.updated_at.timestamp()) if self.updated_at else 0
        return f'/vendors/{self.pk}/photo/?v={ts}'

    @property
    def has_price_range(self):
        return bool(self.price_max and self.price_max > (self.price_estimate or 0))

    @property
    def price_display(self):
        def _fmt(val):
            return f"Rp{int(val or 0):,}".replace(',', '.')
        if self.has_price_range:
            return f"{_fmt(self.price_estimate)} - {_fmt(self.price_max)}"
        return _fmt(self.price_estimate)

    @property
    def price_chip_display(self):
        """Compact price display for card chips so ranges never clip with ellipsis."""
        def _compact(val):
            v = int(val or 0)
            if v >= 1_000_000_000:
                s = f"{v / 1_000_000_000:.1f}".rstrip('0').rstrip('.').replace('.', ',')
                return f"Rp{s}M"
            if v >= 1_000_000:
                s = f"{v / 1_000_000:.1f}".rstrip('0').rstrip('.').replace('.', ',')
                return f"Rp{s}jt"
            if v >= 1_000:
                return f"Rp{v // 1_000}rb"
            return f"Rp{v}"
        if self.has_price_range:
            return f"{_compact(self.price_estimate)} - {_compact(self.price_max)}"
        return self.price_display

    @property
    def weighted_total_score(self):
        """
        Calculate weighted total score (0-100).
        Each score is on 1-5 scale, weights sum to 100.
        Formula: (score/5 * weight) summed across all factors.
        """
        total_weight = (
            self.weight_price + self.weight_quality +
            self.weight_facility + self.weight_reputation
        )
        if total_weight == 0:
            return 0

        raw = (
            (self.score_price / 5 * self.weight_price) +
            (self.score_quality / 5 * self.weight_quality) +
            (self.score_facility / 5 * self.weight_facility) +
            (self.score_reputation / 5 * self.weight_reputation)
        )
        return int(round(raw / total_weight * 100))

    def save(self, *args, **kwargs):
        self.weighted_total_score_db = self.weighted_total_score
        super().save(*args, **kwargs)


class VendorPricelistImage(models.Model):
    """Up to 5 pricelist/brochure images per VendorCandidate for fullscreen lightbox viewing."""
    MAX_PER_VENDOR = 5

    candidate = models.ForeignKey(
        VendorCandidate,
        on_delete=models.CASCADE,
        related_name='pricelist_images',
    )
    image_data = models.TextField('Gambar Pricelist (Data URI)')
    caption = models.CharField('Keterangan Slide', max_length=120, blank=True)
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['sort_order', 'id']
        verbose_name = 'Vendor Pricelist Image'

    def __str__(self):
        return f"Pricelist {self.candidate.name} #{self.pk}"

    @property
    def image_url(self):
        if not self.pk:
            return ''
        ts = int(self.created_at.timestamp()) if self.created_at else 1
        return f'/vendors/pricelist-image/{self.pk}/?v={ts}'
