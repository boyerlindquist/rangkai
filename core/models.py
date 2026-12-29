"""
Core models: AccountProfile, Wedding Workspace, Membership, Invitations, and Orders.
"""
import string
import secrets
from django.db import models
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone


def generate_invite_code():
    """Generate a unique 8-character alphanumeric invite code."""
    alphabet = string.ascii_uppercase + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(8))


def generate_order_code():
    """Generate a unique order code like RNK-20261119-A1B2."""
    date_part = timezone.now().strftime('%Y%m%d')
    alphabet = string.ascii_uppercase + string.digits
    suffix = ''.join(secrets.choice(alphabet) for _ in range(4))
    return f'RNK-{date_part}-{suffix}'


def generate_activation_code():
    """Generate a high-entropy single-use activation code like RNK-8F3K-92PX."""
    alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'  # excludes ambiguous 0/O/1/I
    part1 = ''.join(secrets.choice(alphabet) for _ in range(4))
    part2 = ''.join(secrets.choice(alphabet) for _ in range(4))
    return f'RNK-{part1}-{part2}'


class AccountProfile(models.Model):
    """
    Platform-level profile defining account type, WO agency name, and project quota.
    """
    ACCOUNT_TYPE_CHOICES = [
        ('couple', 'Wedding Owner / Pengantin'),
        ('wo_manager', 'WO Manager'),
        ('crew', 'Crew / Operasional'),
        ('admin', 'Platform Admin'),
    ]
    PLAN_STATUS_CHOICES = [
        ('active', 'Aktif'),
        ('pending', 'Menunggu Pembayaran'),
        ('expired', 'Kedaluwarsa'),
    ]
    BRAND_ACCENT_CHOICES = [
        ('emerald', 'Emerald (Default)'),
        ('sage', 'Soft Sage'),
        ('teal', 'Ocean Teal'),
        ('navy', 'Midnight Navy'),
        ('indigo', 'Royal Indigo'),
        ('plum', 'Royal Plum'),
        ('rose', 'Dusty Rose'),
        ('burgundy', 'Wine Burgundy'),
        ('terracotta', 'Terracotta'),
        ('gold', 'Champagne Gold'),
        ('mocha', 'Warm Mocha'),
        ('slate', 'Charcoal'),
    ]

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='profile',
    )
    account_type = models.CharField(
        'Tipe Akun',
        max_length=20,
        choices=ACCOUNT_TYPE_CHOICES,
        default='couple',
    )
    organization_name = models.CharField(
        'Nama WO / Organisasi',
        max_length=120,
        blank=True,
    )
    brand_tagline = models.CharField(
        'Tagline Brand WO',
        max_length=120,
        blank=True,
        help_text='Contoh: Wedding Planner & Organizer · Jakarta',
    )
    brand_contact = models.CharField(
        'Kontak Brand WO (WA / IG / Web)',
        max_length=120,
        blank=True,
        help_text='Ditampilkan pada header/footer dokumen Rundown & Invoice cetak.',
    )
    brand_address = models.CharField(
        'Alamat Kantor / Studio WO',
        max_length=250,
        blank=True,
        help_text='Ditampilkan pada kop surat Invoice & Buku Panduan Acara.',
    )
    brand_email = models.EmailField(
        'Email Resmi WO',
        max_length=150,
        blank=True,
    )
    brand_instagram = models.CharField(
        'Instagram WO',
        max_length=100,
        blank=True,
        help_text='Contoh: @redvelvet.weddingplanner',
    )
    bank_name = models.CharField(
        'Nama Bank Pembayaran',
        max_length=80,
        blank=True,
        help_text='Contoh: BCA, Mandiri, BNI',
    )
    bank_account_number = models.CharField(
        'Nomor Rekening',
        max_length=60,
        blank=True,
    )
    bank_account_holder = models.CharField(
        'Atas Nama Rekening',
        max_length=120,
        blank=True,
    )
    invoice_signer_name = models.CharField(
        'Nama Penandatangan Invoice',
        max_length=120,
        blank=True,
        help_text='Nama owner / PIC yang tercetak di kolom Dibuat Oleh.',
    )
    invoice_signature_data = models.TextField(
        'Tanda Tangan / Stempel WO (Data URI)',
        blank=True,
        help_text='Gambar PNG tanda tangan / stempel opsional untuk PDF Invoice.',
    )
    default_invoice_tnc = models.TextField(
        'Default Term & Condition Invoice',
        blank=True,
        help_text='Otomatis terisi saat membuat invoice baru (bisa di-custom per invoice).',
    )
    brand_accent = models.CharField(
        'Warna Aksen Brand',
        max_length=20,
        choices=BRAND_ACCENT_CHOICES,
        default='emerald',
    )
    brand_logo_data = models.TextField(
        'Logo Brand WO (Data URI)',
        blank=True,
        help_text='Logo PNG terkompresi (maks. 256x256px) untuk whitelabel workspace & PDF.',
    )
    hide_rangkai_branding = models.BooleanField(
        'Sembunyikan Badge Powered by Rangkai',
        default=False,
        help_text='Khusus paket WO Whitelabel Pro (diatur oleh Platform Admin).',
    )
    project_quota = models.PositiveIntegerField(
        'Kuota Project Aktif',
        default=1,
        help_text='Maksimal project aktif. 0 = tidak terbatas (khusus Admin).',
    )
    plan_status = models.CharField(
        'Status Paket',
        max_length=20,
        choices=PLAN_STATUS_CHOICES,
        default='active',
    )
    terms_accepted_at = models.DateTimeField(
        'Waktu Persetujuan S&K',
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Account Profile'
        verbose_name_plural = 'Account Profiles'

    def __str__(self):
        return f"{self.user.username} ({self.get_account_type_display()})"

    @property
    def is_platform_admin(self):
        return self.account_type == 'admin' or self.user.is_superuser

    @property
    def is_wo_account(self):
        return self.account_type == 'wo_manager'

    @property
    def has_brand_logo(self):
        return bool(self.brand_logo_data and self.brand_logo_data.startswith('data:image/'))

    @property
    def brand_logo_url(self):
        if not self.has_brand_logo or not self.pk:
            return ''
        ts = int(self.updated_at.timestamp()) if self.updated_at else 1
        return f'/brand-logo/{self.pk}/?v={ts}'

    @property
    def has_invoice_signature(self):
        return bool(self.invoice_signature_data and self.invoice_signature_data.startswith('data:image/'))

    @property
    def invoice_signature_url(self):
        if not self.has_invoice_signature or not self.pk:
            return ''
        ts = int(self.updated_at.timestamp()) if self.updated_at else 1
        return f'/brand-signature/{self.pk}/?v={ts}'

    @property
    def formatted_bank_info(self):
        parts = []
        if self.bank_name:
            parts.append(self.bank_name.strip())
        if self.bank_account_number:
            parts.append(self.bank_account_number.strip())
        base = ' '.join(parts)
        if self.bank_account_holder:
            return f"{base} a.n. {self.bank_account_holder.strip()}".strip()
        return base

    def to_brand_dict(self):
        """Return structured whitelabel branding dictionary for templates & PDF exports."""
        name = (self.organization_name or '').strip()
        if not name and not self.has_brand_logo and self.brand_accent == 'emerald':
            return None
        display_name = name or self.user.username
        words = [w for w in display_name.split() if w]
        if len(words) >= 2:
            initials = (words[0][0] + words[1][0]).upper()
        else:
            initials = display_name[:2].upper()
        return {
            'profile_id': self.pk,
            'name': display_name,
            'initials': initials,
            'tagline': (self.brand_tagline or '').strip(),
            'contact': (self.brand_contact or '').strip(),
            'address': (self.brand_address or '').strip(),
            'email': (self.brand_email or '').strip(),
            'instagram': (self.brand_instagram or '').strip(),
            'bank_name': (self.bank_name or '').strip(),
            'bank_account_number': (self.bank_account_number or '').strip(),
            'bank_account_holder': (self.bank_account_holder or '').strip(),
            'formatted_bank_info': self.formatted_bank_info,
            'signer_name': (self.invoice_signer_name or '').strip(),
            'signature_url': self.invoice_signature_url,
            'signature_data': self.invoice_signature_data if self.has_invoice_signature else '',
            'default_tnc': (self.default_invoice_tnc or '').strip(),
            'accent': self.brand_accent or 'emerald',
            'logo_url': self.brand_logo_url,
            'logo_data': self.brand_logo_data if self.has_brand_logo else '',
            'hide_rangkai_branding': bool(self.hide_rangkai_branding),
        }

    @property
    def active_managed_count(self):
        return Wedding.objects.filter(managed_by=self.user, status='active').count()

    @property
    def total_managed_count(self):
        """Total client weddings ever created under this WO (active + archived = credits consumed)."""
        return Wedding.objects.filter(managed_by=self.user).count()

    @property
    def remaining_quota(self):
        if self.is_platform_admin or self.project_quota == 0:
            return None
        return max(self.project_quota - self.total_managed_count, 0)

    @property
    def can_create_wo_project(self):
        if self.is_platform_admin:
            return True
        if self.account_type != 'wo_manager':
            return False
        if self.project_quota == 0:
            return True
        return self.total_managed_count < self.project_quota


def get_or_create_profile(user):
    """Safely fetch or auto-create AccountProfile for any authenticated user without extra User queries."""
    profile, created = AccountProfile.objects.get_or_create(
        user=user,
        defaults={
            'account_type': 'admin' if user.is_superuser else 'couple',
            'project_quota': 0 if user.is_superuser else 1,
        },
    )
    # Attach already-loaded user instance to prevent an extra SELECT on auth_user
    profile.user = user
    if user.is_superuser and profile.account_type != 'admin':
        profile.account_type = 'admin'
        profile.project_quota = 0
        profile.save(update_fields=['account_type', 'project_quota'])
    return profile


def resolve_wo_brand(wedding=None, viewer_profile=None):
    """
    Resolve active Level-1 Whitelabel WO branding dictionary for a wedding workspace
    or WO Portal view. Returns None for regular couple-only workspaces.
    """
    wo_profile = None
    if wedding is not None:
        if getattr(wedding, 'managed_by_id', None):
            wo_profile = AccountProfile.objects.select_related('user').filter(
                user_id=wedding.managed_by_id,
            ).first()
        if wo_profile is None:
            wo_member = (
                WeddingMembership.objects
                .filter(wedding=wedding, role='wo_manager')
                .select_related('user__profile')
                .first()
            )
            if wo_member is not None:
                wo_profile = getattr(wo_member.user, 'profile', None)
    if wo_profile is None and viewer_profile is not None and viewer_profile.is_wo_account:
        wo_profile = viewer_profile

    if wo_profile is None:
        return None
    return wo_profile.to_brand_dict()


class Wedding(models.Model):
    """
    Central workspace that holds all wedding-related data.
    Serves as the tenant isolation boundary (multi-tenancy).
    """
    STATUS_CHOICES = [
        ('active', 'Aktif'),
        ('archived', 'Diarsipkan'),
    ]

    groom_name = models.CharField('Nama Pengantin Pria', max_length=100)
    bride_name = models.CharField('Nama Pengantin Wanita', max_length=100)
    wedding_date = models.DateField('Tanggal Pernikahan', null=True, blank=True)
    total_budget = models.DecimalField(
        'Target Total Budget (Rp)',
        max_digits=15,
        decimal_places=0,
        default=0,
    )
    budget_style = models.CharField(
        'Wedding Style Preset',
        max_length=20,
        choices=[
            ('foodie', 'Foodie Focus'),
            ('aesthetic', 'Aesthetic Focus'),
            ('balanced', 'Standard Balanced'),
        ],
        default='balanced',
    )
    invite_code = models.CharField(
        'Kode Undangan Kolaborasi',
        max_length=8,
        unique=True,
        default=generate_invite_code,
    )
    managed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='managed_weddings',
        verbose_name='Dikelola oleh WO',
    )
    allow_wo_budget_access = models.BooleanField(
        'Izinkan WO Akses Anggaran & Kas',
        default=False,
    )
    allow_wo_notes_access = models.BooleanField(
        'Tampilkan Semua Catatan ke WO & Crew',
        default=False,
    )
    status = models.CharField(
        'Status Workspace',
        max_length=15,
        choices=STATUS_CHOICES,
        default='active',
    )
    members = models.ManyToManyField(
        settings.AUTH_USER_MODEL,
        through='WeddingMembership',
        related_name='weddings',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Wedding Workspace'
        verbose_name_plural = 'Wedding Workspaces'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.groom_name} & {self.bride_name}"

    ARCHIVE_GRACE_DAYS = 30

    @property
    def days_remaining(self):
        """Calculate days until the wedding."""
        if not self.wedding_date:
            return None
        delta = self.wedding_date - timezone.now().date()
        return max(delta.days, 0)

    @property
    def days_since_wedding(self):
        """Return positive number of days passed since wedding_date, or None if upcoming/unset."""
        if not self.wedding_date:
            return None
        delta = (timezone.now().date() - self.wedding_date).days
        return delta if delta > 0 else None

    @property
    def is_past_wo_grace_period(self):
        """True if a WO-managed wedding has passed H+30 days after wedding_date."""
        if not self.managed_by_id or not self.wedding_date:
            return False
        return (timezone.now().date() - self.wedding_date).days > self.ARCHIVE_GRACE_DAYS

    @classmethod
    def auto_archive_past_grace(cls, queryset=None):
        """Auto-archive active WO-managed weddings whose wedding_date is older than H+30 days."""
        from datetime import timedelta
        cutoff = timezone.now().date() - timedelta(days=cls.ARCHIVE_GRACE_DAYS)
        base_qs = queryset if queryset is not None else cls.objects.all()
        return base_qs.filter(
            status='active',
            managed_by__isnull=False,
            wedding_date__lt=cutoff,
        ).update(status='archived')

    @property
    def has_wo_manager(self):
        return bool(self.managed_by_id) or self.memberships.filter(role='wo_manager').exists()

    def regenerate_invite_code(self):
        """Generate a new invite code."""
        self.invite_code = generate_invite_code()
        self.save(update_fields=['invite_code'])


class WeddingMembership(models.Model):
    """
    Through model for User <-> Wedding relationship.
    Supports roles: OWNER, CO_OWNER, WO_MANAGER, CREW.
    Business rule: a user can only hold owner/co_owner in at most 1 wedding.
    """
    ROLE_CHOICES = [
        ('owner', 'Wedding Owner'),
        ('co_owner', 'Co-Owner'),
        ('wo_manager', 'WO Manager'),
        ('crew', 'Crew / Operasional'),
    ]
    TUTORIAL_STATUS_CHOICES = [
        ('not_started', 'Belum Dimulai'),
        ('in_progress', 'Sedang Berjalan'),
        ('completed', 'Selesai'),
        ('dismissed', 'Dilewati'),
    ]

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='wedding_memberships',
    )
    wedding = models.ForeignKey(
        Wedding,
        on_delete=models.CASCADE,
        related_name='memberships',
    )
    role = models.CharField(
        max_length=15,
        choices=ROLE_CHOICES,
        default='owner',
    )
    tutorial_status = models.CharField(
        'Status Tur Praktik',
        max_length=20,
        choices=TUTORIAL_STATUS_CHOICES,
        default='not_started',
    )
    tutorial_step = models.PositiveSmallIntegerField(
        'Langkah Tur Praktik',
        default=0,
    )
    tutorial_state = models.JSONField(
        'State Tur Praktik',
        default=dict,
        blank=True,
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ('user', 'wedding')
        verbose_name = 'Wedding Membership'

    def __str__(self):
        return f"{self.user.username} → {self.wedding} ({self.get_role_display()})"

    def clean(self):
        super().clean()
        if self.role in ('owner', 'co_owner') and self.user_id:
            existing = WeddingMembership.objects.filter(
                user_id=self.user_id,
                role__in=('owner', 'co_owner'),
            )
            if self.pk:
                existing = existing.exclude(pk=self.pk)
            if existing.exists():
                raise ValidationError(
                    'Akun pengantin (Owner / Co-Owner) hanya dapat memiliki 1 workspace pernikahan.'
                )

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)

    @property
    def is_owner_or_co_owner(self):
        return self.role in ('owner', 'co_owner')

    @property
    def is_wo_manager(self):
        return self.role == 'wo_manager'


class WorkspaceInvitation(models.Model):
    """
    Role-bound invitation code/link for onboarding couple (owner/co_owner),
    WO manager, or operational crew into a specific Wedding workspace.
    """
    wedding = models.ForeignKey(
        Wedding,
        on_delete=models.CASCADE,
        related_name='invitations',
    )
    code = models.CharField(
        'Kode Undangan',
        max_length=8,
        unique=True,
        default=generate_invite_code,
    )
    role = models.CharField(
        'Peran yang Diberikan',
        max_length=15,
        choices=WeddingMembership.ROLE_CHOICES,
        default='crew',
    )
    max_uses = models.PositiveIntegerField(
        'Batas Pemakaian',
        null=True,
        blank=True,
        help_text='Kosongkan untuk tanpa batas.',
    )
    uses_count = models.PositiveIntegerField('Jumlah Dipakai', default=0)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_invitations',
    )
    is_active = models.BooleanField('Aktif', default=True)
    expires_at = models.DateTimeField('Kedaluwarsa', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Workspace Invitation'
        verbose_name_plural = 'Workspace Invitations'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.code} → {self.wedding} ({self.get_role_display()})"

    @property
    def is_valid(self):
        if not self.is_active:
            return False
        if self.expires_at and timezone.now() > self.expires_at:
            return False
        if self.max_uses is not None and self.uses_count >= self.max_uses:
            return False
        return True

    def resolve_role_for_join(self):
        """If role is 'owner' and the wedding already has an owner, assign 'co_owner'."""
        if self.role == 'owner' and self.wedding.memberships.filter(role='owner').exists():
            return 'co_owner'
        return self.role


class Order(models.Model):
    """
    Checkout order record (supports Sumopod Managed Payment QRIS and local dev simulation).
    """
    PLAN_CHOICES = [
        ('wedding_owner', 'Paket Wedding Owner'),
        ('wo_manager', 'Paket WO Manager'),
        ('wo_topup', 'Top-Up Kuota Project WO'),
    ]
    PAYMENT_METHOD_CHOICES = [
        ('qris', 'QRIS (Instan)'),
        ('clicky', 'Clicky.id (Kode Aktivasi)'),
        ('partner', 'Partner / Kode Aktivasi'),
        ('va_bca', 'Virtual Account BCA'),
        ('va_mandiri', 'Virtual Account Mandiri'),
        ('va_bni', 'Virtual Account BNI'),
        ('ewallet', 'E-Wallet (GoPay / OVO / DANA)'),
    ]
    STATUS_CHOICES = [
        ('pending', 'Menunggu Pembayaran'),
        ('paid', 'Lunas'),
        ('expired', 'Kedaluwarsa'),
        ('failed', 'Gagal'),
        ('cancelled', 'Dibatalkan'),
    ]

    order_code = models.CharField(
        'Kode Order',
        max_length=24,
        unique=True,
        default=generate_order_code,
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='orders',
    )
    customer_email = models.EmailField('Email Pembeli', blank=True)
    plan_type = models.CharField('Paket', max_length=20, choices=PLAN_CHOICES)
    amount = models.DecimalField('Total (Rp)', max_digits=12, decimal_places=0)
    gateway_fee = models.DecimalField('Biaya Gateway (Rp)', max_digits=12, decimal_places=0, default=0)
    net_amount = models.DecimalField('Nominal Bersih (Rp)', max_digits=12, decimal_places=0, default=0)
    payment_method = models.CharField(
        'Metode Pembayaran',
        max_length=20,
        choices=PAYMENT_METHOD_CHOICES,
        default='qris',
    )
    status = models.CharField(
        'Status',
        max_length=15,
        choices=STATUS_CHOICES,
        default='pending',
    )
    gateway_ref = models.CharField('Referensi Gateway', max_length=100, blank=True)
    payment_link_url = models.URLField('URL Pembayaran', max_length=500, blank=True)
    expires_at = models.DateTimeField('Kedaluwarsa', null=True, blank=True)
    metadata = models.JSONField('Data Onboarding', default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Order'
        verbose_name_plural = 'Orders'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.order_code} ({self.get_plan_type_display()} - {self.get_status_display()})"


class ActivationCode(models.Model):
    """
    Single-use activation / redeem code for off-site purchase channels (e.g. Clicky.id, Lynk.id, WA).
    Redeeming a valid code atomically creates a paid Order and activates the buyer's plan/workspace.
    """
    CHANNEL_CHOICES = [
        ('clicky', 'Clicky.id'),
        ('lynkid', 'Lynk.id'),
        ('whatsapp', 'WhatsApp Manual'),
        ('partner', 'Partner / Promo'),
    ]
    STATUS_CHOICES = [
        ('unused', 'Belum Dipakai'),
        ('redeemed', 'Sudah Dipakai'),
        ('revoked', 'Dicabut'),
    ]

    code = models.CharField(
        'Kode Aktivasi',
        max_length=24,
        unique=True,
        default=generate_activation_code,
    )
    plan_type = models.CharField(
        'Paket',
        max_length=20,
        choices=[
            ('wedding_owner', 'Paket Wedding Owner'),
            ('wo_manager', 'Paket WO Manager'),
        ],
        default='wedding_owner',
    )
    channel = models.CharField(
        'Channel Pembelian',
        max_length=24,
        choices=CHANNEL_CHOICES,
        default='clicky',
    )
    amount = models.DecimalField(
        'Nominal Tercatat (Rp)',
        max_digits=12,
        decimal_places=0,
        default=99000,
    )
    project_quota = models.PositiveIntegerField(
        'Kuota Project',
        null=True,
        blank=True,
        help_text='Kosongkan untuk default paket (10 untuk WO, 1 untuk Pengantin). Isi 0 untuk Tak Terbatas.',
    )
    status = models.CharField(
        'Status',
        max_length=16,
        choices=STATUS_CHOICES,
        default='unused',
    )
    locked_email = models.EmailField(
        'Kunci ke Email Pembeli (Opsional)',
        blank=True,
        help_text='Jika diisi, hanya akun dengan email yang sama yang dapat menukarkan kode ini.',
    )
    note = models.CharField(
        'Catatan / Referensi Order',
        max_length=160,
        blank=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_activation_codes',
    )
    redeemed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='redeemed_activation_codes',
    )
    order = models.OneToOneField(
        Order,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='activation_code',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    redeemed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = 'Kode Aktivasi'
        verbose_name_plural = 'Kode Aktivasi'
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.code} ({self.get_plan_type_display()} - {self.get_status_display()})"

    @staticmethod
    def normalize_code(raw_code):
        return (raw_code or '').strip().upper().replace(' ', '')

    @property
    def effective_quota(self):
        if self.project_quota is not None:
            return self.project_quota
        return 10 if self.plan_type == 'wo_manager' else 1

    def save(self, *args, **kwargs):
        self.code = self.normalize_code(self.code) or generate_activation_code()
        self.locked_email = (self.locked_email or '').strip().lower()
        super().save(*args, **kwargs)


class OutreachLead(models.Model):
    """B2B Wedding Organizer outreach CRM lead managed privately in Platform Admin Console."""
    STATUS_CHOICES = [
        ('new', 'Belum Dikirim'),
        ('sent', 'Terkirim'),
        ('replied', 'Dibalas'),
        ('pitching', 'Demo / Pitching'),
        ('activated', 'Sudah Aktif'),
        ('declined', 'Skip / Tolak'),
    ]

    name = models.CharField('Nama WO', max_length=160)
    city = models.CharField('Kota', max_length=60, blank=True)
    source_platform = models.CharField('Sumber Platform', max_length=60, default='Instagram')
    phone = models.CharField('Nomor WA', max_length=24, blank=True)
    wa_link = models.URLField('Link WA', max_length=255, blank=True)
    ig_handle = models.CharField('Instagram', max_length=80, blank=True)
    tt_handle = models.CharField('TikTok', max_length=80, blank=True)
    web_link = models.URLField('Website / Link Bio', max_length=300, blank=True)
    followers = models.PositiveIntegerField('Followers', null=True, blank=True)
    status = models.CharField('Status Outreach', max_length=20, choices=STATUS_CHOICES, default='new')
    notes = models.TextField('Catatan', blank=True)
    sent_at = models.DateTimeField('Waktu Kirim', null=True, blank=True)
    activation_code = models.ForeignKey(
        ActivationCode,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='outreach_leads',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Prospek Outreach WO'
        verbose_name_plural = 'Prospek Outreach WO'
        ordering = ['id']

    def __str__(self):
        return f"{self.name} ({self.city or '-'}) [{self.get_status_display()}]"

    @staticmethod
    def normalize_phone(raw_phone):
        import re
        digits = re.sub(r'\D', '', (raw_phone or '').lstrip("'"))
        if digits.startswith('0'):
            digits = '62' + digits[1:]
        elif digits.startswith('8'):
            digits = '62' + digits
        if digits.startswith('628') and 10 <= len(digits) <= 15:
            return '+' + digits, f'https://wa.me/{digits}'
        return '', ''

    @property
    def wa_digits(self):
        import re
        digits = re.sub(r'\D', '', self.phone or '')
        if digits.startswith('628') and 10 <= len(digits) <= 15:
            return digits
        return ''

    @property
    def has_wa(self):
        return bool(self.wa_digits or self.wa_link)

    @property
    def brand_ref(self):
        import re
        clean = re.sub(r"[^\w\s&.\-']", '', (self.name or '')).strip()
        generic = {
            'wedding planner & organizer', 'wedding planner & organizer jakarta',
            'wedding planner & organizer jogja', 'wedding organizer jogja',
            'wedding organizer surabaya', 'wedding organizer bandung',
            'wedding planner jakarta', 'wedding planner bandung',
            'wedding planner surabaya', 'wedding planner jogja',
        }
        if not clean or clean.lower() in generic or len(clean) > 40:
            handle = (self.ig_handle or self.tt_handle or '').strip()
            return handle or 'WO kakak'
        return clean
