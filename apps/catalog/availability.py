"""How a product's stock is shown to customers. Read-only: changes go through stock.py."""


def availability(product, low_stock_threshold):
    """Return the stock state and the wording shown for it.

    'Only N left' is shown when stock is at or below the shop's low-stock threshold.
    """
    if product.stock <= 0:
        return {"state": "out_of_stock", "label": "Out of stock", "units_left": None}
    if product.stock <= low_stock_threshold:
        return {"state": "low_stock", "label": f"Only {product.stock} left", "units_left": product.stock}
    return {"state": "in_stock", "label": "In stock", "units_left": None}
