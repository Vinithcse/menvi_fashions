
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth.decorators import login_required, user_passes_test
from .models import Product
from .forms import ProductForm


def is_admin(user):
    return user.is_authenticated and user.is_staff


def home(request):
    products = Product.objects.filter(available=True)
    return render(
        request,
        'store/home.html',
        {'products': products}
    )


@login_required
@user_passes_test(is_admin)
def manage_products(request):
    products = Product.objects.all().order_by('-id')
    return render(
        request,
        'store/manage_products.html',
        {'products': products}
    )


@login_required
@user_passes_test(is_admin)
def add_product(request):
    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES)
        if form.is_valid():
            form.save()
            return redirect('manage_products')
    else:
        form = ProductForm()

    return render(
        request,
        'store/product_form.html',
        {'form': form, 'title': 'Add New Product'}
    )


@login_required
@user_passes_test(is_admin)
def edit_product(request, pk):
    product = get_object_or_404(Product, pk=pk)

    if request.method == 'POST':
        form = ProductForm(
            request.POST,
            request.FILES,
            instance=product
        )
        if form.is_valid():
            form.save()
            return redirect('manage_products')
    else:
        form = ProductForm(instance=product)

    return render(
        request,
        'store/product_form.html',
        {'form': form, 'title': 'Edit Product'}
    )


@login_required
@user_passes_test(is_admin)
def delete_product(request, pk):
    product = get_object_or_404(Product, pk=pk)

    if request.method == 'POST':
        product.delete()
        return redirect('manage_products')

    return render(
        request,
        'store/confirm_delete.html',
        {'product': product}
    )
