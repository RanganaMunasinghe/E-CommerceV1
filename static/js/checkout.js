// Live delivery-fee estimate on the checkout page. Display only: the server
// works out the real fee when the order is placed. Amounts are handled in
// whole cents so no floating-point rounding can show a wrong total.
(function () {
  "use strict";
  var feesElement = document.getElementById("delivery-fees");
  var district = document.getElementById("id_district");
  var feeOut = document.querySelector("[data-delivery-fee]");
  var totalOut = document.querySelector("[data-order-total]");
  if (!feesElement || !district || !feeOut || !totalOut || !window.CHECKOUT) return;

  var fees = JSON.parse(feesElement.textContent);
  var config = window.CHECKOUT;

  function toCents(text) {
    var parts = String(text).split(".");
    return parseInt(parts[0], 10) * 100 + parseInt((parts[1] || "0").padEnd(2, "0").slice(0, 2), 10);
  }

  function format(cents) {
    var whole = Math.floor(cents / 100).toString().replace(/\B(?=(\d{3})+(?!\d))/g, ",");
    return config.currency + " " + whole + "." + String(cents % 100).padStart(2, "0");
  }

  function update() {
    var subtotal = toCents(config.subtotal);
    if (config.free) {
      feeOut.textContent = "Free";
      totalOut.textContent = format(subtotal);
      return;
    }
    var fee = fees[district.value];
    if (fee === undefined) {
      feeOut.textContent = "not available to this district";
      totalOut.textContent = "—";
      return;
    }
    feeOut.textContent = format(toCents(fee));
    totalOut.textContent = format(subtotal + toCents(fee));
  }

  district.addEventListener("change", update);
  update();
})();
