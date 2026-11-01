from django.urls import path
from . import views

urlpatterns = [
    # Storefront URLs
    path('', views.home, name='home'),
    path('products/', views.product_list, name='product_list'),
    path('product/<int:pk>/', views.product_detail, name='product_detail'),

    # Customer accounts
    path('account/login/', views.customer_login, name='customer_login'),
    path('account/register/', views.customer_register, name='customer_register'),
    path('account/verify-otp/', views.verify_registration_otp, name='verify_registration_otp'),
    path('account/', views.account, name='account'),
    path('account/orders/', views.account, name='customer_orders'),
    path('account/orders/<str:order_id>/', views.customer_order_detail, name='customer_order_detail'),
    path('account/logout/', views.customer_logout, name='customer_logout'),
    
    # Cart URLs
    path('cart/', views.cart_detail, name='cart_detail'),
    path('cart/add/<int:pk>/', views.cart_add, name='cart_add'),
    path('cart/update/', views.cart_update_quantity, name='cart_update_quantity'),
    path('cart/remove/<int:pk>/<str:size>/', views.cart_remove, name='cart_remove'),
    path('cart/apply-coupon/', views.apply_coupon_view, name='apply_coupon'),
    path('cart/remove-coupon/', views.remove_coupon_view, name='remove_coupon'),
    
    # Checkout & Payment
    path('checkout/', views.checkout, name='checkout'),
    path('payment/verify/', views.verify_payment, name='verify_payment'),
    path('payment/razorpay/webhook/', views.razorpay_webhook, name='razorpay_webhook'),
    path('order/<str:order_id>/success/', views.order_success, name='order_success'),

    # Admin Management URLs
    path('manage/login/', views.manage_login, name='manage_login'),
    path('manage/logout/', views.manage_logout, name='manage_logout'),
    path('manage/', views.manage_dashboard, name='manage_dashboard'),
    path('manage/products/', views.manage_products, name='manage_products'),
    path('manage/products/add/', views.add_product, name='add_product'),
    path('manage/products/edit/<int:pk>/', views.edit_product, name='edit_product'),
    path('manage/products/delete/<int:pk>/', views.delete_product, name='delete_product'),
    path('manage/stock/', views.manage_stock, name='manage_stock'),
    path('manage/offers/', views.manage_offers, name='manage_offers'),
    path('manage/orders/', views.manage_orders, name='manage_orders'),

    # Backward compatibility
    path('manage-products/', views.manage_products),
    path('manage-products/add/', views.add_product),
    path('manage-products/edit/<int:pk>/', views.edit_product),
    path('manage-products/delete/<int:pk>/', views.delete_product),
]
