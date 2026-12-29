"""
Vendor forms: VendorCandidate CRUD + sanitized photo upload.
"""
import base64
import io
from django import forms
from PIL import Image, ImageOps, UnidentifiedImageError
from vendors.models import VendorCandidate

MAX_VENDOR_PHOTO_BYTES = 5 * 1024 * 1024  # 5 MB raw upload cap
MAX_PRICELIST_IMAGE_BYTES = 6 * 1024 * 1024  # 6 MB raw upload cap


def _process_image_to_data_uri(uploaded_file, max_size=(960, 640), max_bytes=MAX_VENDOR_PHOTO_BYTES, quality=82, label='foto'):
    if not uploaded_file:
        return ''
    if uploaded_file.size > max_bytes:
        mb = max_bytes // (1024 * 1024)
        raise forms.ValidationError(f'Ukuran {label} maksimal {mb} MB.')

    try:
        uploaded_file.seek(0)
        img = Image.open(uploaded_file)
        img.verify()
        uploaded_file.seek(0)
        img = Image.open(uploaded_file)
        img = ImageOps.exif_transpose(img)
    except (UnidentifiedImageError, Exception):
        raise forms.ValidationError('File harus berupa gambar PNG, JPG, atau WebP yang valid.')

    if img.format not in ('PNG', 'JPEG', 'WEBP', 'GIF', None):
        raise forms.ValidationError('Format foto yang didukung: PNG, JPG, atau WebP.')

    if img.mode in ('RGBA', 'LA', 'P'):
        bg = Image.new('RGB', img.size, (255, 255, 255))
        converted = img.convert('RGBA')
        bg.paste(converted, mask=converted.split()[-1])
        img = bg
    else:
        img = img.convert('RGB')

    img.thumbnail(max_size, Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    try:
        img.save(buf, format='WEBP', quality=quality, method=4)
        mime = 'image/webp'
    except Exception:
        buf = io.BytesIO()
        img.save(buf, format='JPEG', quality=quality, optimize=True)
        mime = 'image/jpeg'

    b64 = base64.b64encode(buf.getvalue()).decode('ascii')
    return f'data:{mime};base64,{b64}'


def process_vendor_photo_upload(uploaded_file):
    """Validate, auto-orient, resize (max 960x640), and compress a vendor photo into a Data URI."""
    return _process_image_to_data_uri(uploaded_file, max_size=(960, 640), max_bytes=MAX_VENDOR_PHOTO_BYTES, quality=82, label='foto vendor')


def process_pricelist_image_upload(uploaded_file):
    """Validate & compress a pricelist brochure image preserving text legibility (max 1440x1920)."""
    return _process_image_to_data_uri(uploaded_file, max_size=(1440, 1920), max_bytes=MAX_PRICELIST_IMAGE_BYTES, quality=85, label='gambar pricelist')


class VendorCandidateForm(forms.ModelForm):
    """Form for creating/editing vendor candidates."""
    photo_file = forms.FileField(
        label='Foto Vendor (PNG / JPG / WebP, maks. 5 MB)',
        required=False,
        widget=forms.ClearableFileInput(attrs={
            'accept': 'image/png,image/jpeg,image/webp',
            'class': 'wp-input',
        }),
    )
    remove_photo = forms.BooleanField(
        label='Hapus foto saat ini',
        required=False,
    )

    class Meta:
        model = VendorCandidate
        fields = [
            'name', 'category', 'contact_pic', 'phone',
            'price_estimate', 'price_max', 'offer_link', 'status',
            'score_price', 'score_quality', 'score_facility', 'score_reputation',
            'weight_price', 'weight_quality', 'weight_facility', 'weight_reputation',
            'notes',
        ]
        labels = {
            'name': 'Nama Vendor *',
            'category': 'Kategori *',
            'contact_pic': 'PIC / Kontak',
            'phone': 'No. HP / WhatsApp',
            'price_estimate': 'Harga Mulai / Fix (Rp)',
            'price_max': 'Harga Maksimal (Opsional)',
            'offer_link': 'Link Penawaran',
            'status': 'Status Keputusan',
            'score_price': 'Skor Harga (1-5)',
            'score_quality': 'Skor Kualitas (1-5)',
            'score_facility': 'Skor Fasilitas (1-5)',
            'score_reputation': 'Skor Reputasi (1-5)',
            'notes': 'Catatan',
        }
        widgets = {
            'name': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Nama vendor'}),
            'category': forms.Select(attrs={'class': 'wp-input'}),
            'contact_pic': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Nama PIC'}),
            'phone': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': '08xxxxxxxxxx'}),
            'price_estimate': forms.NumberInput(attrs={'class': 'wp-input', 'placeholder': '0'}),
            'price_max': forms.NumberInput(attrs={'class': 'wp-input', 'placeholder': 'Kosongkan jika harga fix'}),
            'offer_link': forms.URLInput(attrs={'class': 'wp-input', 'placeholder': 'https://...'}),
            'status': forms.Select(attrs={'class': 'wp-input'}),
            'score_price': forms.NumberInput(attrs={'class': 'wp-input', 'min': '1', 'max': '5', 'placeholder': '1-5'}),
            'score_quality': forms.NumberInput(attrs={'class': 'wp-input', 'min': '1', 'max': '5', 'placeholder': '1-5'}),
            'score_facility': forms.NumberInput(attrs={'class': 'wp-input', 'min': '1', 'max': '5', 'placeholder': '1-5'}),
            'score_reputation': forms.NumberInput(attrs={'class': 'wp-input', 'min': '1', 'max': '5', 'placeholder': '1-5'}),
            'weight_price': forms.HiddenInput(),
            'weight_quality': forms.HiddenInput(),
            'weight_facility': forms.HiddenInput(),
            'weight_reputation': forms.HiddenInput(),
            'notes': forms.Textarea(attrs={'class': 'wp-input', 'rows': 2, 'placeholder': 'Catatan hasil survei / bonus paket (opsional)'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for f in ['price_estimate', 'price_max', 'score_price', 'score_quality', 'score_facility', 'score_reputation',
                  'weight_price', 'weight_quality', 'weight_facility', 'weight_reputation']:
            if f in self.fields:
                self.fields[f].required = False

    def clean_price_estimate(self):
        return self.cleaned_data.get('price_estimate') or 0

    def clean_price_max(self):
        val = self.cleaned_data.get('price_max')
        if val is None or val == '' or val <= 0:
            return None
        return val

    def clean(self):
        cleaned = super().clean()
        pmin = cleaned.get('price_estimate') or 0
        pmax = cleaned.get('price_max')
        if pmax is not None and pmin > 0 and pmax < pmin:
            cleaned['price_estimate'], cleaned['price_max'] = pmax, pmin
        return cleaned

    def clean_score_price(self):
        return self.cleaned_data.get('score_price') or 3

    def clean_score_quality(self):
        return self.cleaned_data.get('score_quality') or 3

    def clean_score_facility(self):
        return self.cleaned_data.get('score_facility') or 3

    def clean_score_reputation(self):
        return self.cleaned_data.get('score_reputation') or 3

    def clean_weight_price(self):
        val = self.cleaned_data.get('weight_price')
        return 30 if val is None else val

    def clean_weight_quality(self):
        val = self.cleaned_data.get('weight_quality')
        return 30 if val is None else val

    def clean_weight_facility(self):
        val = self.cleaned_data.get('weight_facility')
        return 20 if val is None else val

    def clean_weight_reputation(self):
        val = self.cleaned_data.get('weight_reputation')
        return 20 if val is None else val

    def clean_photo_file(self):
        f = self.cleaned_data.get('photo_file')
        if not f:
            return ''
        return process_vendor_photo_upload(f)
