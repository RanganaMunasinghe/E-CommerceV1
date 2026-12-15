"""Product filters, used by both the HTML product list and the API.

Keeping one FilterSet guarantees the pages and the API return the same results.
"""

import django_filters
from django.db.models import Q

from apps.catalog.models import Category, Product

SORT_CHOICES = [
    ("newest", "Newest"),
    ("price_asc", "Price: low to high"),
    ("price_desc", "Price: high to low"),
]


def _category_and_descendant_ids(category):
    """A category's id plus every id below it, any number of levels deep."""
    ids = [category.pk]
    level = [category.pk]
    while level:
        level = list(Category.objects.filter(parent_id__in=level).values_list("pk", flat=True))
        ids.extend(level)
    return ids


class ProductFilter(django_filters.FilterSet):
    q = django_filters.CharFilter(method="filter_search", label="Search")
    category = django_filters.ModelChoiceFilter(
        field_name="category",
        to_field_name="slug",
        queryset=Category.objects.filter(is_active=True),
        label="Category",
        empty_label="All categories",
        method="filter_category",
    )
    min_price = django_filters.NumberFilter(field_name="price", lookup_expr="gte", label="Minimum price")
    max_price = django_filters.NumberFilter(field_name="price", lookup_expr="lte", label="Maximum price")
    in_stock = django_filters.BooleanFilter(method="filter_in_stock", label="In stock only")
    sort = django_filters.ChoiceFilter(method="filter_sort", choices=SORT_CHOICES, label="Sort by")

    class Meta:
        model = Product
        fields = []

    def filter_category(self, queryset, name, value):
        if value is None:
            return queryset
        return queryset.filter(category_id__in=_category_and_descendant_ids(value))

    def filter_search(self, queryset, name, value):
        value = value.strip()
        if not value:
            return queryset
        return queryset.filter(
            Q(name__icontains=value) | Q(description__icontains=value) | Q(sku__icontains=value)
        )

    def filter_in_stock(self, queryset, name, value):
        return queryset.filter(stock__gt=0) if value else queryset

    def filter_sort(self, queryset, name, value):
        # Ties are broken by id so pages never repeat or skip a product.
        ordering = {
            "price_asc": ("price", "-id"),
            "price_desc": ("-price", "-id"),
        }.get(value, ("-created_at", "-id"))
        return queryset.order_by(*ordering)
