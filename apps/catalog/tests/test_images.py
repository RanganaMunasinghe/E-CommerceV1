import importlib

import django.views.static
import pytest
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import resolve, reverse

import config.urls
from apps.catalog.models import ProductImage
from apps.catalog.tests.helpers import make_category, make_product
from apps.catalog.validators import MAX_IMAGE_BYTES, validate_image_size


def test_images_larger_than_two_megabytes_are_refused():
    too_big = SimpleUploadedFile("big.jpg", b"0" * (MAX_IMAGE_BYTES + 1))
    with pytest.raises(ValidationError):
        validate_image_size(too_big)


def test_only_jpg_png_and_webp_are_allowed():
    field = ProductImage._meta.get_field("image")
    gif = SimpleUploadedFile("shop.gif", b"GIF89a")
    with pytest.raises(ValidationError):
        for validator in field.validators:
            validator(gif)


def test_media_is_served_in_local_development(settings):
    # config/urls.py adds Django's media view only when DEBUG is on (the local default).
    # Tests run with DEBUG off, so switch it on and reload the URLconf for this check.
    settings.DEBUG = True
    try:
        importlib.reload(config.urls)
        match = resolve("/media/products/example.jpg", urlconf=config.urls)
        assert match.func is django.views.static.serve
    finally:
        settings.DEBUG = False
        importlib.reload(config.urls)


@pytest.mark.django_db
def test_product_page_links_the_gallery_image(client):
    tea = make_category("Tea", "tea")
    product = make_product(tea, "photo-tea")
    ProductImage.objects.create(product=product, image="products/photo-tea.jpg", alt_text="Photo tea")
    response = client.get(reverse("product_detail", args=[product.slug]))
    assert b'src="/media/products/photo-tea.jpg"' in response.content
    assert b'alt="Photo tea"' in response.content
