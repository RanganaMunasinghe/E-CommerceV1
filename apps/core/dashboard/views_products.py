"""Category, product and stock management for /manage/ (see
docs/ARCHITECTURE.md, "Staff dashboard and roles").

Creating, editing and (de)activating products and categories is Shop
Manager only. Viewing stock and making a stock adjustment is Staff and Shop
Manager both; staff never see the product edit form, only stock levels and
the adjustment form (see ARCHITECTURE.md, "Staff see product details only
through stock levels").
"""

from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect

from apps.catalog import selectors, services, stock
from apps.catalog.forms import CategoryForm, ProductForm, ProductImageUploadForm, StockAdjustmentForm
from apps.catalog.models import Category, Product
from apps.core.audit import record_for_user
from apps.core.dashboard.decorators import shop_manager_required, staff_group_required
from apps.core.dashboard.utils import render_manage

PAGE_SIZE = 25


@staff_group_required
def product_list(request):
    products = selectors.all_products()
    page = Paginator(products, PAGE_SIZE).get_page(request.GET.get("page"))
    return render_manage(request, "manage/products/list.html", {"page_obj": page})


@staff_group_required
def product_detail(request, slug):
    product = get_object_or_404(
        Product.objects.select_related("category").prefetch_related("images"), slug=slug
    )
    adjustment_form = StockAdjustmentForm()

    if request.method == "POST" and request.POST.get("action") == "adjust_stock":
        adjustment_form = StockAdjustmentForm(request.POST)
        if adjustment_form.is_valid():
            try:
                stock.adjust(
                    product,
                    adjustment_form.cleaned_data["delta"],
                    user=request.user,
                    note=adjustment_form.cleaned_data["reason"],
                )
            except stock.InsufficientStock:
                messages.error(request, "That adjustment would take stock below zero.")
            else:
                record_for_user(
                    request.user,
                    action="stock.adjusted",
                    target_type="Product",
                    target_id=product.slug,
                    details={
                        "delta": adjustment_form.cleaned_data["delta"],
                        "reason": adjustment_form.cleaned_data["reason"],
                    },
                )
                messages.success(request, f"Stock adjusted by {adjustment_form.cleaned_data['delta']:+d}.")
                return redirect("dashboard_product_detail", slug=product.slug)

    movements = product.stock_movements.order_by("-created_at")[:50]
    return render_manage(
        request,
        "manage/products/detail.html",
        {"product": product, "adjustment_form": adjustment_form, "movements": movements},
    )


@shop_manager_required
def product_create(request):
    if request.method == "POST":
        form = ProductForm(request.POST)
        image_form = ProductImageUploadForm(request.POST, request.FILES)
        if form.is_valid() and image_form.is_valid():
            data = {field: form.cleaned_data[field] for field in form.Meta.fields}
            product = services.create_product(
                data, initial_stock=form.cleaned_data.get("initial_stock") or 0, user=request.user
            )
            services.add_product_images(product, image_form.cleaned_data["images"])
            record_for_user(
                request.user,
                action="product.created",
                target_type="Product",
                target_id=product.slug,
                details=services.product_audit_summary(data),
            )
            messages.success(request, f"{product.name} was created.")
            return redirect("dashboard_product_detail", slug=product.slug)
    else:
        form = ProductForm()
        image_form = ProductImageUploadForm()
    return render_manage(request, "manage/products/form.html", {"form": form, "image_form": image_form})


@shop_manager_required
def product_edit(request, slug):
    product = get_object_or_404(Product.objects.select_related("category"), slug=slug)
    if request.method == "POST":
        # Captured before the form touches the instance: ModelForm.is_valid()
        # calls _post_clean(), which writes cleaned values straight onto
        # instance (the same `product` object passed in below), so reading
        # "before" afterwards would already show the new values.
        before = {"price": str(product.price), "is_active": product.is_active, "category": product.category.slug}
        form = ProductForm(request.POST, instance=product)
        image_form = ProductImageUploadForm(request.POST, request.FILES)
        if form.is_valid() and image_form.is_valid():
            data = {field: form.cleaned_data[field] for field in form.Meta.fields}
            services.update_product(product, data)
            if image_form.cleaned_data["images"]:
                services.add_product_images(product, image_form.cleaned_data["images"])
            record_for_user(
                request.user,
                action="product.updated",
                target_type="Product",
                target_id=product.slug,
                details={"before": before, "after": services.product_audit_summary(data)},
            )
            messages.success(request, f"{product.name} was updated.")
            return redirect("dashboard_product_detail", slug=product.slug)
    else:
        form = ProductForm(instance=product)
        image_form = ProductImageUploadForm()
    return render_manage(
        request, "manage/products/form.html", {"form": form, "image_form": image_form, "product": product}
    )


@shop_manager_required
def product_toggle_active(request, slug):
    product = get_object_or_404(Product, slug=slug)
    if request.method == "POST":
        services.set_product_active(product, is_active=not product.is_active)
        record_for_user(
            request.user,
            action="product.activated" if product.is_active else "product.deactivated",
            target_type="Product",
            target_id=product.slug,
        )
        messages.success(request, f"{product.name} is now {'active' if product.is_active else 'inactive'}.")
    return redirect("dashboard_product_detail", slug=slug)


@shop_manager_required
def category_list(request):
    categories = selectors.all_categories()
    return render_manage(request, "manage/categories/list.html", {"categories": categories})


@shop_manager_required
def category_create(request):
    if request.method == "POST":
        form = CategoryForm(request.POST)
        if form.is_valid():
            category = form.save()
            record_for_user(
                request.user,
                action="category.created",
                target_type="Category",
                target_id=category.slug,
                details=services.category_audit_summary(form.cleaned_data),
            )
            messages.success(request, f"{category.name} was created.")
            return redirect("dashboard_category_list")
    else:
        form = CategoryForm()
    return render_manage(request, "manage/categories/form.html", {"form": form})


@shop_manager_required
def category_edit(request, slug):
    category = get_object_or_404(Category, slug=slug)
    if request.method == "POST":
        before = {"name": category.name, "is_active": category.is_active}
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            form.save()
            record_for_user(
                request.user,
                action="category.updated",
                target_type="Category",
                target_id=category.slug,
                details={"before": before, "after": services.category_audit_summary(form.cleaned_data)},
            )
            messages.success(request, f"{category.name} was updated.")
            return redirect("dashboard_category_list")
    else:
        form = CategoryForm(instance=category)
    return render_manage(request, "manage/categories/form.html", {"form": form, "category": category})


@shop_manager_required
def category_toggle_active(request, slug):
    category = get_object_or_404(Category, slug=slug)
    if request.method == "POST":
        services.set_category_active(category, is_active=not category.is_active)
        record_for_user(
            request.user,
            action="category.activated" if category.is_active else "category.deactivated",
            target_type="Category",
            target_id=category.slug,
        )
        messages.success(request, f"{category.name} is now {'active' if category.is_active else 'inactive'}.")
    return redirect("dashboard_category_list")
