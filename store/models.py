from django.db import models
from django.utils.text import slugify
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
            self.slug = slugify(self.name)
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
        return self.available and self.stock > 0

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
            if gi.image:
                imgs.append(gi.image.url)
            elif gi.image_url:
                imgs.append(gi.image_url)
        if not imgs:
            imgs.append("https://images.unsplash.com/photo-1521572163474-6864f9cf17ab?auto=format&fit=crop&w=800&q=85")
        return imgs

    def get_absolute_url(self):
        from django.urls import reverse
        return reverse('product_detail', args=[self.pk])


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='gallery_images')
    image = models.ImageField(upload_to='products/gallery/', blank=True, null=True)
    image_url = models.CharField(max_length=500, blank=True, help_text="Direct URL fallback for images")
    alt_text = models.CharField(max_length=200, blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order', 'id']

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
    stock = models.PositiveIntegerField(default=10)

    class Meta:
        unique_together = ('product', 'size')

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
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.user.username} - {self.phone}"


class OTPVerification(models.Model):
    phone = models.CharField(max_length=15, db_index=True)
    otp_hash = models.CharField(max_length=128)
    is_verified = models.BooleanField(default=False)
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.phone} (Verified: {self.is_verified})"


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
    ]
    ORDER_STATUS_CHOICES = [
        ('placed', 'Order Placed'),
        ('processing', 'Processing'),
        ('shipped', 'Shipped'),
        ('delivered', 'Delivered'),
        ('cancelled', 'Cancelled'),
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
    shipping_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)

    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES, default='online')
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default='pending')
    payment_id = models.CharField(max_length=100, blank=True)
    gateway_order_id = models.CharField(max_length=100, blank=True, db_index=True)

    order_status = models.CharField(max_length=20, choices=ORDER_STATUS_CHOICES, default='placed')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Order #{self.order_id} - {self.full_name}"


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='items')
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True, blank=True)
    product_name = models.CharField(max_length=200)
    product_image = models.CharField(max_length=500, blank=True)
    size = models.CharField(max_length=10, default='M')
    color = models.CharField(max_length=50, default='Obsidian Black', blank=True)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)

    def __str__(self):
        return f"{self.product_name} ({self.size} / {self.color}) x {self.quantity}"

    @property
    def line_total(self):
        return self.price * self.quantity
