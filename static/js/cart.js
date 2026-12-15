/* Cart interactions: add to cart, quantity changes, removal and the cart
 * badge, all through fetch against /api/v1/cart/. No page reload. Also
 * polls each visible product's stock so the number on screen stays live. */
(function () {
  "use strict";

  var ENDPOINTS = window.CART_API || {
    cart: "/api/v1/cart/",
    items: "/api/v1/cart/items/",
  };
  var POLL_INTERVAL_MS = 20000;

  function csrfToken() {
    var field = document.querySelector("#csrf-form [name=csrfmiddlewaretoken]");
    return field ? field.value : "";
  }

  function request(url, options) {
    options = options || {};
    options.headers = Object.assign(
      { "Content-Type": "application/json", "X-CSRFToken": csrfToken() },
      options.headers || {}
    );
    return fetch(url, options).then(function (response) {
      return response.json().catch(function () {
        return {};
      }).then(function (data) {
        return { ok: response.ok, status: response.status, data: data };
      });
    });
  }

  function itemUrl(itemId) {
    return ENDPOINTS.items + itemId + "/";
  }

  function updateBadge(cart) {
    var badges = document.querySelectorAll("[data-cart-count]");
    var count = cart ? cart.item_count : 0;
    badges.forEach(function (badge) {
      badge.textContent = count;
    });
  }

  function refreshBadge() {
    request(ENDPOINTS.cart, { method: "GET" }).then(function (result) {
      if (result.ok) updateBadge(result.data);
    });
  }

  function updateStockDisplay(product) {
    if (!product) return;
    var labels = document.querySelectorAll('[data-stock-label="' + product.id + '"]');
    labels.forEach(function (label) {
      label.className = "stock stock-" + product.stock_status;
      label.textContent = stockLabelText(product);
    });
    var buttons = document.querySelectorAll('[data-add-to-cart][data-product-id="' + product.id + '"]');
    buttons.forEach(function (button) {
      button.disabled = product.stock_status === "out_of_stock";
    });
  }

  function stockLabelText(product) {
    if (product.stock_status === "out_of_stock") return "Out of stock";
    if (product.stock_status === "low_stock") return "Only " + product.units_left + " left";
    return "In stock";
  }

  function showMessage(element, text, isError) {
    if (!element) return;
    element.textContent = text;
    element.classList.toggle("error", Boolean(isError));
  }

  function addedProduct(cartData, productId) {
    var items = cartData.items || [];
    for (var i = 0; i < items.length; i += 1) {
      if (items[i].product.id === productId) return items[i].product;
    }
    return null;
  }

  function handleAddToCart(productId, quantity, messageEl) {
    return request(ENDPOINTS.items, {
      method: "POST",
      body: JSON.stringify({ product_id: productId, quantity: quantity }),
    }).then(function (result) {
      if (result.ok) {
        updateBadge(result.data);
        updateStockDisplay(addedProduct(result.data, productId));
        showMessage(messageEl, "Added to cart.", false);
      } else if (result.status === 409) {
        showMessage(messageEl, result.data.message || "That item is out of stock.", true);
        if (result.data.details && typeof result.data.details.available === "number") {
          updateStockDisplay({
            id: productId,
            stock_status: result.data.details.available > 0 ? "low_stock" : "out_of_stock",
            units_left: result.data.details.available,
          });
        }
      } else {
        showMessage(messageEl, "Something went wrong. Please try again.", true);
      }
      return result;
    });
  }

  function bindAddToCartButtons() {
    document.querySelectorAll("[data-add-to-cart]").forEach(function (button) {
      button.addEventListener("click", function () {
        var productId = Number(button.dataset.productId);
        var message = button.parentElement.querySelector("[data-add-to-cart-message]");
        button.disabled = true;
        handleAddToCart(productId, 1, message).then(function () {
          button.disabled = false;
        });
      });
    });

    document.querySelectorAll("[data-add-to-cart-form]").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        var productId = Number(form.dataset.productId);
        var quantity = Number(form.querySelector("input[name=quantity]").value) || 1;
        var message = document.querySelector("[data-add-to-cart-message]");
        handleAddToCart(productId, quantity, message);
      });
    });
  }

  // ---- cart page: quantity changes and removal ----

  function renderCartItem(item) {
    var quantityEl = document.querySelector('[data-cart-item-quantity="' + item.id + '"]');
    var totalEl = document.querySelector('[data-cart-item-total="' + item.id + '"]');
    if (quantityEl) quantityEl.textContent = item.quantity;
    if (totalEl) totalEl.textContent = money(item.line_total);
  }

  function money(amount) {
    var number = Number(amount);
    return "LKR " + number.toFixed(2).replace(/\d(?=(\d{3})+\.)/g, "$&,");
  }

  function renderCart(cart) {
    updateBadge(cart);
    var subtotalEl = document.querySelector("[data-cart-subtotal]");
    if (subtotalEl) subtotalEl.textContent = money(cart.subtotal);
    (cart.items || []).forEach(renderCartItem);
  }

  function removeRow(itemId) {
    var row = document.querySelector('[data-cart-item-row="' + itemId + '"]');
    if (row) row.remove();
  }

  function setItemQuantity(itemId, quantity, messageEl) {
    return request(itemUrl(itemId), {
      method: "PATCH",
      body: JSON.stringify({ quantity: quantity }),
    }).then(function (result) {
      if (result.ok) {
        renderCart(result.data);
      } else if (result.status === 409) {
        showMessage(messageEl, result.data.message, true);
      } else {
        showMessage(messageEl, "Could not update that item.", true);
      }
      return result;
    });
  }

  function removeItem(itemId, messageEl) {
    return request(itemUrl(itemId), { method: "DELETE" }).then(function (result) {
      if (result.ok || result.status === 204) {
        removeRow(itemId);
        refreshBadge();
      } else {
        showMessage(messageEl, "Could not remove that item.", true);
      }
      return result;
    });
  }

  function bindCartPage() {
    var message = document.querySelector("[data-cart-message]");

    document.querySelectorAll("[data-cart-increase]").forEach(function (button) {
      button.addEventListener("click", function () {
        var itemId = button.dataset.cartIncrease;
        var current = Number(document.querySelector('[data-cart-item-quantity="' + itemId + '"]').textContent);
        setItemQuantity(itemId, current + 1, message);
      });
    });

    document.querySelectorAll("[data-cart-decrease]").forEach(function (button) {
      button.addEventListener("click", function () {
        var itemId = button.dataset.cartDecrease;
        var current = Number(document.querySelector('[data-cart-item-quantity="' + itemId + '"]').textContent);
        if (current <= 1) {
          removeItem(itemId, message);
        } else {
          setItemQuantity(itemId, current - 1, message);
        }
      });
    });

    document.querySelectorAll("[data-cart-remove]").forEach(function (button) {
      button.addEventListener("click", function () {
        removeItem(button.dataset.cartRemove, message);
      });
    });
  }

  // ---- live stock polling ----

  function pollStock() {
    var slugs = Array.from(document.querySelectorAll("[data-product-slug]"))
      .map(function (el) {
        return el.dataset.productSlug;
      })
      .filter(function (slug, index, all) {
        return slug && all.indexOf(slug) === index;
      });
    slugs.forEach(function (slug) {
      fetch("/api/v1/products/" + slug + "/")
        .then(function (response) {
          return response.ok ? response.json() : null;
        })
        .then(function (product) {
          if (product) updateStockDisplay(product);
        })
        .catch(function () {
          /* A missed poll is harmless; the next one will catch up. */
        });
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    bindAddToCartButtons();
    if (document.querySelector("[data-cart-root]")) bindCartPage();
    refreshBadge();
    if (document.querySelectorAll("[data-product-slug]").length) {
      setInterval(pollStock, POLL_INTERVAL_MS);
    }
  });
})();
