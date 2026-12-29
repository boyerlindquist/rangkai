"""
Finance models: BudgetCategory, BudgetItem, ContributionShare.
"""
import re
from django.conf import settings
from django.db import models
from django.utils import timezone
from django.utils.html import escape
from core.models import Wedding


DEFAULT_WO_INVOICE_TNC = """I. Pembayaran
Pembayaran dapat dilakukan melalui transfer bank dengan melampirkan bukti transfer ke rekening yang tercantum di atas.

II. Ketentuan Pembayaran
• DP minimal 30% maksimal pada hari yang disepakati setelah invoice diterima.
• Pelunasan 70% maksimal H-30 sebelum tanggal acara.
• Apabila ketentuan pembayaran tidak terpenuhi tanpa persetujuan pihak manajemen, pemesanan dapat dianggap dibatalkan.

III. Pembatalan atau Penundaan
• DP yang telah dibayarkan tidak dapat dikembalikan (hangus).
• Perubahan tanggal wajib diinformasikan secara tertulis dan disepakati kedua belah pihak.

IV. Perubahan & Item Tambahan
• Perubahan atau penambahan item wajib diinformasikan maksimal H-21 sebelum acara dan dapat menyesuaikan total harga.
• Harga belum termasuk biaya kebersihan gedung, deposit venue, atau meal crew di luar kesepakatan paket."""


class BudgetCategory(models.Model):
    """Master budget category with default allocation percentage."""
    wedding = models.ForeignKey(
        Wedding,
        on_delete=models.CASCADE,
        related_name='budget_categories',
    )
    name = models.CharField('Nama Kategori', max_length=100)
    icon = models.CharField('Ikon', max_length=100, default='<i data-lucide="folder"></i>', blank=True)
    allocation_percentage = models.DecimalField(
        'Alokasi Default (%)',
        max_digits=5,
        decimal_places=2,
        default=0,
    )
    allocated_budget = models.DecimalField(
        'Pagu Nominal (Rp)',
        max_digits=15,
        decimal_places=0,
        default=0,
    )
    is_allocation_locked = models.BooleanField('Kunci Pagu', default=False)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['sort_order', 'name']
        verbose_name = 'Budget Category'
        verbose_name_plural = 'Budget Categories'

    def __str__(self):
        return f"{self.icon} {self.name}"

    @property
    def icon_html(self):
        """Safely render category icon whether stored as Lucide HTML, Lucide slug, or emoji."""
        raw = (self.icon or '').strip()
        if not raw:
            return '<i data-lucide="folder"></i>'
        if '<' in raw and '>' in raw:
            return raw
        if re.fullmatch(r'[a-z][a-z0-9-]{0,40}', raw):
            return f'<i data-lucide="{raw}"></i>'
        return escape(raw)

    @property
    def allocated_amount(self):
        """Calculate allocated amount from exact nominal ceiling or wedding total budget."""
        if self.allocated_budget and self.allocated_budget > 0:
            return self.allocated_budget
        if self.wedding.total_budget and self.wedding.total_budget > 0:
            return round((self.wedding.total_budget * self.allocation_percentage) / 100)
        if 'items' in getattr(self, '_prefetched_objects_cache', {}):
            return sum((item.allocated_amount or 0) for item in self.items.all())
        return self.items.aggregate(total=models.Sum('allocated_amount'))['total'] or 0

    @property
    def total_actual(self):
        if 'items' in getattr(self, '_prefetched_objects_cache', {}):
            return sum((item.actual_cost or 0) for item in self.items.all())
        return self.items.aggregate(total=models.Sum('actual_cost'))['total'] or 0

    @property
    def total_paid(self):
        if 'items' in getattr(self, '_prefetched_objects_cache', {}):
            return sum((item.paid_amount or 0) for item in self.items.all())
        return self.items.aggregate(total=models.Sum('paid_amount'))['total'] or 0

    @property
    def variance(self):
        """Difference between allocated and actual. Positive = under budget."""
        return self.allocated_amount - self.total_actual


class BudgetItem(models.Model):
    """Individual expense item within a budget category."""
    PAYER_CHOICES = [
        ('groom', 'Pengantin Pria'),
        ('bride', 'Pengantin Wanita'),
        ('joint', 'Tabungan Bersama'),
        ('groom_family', 'Keluarga Pria'),
        ('bride_family', 'Keluarga Wanita'),
    ]

    PAYMENT_STATUS_CHOICES = [
        ('unpaid', 'Belum Dibayar'),
        ('dp_paid', 'DP Dibayar'),
        ('partial', 'Sebagian Dibayar'),
        ('settled', 'Lunas'),
    ]

    category = models.ForeignKey(
        BudgetCategory,
        on_delete=models.CASCADE,
        related_name='items',
    )
    wedding = models.ForeignKey(
        Wedding,
        on_delete=models.CASCADE,
        related_name='budget_items',
    )
    name = models.CharField('Nama Item', max_length=200)
    vendor_name = models.CharField('Nama Vendor', max_length=200, blank=True)
    allocated_amount = models.DecimalField(
        'Alokasi Target (Rp)',
        max_digits=15,
        decimal_places=0,
        default=0,
    )
    actual_cost = models.DecimalField(
        'Harga Deal / Actual (Rp)',
        max_digits=15,
        decimal_places=0,
        default=0,
    )
    paid_amount = models.DecimalField(
        'Sudah Dibayar (Rp)',
        max_digits=15,
        decimal_places=0,
        default=0,
    )
    payer = models.CharField(
        'Penanggung Jawab Pembayaran',
        max_length=15,
        choices=PAYER_CHOICES,
        default='joint',
    )
    payment_status = models.CharField(
        'Status Pembayaran',
        max_length=10,
        choices=PAYMENT_STATUS_CHOICES,
        default='unpaid',
    )
    due_date = models.DateField('Tanggal Jatuh Tempo', null=True, blank=True)
    is_private_to_couple = models.BooleanField(
        'Privat Pasangan (Sembunyikan dari WO)',
        default=False,
    )
    notes = models.TextField('Catatan', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['due_date', 'name']
        verbose_name = 'Budget Item'

    def __str__(self):
        return self.name

    @property
    def remaining(self):
        return self.actual_cost - self.paid_amount

    @property
    def is_overdue(self):
        from django.utils import timezone
        if self.due_date and self.payment_status != 'settled':
            return self.due_date < timezone.now().date()
        return False


class ContributionShare(models.Model):
    """Split-bill configuration for each contributor."""
    CONTRIBUTOR_CHOICES = [
        ('groom', 'Pengantin Pria'),
        ('bride', 'Pengantin Wanita'),
        ('groom_family', 'Keluarga Pria'),
        ('bride_family', 'Keluarga Wanita'),
    ]

    wedding = models.ForeignKey(
        Wedding,
        on_delete=models.CASCADE,
        related_name='contribution_shares',
    )
    contributor = models.CharField(
        'Kontributor',
        max_length=15,
        choices=CONTRIBUTOR_CHOICES,
    )
    percentage = models.DecimalField(
        'Persentase Kontribusi (%)',
        max_digits=5,
        decimal_places=2,
        default=0,
    )
    fixed_amount = models.DecimalField(
        'Nominal Tetap (Rp)',
        max_digits=15,
        decimal_places=0,
        default=0,
        help_text='Jika diisi, akan override persentase.',
    )

    class Meta:
        unique_together = ('wedding', 'contributor')
        verbose_name = 'Contribution Share'

    def __str__(self):
        return f"{self.get_contributor_display()} - {self.percentage}%"



class SavingsGoal(models.Model):
    """Tracker for joint savings goal."""
    wedding = models.OneToOneField(
        Wedding,
        on_delete=models.CASCADE,
        related_name='savings_goal',
    )
    target_amount = models.DecimalField(
        'Target Tabungan (Rp)',
        max_digits=15,
        decimal_places=0,
        default=0,
    )
    monthly_deposit = models.DecimalField(
        'Kesanggupan Tabung Per Bulan (Rp)',
        max_digits=15,
        decimal_places=0,
        default=0,
    )
    
    class Meta:
        verbose_name = 'Savings Goal'

    def __str__(self):
        return f"Goal for {self.wedding}"

    @property
    def total_saved(self):
        if hasattr(self, '_cached_total_saved'):
            return self._cached_total_saved
        if 'deposits' in getattr(self, '_prefetched_objects_cache', {}):
            return sum((d.amount or 0) for d in self.deposits.all())
        return self.deposits.aggregate(total=models.Sum('amount'))['total'] or 0

    @property
    def remaining(self):
        return max(0, self.target_amount - self.total_saved)


class SavingsDeposit(models.Model):
    """Individual deposit to the savings goal."""
    goal = models.ForeignKey(
        SavingsGoal,
        on_delete=models.CASCADE,
        related_name='deposits',
    )
    amount = models.DecimalField('Nominal Setoran (Rp)', max_digits=15, decimal_places=0)
    date = models.DateField('Tanggal Setoran')
    depositor = models.CharField('Penyetor (Pria/Wanita/Bersama)', max_length=50)
    notes = models.TextField('Catatan', blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-date', '-created_at']

    def __str__(self):
        return f"Rp {self.amount} on {self.date}"


class WOInvoice(models.Model):
    """Official WO-branded client invoice (supports All-In Bundling & Per-Item with multi-DP terms)."""
    PRICING_MODE_CHOICES = [
        ('itemized', 'Per Item / Per Paket'),
        ('bundled', 'All-In Bundling (1 Harga Total)'),
    ]

    wedding = models.ForeignKey(
        Wedding,
        on_delete=models.CASCADE,
        related_name='wo_invoices',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_wo_invoices',
    )
    invoice_number = models.CharField('Nomor Invoice', max_length=60, blank=True)
    client_name = models.CharField('Nama Klien', max_length=200)
    event_name = models.CharField('Nama Acara', max_length=160, default='Akad & Resepsi')
    event_date = models.DateField('Tanggal Acara', null=True, blank=True)
    event_venue = models.CharField('Tempat / Venue', max_length=220, blank=True)
    issue_date = models.DateField('Tanggal Invoice', default=timezone.localdate)
    due_date = models.DateField('Jatuh Tempo', null=True, blank=True)

    pricing_mode = models.CharField(
        'Mode Harga',
        max_length=15,
        choices=PRICING_MODE_CHOICES,
        default='itemized',
    )
    bundled_total = models.DecimalField(
        'Total Harga Paket All-In (Rp)',
        max_digits=15,
        decimal_places=0,
        default=0,
    )
    discount_label = models.CharField('Label Diskon', max_length=80, blank=True, default='Diskon')
    discount_amount = models.DecimalField(
        'Diskon Total (Rp)',
        max_digits=15,
        decimal_places=0,
        default=0,
    )

    bank_info_text = models.TextField('Info Rekening Pembayaran', blank=True)
    terms_and_conditions = models.TextField('Term & Condition', blank=True)
    signer_name = models.CharField('Nama Penandatangan (WO)', max_length=120, blank=True)
    notes = models.TextField('Catatan / Reminder Penutup', blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-issue_date', '-created_at']
        verbose_name = 'WO Invoice'
        verbose_name_plural = 'WO Invoices'

    def __str__(self):
        return f"{self.invoice_number or 'INV'} - {self.client_name}"

    @property
    def subtotal(self):
        if self.pricing_mode == 'bundled':
            return self.bundled_total or 0
        if 'items' in getattr(self, '_prefetched_objects_cache', {}):
            return sum((it.price or 0) for it in self.items.all())
        return self.items.aggregate(total=models.Sum('price'))['total'] or 0

    @property
    def grand_total(self):
        return max(0, (self.subtotal or 0) - (self.discount_amount or 0))

    @property
    def total_paid(self):
        if 'payment_terms' in getattr(self, '_prefetched_objects_cache', {}):
            return sum((t.amount or 0) for t in self.payment_terms.all() if t.is_paid)
        return self.payment_terms.filter(is_paid=True).aggregate(total=models.Sum('amount'))['total'] or 0

    @property
    def remaining_balance(self):
        return max(0, self.grand_total - self.total_paid)

    @property
    def is_lunas(self):
        return self.grand_total > 0 and self.remaining_balance == 0

    @property
    def payment_status_label(self):
        if self.is_lunas:
            return 'Lunas'
        if self.total_paid > 0:
            return 'DP / Sebagian'
        return 'Belum Dibayar'

    @property
    def payment_status_key(self):
        if self.is_lunas:
            return 'paid'
        if self.total_paid > 0:
            return 'partial'
        return 'unpaid'


class WOInvoiceItem(models.Model):
    """Line item or bundled sub-package inside a WOInvoice."""
    invoice = models.ForeignKey(
        WOInvoice,
        on_delete=models.CASCADE,
        related_name='items',
    )
    title = models.CharField('Nama Item / Paket / Vendor', max_length=200)
    description = models.TextField('Rincian / Spesifikasi (1 baris = 1 poin)', blank=True)
    qty_label = models.CharField('Qty', max_length=40, blank=True)
    duration_label = models.CharField('Durasi', max_length=40, blank=True)
    original_price = models.DecimalField(
        'Harga Normal / Coret (Rp)',
        max_digits=15,
        decimal_places=0,
        null=True,
        blank=True,
    )
    price = models.DecimalField(
        'Harga Deal (Rp)',
        max_digits=15,
        decimal_places=0,
        default=0,
    )
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['sort_order', 'id']
        verbose_name = 'WO Invoice Item'

    def __str__(self):
        return self.title

    @property
    def description_lines(self):
        return [entry['text'] for entry in self.structured_lines]

    @property
    def structured_lines(self):
        """Parse description into hierarchical sub-points (1.1, 1.1.1, 1.1.1.1, ...)."""
        if not self.description:
            return []
        raw_entries = []
        prev_level = -1
        for raw in self.description.splitlines():
            expanded = raw.replace('\t', '  ')
            stripped = expanded.strip()
            if not stripped:
                continue
            lead_spaces = len(expanded) - len(expanded.lstrip(' '))
            if lead_spaces >= 2:
                lvl = min(3, lead_spaces // 2)
            else:
                # Detect pasted multi-segment numbers like "1.1.1 ..." -> level 1, "1.1.1.1 ..." -> level 2
                m_num = re.match(r'^(\d+(?:\.\d+)+)\.?\s+', stripped)
                if m_num:
                    seg_count = len(m_num.group(1).split('.'))
                    lvl = max(0, min(3, seg_count - 2))
                else:
                    lvl = 0
            if prev_level < 0:
                lvl = 0
            elif lvl > prev_level + 1:
                lvl = prev_level + 1
            cleaned = re.sub(r'^(?:[•\-\*]\s+|\d+(?:\.\d+)+\.?\s+|\d+[.)]\s+)', '', stripped).strip()
            if not cleaned:
                continue
            raw_entries.append((lvl, cleaned))
            prev_level = lvl

        counters = [0, 0, 0, 0]
        result = []
        for lvl, text in raw_entries:
            counters[lvl] += 1
            for j in range(lvl + 1, 4):
                counters[j] = 0
            for j in range(lvl):
                if counters[j] == 0:
                    counters[j] = 1
            rel_num = '.'.join(str(counters[j]) for j in range(lvl + 1))
            result.append({
                'level': lvl,
                'rel_num': rel_num,
                'text': text,
            })
        return result

    @property
    def has_strike_price(self):
        return bool(self.original_price and self.original_price > (self.price or 0))


class WOInvoicePaymentTerm(models.Model):
    """Flexible multi-DP payment schedule row (DP I, DP II, DP III, Pelunasan)."""
    invoice = models.ForeignKey(
        WOInvoice,
        on_delete=models.CASCADE,
        related_name='payment_terms',
    )
    label = models.CharField('Termin', max_length=60)
    amount = models.DecimalField('Nominal (Rp)', max_digits=15, decimal_places=0, default=0)
    status_note = models.CharField('Keterangan / Jatuh Tempo', max_length=200, blank=True)
    is_paid = models.BooleanField('Sudah Diterima', default=False)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['sort_order', 'id']
        verbose_name = 'WO Invoice Payment Term'

    def __str__(self):
        return f"{self.label}: Rp {self.amount}"


class WOInvoicePreset(models.Model):
    """Reusable WO package/item template so WOs don't retype 20-bullet packages for every client."""
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='wo_invoice_presets',
    )
    name = models.CharField('Nama Template Paket', max_length=160)
    description = models.TextField('Rincian Poin Paket', blank=True)
    original_price = models.DecimalField('Harga Normal (Rp)', max_digits=15, decimal_places=0, null=True, blank=True)
    default_price = models.DecimalField('Harga Deal Default (Rp)', max_digits=15, decimal_places=0, default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']
        verbose_name = 'WO Invoice Package Preset'

    def __str__(self):
        return self.name
