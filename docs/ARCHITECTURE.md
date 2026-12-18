# Architecture

This describes the design approved in [ROADMAP.md](../ROADMAP.md).

**†** marks a design choice the owner has not separately confirmed.

## Overview

One Django project serves the storefront, the staff dashboard, Django admin and the REST API, using one database.

Each client shop gets its own installation of the **same code**: its own deployment, database, uploaded files, `.env` and `SiteSettings` row. This is not a multi-tenant system: one running site serves one shop, no model has a "shop" field, and the code is never copied or forked per client.

Runtime requests (this shows traffic, **not** Python imports):

```
Browser ────────────► web pages and /api/v1/ ──┐
Staff ──────────────► dashboard and admin ─────┼──► Django apps ──► database
MCP server (later) ─► /api/v1/ admin API ──────┤
PayHere ────────────► payment notify URL ──────┘
Django apps ────────► PayHere Retrieval API
```

SQLite is used for local development, PostgreSQL in CI and production.

## Django configuration (`config/`)

| File | Purpose |
|---|---|
| `settings/base.py` | Shared settings, reads `.env` with django-environ |
| `settings/dev.py` | Local development: debug, SQLite, console email |
| `settings/prod.py` | Production: debug off, PostgreSQL, SMTP email, HTTPS security |
| `urls.py` | Top-level routes, including `/api/v1/` |

## Store configuration

| Kind | Where | Examples |
|---|---|---|
| Secrets and server settings | `.env` | secret key, database, PayHere credentials, email server |
| Branding and shop options | `SiteSettings` model in `core` | name, logo, colours, currency |
| Delivery pricing (Phase 6) | `DeliveryZone` model and free-delivery threshold | fee per district |

`SITE_NAME` and `CURRENCY` in `.env` are only the starting defaults for `SiteSettings`.

## Applications and model ownership

| App | Owns | Responsibility |
|---|---|---|
| `core` | `SiteSettings`, `AuditLog` | Money helpers, shared model base, home page, staff dashboard |
| `accounts` | `User`, `ApiKey` (Phase 5) | Email-based login, logout, password reset, staff groups, API key authentication |
| `catalog` | `Category`, `Product`, `ProductImage` | Products, stock quantity, `stock.py` |
| `cart` | `Cart`, `CartItem` | Carts, cart reservations, cart merge |
| `orders` | `Address`, `Order`, `OrderItem`, `StockMovement`, `DeliveryZone` † (Phase 6) | Checkout, order lifecycle, order stock holds, delivery fees, confirmation email |
| `payments` | `Payment`, `PaymentNotification`, `PaymentLookup` (Phase 6) | PayHere checkout, webhook, Retrieval API, payment review, expiry of unpaid orders |
| `privacy` | `ConsentRecord` (Phase 6) | Consent, export, anonymisation, retention, privacy and terms pages |

`DeliveryZone` belongs to `orders` † because checkout needs it and `orders` may not import `payments`.

Each app keeps its own tests in `tests/`.

## Python import dependencies

`A → B` means module A **imports** module B. These are code imports, not request flow. The main edges are shown.

```
accounts.models, catalog.models   → core
cart.models                       → core
orders.models                     → core
catalog.stock                     → catalog.models, orders.models
cart.services                     → cart.models, catalog.stock
orders.services                   → orders.models, cart.services, catalog.stock
payments.services                 → payments.models, orders.services, core
privacy.consent                   → privacy.models
privacy.export, anonymisation     → privacy.models, orders.models (anonymisation also core.audit)
orders and accounts views         → privacy.consent
core.dashboard                    → services, selectors and forms of the other apps
```

Rules:

- **`core` foundation** (models, money helpers, base classes) imports no other app.
- **`core/dashboard/`** is a presentation layer that owns no models. It uses each app's `services.py` (changes), `selectors.py` (reads) and `forms.py`, not their models directly. Only `config/urls.py` imports it.
- Models point at other apps with string references (`"catalog.Product"`, `settings.AUTH_USER_MODEL`), not imports.
- `cart` never imports `orders` directly. It does reach `orders.models` through `catalog.stock`, which is safe because `orders.models` imports nothing from `cart` or `catalog`.
- `orders` never imports `payments`. `payments` calls `orders` services.
- `privacy.consent` imports only `privacy.models`, so `orders` and `accounts` can use it while `privacy.export` reads their data.
- `cart` learns about logins from Django's `user_logged_in` signal.

## Stock service

`apps/catalog/stock.py` is the **only** code that changes stock.

| Function | Purpose | Phase |
|---|---|---|
| Set initial stock | Stock for a newly created product | 1 |
| Reserve | Take units out of available stock | 1 |
| Release | Put units back | 1 |
| Adjust | Manual correction by staff | 5 |

`reserve` and `release` accept positive whole numbers only: not zero, negatives, fractions, booleans or text. Initial stock accepts zero or more.

`Product.stock` means **available** units. Each change and its `StockMovement` are written in one `transaction.atomic()` block:

1. Change stock with a single `UPDATE` using `F()`. Reserving also requires `stock__gte=quantity`.
2. If no row is updated, raise `InsufficientStock` and record nothing.
3. Create the `StockMovement`. If this fails, the stock change is rolled back.

When the caller already has a transaction open, these calls join it.

**Initial stock.** A product is created with zero stock, then the service sets the starting quantity and records it, all in the same transaction. A database constraint allows one initial movement per product. Django admin offers the quantity only on the "add product" form and shows stock as read-only afterwards. `seed_demo` sets it only for products it has just created. No public stock endpoint exists in Phase 1.

### Avoiding circular imports

| File | Imports | Never imports |
|---|---|---|
| `catalog/models.py` | `core` | `orders`, `stock.py` |
| `orders/models.py` | `core`; it refers to the product as `"catalog.Product"` | `catalog.models`, `stock.py` |
| `catalog/stock.py` | `catalog.models.Product`, `orders.models.StockMovement` | services, views |

`StockMovement` stays in `orders`, so `stock.py` is the one place where `catalog` depends on `orders`. Django loads every `models.py` first, and no `models.py` or `apps.py` imports `stock.py`, so there is no circular import. Migrations follow the model references: `orders` depends on `accounts` and `catalog`, `cart` depends on `catalog`, and `catalog` never depends on `orders`.

**Reading never changes stock.** Product pages, searches, stock polling and every `GET` request leave stock untouched.

## Stock-hold state

Holds are recorded explicitly † so that each is released or transferred exactly once. Fields are added by the phase that first uses them.

| Record | Fields † |
|---|---|
| `CartItem` (one per cart and product) | `quantity`; `hold_status`: HELD, RELEASED or TRANSFERRED; `expires_at` |
| `Order` | `stock_status`: HELD, COMMITTED or RELEASED; `placed_at`; `payment_due_at` (PayHere only); `cancel_reason`: CUSTOMER, STAFF or PAYMENT_EXPIRED |

| Event | Change |
|---|---|
| Add to cart | Reserve; item HELD, `expires_at` = now + 15 minutes |
| Change quantity | Reserve or release the difference |
| Cart activity | `expires_at` refreshed for all unexpired HELD items |
| Item removed, or expired hold cleaned up | HELD → RELEASED; stock released once |
| Checkout | Item HELD → TRANSFERRED; no stock change |
| COD order placed | Order stock COMMITTED; no payment timeout |
| PayHere order placed | Order stock HELD; `payment_due_at` = `placed_at` + 30 minutes, never refreshed |
| Payment confirmed | HELD → COMMITTED; no stock change |
| Cancellation or payment expiry | HELD or COMMITTED → RELEASED; stock released once |
| Shop Manager restores an expired order | RELEASED → COMMITTED; stock reserved again |

**Cart activity** † means a `POST` that adds, changes or removes an item or starts checkout, or logging in with a cart. Viewing the cart and stock polling are not activity and refresh nothing.

**Expired holds cannot be refreshed.** A hold is valid only while `expires_at` is later than now, whether or not cleanup has run. Adding that product again releases the old hold and makes a new reservation.

## Concurrency

Every operation on a hold opens a transaction, locks the row with `select_for_update()`, re-checks its state **and time**, and only then acts. A second request finds the state already changed and does nothing.

### Lock order

All code takes locks in this order, skipping what it does not need:

1. `Cart` rows, by ascending ID
2. `Order` row
3. `CartItem` rows, by ascending ID
4. `Payment` and `PaymentNotification` rows
5. `Product` rows, by ascending product ID

Every multi-product operation (checkout, cart merge, cancellation, expiry, restoration) updates products in ascending ID order to reduce deadlocks.

### Races †

| Race | Outcome |
|---|---|
| Cart refresh and expiry | Refresh succeeds only if the hold is still valid under lock; otherwise it must be reserved again |
| Checkout finds an expired item | Release it and reserve again in the same transaction. If any item cannot be reserved, nothing changes, no order is created and the customer is told which |
| Cleanup and checkout | Both lock the cart first; the second sees the new state |
| Checkout submitted twice | The second finds the items TRANSFERRED and creates no order |
| Two releases of one hold | Only the first finds it held |
| Cancellation and payment confirmation | Both lock the order. A payment processed after cancellation is flagged for review |
| Webhook and order expiry | See "Webhook receipt and expiry" |

### Database limitation

**PostgreSQL is the authority for concurrency and row-locking tests.** SQLite ignores `select_for_update()`, so it gives no equivalent concurrency guarantee and cannot validate race conditions. Those tests are skipped on SQLite and run in CI on PostgreSQL †.

## Expiry and cleanup

A hold **expires logically** at its timestamp. Its stock is **physically released** when a cleanup command next runs, so release is not instantaneous.

| Command | App | Releases | Added |
|---|---|---|---|
| `release_expired_reservations` | `cart` | Expired cart holds (15 minutes) | Phase 3 |
| `expire_unpaid_orders` † | `payments` | Unpaid PayHere orders (30 minutes, after a short safety margin) | Phase 6 |
| `anonymise_guest_data` † | `privacy` | Not stock: anonymises old guest data (see "Privacy (Phase 6 part B)"). Daily is enough | Phase 6 |

- In development and tests the commands are run by hand or called directly; nothing schedules them before Phase 7.
- In production, run both **every minute** †, or at the shortest interval the host offers, and document that delay.
- Both are idempotent. Each cart or order is handled in its own transaction, so one failure does not stop the rest.
- A failed or missed run needs no repair: the next run picks up everything overdue.

## Guest cart merge (Phase 3)

The guest cart's ID is stored in the session **data**, not found by session key, because Django changes the key at login. (Django discards session data if a different user was signed in, which correctly drops that cart.) On login, in one transaction:

1. Lock both carts by ascending ID, then their items.
2. Work through products in ascending ID order. Release any expired hold first.
3. Units still held in either cart move to the account item and are **not reserved again**. Duplicate products have their quantities added.
4. Units no longer held are reserved again, only up to what is available. The customer is told about every reduced or unavailable item; the cart never claims stock it does not hold.
5. All held items get a new 15-minute expiry, because logging in is cart activity.
6. Every processed guest item is marked TRANSFERRED and the guest cart ID is removed from the session.

Running the merge twice changes nothing, since no guest item is still waiting.

## Order and payment state

Order status, payment status and stock status are **separate**. Cancelling an order does not mean its payment was refunded.

| Field | Values |
|---|---|
| `Order.status` | PENDING, PROCESSING, SHIPPED, DELIVERED, CANCELLED |
| `Order.payment_method` | COD, PAYHERE |
| `Order.payment_status` † | UNPAID, PAID, CHARGED_BACK |
| `Order.stock_status` † | HELD, COMMITTED, RELEASED |
| `Payment.status` † | Mirrors PayHere: pending, success, cancelled, failed, chargeback |
| `Payment.review_status` † | NOT_REQUIRED, FLAGGED, RESOLVED |

### Valid combinations †

| Method | Order status | Payment status | Stock | Meaning |
|---|---|---|---|---|
| COD | PENDING, PROCESSING, SHIPPED or DELIVERED | UNPAID (see open question 3) | COMMITTED | Placed, to be paid on delivery |
| COD | CANCELLED | UNPAID | RELEASED | Cancelled |
| PayHere | PENDING | UNPAID | HELD | Awaiting payment |
| PayHere | PENDING, PROCESSING, SHIPPED or DELIVERED | PAID | COMMITTED | Paid |
| PayHere | CANCELLED | UNPAID | RELEASED | Expired or cancelled unpaid |
| PayHere | CANCELLED | PAID | RELEASED | Cancelled after payment; refund **not** implied |
| PayHere | any of the above with a payment | CHARGED_BACK | unchanged | Chargeback, flagged |

Every other combination is invalid, for example PAID with HELD stock, an unpaid PayHere order in PROCESSING, or a CANCELLED order still holding stock. The services enforce this, backed by database constraints where practical.

### Valid transitions

| From → to | Who | Condition |
|---|---|---|
| PENDING → PROCESSING | Staff users | COD, or PayHere that is PAID |
| PROCESSING → SHIPPED | Staff users | |
| SHIPPED → DELIVERED | Staff users | |
| PENDING → CANCELLED | Customer (own order), staff users, or payment expiry † | Customer: PENDING only. Expiry: unpaid PayHere only |
| PROCESSING → CANCELLED | Staff users | |
| CANCELLED → PENDING | Shop Manager | Only an order cancelled by payment expiry, with verified payment and all stock available |

SHIPPED and DELIVERED orders cannot be cancelled. Nothing moves out of DELIVERED.

A failed or cancelled payment attempt leaves the order PENDING and its stock held, so the customer can retry until the deadline †. A paid order stays PENDING until staff process it †.

## Cancellation

- Customers may cancel their own orders only while PENDING.
- Staff may cancel orders while PENDING or PROCESSING.
- Stock returns exactly once.
- No refund is ever made automatically.
- **A paid order that is cancelled** (confirmed 18 December 2026) keeps `payment_status` PAID, releases its stock, and its confirming payment is flagged for Shop Manager review (`PAID_ORDER_CANCELLED`). Refunds are arranged by hand outside the app; the Shop Manager records the decision.
- Orders may not import payments, so `cancel_locked_order` sends the `order_cancelling` signal inside the cancelling transaction, after the Order row is locked and before any Product row is locked; the payments app's receiver flags the payment. Customer cancellation, staff cancellation and payment expiry all go through `cancel_locked_order`, so stock is released by one code path.

## Checkout and order placement (Phase 4)

### Order lifecycle (plain text)

```
                 place_order                 staff            staff            staff
   (cart) ─────────────────────► PENDING ─────────► PROCESSING ────► SHIPPED ────► DELIVERED
                                    │  │                │
                     customer /    │  │   staff         │
                     payment expiry│  └──────────────────┘
                     (CANCEL) ◄────┘        (CANCEL)
                                    │
                        Shop Manager restores
                        (payment-expiry cancels only,
                         verified payment, stock re-reserved)
                                    ▲
                                CANCELLED
```

SHIPPED and DELIVERED are terminal in this phase (no cancel, no restore). The
`CANCELLED → PENDING` restore path is Phase 6 (payment review); Phase 4 only
ever reaches CANCELLED from PENDING, by the customer.

### Checkout (`apps.orders.services.place_order`)

1. Lock order, exactly the sequence in "Lock order" above: the `Cart` row,
   then its `CartItem` rows ascending by id (`apps.cart.services.lock_cart_and_items`,
   shared with the cart app so both follow one lock path on the same cart),
   then the `Product` rows ascending by id. No `Order` row exists yet to lock.
2. An empty cart (nothing left to check out, including a cart already
   checked out by a concurrent request) aborts with `EmptyCart`; no order,
   no stock change.
3. For each item, still following "Checkout finds an expired item" above:
   a still-valid HELD item is transferred as-is (its stock stays reserved,
   never touched again). An item whose hold has expired is released and
   reserved again for the same quantity, in the same transaction, which
   cannot fail while this checkout holds the product's row lock; the
   `ItemsUnavailable` path stays in place for correctness if that ever
   changes, and the customer is told which items it affects.
4. Any `ItemsUnavailable` aborts the whole transaction: nothing is written,
   including the release/reserve pair above, and no order is created.
5. Otherwise: work out the delivery fee (see "Delivery fees"; an inactive
   district aborts with `DeliveryUnavailable` and nothing is written), then
   create the `Order` (COD: stock COMMITTED, no payment timeout; PayHere:
   stock HELD, `payment_due_at` = `placed_at` + 30 minutes), copy each line into `OrderItem`, mark the transferred
   `CartItem` rows TRANSFERRED and delete them, and queue the confirmation
   email with `transaction.on_commit` so a mail failure can never undo the
   order. A PayHere order's confirmation email is sent only when payment is
   confirmed (or the Shop Manager restores it).

### Delivery fees (Phase 6)

- `DeliveryZone` (in `orders`): one row per district, all 25 created by a data migration with example fees (Colombo 300, Gampaha and Kalutara 350, others 450, in the shop currency). Change them in Django admin; rows are never added or deleted there.
- An inactive zone means no delivery to that district: checkout refuses it and nothing is written.
- `SiteSettings.free_delivery_threshold`: when set, a subtotal **at or above** it has free delivery. Empty means never free.
- The fee is computed on the server at checkout and copied onto the order (`delivery_fee`, `total` = subtotal + fee); a later fee change never alters an existing order. The checkout page shows a live estimate from a fee table; the server's figure is the one charged.
- Unpaid PayHere orders are not counted in the daily sales figures.

### Cancellation (`apps.orders.services.cancel_order`)

1. Lock the `Order` row, then the `Product` rows of its items, ascending by
   id (lock order again, skipping the cart and payment steps this call has
   none of).
2. Re-check status **under the lock**: only PENDING may be cancelled. A
   second concurrent cancel finds it already CANCELLED and is refused, so
   stock is released exactly once.
3. Release each item's stock, set `status=CANCELLED`,
   `cancel_reason=CUSTOMER`, `stock_status=RELEASED`.

### Guest confirmation page

The order number is kept in the placing session (`request.session`) after
checkout, and never removed, so a refresh still works for that same
session. It is never looked up by number alone: a request is shown the page
only if it is the logged-in owner, or the session that placed it. Anyone
else — including a guest who closed that session — uses the separate
order-number-plus-email lookup page instead.

## PayHere

### Confirmed payment rules

**A valid, signature-verified notification is eligible to confirm an order only if:**
- `status_code` is exactly `2`.
- It was received before `payment_due_at`, judged by the server's own receipt time.
- Merchant, order, amount and currency match.
- The payment has not already been processed.
- The order is PENDING, unpaid and its stock HELD.

Pending, cancelled, failed and chargeback statuses never confirm an order, and a chargeback is never treated as a new payment.

A signed success notification received in time is accepted as evidence of a successful payment. It does not establish the exact completion time. **Arrival time alone is never used as proof that a payment was completed late.** Any date value sent with a request is ignored for this purpose.

**After the deadline:**
- A payment first discovered after the deadline is flagged for staff review and confirms nothing.
- An expired order is **never restored automatically**.
- A refund is **never issued automatically**.

### Webhook receipt and expiry

Receiving and processing are separate steps, so a processing delay cannot make an on-time notification late. `PaymentNotification` † stores order, `payment_id`, status code, amount, currency, `received_at`, `processed_at`, outcome and delivery count.

**1. Receipt** (in the webhook request)
1. Take `received_at` from the server clock as the first action.
2. Verify the signature and check the merchant and order. If either fails, reject and log; store and change nothing.
3. Insert the notification in its own short transaction and commit it. It is unique on `payment_id` and status code: a repeat only increases the delivery count and keeps the **first** `received_at`.
4. Once it is committed, answer `200` even if processing then fails †.

The webhook view must not run inside a request-wide transaction (`ATOMIC_REQUESTS` stays off), or step 3 would not be saved before processing.

**2. Processing** (immediately afterwards, in a second transaction)
1. Lock the order, then the payment and notification.
2. Stop if `processed_at` is set.
3. Compare `received_at`, never the current time, with `payment_due_at`.
4. Apply the outcome, set `processed_at` and commit, all together.

| Notification | Outcome |
|---|---|
| Success, in time, order still awaiting payment | Confirm: PAID, stock COMMITTED |
| Success, after the deadline | Flag for review; confirm nothing |
| Success, order cancelled by a customer or staff | Flag for review |
| Success, second payment for a paid order | Flag for review and possible refund |
| Wrong amount or currency | Record and flag †; never confirm |
| Pending, cancelled or failed | Record only |
| Chargeback | Update the payment, set CHARGED_BACK and flag † |

If processing crashes, the stored notification stays unprocessed. The expiry command, or a repeat from PayHere, processes it later with the original `received_at`.

**3. Expiry** (`expire_unpaid_orders`)
1. Process any stored, unprocessed notifications.
2. Select PayHere orders still awaiting payment where now is at least `payment_due_at` plus a **60-second safety margin** †.
3. For each, in one transaction, lock the order and check again. If an in-time success notification is waiting, process it first. Unless that confirms the order, cancel it (PAYMENT_EXPIRED) and release the stock. If processing raises an error, keep the stock held and report the error for the next run.
4. **After all releases are committed**, look the expired orders up with the Retrieval API, outside any transaction, with a short timeout. Record and flag any successful payment found.

**Why the safety margin.** A notification can arrive just before the deadline and still be saving when the command runs. The production web server must end any request after at most 30 seconds †, so by 60 seconds every on-time notification is either saved or its request has failed. The margin delays only the physical release; the 30-minute deadline does not change. It assumes the web server and the command use synchronised clocks.

If that assumption is ever broken and an in-time notification meets an already expired order, it is flagged as **received in time**, not as late, for the Shop Manager. Nothing is restored automatically.

A failed or slow lookup cannot delay a release, because every release happens first. Lookups respect the rate limit and a lookup result never confirms or restores an order. The schedule must let a new run start even if an earlier one is still looking up payments †. Each expired order is looked up once †: a failed or interrupted lookup is logged, not retried.

`payment_id` is not part of the signature (see below), so it identifies a record but is not proof on its own. The Shop Manager verifies an extra payment in PayHere before arranging a refund.

### Payment review (Phase 6)

| Action | Shop Manager | Staff |
|---|---|---|
| View flagged cases, order, payment details and review status | Yes | Yes |
| Restore an expired order | Yes | No |
| Decide that a refund should be arranged | Yes | No |
| Record the final decision | Yes | No |

To restore an order, the Shop Manager must first verify the payment. The system then locks the order and reserves **every** item again in a nested transaction. If any item is unavailable, nothing is reserved, the order stays cancelled and the case stays flagged. Only orders cancelled by payment expiry can be restored.

Refunds are arranged by a person outside this application; the dashboard records the decision. Every privileged decision is written to `AuditLog` with who, what, when and a note. These checks are enforced in the service layer, not only by hiding buttons, and the admin API offers no restore or refund action †.

### Documentation findings

From the official [Checkout API](https://support.payhere.lk/api-&-mobile-sdk/checkout-api) and [Retrieval API](https://support.payhere.lk/api-&-mobile-sdk/retrieval-api) pages, read on 14 December 2026 and **re-read on 18 December 2026** (both pages last updated 4 September 2026) before implementing part A. **Not yet verified against the live sandbox** (needs a public HTTPS address).

**Implemented from the pages (part A)**
- Checkout form: `POST` to `https://sandbox.payhere.lk/pay/checkout` (live `https://www.payhere.lk/pay/checkout`; without `www` PayHere answers PH-0022). Required fields: `merchant_id`, `return_url`, `cancel_url`, `notify_url`, `first_name`, `last_name`, `email`, `phone`, `address`, `city`, `country`, `order_id`, `items`, `currency`, `amount`, `hash`. Currencies: LKR and USD only, so PayHere is offered only when the shop currency is one of them and the merchant ID and secret are set.
- `hash = UPPER(md5(merchant_id + order_id + amount + currency + UPPER(md5(merchant_secret))))`, amount with two decimals and no thousands separator. Built only on the server (`apps/payments/payhere.py`).
- `md5sig = UPPER(md5(merchant_id + order_id + payhere_amount + payhere_currency + status_code + UPPER(md5(merchant_secret))))`, compared in constant time against the exact posted strings.
- PayHere sends **no payment status** to `return_url`: the return page only shows what the database says.
- `notify_url`, `return_url` and `cancel_url` are built from `SITE_URL` in `.env`.
- Retrieval API: `POST /merchant/v1/oauth/token` (Basic `Base64(AppID:AppSecret)`, `grant_type=client_credentials`), then `GET /merchant/v1/payment/search?order_id=...` with the Bearer token. Implemented with the standard library (`apps/payments/retrieval.py`), 10-second timeout, at most one request per 0.6 seconds. Skipped when the App ID or Secret is empty; a failed lookup is recorded in `PaymentLookup` and never retried.

**Earlier findings, still true**

**Checkout and webhook**
- The notification is an `application/x-www-form-urlencoded` POST.
- Status codes: `2` success, `0` pending, `-1` cancelled, `-2` failed, `-3` chargeback.
- It is verified with `md5sig`, built from the merchant ID, order ID, amount, currency, status code and hashed merchant secret. `payment_id` and any time value are not covered by it.
- It carries no payment completion timestamp.
- Webhook retry frequency and delivery guarantees are not documented.
- No payment-session expiry parameter is documented.

**Retrieval API**
- Returns details of successful payments by order ID. A payment counts as successful only while its status is received, not refunded or charged back †.
- `data[*].date` exists, with the example format `YYYY-MM-DD HH:MM:SS`. Its timezone is not specified and it is not guaranteed to be the completion time. It is not used as proof without sandbox verification.
- One order ID may return several successful payments.
- Top-level `-1` means no records found. `-2` is ambiguous: the page describes it inconsistently.
- Uses OAuth: App ID and App Secret are exchanged for a Bearer access token. The example token lifetime is 599 seconds; do not assume a fixed value.
- Has Sandbox and Live endpoints.
- Live access requires PayHere to whitelist the server's IP address.
- The live rate limit is 20 requests in 10 seconds.

### Testing webhooks locally

PayHere cannot reach `127.0.0.1`. Use a public HTTPS development tunnel or a staging deployment, set `SITE_URL` to that address (the notify URL is built from it) and add its host to `DJANGO_ALLOWED_HOSTS`. Choose the tunnel tool when Phase 6 starts and check its current terms. Automated tests never call PayHere.

## REST API

- Versioned under `/api/v1/`; breaking changes need a new version.
- Each app holds its own serializers and API views and shares rules with the web pages through services.
- No delete endpoints for products or orders.
- OpenAPI schema and docs are generated by drf-spectacular.

| API | Phase | Authentication | Allowed |
|---|---|---|---|
| Schema | 1 | None † | Read the schema |
| Products and Swagger UI | 2 | None | Public, read-only, active products only. Swagger UI at `/api/v1/docs/` |
| Cart | 3 | Django session, guests included | Only the caller's own cart |
| Customer orders | 4 | Django session, signed in † | Only the caller's own orders |
| Admin | 5 | API key only | Actions allowed by the key's scopes |

Guest order lookup is a web form (order number and email), not part of the customer API †. Both values must match, and failures give the same message so that order numbers cannot be probed.

API keys are stored hashed †, scoped and revocable †. Every write made with a key is recorded in the audit log.

### API key scopes

| Scope | Allows |
|---|---|
| `orders:read` | `GET /api/v1/admin/orders/` |
| `orders:write` | `PATCH /api/v1/admin/orders/<order_number>/status/` |
| `products:read` | Reserved for a future read endpoint; no admin product list exists yet |
| `products:write` | `PATCH /api/v1/admin/products/<slug>/` (price, `is_active`) |
| `stock:write` | `POST /api/v1/admin/products/<slug>/stock-adjustments/` |
| `reports:read` | `GET /api/v1/admin/reports/daily-sales/`, `GET /api/v1/admin/reports/low-stock/` |

A key carries a JSON list of these scopes, set when it is created from `/manage/api-keys/` (Shop Manager only). Each admin endpoint checks for exactly the scope it needs; a key missing that scope gets a plain `403`, in the same shape as every other API error. The raw key is shown once, at creation, then discarded; only its SHA-256 hash and an 8-character prefix (for telling keys apart in a list) are stored. A revoked or inactive key fails authentication outright (`401`), before any scope is even considered.

## CSRF and request authentication

| Request | Protection |
|---|---|
| Browser with a session cookie, unsafe method | CSRF token required. This includes **guest** cart requests: DRF's session authentication checks CSRF only for signed-in users, so guest endpoints must enforce it explicitly |
| API key | The key is the authentication. These endpoints do not accept session cookies |
| PayHere webhook | No browser session is involved. It is exempt from the CSRF token check and authenticated by verifying the PayHere signature |

## Staff dashboard and roles

Exactly two staff groups exist. The owner has confirmed this matrix:

| Area | Shop Manager | Staff |
|---|---|---|
| Orders: view, update status, cancel PENDING or PROCESSING | Yes | Yes |
| Stock: view levels and make manual adjustments (Phase 5) | Yes | Yes |
| Payment review: view flagged cases | Yes | Yes |
| Payment review: restore an expired order, decide a refund, record the final decision | Yes | No |
| Products and categories: create, edit, deactivate | Yes | No |
| Customer accounts: edit or anonymise | Yes | No |
| Site settings, including guest-data retention | Yes | No |
| API keys and staff groups | Yes | No |

Shop Manager has everything. Staff have orders and stock only, plus view-only access to flagged payments. Every privileged action is audit logged.

Staff see product details only through stock levels, so the dashboard shows stock without allowing product edits.

## Email

Development prints email to the console †. Production sends through SMTP using `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` and `DEFAULT_FROM_EMAIL`. An email failure must not undo a placed order †.

## Data rules

- **Money:** `Decimal` and `DecimalField` only, never float. Currency comes from store settings (default LKR).
- **Order history:** order items copy the product name and price, so later edits do not change past orders.
- **Shipping address:** an order keeps its own copy of the shipping address, so later edits to a saved address do not change it.
- **No deletion:** products are deactivated and orders cancelled.

## Templates and static files

- `templates/`: server-rendered pages sharing one base layout.
- `static/`: plain CSS and small vanilla JS modules. No build step.
- Shop colours are passed to CSS as variables.
- Uploaded files (`media/`) are not committed to Git.

## Privacy and security

- Privacy features live in their own app. The supplied privacy text is a **template, not legal advice**; each shop must check it with a qualified person.
- Secrets come only from `.env` or the server environment.
- Customers can only access their own orders and data.
- **Guest-data retention:** the period in days is `SiteSettings.guest_data_retention_days`, set per shop. The retention command does nothing until it is set.

### Privacy (Phase 6 part B)

| Module | Imports | Does |
|---|---|---|
| `privacy.consent` | `privacy.models` only | `POLICY_VERSION`, `record_consent()`, banner cookie checks. Used by the accounts and orders views |
| `privacy.export` | `privacy.models`, `orders.models` | "Download my data" JSON |
| `privacy.anonymisation` | `privacy.models`, `orders.models`, `core.audit` | "Delete my account" and guest-data retention |
| `privacy.views` | the three above | Pages, banner, download, delete |

A test checks the `privacy.consent` import rule.

- **`ConsentRecord`:** subject (user, guest email or session key), purpose (`PRIVACY_POLICY`, `OPTIONAL_COOKIES`), granted, policy version, source (registration, checkout, banner) and time. Append-only. Registration and web checkout require the privacy checkbox and record it; checkout records it only after the order exists. The customer order API (signed-in only, already consented at registration) is unchanged †.
- **Banner:** a plain form, no JavaScript. The answer is recorded and kept in a `privacy_consent` cookie (`<version>:1|0`, one year); a new `POLICY_VERSION` shows the banner again. The template sets **no optional cookies**; future analytics must check `has_optional_cookie_consent()`.
- **Export:** only rows linked to the signed-in account: profile, addresses, orders with items and payments (staff review notes left out), consent records. Money as strings. Guest orders with the same email are excluded †, since an email alone does not prove identity. Read through reverse relations, so `privacy` imports nothing from `payments`.
- **Delete my account:** confirmed by password. Refused for staff accounts and while any order is PENDING, PROCESSING or SHIPPED † (that order still needs the address). Otherwise, in one transaction: order shipping name, phone, street and city replaced (district, items, prices and totals kept), saved addresses deleted, consent records keep only purpose/decision/version/time, and the user row is kept (orders still point at it) with email `deleted-user-<id>@anonymised.invalid`, no name, an unusable password and `is_active` off. Audit logged as `customer #<id>`, never by email. The cart is left; its holds expire normally †.
- **Retention:** `anonymise_guest_data` anonymises guest orders that are DELIVERED or CANCELLED and older than the retention days the same way, with guest email `guest-order-<id>@anonymised.invalid` (an order must keep a user or a guest email), and clears guest emails and session keys on old consent records. Idempotent.

## Future MCP integration

A separate MCP server, in its own follow-up project, will call `/api/v1/` with a scoped API key. It is read-only by default, asks for confirmation before price changes above 20% and has no delete tools. It gets no direct database access, so permissions, stock rules and audit logging always apply.
