"""
Operations forms: TaskMilestone, RundownEvent, AssetCustodian, FabricEntry.
"""
from django import forms
from operations.models import TaskMilestone, RundownEvent, RundownSession, AssetCustodian, FabricEntry


class TaskMilestoneForm(forms.ModelForm):
    """Form for creating custom task milestones."""
    class Meta:
        model = TaskMilestone
        fields = ['phase', 'category', 'title', 'assignee', 'due_date', 'is_critical', 'linked_tool']
        widgets = {
            'phase': forms.Select(attrs={'class': 'wp-input'}),
            'category': forms.Select(attrs={'class': 'wp-input'}),
            'title': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Judul tugas'}),
            'assignee': forms.Select(attrs={'class': 'wp-input'}),
            'due_date': forms.DateInput(attrs={'type': 'date', 'class': 'wp-input'}, format='%Y-%m-%d'),
            'linked_tool': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Nama tool terkait (opsional)'}),
        }

    def __init__(self, *args, wedding=None, phases=None, **kwargs):
        super().__init__(*args, **kwargs)
        if phases is not None:
            self.fields['phase'].widget.choices = (
                [(p.key, p.label) for p in phases] if phases else TaskMilestone.PHASE_CHOICES
            )
            return
        if wedding is None and getattr(self.instance, 'wedding_id', None):
            wedding = self.instance.wedding
        if wedding is not None:
            phase_list = list(wedding.timeline_phases.all().order_by('sort_order', 'id'))
            if phase_list:
                self.fields['phase'].widget.choices = [(p.key, p.label) for p in phase_list]
            else:
                self.fields['phase'].widget.choices = TaskMilestone.PHASE_CHOICES
        else:
            self.fields['phase'].widget.choices = TaskMilestone.PHASE_CHOICES


class RundownEventForm(forms.ModelForm):
    """Form for creating D-Day rundown entries (supports multi-session, optional end_time, sub-tasks & vendor)."""
    class Meta:
        model = RundownEvent
        fields = ['session', 'start_time', 'end_time', 'activity', 'sub_tasks', 'location', 'vendor_name', 'pic', 'notes']
        labels = {
            'session': 'Sesi Acara (Opsional)',
            'start_time': 'Waktu Mulai *',
            'end_time': 'Waktu Selesai (Opsional)',
            'activity': 'Judul Agenda *',
            'sub_tasks': 'Rincian Tugas / Breakdown',
            'location': 'Lokasi',
            'vendor_name': 'Vendor Terkait',
            'pic': 'PIC Teknis / Crew',
            'notes': 'Catatan / Cue Tambahan',
        }
        widgets = {
            'session': forms.Select(attrs={'class': 'wp-input'}),
            'start_time': forms.TimeInput(attrs={'type': 'time', 'class': 'wp-input'}),
            'end_time': forms.TimeInput(attrs={'type': 'time', 'class': 'wp-input'}),
            'activity': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Misal: Persiapan Prosesi Akad Nikah'}),
            'sub_tasks': forms.Textarea(attrs={'class': 'wp-input', 'rows': 3, 'placeholder': 'Tulis per baris. Awali "- " jika ingin dijadikan bullet point, misal:\nTim standby 15 menit sebelumnya\n- Check sound MC & Qori\n- Siapkan mahar & cincin di meja akad'}),
            'location': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Ballroom / Ruang Akad'}),
            'vendor_name': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Misal: MUA, MC, Dekor, Fotografer'}),
            'pic': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'PIC WO / Keluarga'}),
            'notes': forms.Textarea(attrs={'class': 'wp-input', 'rows': 2, 'placeholder': 'Cue musik, lighting, atau perhatian khusus...'}),
        }

    def __init__(self, *args, wedding=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['session'].required = False
        self.fields['session'].empty_label = '-- Jadwal Utama (Tanpa Sesi) --'
        self.fields['end_time'].required = False
        self.fields['sub_tasks'].required = False
        self.fields['vendor_name'].required = False
        if wedding is not None:
            self.fields['session'].queryset = RundownSession.objects.filter(wedding=wedding).order_by('sort_order', 'session_date', 'id')
        else:
            self.fields['session'].queryset = RundownSession.objects.none()


class AssetCustodianForm(forms.ModelForm):
    """Form for tracking D-Day assets."""
    ASSET_STATUS_ID_CHOICES = [
        ('pending', 'Belum Disiapkan'),
        ('loaded', 'Masuk Mobil'),
        ('received', 'Tiba di Venue'),
        ('handed', 'Diserahkan ke WO'),
        ('packed', 'Diamankan Kembali'),
    ]

    class Meta:
        model = AssetCustodian
        fields = ['name', 'asset_category', 'pic_name', 'pic_contact', 'vehicle_info', 'status', 'notes']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Nama barang'}),
            'asset_category': forms.Select(attrs={'class': 'wp-input'}),
            'pic_name': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Nama PIC pembawa'}),
            'pic_contact': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': '08xxxxxxxxxx'}),
            'vehicle_info': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Plat nomor / nama driver'}),
            'status': forms.Select(attrs={'class': 'wp-input'}),
            'notes': forms.Textarea(attrs={'class': 'wp-input', 'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['status'].choices = self.ASSET_STATUS_ID_CHOICES
        self.fields['status'].widget.choices = self.ASSET_STATUS_ID_CHOICES


class FabricEntryForm(forms.ModelForm):
    """Form for fabric yardage calculator entries."""
    class Meta:
        model = FabricEntry
        fields = ['recipient_name', 'gender', 'garment_type', 'size_category']
        widgets = {
            'recipient_name': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Nama penerima seragam'}),
            'gender': forms.Select(attrs={'class': 'wp-input'}),
            'garment_type': forms.Select(attrs={'class': 'wp-input'}),
            'size_category': forms.Select(attrs={'class': 'wp-input'}),
        }



from operations.models import DocumentRequirement, SeserahanItem

class DocumentRequirementForm(forms.ModelForm):
    class Meta:
        model = DocumentRequirement
        fields = ['name', 'party', 'status', 'notes']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Nama Dokumen'}),
            'party': forms.Select(attrs={'class': 'wp-input'}),
            'status': forms.Select(attrs={'class': 'wp-input'}),
            'notes': forms.Textarea(attrs={'class': 'wp-input', 'rows': 1}),
        }

class SeserahanItemForm(forms.ModelForm):
    class Meta:
        model = SeserahanItem
        fields = ['name', 'category', 'est_price', 'actual_price', 'status', 'pic', 'notes']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Nama Barang'}),
            'category': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Kategori'}),
            'est_price': forms.NumberInput(attrs={'class': 'wp-input'}),
            'actual_price': forms.NumberInput(attrs={'class': 'wp-input'}),
            'status': forms.Select(attrs={'class': 'wp-input'}),
            'pic': forms.TextInput(attrs={'class': 'wp-input'}),
            'notes': forms.Textarea(attrs={'class': 'wp-input', 'rows': 1}),
        }


    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in ['est_price', 'actual_price', 'status']:
            if f in self.fields:
                self.fields[f].required = False

    def clean_est_price(self):
        return self.cleaned_data.get('est_price') or 0

    def clean_actual_price(self):
        return self.cleaned_data.get('actual_price') or 0

    def clean_status(self):
        return self.cleaned_data.get('status') or 'none'
