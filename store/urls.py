
from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('manage-products/', views.manage_products, name='manage_products'),
    path('manage-products/add/', views.add_product, name='add_product'),
    path('manage-products/edit/<int:pk>/', views.edit_product, name='edit_product'),
    path('manage-products/delete/<int:pk>/', views.delete_product, name='delete_product'),
]
