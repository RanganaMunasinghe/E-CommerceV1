import pytest
from django.urls import reverse

from apps.catalog.availability import availability
from apps.core.models import SiteSettings
from apps.catalog.models import Product
from apps.catalog.tests.helpers import make_category, make_product
from apps.orders.models import StockMovement


@pytest.fixture
def tea(db):
    return make_category("Tea", "tea")


@pytest.fixture
def catalog(tea):
    """Twelve products: enough for two pages once a page holds 12 - we use 30 below where needed."""
    return [make_product(tea, f"tea-{i:02d}", price=str(100 + i), units=5) for i in range(12)]


# ---- availability wording ----

def test_availability_states_use_the_low_stock_threshold(tea):
    p = make_product(tea, "x", units=0)
    assert availability(p, 5)["state"] == "out_of_stock"
    p.stock = 5
    assert availability(p, 5) == {"state": "low_stock", "label": "Only 5 left", "units_left": 5}
    p.stock = 6
    assert availability(p, 5)["state"] == "in_stock"


# ---- pages ----

@pytest.mark.django_db
def test_home_page_shows_featured_and_newest(client, tea):
    make_product(tea, "featured-one", is_featured=True)
    make_product(tea, "plain-one")
    response = client.get(reverse("home"))
    assert response.status_code == 200
    assert b"Featured" in response.content and b"Featured One" in response.content
    assert b"Newest" in response.content


@pytest.mark.django_db
def test_product_list_shows_only_active_products_in_active_categories(client, tea):
    make_product(tea, "visible", name="Visible Tea")
    make_product(tea, "hidden", name="Hidden Tea", is_active=False)
    old = make_category("Old", "old", is_active=False)
    make_product(old, "in-old-category", name="Old Category Tea")
    response = client.get(reverse("product_list"))
    assert b"Visible Tea" in response.content
    assert b"Hidden Tea" not in response.content
    assert b"Old Category Tea" not in response.content


@pytest.mark.django_db
def test_inactive_product_detail_is_not_found(client, tea):
    make_product(tea, "hidden", is_active=False)
    assert client.get(reverse("product_detail", args=["hidden"])).status_code == 404


@pytest.mark.django_db
def test_product_detail_shows_stock_state_and_no_purchase_button(client, tea):
    sold_out = make_product(tea, "sold-out", units=0)
    low = make_product(tea, "low", units=3)
    response = client.get(reverse("product_detail", args=[sold_out.slug]))
    assert b"Out of stock" in response.content
    assert b"Add to cart" not in response.content
    response = client.get(reverse("product_detail", args=[low.slug]))
    assert b"Only 3 left" in response.content


@pytest.mark.django_db
def test_product_card_shows_stock_badges(client, tea):
    make_product(tea, "in", name="In Stock One", units=20)
    make_product(tea, "out", name="Out One", units=0)
    response = client.get(reverse("product_list"))
    assert b"In stock" in response.content
    assert b"Out of stock" in response.content


@pytest.mark.django_db
def test_category_page_lists_only_that_category(client, tea):
    spices = make_category("Spices", "spices")
    make_product(tea, "green", name="Green Tea Leaf")
    make_product(spices, "clove", name="Clove Spice")
    response = client.get(reverse("category_detail", args=["spices"]))
    assert response.status_code == 200
    assert b"Clove Spice" in response.content
    assert b"Green Tea Leaf" not in response.content


@pytest.mark.django_db
def test_unknown_category_is_not_found(client):
    assert client.get(reverse("category_detail", args=["nope"])).status_code == 404


@pytest.mark.django_db
def test_category_filter_includes_products_from_child_categories(client):
    drinks = make_category("Drinks", "drinks")
    tea = make_category("Tea", "tea", parent=drinks)
    herbal = make_category("Herbal", "herbal", parent=tea)
    make_product(drinks, "soda", name="Soda")
    make_product(tea, "green", name="Green Tea")
    make_product(herbal, "chamomile", name="Chamomile")
    spices = make_category("Spices", "spices")
    make_product(spices, "clove", name="Clove Spice")

    response = client.get(reverse("category_detail", args=["drinks"]))
    assert b"Soda" in response.content
    assert b"Green Tea" in response.content
    assert b"Chamomile" in response.content
    assert b"Clove Spice" not in response.content

    response = client.get(reverse("product_list"), {"category": "tea"})
    assert b"Green Tea" in response.content
    assert b"Chamomile" in response.content
    assert b"Soda" not in response.content


@pytest.mark.django_db
def test_custom_404_page_is_used(client):
    response = client.get("/no-such-page/")
    assert response.status_code == 404
    assert b"Page not found" in response.content


@pytest.mark.django_db
def test_empty_state_when_no_products_match(client, tea):
    make_product(tea, "green", name="Green Tea Leaf")
    response = client.get(reverse("product_list"), {"q": "zzz-nothing"})
    assert response.status_code == 200
    assert b"No products match these filters" in response.content


@pytest.mark.django_db
def test_invalid_filter_value_shows_a_message_not_results(client, tea):
    make_product(tea, "green", name="Green Tea Leaf")
    response = client.get(reverse("product_list"), {"min_price": "abc"})
    assert response.status_code == 200
    assert b"Some filter values are not valid" in response.content
    assert b"Green Tea Leaf" not in response.content


@pytest.mark.django_db
def test_viewing_pages_never_changes_stock(client, tea):
    product = make_product(tea, "green", units=7)
    movements = StockMovement.objects.count()
    client.get(reverse("product_list"))
    client.get(reverse("product_detail", args=[product.slug]))
    client.get(reverse("home"))
    assert Product.objects.get(pk=product.pk).stock == 7
    assert StockMovement.objects.count() == movements


# ---- filters and pagination on the HTML list ----

@pytest.mark.django_db
def test_search_matches_name_description_and_sku(client, tea):
    make_product(tea, "by-name", name="Ceylon Gold")
    make_product(tea, "by-desc", name="Plain", description="Smoky ceylon notes")
    make_product(tea, "by-sku", name="Other", sku="ZX-999")
    for term, expected in [("ceylon", [b"Ceylon Gold", b"Plain"]), ("zx-999", [b"Other"])]:
        content = client.get(reverse("product_list"), {"q": term}).content
        for text in expected:
            assert text in content


@pytest.mark.django_db
def test_price_range_and_in_stock_filters(client, tea):
    make_product(tea, "cheap-in", name="Cheap In", price="50.00", units=3)
    make_product(tea, "mid-out", name="Mid Out", price="150.00", units=0)
    make_product(tea, "dear-in", name="Dear In", price="500.00", units=3)
    content = client.get(reverse("product_list"), {"min_price": "100", "max_price": "600"}).content
    assert b"Mid Out" in content and b"Dear In" in content and b"Cheap In" not in content
    content = client.get(reverse("product_list"), {"in_stock": "true"}).content
    assert b"Mid Out" not in content and b"Cheap In" in content


@pytest.mark.django_db
def test_sort_by_price_both_directions(client, tea):
    make_product(tea, "a", name="A Tea", price="300.00")
    make_product(tea, "b", name="B Tea", price="100.00")
    make_product(tea, "c", name="C Tea", price="200.00")
    asc = [p.name for p in client.get(reverse("product_list"), {"sort": "price_asc"}).context["page_obj"]]
    desc = [p.name for p in client.get(reverse("product_list"), {"sort": "price_desc"}).context["page_obj"]]
    assert asc == ["B Tea", "C Tea", "A Tea"]
    assert desc == ["A Tea", "C Tea", "B Tea"]


@pytest.mark.django_db
def test_pagination_is_twelve_per_page_and_keeps_filters(client, tea):
    for i in range(30):
        make_product(tea, f"item-{i:02d}", name=f"Item {i:02d}", price=str(10 + i))
    first = client.get(reverse("product_list"), {"sort": "price_asc", "q": "item"})
    assert len(first.context["page_obj"]) == 12
    assert first.context["page_obj"].paginator.num_pages == 3
    assert b"sort=price_asc" in first.content and b"page=2" in first.content
    last = client.get(reverse("product_list"), {"sort": "price_asc", "q": "item", "page": 3})
    assert len(last.context["page_obj"]) == 6


@pytest.mark.django_db
def test_product_list_query_count_stays_bounded(client, tea, django_assert_max_num_queries):
    for i in range(30):
        make_product(tea, f"bulk-{i:02d}", units=4)
    SiteSettings.load()  # first use creates the row; measure normal page loads only
    with django_assert_max_num_queries(8):
        response = client.get(reverse("product_list"))
    assert response.status_code == 200
