from django.db import models
from django.conf import settings
from django.core.validators import MinValueValidator
from django.utils.text import slugify
from django.core.validators import MaxValueValidator, MinValueValidator
from decimal import Decimal


class Category(models.Model):
    name = models.CharField(max_length=100)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to='categories/', blank=True, null=True)

    class Meta:
        verbose_name_plural = 'Categories'
        ordering = ['name']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)


class Product(models.Model):
    category = models.ForeignKey(Category, on_delete=models.SET_NULL, null=True, blank=True, related_name='products')
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, blank=True)
    description = models.TextField(blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    original_price = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, help_text="MRP / Strikethrough price for discount")
    image = models.ImageField(
        upload_to='products/',
        blank=True,
        null=True
    )
    colors = models.CharField(
        max_length=255, 
        default='Obsidian Black, Vintage Charcoal, Bone Ecru', 
        blank=True,
        help_text="Comma-separated color choices"
    )
    color_hexes = models.JSONField(default=dict, blank=True, help_text="Hex values keyed by colour name.")
    fit_type = models.CharField(max_length=80, blank=True, help_text="Enter a fit only when confirmed by the garment supplier.")
    fabric_details = models.CharField(max_length=250, blank=True, help_text="Verified composition and fabric details.")
    gsm = models.PositiveSmallIntegerField(null=True, blank=True, help_text="Verified garment fabric weight in GSM.")
    stock = models.PositiveIntegerField(default=50, blank=True, help_text="Total stock quantity")
    badge = models.CharField(max_length=50, blank=True, help_text="e.g. HOT, NEW, 30% OFF")
    is_featured = models.BooleanField(default=False)
    available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            base_slug = slugify(self.name)[:200] or 'product'
            candidate = base_slug
            suffix = 2
            while Product.objects.exclude(pk=self.pk).filter(slug=candidate).exists():
                tail = f'-{suffix}'
                candidate = f'{base_slug[:220 - len(tail)]}{tail}'
                suffix += 1
            self.slug = candidate
        if self.stock <= 0:
            self.available = False
        super().save(*args, **kwargs)

    @property
    def discount_percent(self):
        if self.original_price and self.original_price > self.price:
            return int(round(((self.original_price - self.price) / self.original_price) * 100))
        return 0

    @property
    def is_low_stock(self):
        return 0 < self.stock <= 5

    @property
    def is_in_stock(self):
        if not self.available:
            return False
        variants = list(self.size_stocks.all())
        return any(variant.stock > 0 for variant in variants) if variants else self.stock > 0

    @property
    def color_list(self):
        if not self.colors:
            return ['Obsidian Black']
        return [c.strip() for c in self.colors.split(',') if c.strip()]

    @property
    def all_images(self):
        """Returns list of image URLs for swipeable carousel"""
        imgs = []
        if self.image:
            imgs.append(self.image.url)
        for gi in self.gallery_images.all():
            if gi.color:
                continue
            if gi.image:
                imgs.append(gi.image.url)
            elif gi.image_url:
                imgs.append(gi.image_url)
        if not imgs:
            for gi in self.gallery_images.all():
                if gi.image:
                    imgs.append(gi.image.url)
                elif gi.image_url:
                    imgs.append(gi.image_url)
        return imgs

    def get_absolute_url(self):
        from django.urls import reverse
        return reverse('product_detail_slug', args=[self.pk, self.slug])


class ProductImage(models.Model):
    VIEW_TYPE_CHOICES = [
        ('front', 'Front'), ('back', 'Back'), ('detail', 'Detail'), ('color', 'Colour-specific'),
    ]
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='gallery_images')
    image = models.ImageField(upload_to='products/gallery/', blank=True, null=True)
    image_url = models.CharField(max_length=500, blank=True, help_text="Direct URL fallback for images")
    alt_text = models.CharField(max_length=200, blank=True)
    color = models.CharField(max_length=50, blank=True, help_text="Optional color this image belongs to")
    order = models.PositiveIntegerField(default=0)
    view_type = models.CharField(max_length=12, choices=VIEW_TYPE_CHOICES, default='detail')
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ['order', 'id']
        constraints = [
            models.UniqueConstraint(fields=['product'], condition=models.Q(is_primary=True), name='store_productimage_one_primary'),
        ]

    def __str__(self):
        return f"{self.product.name} - Image {self.id}"


class ProductSizeStock(models.Model):
    SIZE_CHOICES = [
        ('S', 'S'),
        ('M', 'M'),
        ('L', 'L'),
        ('XL', 'XL'),
        ('XXL', 'XXL'),
    ]
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='size_stocks')
    size = models.CharField(max_length=10, choices=SIZE_CHOICES)
    color = models.CharField(max_length=50, blank=True, default='')
    sku = models.CharField(max_length=100, blank=True, default='')
    stock = models.PositiveIntegerField(default=10)
    price_override = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(Decimal('0.00'))])
    chest_cm = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    length_cm = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    shoulder_cm = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    sleeve_cm = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['product', 'size', 'color'], name='store_variant_product_size_color_uniq'),
            models.UniqueConstraint(fields=['sku'], condition=~models.Q(sku=''), name='store_variant_sku_uniq'),
        ]

    def __str__(self):
        return f"{self.product.name} - {self.size} ({self.stock})"


class CustomerProfile(models.Model):
    user = models.OneToOneField('auth.User', on_delete=models.CASCADE, related_name='customer_profile')
    phone = models.CharField(max_length=15, unique=True, null=True, blank=True, db_index=True)
    default_address = models.TextField(blank=True)
    default_city = models.CharField(max_length=100, blank=True)
    default_state = models.CharField(max_length=100, blank=True)
    default_pincode = models.CharField(max_length=10, blank=True)
    default_landmark = models.CharField(max_length=150, blank=True)
    address_type = models.CharField(max_length=20, default='home', choices=[
        ('home', 'Home (All day delivery)'),
        ('work', 'Work / Office (Delivery 9 AM - 6 PM)'),
        ('other', 'Other')
    ])
    is_blocked = models.BooleanField(default=False, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Customer profile #{self.pk}"


class OTPVerification(models.Model):
    phone = models.CharField(max_length=15, db_index=True)
    request_ip_hash = models.CharField(max_length=64, blank=True, default='', db_index=True)
    otp_hash = models.CharField(max_length=128)
    is_verified = models.BooleanField(default=False)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"OTP verification #{self.pk}"


class Offer(models.Model):
    DISCOUNT_TYPE_CHOICES = [
        ('percent', 'Percentage (%)'),
        ('flat', 'Flat Amount (₹)'),
    ]
    code = models.CharField(max_length=50, unique=True)
    title = models.CharField(max_length=150, help_text="e.g. Weekend Street Drop 15% OFF")
    description = models.TextField(blank=True)
    discount_type = models.CharField(max_length=10, choices=DISCOUNT_TYPE_CHOICES, default='percent')
    discount_value = models.DecimalField(max_digits=10, decimal_places=2)
    min_order_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    max_discount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    active = models.BooleanField(default=True)
    usage_limit = models.PositiveIntegerField(null=True, blank=True)
    per_user_limit = models.PositiveIntegerField(null=True, blank=True)
    starts_at = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.code} - {self.title}"

    def calculate_discount(self, subtotal):
        subtotal = Decimal(str(subtotal))
        if subtotal < self.min_order_amount:
            return Decimal('0.00')
        if self.discount_type == 'percent':
            discount = (subtotal * Decimal(str(self.discount_value))) / Decimal('100.00')
            if self.max_discount and discount > self.max_discount:
                discount = Decimal(str(self.max_discount))
        else:
            discount = Decimal(str(self.discount_value))
        if discount > subtotal:
            discount = subtotal
        return discount.quantize(Decimal('0.01'))


class Order(models.Model):
    PAYMENT_METHOD_CHOICES = [
        ('online', 'Online Payment (Cards / UPI / NetBanking)'),
        ('cod', 'Cash on Delivery (COD)'),
    ]
    PAYMENT_STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('paid', 'Paid'),
        ('failed', 'Failed'),
        ('refunded', 'Refunded'),
    ]
    ORDER_STATUS_CHOICES = [
        ('placed', 'Order Placed'),
        ('payment_failed', 'Payment Failed'),
        ('payment_confirmed', 'Payment Confirmed'),
        ('processing', 'Processing'),
        ('packed', 'Packed'),
        ('shipped', 'Shipped'),
        ('out_for_delivery', 'Out for Delivery'),
        ('delivered', 'Delivered'),
        ('cancelled', 'Cancelled'),
        ('returned', 'Returned'),
        ('refunded', 'Refunded'),
    ]
    ADDRESS_TYPE_CHOICES = [
        ('home', 'Home (All day delivery)'),
        ('work', 'Work / Office (Delivery 9 AM - 6 PM)'),
        ('other', 'Other'),
    ]

    order_id = models.CharField(max_length=64, unique=True, editable=False)
    user = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True)
    full_name = models.CharField(max_length=150)
    email = models.EmailField(blank=True, default='')  # Email is optional!
    phone = models.CharField(max_length=20)
    address = models.TextField(help_text="House/Flat/Building and Street/Locality")
    landmark = models.CharField(max_length=150, blank=True, default='')
    city = models.CharField(max_length=100)
    state = models.CharField(max_length=100)
    pincode = models.CharField(max_length=10)
    address_type = models.CharField(max_length=20, choices=ADDRESS_TYPE_CHOICES, default='home')

    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    coupon_code = models.CharField(max_length=50, blank=True)
    coupon_offer = models.ForeignKey('Offer', on_delete=models.SET_NULL, null=True, blank=True, related_name='orders')
    shipping_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)

    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES, default='online')
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default='pending')
    payment_id = models.CharField(max_length=100, blank=True)
    gateway_order_id = models.CharField(max_length=100, blank=True, db_index=True)
    tracking_number = models.CharField(max_length=100, blank=True)
    tracking_url = models.URLField(max_length=500, blank=True)

    order_status = models.CharField(max_length=20, choices=ORDER_STATUS_CHOICES, default='placed')
    inventory_deducted = models.BooleanField(default=False)
    inventory_restored = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['order_status'], name='store_order_status_idx'),
            models.Index(fields=['created_at'], name='store_order_created_idx'),
            models.Index(fields=['phone'], name='store_order_phone_idx'),
        ]

    def __str__(self):
        return f"Order #{self.order_id} - {self.full_name}"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True)
    product_name = models.CharField(max_length=200)
    product_image = models.CharField(max_length=500, blank=True)
    size = models.CharField(max_length=10, default='M')
    color = models.CharField(max_length=50, default='Obsidian Black', blank=True)
    sku = models.CharField(max_length=100, blank=True, default='')
    price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)

    def save(self, *args, **kwargs):
        if not self.sku and self.product_id:
            self.sku = ProductSizeStock.objects.filter(product_id=self.product_id, size=self.size, color__iexact=self.color).values_list('sku', flat=True).first() or ProductSizeStock.objects.filter(product_id=self.product_id, size=self.size, color='').values_list('sku', flat=True).first() or ''
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.product_name} ({self.size} / {self.color}) x {self.quantity}"

    @property
    def line_total(self):
        return self.price * self.quantity


class ProductReview(models.Model):
    """A review linked to a customer's paid order; pending reviews are never public."""
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='reviews')
    user = models.ForeignKey('auth.User', on_delete=models.CASCADE, related_name='product_reviews')
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='reviews')
    rating = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    title = models.CharField(max_length=120)
    body = models.TextField(max_length=2000)
    approved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']
        constraints = [
            models.UniqueConstraint(fields=['product', 'user', 'order'], name='one_review_per_customer_product_order'),
        ]

    def __str__(self):
        return f'{self.product.name} review by {self.user}'


class NewsletterSubscriber(models.Model):
    email = models.EmailField(unique=True)
    consented_at = models.DateTimeField(auto_now_add=True)
    active = models.BooleanField(default=True)

    class Meta:
        ordering = ['-consented_at']

    def save(self, *args, **kwargs):
        self.email = self.email.strip().lower()
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email


class BusinessSettings(models.Model):
    """Seller identity and transactional invoice sequence configuration."""
    legal_name = models.CharField(max_length=200, blank=True)
    address = models.TextField(blank=True)
    gstin = models.CharField(max_length=15, blank=True)
    pan = models.CharField(max_length=10, blank=True)
    state_code = models.CharField(max_length=2, blank=True)
    state_name = models.CharField(max_length=100, blank=True)
    default_hsn_code = models.CharField(max_length=20, blank=True)
    default_gst_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    invoice_terms = models.TextField(blank=True)
    invoice_prefix = models.CharField(max_length=30, default='MENVI')
    financial_year = models.CharField(max_length=9, blank=True)
    next_invoice_sequence = models.PositiveIntegerField(default=1)
    credit_note_financial_year = models.CharField(max_length=9, blank=True)
    next_credit_note_sequence = models.PositiveIntegerField(default=1)
    status_stuck_hours = models.PositiveSmallIntegerField(default=24, help_text='Hours before an in-progress order appears as delayed.')
    return_window_days = models.PositiveSmallIntegerField(default=7, help_text='Confirmed 7-day return/exchange window after delivery.')
    delivery_days_min = models.PositiveSmallIntegerField(default=3, help_text='Minimum estimated delivery time shown after a valid PIN check.')
    delivery_days_max = models.PositiveSmallIntegerField(default=4, help_text='Maximum estimated delivery time shown after a valid PIN check.')
    free_delivery_all_pincodes = models.BooleanField(default=True, help_text='Offer free delivery to every syntactically valid Indian PIN code.')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = 'Business settings'

    def __str__(self):
        return self.legal_name or 'Business settings (details not configured)'


class Invoice(models.Model):
    """Issued invoice with frozen order, seller, and tax snapshot data."""
    order = models.OneToOneField(Order, on_delete=models.PROTECT, related_name='invoice')
    invoice_number = models.CharField(max_length=40, unique=True)
    financial_year = models.CharField(max_length=9)
    sequence_number = models.PositiveIntegerField()
    invoice_date = models.DateTimeField()
    seller_snapshot = models.JSONField(default=dict)
    customer_snapshot = models.JSONField(default=dict)
    order_snapshot = models.JSONField(default=dict)
    place_of_supply = models.CharField(max_length=100, blank=True)
    taxable_value = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    cgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    sgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    igst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    shipping_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    grand_total = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-invoice_date']
        constraints = [
            models.UniqueConstraint(fields=['financial_year', 'sequence_number'], name='store_invoice_year_seq_uniq'),
        ]
        indexes = [models.Index(fields=['financial_year', 'sequence_number'], name='store_invoice_fy_seq_idx')]

    def __str__(self):
        return self.invoice_number


class InvoiceItem(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name='items')
    product_name = models.CharField(max_length=200)
    sku = models.CharField(max_length=100, blank=True)
    hsn_code = models.CharField(max_length=20, blank=True)
    size = models.CharField(max_length=20, blank=True)
    color = models.CharField(max_length=50, blank=True)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    taxable_value = models.DecimalField(max_digits=12, decimal_places=2)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal('0.00'))
    cgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    sgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    igst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))

    def __str__(self):
        return f'{self.product_name} × {self.quantity}'


class CreditNote(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name='credit_notes')
    return_request = models.ForeignKey('ReturnRequest', on_delete=models.SET_NULL, null=True, blank=True, related_name='credit_notes')
    credit_note_number = models.CharField(max_length=40, unique=True)
    financial_year = models.CharField(max_length=9, blank=True, default='')
    sequence_number = models.PositiveIntegerField(null=True, blank=True)
    issued_at = models.DateTimeField()
    reason = models.TextField(blank=True)
    taxable_value = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    cgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    sgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    igst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal('0.00'))
    total_amount = models.DecimalField(max_digits=12, decimal_places=2)
    snapshot = models.JSONField(default=dict)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=['financial_year', 'sequence_number'], name='store_creditnote_year_seq_uniq'),
        ]

    def __str__(self):
        return self.credit_note_number


class OrderStatusHistory(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='status_history')
    from_status = models.CharField(max_length=30, blank=True)
    to_status = models.CharField(max_length=30, choices=Order.ORDER_STATUS_CHOICES)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='order_status_changes')
    note = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['created_at', 'pk']
        indexes = [models.Index(fields=['order', 'created_at'], name='store_status_order_time_idx')]


class ShippingDetail(models.Model):
    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name='shipping_detail')
    courier_name = models.CharField(max_length=100, blank=True)
    awb_number = models.CharField(max_length=100, blank=True, db_index=True)
    tracking_url = models.URLField(max_length=500, blank=True)
    expected_delivery_date = models.DateField(null=True, blank=True)
    weight_grams = models.PositiveIntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)


class InventoryLog(models.Model):
    REASON_CHOICES = [('damaged', 'Damaged'), ('restock', 'Restock'), ('correction', 'Correction'), ('sale', 'Sale'), ('return', 'Return'), ('cancelled_order', 'Order cancellation')]
    order = models.ForeignKey(Order, on_delete=models.SET_NULL, null=True, blank=True, related_name='inventory_logs')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True, related_name='inventory_logs')
    size_stock = models.ForeignKey(ProductSizeStock, on_delete=models.SET_NULL, null=True, blank=True, related_name='inventory_logs')
    quantity_delta = models.IntegerField()
    reason = models.CharField(max_length=20, choices=REASON_CHOICES)
    note = models.TextField(blank=True)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='inventory_changes')
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']


class ReturnRequest(models.Model):
    STATUS_CHOICES = [
        ('requested', 'Requested'), ('approved', 'Approved'), ('rejected', 'Rejected'),
        ('pickup_scheduled', 'Pickup Scheduled'), ('received', 'Received'),
        ('refund_initiated', 'Refund Initiated'), ('refunded', 'Refunded'), ('exchanged', 'Exchanged'),
    ]
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name='return_requests')
    order_item = models.ForeignKey(OrderItem, on_delete=models.SET_NULL, null=True, blank=True, related_name='return_requests')
    customer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='return_requests')
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default='requested', db_index=True)
    request_type = models.CharField(max_length=12, choices=[('return', 'Return'), ('exchange', 'Exchange')], default='return')
    reason = models.TextField()
    evidence_photo = models.ImageField(upload_to='returns/evidence/', null=True, blank=True)
    exchange_size = models.CharField(max_length=10, blank=True)
    exchange_color = models.CharField(max_length=50, blank=True)
    seller_note = models.TextField(blank=True)
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    refund_attempts = models.PositiveSmallIntegerField(default=0)
    restock = models.BooleanField(default=False)
    gateway_refund_id = models.CharField(max_length=100, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']


class AuditLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='seller_audit_events')
    action = models.CharField(max_length=100)
    object_type = models.CharField(max_length=100)
    object_id = models.CharField(max_length=100, blank=True)
    changes = models.JSONField(default=dict)
    note = models.TextField(blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-created_at']
        permissions = [('view_seller_auditlog', 'Can view seller audit log'), ('manage_seller_staff', 'Can manage Seller Hub staff')]


class CouponRedemption(models.Model):
    offer = models.ForeignKey(Offer, on_delete=models.PROTECT, related_name='redemptions')
    order = models.OneToOneField(Order, on_delete=models.PROTECT, related_name='coupon_redemption')
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='coupon_redemptions')
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [models.Index(fields=['offer', 'user'], name='store_coupon_user_idx')]


class RazorpayWebhookEvent(models.Model):
    event_id = models.CharField(max_length=100, unique=True)
    event_type = models.CharField(max_length=100)
    is_processed = models.BooleanField(default=False)
    processed_at = models.DateTimeField(auto_now_add=True)


class InternalOrderNote(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='internal_notes')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='seller_order_notes')
    body = models.TextField(max_length=4000)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['created_at', 'pk']


class SellerSecurityProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='seller_security')
    must_change_password = models.BooleanField(default=True)
    require_totp = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f'Seller security for {self.user.get_username()}'
