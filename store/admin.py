from django.contrib import admin
from .models import Category, Product, ProductReview, NewsletterSubscriber, ProductSizeStock, Offer, Order, OrderItem


class ProductSizeStockInline(admin.TabularInline):
    model = ProductSizeStock
    extra = 1


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ['name', 'slug']
    prepopulated_fields = {'slug': ('name',)}


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ['name', 'category', 'price', 'original_price', 'stock', 'available', 'is_featured', 'badge']
    list_filter = ['available', 'is_featured', 'category']
    search_fields = ['name', 'description']
    inlines = [ProductSizeStockInline]


@admin.register(Offer)
class OfferAdmin(admin.ModelAdmin):
    list_display = ['code', 'title', 'discount_type', 'discount_value', 'min_order_amount', 'active', 'valid_until']
    list_filter = ['active', 'discount_type']
    search_fields = ['code', 'title']


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    extra = 0
    readonly_fields = ['product_name', 'size', 'price', 'quantity', 'line_total']


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    list_display = ['order_id', 'full_name', 'phone', 'total_amount', 'payment_method', 'payment_status', 'order_status', 'created_at']
    list_filter = ['order_status', 'payment_status', 'payment_method']
    search_fields = ['order_id', 'full_name', 'email', 'phone']
    inlines = [OrderItemInline]


@admin.register(ProductReview)
class ProductReviewAdmin(admin.ModelAdmin):
    list_display = ['product', 'user', 'rating', 'approved', 'created_at']
    list_filter = ['approved', 'rating', 'created_at']
    search_fields = ['product__name', 'user__username', 'title', 'body']
    readonly_fields = ['product', 'user', 'order', 'rating', 'title', 'body', 'created_at']


@admin.register(NewsletterSubscriber)
class NewsletterSubscriberAdmin(admin.ModelAdmin):
    list_display = ['email', 'active', 'consented_at']
    list_filter = ['active', 'consented_at']
    search_fields = ['email']
    readonly_fields = ['email', 'consented_at']
