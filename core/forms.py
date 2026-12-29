"""
Core forms: Registration, Login, Join Workspace, Checkout, WO Project, Wedding Settings.
"""
import base64
import io
from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.forms import AuthenticationForm
from core.models import AccountProfile, Wedding, WorkspaceInvitation, Order


def resolve_invite_code(code):
    """
    Resolve an 8-character invite code from WorkspaceInvitation (preferred)
    or fallback to legacy Wedding.invite_code (assigned as crew).
    Returns tuple: (wedding, target_role, invitation_obj_or_None, error_message_or_None)
    """
    code = (code or '').strip().upper()
    if not code:
        return None, None, None, 'Masukkan kode undangan 8 karakter.'

    inv = WorkspaceInvitation.objects.select_related('wedding').filter(code=code).first()
    if inv:
        if not inv.is_valid:
            return None, None, inv, 'Kode undangan sudah tidak aktif, kedaluwarsa, atau mencapai batas pemakaian.'
        if inv.wedding.status == 'archived':
            return None, None, inv, 'Workspace pernikahan ini sudah diarsipkan dan tidak menerima anggota baru.'
        return inv.wedding, inv.resolve_role_for_join(), inv, None

    wedding = Wedding.objects.filter(invite_code=code).first()
    if wedding:
        if wedding.status == 'archived':
            return None, None, None, 'Workspace pernikahan ini sudah diarsipkan dan tidak menerima anggota baru.'
        return wedding, 'crew', None, None

    return None, None, None, 'Kode undangan tidak ditemukan. Periksa kembali kode dari pengantin atau WO.'


class RegisterForm(forms.ModelForm):
    """Pure Layer-1 identity registration (username, email, password only)."""
    password = forms.CharField(
        min_length=8,
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Minimal 8 karakter',
            'class': 'wp-input',
        }),
    )
    password_confirm = forms.CharField(
        label='Konfirmasi Password',
        widget=forms.PasswordInput(attrs={
            'placeholder': 'Ulangi password',
            'class': 'wp-input',
        }),
    )
    accept_terms = forms.BooleanField(
        required=True,
        error_messages={
            'required': 'Centang persetujuan Syarat & Ketentuan serta Kebijakan Privasi untuk melanjutkan.',
        },
    )

    class Meta:
        model = User
        fields = ['username', 'email']
        widgets = {
            'username': forms.TextInput(attrs={
                'placeholder': 'Username akun',
                'class': 'wp-input',
                'autofocus': True,
            }),
            'email': forms.EmailInput(attrs={
                'placeholder': 'email@contoh.com',
                'class': 'wp-input',
            }),
        }

    def clean_email(self):
        email = (self.cleaned_data.get('email') or '').strip().lower()
        if not email:
            raise forms.ValidationError('Email wajib diisi.')
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('Email ini sudah terdaftar. Silakan masuk atau gunakan email lain.')
        return email

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get('password') != cleaned_data.get('password_confirm'):
            self.add_error('password_confirm', 'Konfirmasi password tidak cocok.')
        return cleaned_data


class CheckoutForm(forms.Form):
    """Pure Layer-2 package & workspace checkout form (for already-authenticated users)."""
    plan_type = forms.ChoiceField(
        choices=Order.PLAN_CHOICES,
        initial='wedding_owner',
        widget=forms.HiddenInput(),
    )
    payment_method = forms.ChoiceField(
        choices=Order.PAYMENT_METHOD_CHOICES,
        initial='qris',
        required=False,
        widget=forms.RadioSelect(),
    )
    # Couple-specific fields
    groom_name = forms.CharField(
        label='Nama Pengantin Pria',
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Contoh: Dimas',
            'class': 'wp-input',
        }),
    )
    bride_name = forms.CharField(
        label='Nama Pengantin Wanita',
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Contoh: Nadya',
            'class': 'wp-input',
        }),
    )
    wedding_date = forms.DateField(
        label='Perkiraan Tanggal Pernikahan (Opsional)',
        required=False,
        widget=forms.DateInput(attrs={
            'type': 'date',
            'class': 'wp-input',
        }, format='%Y-%m-%d'),
    )
    # WO-specific field
    organization_name = forms.CharField(
        label='Nama WO / Brand Organisasi',
        max_length=120,
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Contoh: Surya Wedding Organizer',
            'class': 'wp-input',
        }),
    )
    accept_terms = forms.BooleanField(
        required=True,
        error_messages={
            'required': 'Centang persetujuan Syarat & Ketentuan serta Kebijakan Pembayaran & Refund untuk melanjutkan.',
        },
    )

    def clean(self):
        cleaned_data = super().clean()
        cleaned_data['payment_method'] = cleaned_data.get('payment_method') or 'qris'
        plan = cleaned_data.get('plan_type') or 'wedding_owner'
        if plan == 'wedding_owner':
            if not (cleaned_data.get('groom_name') or '').strip():
                self.add_error('groom_name', 'Nama pengantin pria wajib diisi.')
            if not (cleaned_data.get('bride_name') or '').strip():
                self.add_error('bride_name', 'Nama pengantin wanita wajib diisi.')
        elif plan == 'wo_manager':
            if not (cleaned_data.get('organization_name') or '').strip():
                self.add_error('organization_name', 'Nama WO / brand wajib diisi untuk paket WO Manager.')
        return cleaned_data


class WOProjectCreateForm(forms.ModelForm):
    """Form for WO Manager to create a new client wedding project."""
    class Meta:
        model = Wedding
        fields = ['groom_name', 'bride_name', 'wedding_date', 'budget_style']
        widgets = {
            'groom_name': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Nama Pengantin Pria'}),
            'bride_name': forms.TextInput(attrs={'class': 'wp-input', 'placeholder': 'Nama Pengantin Wanita'}),
            'wedding_date': forms.DateInput(attrs={'type': 'date', 'class': 'wp-input'}, format='%Y-%m-%d'),
            'budget_style': forms.Select(attrs={'class': 'wp-input'}),
        }


class LoginForm(AuthenticationForm):
    """Styled login form supporting authentication via either Username or Email."""
    username = forms.CharField(
        label='Username atau Email',
        widget=forms.TextInput(attrs={
            'placeholder': 'Username atau email@contoh.com',
            'class': 'wp-input',
            'autofocus': True,
            'autocomplete': 'username',
        }),
    )
    password = forms.CharField(widget=forms.PasswordInput(attrs={
        'placeholder': 'Password',
        'class': 'wp-input',
        'autocomplete': 'current-password',
    }))

    def clean(self):
        from django.contrib.auth import authenticate

        identifier = (self.cleaned_data.get('username') or '').strip()
        password = self.cleaned_data.get('password')

        if identifier and password:
            # First try standard username authentication
            user = authenticate(self.request, username=identifier, password=password)
            if user is None and '@' in identifier:
                # Fallback: match user(s) by case-insensitive email
                candidates = User.objects.filter(email__iexact=identifier).only('username')
                for candidate in candidates:
                    user = authenticate(self.request, username=candidate.username, password=password)
                    if user is not None:
                        break
            if user is None:
                raise self.get_invalid_login_error()
            self.confirm_login_allowed(user)
            self.user_cache = user

        return self.cleaned_data


class JoinWorkspaceForm(forms.Form):
    """Join an existing workspace via invite code."""
    invite_code = forms.CharField(
        label='Kode Undangan',
        max_length=8,
        widget=forms.TextInput(attrs={
            'placeholder': 'CONTOH: AB12CD34',
            'class': 'wp-input font-mono',
            'style': 'text-transform: uppercase; letter-spacing: 3px; text-align: center; font-size: 1.25rem;',
        }),
    )


class RedeemCodeForm(forms.Form):
    """Redeem a single-use purchase activation code (e.g. from Clicky.id / WhatsApp)."""
    code = forms.CharField(
        label='Kode Aktivasi',
        max_length=24,
        widget=forms.TextInput(attrs={
            'placeholder': 'RNK-XXXX-XXXX',
            'class': 'wp-input font-mono',
            'style': 'text-transform: uppercase; letter-spacing: 2px; font-size: 1.05rem;',
            'autocomplete': 'off',
        }),
    )
    groom_name = forms.CharField(
        label='Nama Pengantin Pria',
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Contoh: Dimas',
            'class': 'wp-input',
        }),
    )
    bride_name = forms.CharField(
        label='Nama Pengantin Wanita',
        max_length=100,
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Contoh: Nadya',
            'class': 'wp-input',
        }),
    )
    wedding_date = forms.DateField(
        label='Perkiraan Tanggal Pernikahan (Opsional)',
        required=False,
        widget=forms.DateInput(attrs={
            'type': 'date',
            'class': 'wp-input',
        }, format='%Y-%m-%d'),
    )
    organization_name = forms.CharField(
        label='Nama WO / Brand Organisasi',
        max_length=120,
        required=False,
        widget=forms.TextInput(attrs={
            'placeholder': 'Contoh: Surya Wedding Organizer',
            'class': 'wp-input',
        }),
    )

    def clean_code(self):
        return (self.cleaned_data.get('code') or '').strip().upper().replace(' ', '')


class WeddingSettingsForm(forms.ModelForm):
    """Edit wedding workspace settings (hides budget fields when WO lacks finance access)."""
    class Meta:
        model = Wedding
        fields = ['groom_name', 'bride_name', 'wedding_date', 'total_budget', 'budget_style']
        widgets = {
            'groom_name': forms.TextInput(attrs={'class': 'wp-input'}),
            'bride_name': forms.TextInput(attrs={'class': 'wp-input'}),
            'wedding_date': forms.DateInput(attrs={'type': 'date', 'class': 'wp-input'}, format='%Y-%m-%d'),
            'total_budget': forms.NumberInput(attrs={'class': 'wp-input'}),
            'budget_style': forms.Select(attrs={'class': 'wp-input'}),
        }

    def __init__(self, *args, hide_budget_fields=False, lock_couple_names=False, **kwargs):
        super().__init__(*args, **kwargs)
        if hide_budget_fields:
            self.fields.pop('total_budget', None)
            self.fields.pop('budget_style', None)
        if lock_couple_names:
            for fname in ('groom_name', 'bride_name'):
                if fname in self.fields:
                    self.fields[fname].disabled = True
                    self.fields[fname].widget.attrs['readonly'] = 'readonly'
                    self.fields[fname].widget.attrs['style'] = 'opacity:0.72;cursor:not-allowed;'
            if 'bride_name' in self.fields:
                self.fields['bride_name'].help_text = (
                    'Nama pengantin dikunci untuk akun WO agar identitas project klien terjaga. '
                    'Tanggal pernikahan tetap dapat diubah bila ada penjadwalan ulang.'
                )


WO_ACCENT_SWATCHES = [
    {'key': 'emerald', 'label': 'Emerald', 'hex': '#107a57'},
    {'key': 'sage', 'label': 'Soft Sage', 'hex': '#4f7a65'},
    {'key': 'teal', 'label': 'Ocean Teal', 'hex': '#0d7490'},
    {'key': 'navy', 'label': 'Midnight Navy', 'hex': '#1e4b85'},
    {'key': 'indigo', 'label': 'Royal Indigo', 'hex': '#4348a8'},
    {'key': 'plum', 'label': 'Royal Plum', 'hex': '#73388c'},
    {'key': 'rose', 'label': 'Dusty Rose', 'hex': '#b54865'},
    {'key': 'burgundy', 'label': 'Wine Burgundy', 'hex': '#8f243e'},
    {'key': 'terracotta', 'label': 'Terracotta', 'hex': '#b85535'},
    {'key': 'gold', 'label': 'Champagne Gold', 'hex': '#9e6e1b'},
    {'key': 'mocha', 'label': 'Warm Mocha', 'hex': '#7a543e'},
    {'key': 'slate', 'label': 'Charcoal', 'hex': '#334155'},
]


def process_brand_logo_upload(uploaded_file):
    """
    Validate and convert an uploaded WO logo (PNG/JPG/WebP, max 2MB) into a clean
    resized 256x256 PNG data URI via Pillow (with strict magic-byte fallback if Pillow is absent).
    """
    if uploaded_file.size > 2 * 1024 * 1024:
        raise forms.ValidationError('Ukuran logo maksimal 2 MB.')

    try:
        from PIL import Image, UnidentifiedImageError
    except ImportError:
        # Pure-Python safe magic-byte fallback (blocks SVG/HTML/polyglots)
        uploaded_file.seek(0)
        raw = uploaded_file.read()
        if len(raw) > 512 * 1024:
            raise forms.ValidationError('Ukuran file logo terlalu besar (maks. 512 KB tanpa Pillow).')
        if raw.startswith(b'\x89PNG\r\n\x1a\n'):
            mime = 'image/png'
        elif raw.startswith(b'\xff\xd8\xff'):
            mime = 'image/jpeg'
        elif raw[:4] == b'RIFF' and raw[8:12] == b'WEBP':
            mime = 'image/webp'
        else:
            raise forms.ValidationError('Format logo yang didukung: PNG, JPG, atau WebP.')
        b64 = base64.b64encode(raw).decode('ascii')
        return f'data:{mime};base64,{b64}'

    try:
        uploaded_file.seek(0)
        img = Image.open(uploaded_file)
        img.verify()
        uploaded_file.seek(0)
        img = Image.open(uploaded_file)
    except (UnidentifiedImageError, Exception):
        raise forms.ValidationError('File harus berupa gambar PNG, JPG, atau WebP yang valid.')

    if img.format not in ('PNG', 'JPEG', 'WEBP', 'GIF'):
        raise forms.ValidationError('Format logo yang didukung: PNG, JPG, atau WebP.')

    img = img.convert('RGBA')
    img.thumbnail((256, 256), Image.Resampling.LANCZOS)

    buf = io.BytesIO()
    img.save(buf, format='PNG', optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode('ascii')
    return f'data:image/png;base64,{b64}'


class WOBrandingForm(forms.ModelForm):
    """Level-1 Soft Whitelabel branding settings for WO Manager accounts."""
    brand_logo_file = forms.FileField(
        label='Logo WO (PNG / JPG / WebP, maks. 2 MB)',
        required=False,
        widget=forms.ClearableFileInput(attrs={
            'accept': 'image/png,image/jpeg,image/webp',
            'class': 'wp-input',
        }),
    )
    remove_logo = forms.BooleanField(
        label='Hapus logo saat ini',
        required=False,
    )
    invoice_signature_file = forms.FileField(
        label='Tanda Tangan / Stempel WO (PNG transparan, opsional)',
        required=False,
        widget=forms.ClearableFileInput(attrs={
            'accept': 'image/png,image/jpeg,image/webp',
            'class': 'wp-input',
        }),
    )
    invoice_signature_drawn = forms.CharField(
        required=False,
        widget=forms.HiddenInput(),
    )
    remove_signature = forms.BooleanField(
        label='Hapus tanda tangan saat ini',
        required=False,
    )

    class Meta:
        model = AccountProfile
        fields = [
            'organization_name', 'brand_tagline', 'brand_contact',
            'brand_address', 'brand_email', 'brand_instagram',
            'bank_name', 'bank_account_number', 'bank_account_holder',
            'invoice_signer_name', 'default_invoice_tnc', 'brand_accent',
        ]
        widgets = {
            'organization_name': forms.TextInput(attrs={
                'class': 'wp-input',
                'placeholder': 'Contoh: Redvelvet Wedding Planner',
                'maxlength': '120',
            }),
            'brand_tagline': forms.TextInput(attrs={
                'class': 'wp-input',
                'placeholder': 'Contoh: Wedding Planner & Organizer · Surabaya',
                'maxlength': '120',
            }),
            'brand_contact': forms.TextInput(attrs={
                'class': 'wp-input',
                'placeholder': 'Contoh: 0822-2722-0749',
                'maxlength': '120',
            }),
            'brand_address': forms.TextInput(attrs={
                'class': 'wp-input',
                'placeholder': 'Contoh: Jl. Baratajaya II No. 32, Surabaya',
                'maxlength': '250',
            }),
            'brand_email': forms.EmailInput(attrs={
                'class': 'wp-input',
                'placeholder': 'Contoh: hello@namawo.com',
                'maxlength': '150',
            }),
            'brand_instagram': forms.TextInput(attrs={
                'class': 'wp-input',
                'placeholder': 'Contoh: @namawonya',
                'maxlength': '100',
            }),
            'bank_name': forms.TextInput(attrs={
                'class': 'wp-input',
                'placeholder': 'Contoh: BCA / Mandiri / BNI',
                'maxlength': '80',
            }),
            'bank_account_number': forms.TextInput(attrs={
                'class': 'wp-input font-mono',
                'placeholder': 'Contoh: 1300242584',
                'maxlength': '60',
            }),
            'bank_account_holder': forms.TextInput(attrs={
                'class': 'wp-input',
                'placeholder': 'Contoh: Dwi Andrey Prayogo',
                'maxlength': '120',
            }),
            'invoice_signer_name': forms.TextInput(attrs={
                'class': 'wp-input',
                'placeholder': 'Nama penandatangan di bawah invoice',
                'maxlength': '120',
            }),
            'default_invoice_tnc': forms.Textarea(attrs={
                'class': 'wp-input',
                'rows': 5,
                'placeholder': 'Kosongkan untuk pakai template standar WO Indonesia, atau tulis Term & Condition default WO Anda...',
            }),
            'brand_accent': forms.HiddenInput(),
        }

    def clean_organization_name(self):
        val = (self.cleaned_data.get('organization_name') or '').strip()
        if not val:
            raise forms.ValidationError('Nama WO / brand wajib diisi.')
        return val

    def clean_brand_logo_file(self):
        f = self.cleaned_data.get('brand_logo_file')
        if not f:
            return ''
        return process_brand_logo_upload(f)

    def clean_invoice_signature_file(self):
        f = self.cleaned_data.get('invoice_signature_file')
        if not f:
            return ''
        return process_brand_logo_upload(f)

    def clean_invoice_signature_drawn(self):
        raw = (self.cleaned_data.get('invoice_signature_drawn') or '').strip()
        if not raw:
            return ''
        if not raw.startswith('data:image/png;base64,'):
            raise forms.ValidationError('Format tanda tangan manual tidak valid.')
        try:
            b64_part = raw.split(',', 1)[1]
            raw_bytes = base64.b64decode(b64_part)
            if len(raw_bytes) > 2 * 1024 * 1024:
                raise forms.ValidationError('Ukuran gambar tanda tangan terlalu besar.')
            img = Image.open(io.BytesIO(raw_bytes))
            img = img.convert('RGBA')
            bbox = img.getbbox()
            if bbox:
                pad = 12
                w, h = img.size
                img = img.crop((
                    max(0, bbox[0] - pad),
                    max(0, bbox[1] - pad),
                    min(w, bbox[2] + pad),
                    min(h, bbox[3] + pad),
                ))
            img.thumbnail((600, 260), Image.Resampling.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format='PNG', optimize=True)
            out_b64 = base64.b64encode(buf.getvalue()).decode('ascii')
            return f'data:image/png;base64,{out_b64}'
        except forms.ValidationError:
            raise
        except Exception:
            raise forms.ValidationError('Gagal memproses gambar tanda tangan manual.')
