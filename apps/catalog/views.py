"""Customer-facing pages. Read-only: viewing a page never changes stock."""

from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, render

from apps.catalog.filters import ProductFilter
from apps.catalog.models import Category
from apps.catalog.queries import storefront_products, with_images

PAGE_SIZE = 12


def home(request):
    products = with_images(storefront_products())
    return render(
        request,
        "catalog/home.html",
        {
            "featured": products.filter(is_featured=True)[:4],
            "newest": products[:8],
        },
    )


def product_list(request, category=None):
    """Product list, optionally limited to one category. Filters stay in the query string."""
    data = request.GET.copy()
    if category is not None:
        data["category"] = category.slug
    filterset = ProductFilter(data, queryset=storefront_products())

    if filterset.is_valid():
        products = with_images(filterset.qs)
    else:
        products = storefront_products().none()

    page = Paginator(products, PAGE_SIZE).get_page(request.GET.get("page"))
    other_params = request.GET.copy()
    other_params.pop("page", None)
    return render(
        request,
        "catalog/product_list.html",
        {
            "filterset": filterset,
            "page_obj": page,
            "category": category,
            "query_string": other_params.urlencode(),
        },
    )


def category_detail(request, slug):
    category = get_object_or_404(Category, slug=slug, is_active=True)
    return product_list(request, category=category)


def product_detail(request, slug):
    product = get_object_or_404(with_images(storefront_products()), slug=slug)
    return render(request, "catalog/product_detail.html", {"product": product})
