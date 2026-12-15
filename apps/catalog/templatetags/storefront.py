from django import template

from apps.catalog.availability import availability as stock_availability

register = template.Library()


@register.filter
def availability(product, low_stock_threshold):
    return stock_availability(product, low_stock_threshold)
