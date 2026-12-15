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
  //
  // Every mutation re-renders the whole cart area from the cart the API
  // just returned, so the subtotal and the empty state are always in sync
  // with the server, including when the last item is removed or reduced to
  // zero. Click handling is delegated to the (never replaced) root element,
  // so it keeps working after the rows underneath it are rebuilt.

  function money(amount, currency) {
    var number = Number(amount);
    var formatted = number.toFixed(2).replace(/\d(?=(\d{3})+\.)/g, "$&,");
    return currency ? currency + " " + formatted : formatted;
  }

  function escapeHtml(text) {
    var div = document.createElement("div");
    div.textContent = text == null ? "" : String(text);
    return div.innerHTML;
  }

  function cartItemRowHtml(item, currency) {
    var productUrl = "/products/" + encodeURIComponent(item.product.slug) + "/";
    return (
      '<tr data-cart-item-row="' + item.id + '">' +
      '<td><a href="' + productUrl + '">' + escapeHtml(item.product.name) + "</a></td>" +
      "<td>" + money(item.product.price, currency) + "</td>" +
      "<td>" +
      '<button type="button" class="qty-button" data-cart-decrease="' + item.id + '" aria-label="Decrease quantity">-</button> ' +
      '<span data-cart-item-quantity="' + item.id + '">' + item.quantity + "</span> " +
      '<button type="button" class="qty-button" data-cart-increase="' + item.id + '" aria-label="Increase quantity">+</button>' +
      "</td>" +
      '<td data-cart-item-total="' + item.id + '">' + money(item.line_total, currency) + "</td>" +
      '<td><button type="button" class="button remove" data-cart-remove="' + item.id + '">Remove</button></td>' +
      "</tr>"
    );
  }

  function emptyCartHtml() {
    var productsUrl = (window.CART_API && window.CART_API.products) || "/products/";
    return (
      '<div class="empty" data-cart-empty>' +
      "<p>Your cart is empty.</p>" +
      '<p><a href="' + productsUrl + '">Browse products</a> to add something.</p>' +
      "</div>"
    );
  }

  function renderCartPage(cart) {
    updateBadge(cart);
    var root = document.querySelector("[data-cart-root]");
    if (!root) return;
    var items = cart.items || [];
    var body;
    if (items.length === 0) {
      body = emptyCartHtml();
    } else {
      var rows = items.map(function (item) {
        return cartItemRowHtml(item, cart.currency);
      }).join("");
      body =
        '<table class="cart-table" data-cart-table>' +
        "<thead><tr><th>Product</th><th>Price</th><th>Quantity</th><th>Line total</th><th></th></tr></thead>" +
        '<tbody data-cart-items>' + rows + "</tbody>" +
        "</table>" +
        '<p class="cart-subtotal">Subtotal: <span data-cart-subtotal>' + money(cart.subtotal, cart.currency) + "</span></p>";
    }
    root.innerHTML = body + '<p class="cart-message" data-cart-message aria-live="polite"></p>';
  }

  function cartPageMessage() {
    return document.querySelector("[data-cart-root] [data-cart-message]");
  }

  function setItemQuantity(itemId, quantity) {
    return request(itemUrl(itemId), {
      method: "PATCH",
      body: JSON.stringify({ quantity: quantity }),
    }).then(function (result) {
      if (result.ok) {
        renderCartPage(result.data);
      } else if (result.status === 409) {
        showMessage(cartPageMessage(), result.data.message, true);
      } else {
        showMessage(cartPageMessage(), "Could not update that item.", true);
      }
      return result;
    });
  }

  function removeItem(itemId) {
    return request(itemUrl(itemId), { method: "DELETE" }).then(function (result) {
      if (result.ok) {
        renderCartPage(result.data);
      } else {
        showMessage(cartPageMessage(), "Could not remove that item.", true);
      }
      return result;
    });
  }

  function bindCartPage() {
    var root = document.querySelector("[data-cart-root]");
    if (!root) return;

    root.addEventListener("click", function (event) {
      var increase = event.target.closest("[data-cart-increase]");
      var decrease = event.target.closest("[data-cart-decrease]");
      var remove = event.target.closest("[data-cart-remove]");

      if (increase) {
        var itemId = increase.dataset.cartIncrease;
        var current = Number(root.querySelector('[data-cart-item-quantity="' + itemId + '"]').textContent);
        setItemQuantity(itemId, current + 1);
      } else if (decrease) {
        var decreaseId = decrease.dataset.cartDecrease;
        var decreaseCurrent = Number(root.querySelector('[data-cart-item-quantity="' + decreaseId + '"]').textContent);
        if (decreaseCurrent <= 1) {
          removeItem(decreaseId);
        } else {
          setItemQuantity(decreaseId, decreaseCurrent - 1);
        }
      } else if (remove) {
        removeItem(remove.dataset.cartRemove);
      }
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
