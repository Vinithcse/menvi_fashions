from django import forms
from django.contrib.auth.forms import UserCreationForm, AuthenticationForm
from django.contrib.auth.models import User
from .models import Product, ProductImage, ProductReview, NewsletterSubscriber, Offer, Order
from .services.sms import _normalize_indian_phone


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    widget = MultipleFileInput

    def clean(self, data, initial=None):
        if not data:
            return []
        files = data if isinstance(data, (list, tuple)) else [data]
        return [super(MultipleFileField, self).clean(file, initial) for file in files]


class ProductForm(forms.ModelForm):
    gallery_uploads = MultipleFileField(required=False, label='Additional product photos', widget=MultipleFileInput(attrs={'class': 'form-input', 'accept': 'image/*'}))
    # Total stock can be optional; if omitted it's computed from sizes
    stock = forms.IntegerField(
        label="Total Stock",
        required=False,
        widget=forms.NumberInput(attrs={
            'class': 'form-input',
            'placeholder': 'Total stock count',
            'min': '0',
            'readonly': 'readonly',
        })
    )
    # Field to specify initial stock for sizes when creating
    stock_s = forms.IntegerField(label="Stock Size S", initial=10, min_value=0, required=False)
    stock_m = forms.IntegerField(label="Stock Size M", initial=15, min_value=0, required=False)
    stock_l = forms.IntegerField(label="Stock Size L", initial=15, min_value=0, required=False)
    stock_xl = forms.IntegerField(label="Stock Size XL", initial=10, min_value=0, required=False)
    stock_xxl = forms.IntegerField(label="Stock Size XXL", initial=5, min_value=0, required=False)

    class Meta:
        model = Product
        fields = [
            'name',
            'category',
            'description',
            'fit_type',
            'fabric_details',
            'gsm',
            'price',
            'original_price',
            'image',
            'colors',
            'stock',
            'badge',
            'available',
            'is_featured',
        ]
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-input',
                'placeholder': 'e.g. Zen Cyberpunk Oversized Tee',
                'required': 'required',
            }),
            'category': forms.Select(attrs={
                'class': 'form-input',
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-input',
                'placeholder': 'Fabric composition, GSM, styling notes, fit details...',
                'rows': 4,
            }),
            'fit_type': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'e.g. Regular fit (verified product detail)'}),
            'fabric_details': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Verified fabric composition'}),
            'gsm': forms.NumberInput(attrs={'class': 'form-input', 'min': '1', 'max': '2000', 'placeholder': 'Only if verified'}),
            'price': forms.NumberInput(attrs={
                'class': 'form-input',
                'placeholder': 'e.g. 499.00',
                'step': '0.01',
                'min': '0',
                'required': 'required',
            }),
            'original_price': forms.NumberInput(attrs={
                'class': 'form-input',
                'placeholder': 'e.g. 799.00 (MRP for discount calculation)',
                'step': '0.01',
                'min': '0',
            }),
            'colors': forms.TextInput(attrs={
                'class': 'form-input',
                'placeholder': 'e.g. Obsidian Black, Midnight Navy, Bone Ecru',
            }),
            'badge': forms.TextInput(attrs={
                'class': 'form-input',
                'placeholder': 'e.g. NEW DROP, 30% OFF, BESTSELLER',
            }),
            'available': forms.CheckboxInput(attrs={
                'class': 'form-checkbox',
            }),
            'is_featured': forms.CheckboxInput(attrs={
                'class': 'form-checkbox',
            }),
        }

    def clean_gallery_uploads(self):
        uploads = self.cleaned_data.get('gallery_uploads', [])
        if any(upload.size > 10 * 1024 * 1024 for upload in uploads):
            raise forms.ValidationError('Each product image must be 10 MB or smaller.')
        return uploads

    def clean_image(self):
        image = self.cleaned_data.get('image')
        if image and image.size > 10 * 1024 * 1024:
            raise forms.ValidationError('The main product image must be 10 MB or smaller.')
        return image

    def clean_price(self):
        price = self.cleaned_data['price']
        if price <= 0:
            raise forms.ValidationError('Price must be greater than zero.')
        return price

    def clean_gsm(self):
        gsm = self.cleaned_data.get('gsm')
        if gsm is not None and not 1 <= gsm <= 2000:
            raise forms.ValidationError('Enter a fabric weight between 1 and 2000 GSM.')
        return gsm


class OfferForm(forms.ModelForm):
    class Meta:
        model = Offer
        fields = [
            'code',
            'title',
            'description',
            'discount_type',
            'discount_value',
            'min_order_amount',
            'max_discount',
            'active',
            'valid_until',
        ]
        widgets = {
            'code': forms.TextInput(attrs={
                'class': 'form-input',
                'placeholder': 'e.g. STREET20',
                'style': 'text-transform: uppercase;',
                'required': 'required',
            }),
            'title': forms.TextInput(attrs={
                'class': 'form-input',
                'placeholder': 'e.g. Streetwear Fest 20% OFF',
                'required': 'required',
            }),
            'description': forms.Textarea(attrs={
                'class': 'form-input',
                'placeholder': 'Offer description / terms',
                'rows': 2,
            }),
            'discount_type': forms.Select(attrs={
                'class': 'form-input',
            }),
            'discount_value': forms.NumberInput(attrs={
                'class': 'form-input',
                'placeholder': 'e.g. 20 (for 20%) or 150 (for flat ₹150)',
                'step': '0.01',
                'min': '0',
                'required': 'required',
            }),
            'min_order_amount': forms.NumberInput(attrs={
                'class': 'form-input',
                'placeholder': 'e.g. 499.00',
                'step': '0.01',
                'min': '0',
            }),
            'max_discount': forms.NumberInput(attrs={
                'class': 'form-input',
                'placeholder': 'Max discount cap in ₹ (optional)',
                'step': '0.01',
                'min': '0',
            }),
            'active': forms.CheckboxInput(attrs={
                'class': 'form-checkbox',
            }),
            'valid_until': forms.DateInput(attrs={
                'class': 'form-input',
                'type': 'date',
            }),
        }

    def clean_discount_value(self):
        value = self.cleaned_data['discount_value']
        discount_type = self.data.get('discount_type', 'percent')
        if value <= 0:
            raise forms.ValidationError('Discount must be greater than zero.')
        if discount_type == 'percent' and value > 100:
            raise forms.ValidationError('Percentage discount cannot exceed 100%.')
        return value


class CheckoutForm(forms.ModelForm):
    """
    Professional address form with landmark, address_type, and optional email.
    """
    ADDRESS_TYPE_CHOICES = [
        ('home', '🏠 Home — All-day delivery'),
        ('work', '🏢 Work / Office — Mon–Sat, 9 AM – 6 PM'),
        ('other', '📍 Other'),
    ]

    address_type = forms.ChoiceField(
        choices=ADDRESS_TYPE_CHOICES,
        initial='home',
        widget=forms.RadioSelect(attrs={'class': 'address-type-radio'}),
        label='Address Type',
        required=False,
    )
    landmark = forms.CharField(
        max_length=150,
        required=False,
        label='Landmark / Nearby Spot',
        widget=forms.TextInput(attrs={
            'class': 'checkout-input',
            'placeholder': 'e.g. Near City Mall, Opposite Metro Gate',
        }),
    )

    class Meta:
        model = Order
        fields = [
            'full_name',
            'email',
            'phone',
            'address',
            'landmark',
            'city',
            'state',
            'pincode',
            'address_type',
            'payment_method',
        ]
        widgets = {
            'full_name': forms.TextInput(attrs={
                'class': 'checkout-input',
                'placeholder': 'Your Full Name',
                'required': 'required',
            }),
            'email': forms.EmailInput(attrs={
                'class': 'checkout-input',
                'placeholder': 'email@example.com (optional)',
            }),
            'phone': forms.TextInput(attrs={
                'class': 'checkout-input',
                'placeholder': '10-digit mobile number',
                'required': 'required',
                'maxlength': '15',
            }),
            'address': forms.Textarea(attrs={
                'class': 'checkout-input',
                'placeholder': 'Flat / House No., Building Name, Street, Area, Locality',
                'rows': 2,
                'required': 'required',
            }),
            'city': forms.TextInput(attrs={
                'class': 'checkout-input',
                'placeholder': 'City',
                'required': 'required',
            }),
            'state': forms.TextInput(attrs={
                'class': 'checkout-input',
                'placeholder': 'State',
                'required': 'required',
            }),
            'pincode': forms.TextInput(attrs={
                'class': 'checkout-input',
                'placeholder': '6-digit PIN code',
                'required': 'required',
                'maxlength': '6',
            }),
            'payment_method': forms.RadioSelect(),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Email is optional for phone-first users
        self.fields['email'].required = False

    def clean_phone(self):
        phone = self.cleaned_data['phone'].strip()
        digits = ''.join(filter(str.isdigit, phone))
        if len(digits) == 12 and digits.startswith('91'):
            digits = digits[2:]
        elif len(digits) == 11 and digits.startswith('0'):
            digits = digits[1:]
        if len(digits) != 10 or digits[0] not in '6789':
            raise forms.ValidationError('Enter a valid 10-digit Indian mobile number.')
        return digits

    def clean_pincode(self):
        pincode = self.cleaned_data['pincode'].strip()
        if not pincode.isascii() or not pincode.isdigit() or len(pincode) != 6 or pincode[0] == '0':
            raise forms.ValidationError('Enter a valid 6-digit PIN code.')
        return pincode


class ProductReviewForm(forms.ModelForm):
    class Meta:
        model = ProductReview
        fields = ['rating', 'title', 'body']
        widgets = {
            'rating': forms.Select(choices=[(value, f'{value} / 5') for value in range(5, 0, -1)]),
            'title': forms.TextInput(attrs={'maxlength': 120}),
            'body': forms.Textarea(attrs={'rows': 4, 'maxlength': 2000}),
        }


class NewsletterSubscriptionForm(forms.Form):
    email = forms.EmailField(max_length=254)
    consent = forms.BooleanField(required=True, label='I agree to receive MENVI Fashions email updates.')

    def save(self):
        email = self.cleaned_data['email'].strip().lower()
        subscriber, created = NewsletterSubscriber.objects.get_or_create(email=email)
        if not subscriber.active:
            subscriber.active = True
            subscriber.save(update_fields=['active'])
        return subscriber, created


class OrderManagementForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ['order_status', 'tracking_number', 'tracking_url']
        widgets = {
            'order_status': forms.Select(attrs={'class': 'status-select'}),
            'tracking_number': forms.TextInput(attrs={'maxlength': 100, 'placeholder': 'Carrier tracking number'}),
            'tracking_url': forms.URLInput(attrs={'maxlength': 500, 'placeholder': 'https://carrier.example/track/...'}),
        }


# ─── Phone OTP Registration Forms ────────────────────────────────────────────

class PhoneRegistrationForm(forms.Form):
    """Step 1: Phone number collection."""
    phone = forms.CharField(
        max_length=15,
        label='Mobile Number',
        widget=forms.TextInput(attrs={
            'class': 'account-input',
            'placeholder': '10-digit mobile number',
            'autocomplete': 'tel',
            'inputmode': 'numeric',
            'maxlength': '15',
        }),
    )
    first_name = forms.CharField(
        max_length=150,
        label='First Name',
        widget=forms.TextInput(attrs={
            'class': 'account-input',
            'placeholder': 'First Name',
            'autocomplete': 'given-name',
        }),
    )
    last_name = forms.CharField(
        max_length=150,
        required=False,
        label='Last Name',
        widget=forms.TextInput(attrs={
            'class': 'account-input',
            'placeholder': 'Last Name (optional)',
            'autocomplete': 'family-name',
        }),
    )
    email = forms.EmailField(
        required=False,
        label='Email Address',
        widget=forms.EmailInput(attrs={
            'class': 'account-input',
            'placeholder': 'Email (optional — for order tracking)',
            'autocomplete': 'email',
        }),
    )
    password = forms.CharField(
        label='Create Password',
        widget=forms.PasswordInput(attrs={
            'class': 'account-input',
            'placeholder': 'Create a secure password',
            'autocomplete': 'new-password',
        }),
        min_length=8,
    )

    def clean_phone(self):
        phone = _normalize_indian_phone(self.cleaned_data['phone'])
        if not phone:
            raise forms.ValidationError('Enter a valid 10-digit Indian mobile number.')
        # Check if phone already registered
        from .models import CustomerProfile
        if CustomerProfile.objects.filter(phone=phone).exists() or User.objects.filter(username=phone).exists():
            raise forms.ValidationError('This mobile number is already registered. Please login.')
        return phone

    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip().lower()
        if email and User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('This email is already linked to an account.')
        return email


class PhoneLoginForm(forms.Form):
    """First step of the customer phone-and-code sign-in flow."""
    phone = forms.CharField(
        max_length=15,
        label='Mobile number',
        widget=forms.TextInput(attrs={
            'class': 'account-input phone-login-input',
            'placeholder': '10-digit mobile number',
            'autocomplete': 'tel',
            'inputmode': 'numeric',
            'maxlength': '15',
            'aria-describedby': 'phoneLoginHelp',
        }),
    )

    def clean_phone(self):
        phone = _normalize_indian_phone(self.cleaned_data['phone'])
        if not phone:
            raise forms.ValidationError('Enter a valid 10-digit mobile number starting with 6–9.')
        return phone


class CustomerSetupForm(forms.Form):
    """Name and optional email collected only after phone ownership is verified."""
    name = forms.CharField(
        max_length=150,
        label='Your name',
        widget=forms.TextInput(attrs={
            'class': 'account-input',
            'autocomplete': 'name',
            'placeholder': 'Your name',
        }),
    )
    email = forms.EmailField(
        max_length=254,
        required=False,
        label='Email address (optional)',
        widget=forms.EmailInput(attrs={
            'class': 'account-input',
            'autocomplete': 'email',
            'placeholder': 'Email address (optional)',
        }),
    )

    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip().lower()
        if email and User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('This email is already linked to an account. Leave it blank or use another email.')
        return email


class OTPVerifyForm(forms.Form):
    """OTP input — 6-digit code."""
    otp_code = forms.CharField(
        max_length=6,
        min_length=6,
        label='OTP Code',
        widget=forms.TextInput(attrs={
            'class': 'otp-input',
            'placeholder': '● ● ● ● ● ●',
            'autocomplete': 'one-time-code',
            'inputmode': 'numeric',
            'maxlength': '6',
        }),
    )

    def clean_otp_code(self):
        code = self.cleaned_data['otp_code'].strip()
        if len(code) != 6 or not code.isascii() or not code.isdigit():
            raise forms.ValidationError('Enter the 6-digit code.')
        return code


# ─── Standard Email Registration ─────────────────────────────────────────────

class CustomerRegistrationForm(UserCreationForm):
    email = forms.EmailField(required=False, widget=forms.EmailInput(attrs={'class': 'account-input', 'placeholder': 'Email address (optional)', 'autocomplete': 'email'}))
    first_name = forms.CharField(max_length=150, required=True, widget=forms.TextInput(attrs={'class': 'account-input', 'placeholder': 'First name', 'autocomplete': 'given-name'}))
    last_name = forms.CharField(max_length=150, required=False, widget=forms.TextInput(attrs={'class': 'account-input', 'placeholder': 'Last name', 'autocomplete': 'family-name'}))

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ('username', 'first_name', 'last_name', 'email')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name, field in self.fields.items():
            field.widget.attrs.setdefault('class', 'account-input')
            field.widget.attrs.setdefault('placeholder', field.label)
            field.help_text = ''

    def clean_email(self):
        email = self.cleaned_data.get('email', '').strip().lower()
        if email and User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError('An account with this email already exists.')
        return email


class CustomerAuthenticationForm(AuthenticationForm):
    username = forms.CharField(label='Email or username', widget=forms.TextInput(attrs={'class': 'account-input', 'placeholder': 'Email address or username', 'autocomplete': 'username'}))
    password = forms.CharField(widget=forms.PasswordInput(attrs={'class': 'account-input', 'placeholder': 'Password', 'autocomplete': 'current-password'}))

    def clean(self):
        supplied_username = self.cleaned_data.get('username', '').strip()
        password = self.cleaned_data.get('password')
        if not supplied_username or not password:
            return self.cleaned_data

        candidates = []
        if '@' in supplied_username:
            candidates.extend(User.objects.filter(email__iexact=supplied_username).values_list('username', flat=True))
        candidates.append(supplied_username)
        self.user_cache = None
        for candidate in dict.fromkeys(candidates):
            user = authenticate(request=self.request, username=candidate, password=password)
            if user is not None:
                self.user_cache = user
                break
        if self.user_cache is None:
            raise forms.ValidationError(
                self.error_messages['invalid_login'],
                code='invalid_login',
                params={'username': self.username_field.verbose_name},
            )
        self.confirm_login_allowed(self.user_cache)
        return self.cleaned_data
