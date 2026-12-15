"""Product and category forms for the staff dashboard."""

from django import forms

from apps.catalog.models import Category, Product, ProductImage
from apps.catalog.validators import IMAGE_EXTENSIONS, validate_image_size


class MultipleFileInput(forms.ClearableFileInput):
    allow_multiple_selected = True


class MultipleFileField(forms.FileField):
    """A FileField that accepts several files at once (the standard Django
    pattern: the widget collects a list, and clean() runs on each one)."""

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("widget", MultipleFileInput())
        super().__init__(*args, **kwargs)

    def clean(self, data, initial=None):
        single_clean = super().clean
        if isinstance(data, (list, tuple)):
            return [single_clean(item, initial) for item in data]
        return single_clean(data, initial)


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "slug", "parent", "is_active"]


class ProductForm(forms.ModelForm):
    # Not a model field: starting stock is entered once, when the product is created.
    initial_stock = forms.IntegerField(min_value=0, required=False, initial=0, help_text="Starting stock.")

    class Meta:
        model = Product
        fields = ["category", "name", "slug", "sku", "description", "price", "is_active", "is_featured"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            # Stock is changed only through a stock adjustment once the product exists.
            del self.fields["initial_stock"]


class ProductImageUploadForm(forms.Form):
    images = MultipleFileField(required=False)

    def clean_images(self):
        files = self.cleaned_data.get("images") or []
        for image_file in files:
            extension = image_file.name.rsplit(".", 1)[-1].lower() if "." in image_file.name else ""
            if extension not in IMAGE_EXTENSIONS:
                raise forms.ValidationError(f"{image_file.name}: only JPG, PNG or WebP images are allowed.")
            validate_image_size(image_file)
        return files


class ProductImageForm(forms.ModelForm):
    class Meta:
        model = ProductImage
        fields = ["alt_text", "position"]


class StockAdjustmentForm(forms.Form):
    delta = forms.IntegerField(
        help_text="Positive to add stock, negative to remove it. Cannot be zero.",
    )
    reason = forms.CharField(max_length=200, help_text="Why this correction is being made.")

    def clean_delta(self):
        delta = self.cleaned_data["delta"]
        if delta == 0:
            raise forms.ValidationError("The adjustment cannot be zero.")
        return delta
