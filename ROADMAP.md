# Roadmap

Seven development phases, then MCP as a separate follow-up project. One phase per session. Do not start a later phase early.

**Roadmap status: APPROVED** by the project owner on 14 December 2026.

Decisions confirmed by the owner are stated without a mark. **†** marks a design choice the owner has not separately confirmed. Design details are in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

| Phase | Name | Branch | Status |
|---|---|---|---|
| 1 | Foundation | `phase-1-foundation` | **Merged** to `main`, tagged `phase-1` |
| 2 | Catalog | `phase-2-catalog` | **Merged** to `main`, tagged `phase-2` |
| 3 | Cart and Stock | `phase-3-cart-stock` | **Merged** to `main`, tagged `phase-3` |
| 4 | Accounts and Orders | `phase-4-accounts-orders` | **Merged** to `main`, tagged `phase-4` |
| 5 | Admin Dashboard and API Keys | `phase-5-dashboard-api` | **Merged** to `main`, tagged `phase-5` |
| 6 | PayHere, PDPA and Hardening | `phase-6a-payments` (part A), then parts B and C | Part A **merged** to `main`, tagged `phase-6a`; part B (privacy) **merged** to `main`, tagged `phase-6b`; part C (security) **merged** to `main`, tagged `phase-6c` |
| 7 | Testing, Deployment and Documentation | `phase-7-release` | Not started |

## Client architecture

One shared codebase, configured per client. Each client has its own installation: deployment, database, uploaded files, `.env` and `SiteSettings`. This is **not** multi-tenant, and the code is never copied per client.

## Confirmed decisions

- Cart reservation: **15 minutes**, refreshed by cart activity.
- Unpaid PayHere order hold: **30 minutes** from order placement, not refreshed.
- COD: no payment timeout.
- Each hold is released exactly once; checkout transfers a reservation without deducting twice.
- A signed `status_code=2` webhook received before the deadline is eligible to confirm payment, judged by the server's receipt time, even if processed later.
- Webhook arrival time alone is never proof that a payment was completed late.
- Starting stock is set through `apps/catalog/stock.py`.
- Only Shop Manager restores an expired order, decides on a refund or records the final review decision.
- A payment first discovered after the deadline goes to staff review. Nothing is restored or refunded automatically.
- `reserve` and `release` accept positive whole numbers only; initial stock accepts zero or more.
- Order statuses: PENDING, PROCESSING, SHIPPED, DELIVERED, CANCELLED.
- Staff group: orders and stock. Shop Manager: everything.
- Guest cart merge is Phase 3. Swagger UI is Phase 2. Password reset is in scope (Phase 4).
- Guest-data retention days are configurable per shop.
- An order keeps its own copy of the shipping address.
- **Option B is final:** nothing is restored or refunded automatically (confirmed 18 December 2026).
- **Cancelling a paid order** (confirmed 18 December 2026): the order keeps `payment_status` PAID, its stock is released, and its payment is flagged for Shop Manager review. Refunds are arranged by hand outside the app; the Shop Manager records the decision.
- **Chargeback** (confirmed 18 December 2026): sets `payment_status` CHARGED_BACK, flags the case for review, and changes nothing else automatically.

## API delivery

| Phase | API work |
|---|---|
| 1 | DRF setup, empty `/api/v1/` router, schema endpoint |
| 2 | Read-only product API, Swagger UI |
| 3 | Cart API |
| 4 | Customer order API |
| 5 | Admin API with scoped keys |

## Model ownership

| App | Models | Phase |
|---|---|---|
| `core` | `SiteSettings`, `AuditLog` | 1 |
| `accounts` | `User` (email-based) | 1 |
| `accounts` | `ApiKey` | 5 |
| `catalog` | `Category`, `Product`, `ProductImage` | 1 |
| `cart` | `Cart`, `CartItem` | 1 |
| `orders` | `Address`, `Order`, `OrderItem`, `StockMovement` | 1 |
| `orders` | `DeliveryZone` | 6 |
| `payments` | `Payment`, `PaymentNotification`, `PaymentLookup` | 6 |
| `privacy` | `ConsentRecord` | 6 |

## Definition of done (every phase)

- `pytest` passes and `python manage.py check` is clean.
- Every new behaviour has tests.
- README and this roadmap are updated.
- The phase branch is merged to `main`, pushed, and tagged `phase-N`.

---

## Phase 1: Foundation

**Status: Merged** to `main` and tagged `phase-1`. CI green on PostgreSQL.

**Objective:** the project skeleton, data model and safe stock layer.

**Scope**
- Django project structure with split settings (`base`, `dev`, `prod`).
- All apps: `core`, `catalog`, `cart`, `orders`, `accounts`, `payments`, `privacy`. The `payments` and `privacy` models come in Phase 6.
- Custom **email-based** `User` model, created **before the first migration**.
- The Phase 1 models listed under Model ownership.
- `Order` carries a copy of the shipping address fields, not a link to the customer's address record.
- Stock service in `apps/catalog/stock.py`: **reserve**, **release** and **initial stock**, atomic and `F()`-based, each recording a `StockMovement`, with tests. `reserve` and `release` reject anything except positive whole numbers; initial stock accepts zero or more.
- Initial stock can be set when a product is created, in Django admin and in `seed_demo`, only through the stock service.
- All models registered in Django admin.
- Idempotent `seed_demo` command: 3 categories and at least 12 products.
- DRF setup, empty `/api/v1/` router and schema endpoint.
- PostgreSQL configuration and the `psycopg` driver.
- GitHub Actions CI running on PostgreSQL.
- README skeleton and initial documentation.
- † django-environ reading `.env`; SQLite by default for local development.
- † `Decimal` money helpers, `Asia/Colombo` timezone, base templates.
- † In admin: no deletion of products or orders; stock (after creation), stock movements and audit entries are read-only.

**Not in this phase:** manual stock adjustment, and any public stock endpoint.

**Dependencies:** none.

**Testing:** reserve and release, never below zero, rejecting zero, negative, fractional and non-numeric quantities; initial stock creates exactly one movement, and a failed movement leaves no stock; user creation with email; `seed_demo` run twice creates no duplicate products or movements; schema endpoint responds.

**Done when:** a fresh clone can migrate, seed and run by following the README; all models appear in admin; a product can be added with stock; CI is green on PostgreSQL.

## Phase 2: Catalog

**Status: Merged** to `main` and tagged `phase-2`. CI green on PostgreSQL.

**Objective:** customers can find and view products.

**Scope**
- Customer-facing category and product list pages.
- Product detail pages with an image gallery, using `ProductImage`.
- Search.
- Filters: category, price and in stock.
- Sorting and pagination.
- Public read-only product API.
- Swagger UI for the API at `/api/v1/docs/`.
- † Branding from `SiteSettings` applied to the storefront.
- † Image type and size limits.

**Dependencies:** Phase 1.

**Testing:** search, each filter, sorting and pagination; inactive products hidden on pages and API; the API rejects writes; reading pages and the API changes no stock.

**Done when:** a visitor can find a seeded product by browsing, searching and filtering, and the same product is available from the API.

## Phase 3: Cart and Stock

**Status: Merged** to `main` and tagged `phase-3`. CI green on PostgreSQL.

**Objective:** adding to the cart reserves stock, so two customers cannot buy the same last item.

**Scope**
- Add, update and remove cart items, for guests and signed-in users.
- Guest cart merged into the account cart on login. Login uses Django's own login; registration and login pages come in Phase 4.
- Stock is **reserved when an item is added to the cart**.
- Reservation expires after **15 minutes** by default.
- Cart activity refreshes the reservation expiry.
- Stock is released when an item is removed or its expired reservation is cleaned up.
- Explicit reservation state and expiry time on cart items; an expired hold cannot be refreshed.
- † Viewing the cart or polling stock does not refresh a reservation.
- Idempotent `release_expired_reservations` management command.
- Live stock updates without page reload.
- All stock changes go through the stock service.
- Cart API, with CSRF protection for guests too.
- † Live updates by vanilla JS `fetch` polling.

Expiry is logical at the timestamp; stock is physically released when the command next runs. Reading a product or loading a page never releases stock.

**Dependencies:** Phase 2, and the accounts model from Phase 1.

**Testing (concurrency on PostgreSQL):** simultaneous adds cannot oversell; cart merge with duplicate products, expired items and short stock, including the session key change at login; refresh racing expiry; two releases of one item; an expired but uncleaned item cannot be refreshed; running the command twice releases once; unsafe requests without a CSRF token are refused; `GET` requests change no stock.

**Done when:** parallel requests cannot oversell, running the command returns expired stock, and stock on screen updates without a reload.

## Phase 4: Accounts and Orders

**Status: Merged** to `main` and tagged `phase-4`. CI green on PostgreSQL.

**Objective:** guests and registered customers can place and manage orders.

**Scope**
- Registration, login and logout.
- Password reset.
- Guest checkout and registered-user checkout.
- Cash on delivery (COD), with no payment timeout.
- Saved addresses.
- Order status lifecycle: PENDING, PROCESSING, SHIPPED, DELIVERED, CANCELLED.
- `OrderItem` copies of product name and price, and a copy of the shipping address.
- Checkout transfers the cart reservation to the order without deducting stock twice.
- Order history.
- Customers may cancel their own orders **only while PENDING**; stock returns exactly once.
- Guest order lookup by **order number and email**.
- Order confirmation email; production email settings.
- Customer order API.
- Delivery fee is zero until Phase 6.
- † Customer order API is for signed-in customers only; console email in development.

**Dependencies:** Phase 3.

**Testing:** guest and registered checkout; expired item at checkout; checkout racing cleanup (PostgreSQL); double submit creates one order; later address changes do not alter an existing order; cancelling twice releases once; cancelling a non-PENDING order is refused; guest lookup needs both values; confirmation email sent; customers cannot see each other's orders.

**Done when:** a guest and a registered customer can each place a COD order, receive the email, look it up and cancel it while PENDING.

## Phase 5: Admin Dashboard and API Keys

**Status: Merged** to `main` and tagged `phase-5`. CI green on PostgreSQL.

**Objective:** staff run the shop from a custom dashboard, and trusted programs use scoped API keys.

**Scope**
- Custom staff dashboard, in `core/dashboard/`.
- Product and category management.
- Order management.
- Staff may cancel orders while **PENDING or PROCESSING**; stock returns exactly once.
- Manual stock adjustments through the stock service.
- Customer management.
- Staff groups **Shop Manager** and **Staff** only. Shop Manager has full access. Staff manage orders and stock and view flagged payments. The architecture document has the full matrix.
- `ApiKey` model in `accounts`: scoped, † hashed and revocable.
- Audit logging of every write made with an API key.
- Admin API, authenticated by API key only.
- No delete endpoints for products or orders; deactivate or cancel.
- Small leftover from Phase 4: a default flag on a customer's saved addresses, so one can be marked as the one to use first at checkout.

**Dependencies:** Phases 2 to 4.

**Testing:** each group and key scope; revoked keys fail; session cookies are refused by the admin API; every API-key write is audited; adjustments create `StockMovement` records; cancellation rules by status; DELETE is refused.

**Done when:** staff can do daily work from the dashboard according to their group, and every admin API endpoint is documented and permission-tested.

## Phase 6: PayHere, PDPA and Hardening

**Objective:** online payment in the sandbox, privacy rights, and a secured application.

**Status:** delivered in three parts, one branch each. **Part A** (payments and delivery, the first three scope blocks below) is **merged** to `main` and tagged `phase-6a`; CI green on PostgreSQL. Not yet verified against the real PayHere sandbox (needs a public HTTPS address; see docs/ARCHITECTURE.md, "Testing webhooks locally"). **Part B** (privacy, the privacy scope block below) is **merged** to `main` and tagged `phase-6b`; CI green on PostgreSQL; it also fixes the staff-groups migration so both groups get their Django permissions on a fresh database. **Part C** (security) is **merged** to `main` and tagged `phase-6c`; CI green on PostgreSQL.

**Scope: payments and delivery**
- `Payment` model and PayHere sandbox checkout.
- Server-side hash generation.
- Verified, idempotent webhook: signature, `status_code` `2`, merchant, order, amount, currency, duplicate check and order state.
- Server receipt time (`received_at`) saved durably before processing, and used to judge the deadline.
- Return and cancel pages; the return page is not proof of payment †.
- `DeliveryZone` model covering all **25 Sri Lankan districts**.
- Delivery fee by district, and a free-delivery threshold.

**Scope: unpaid order hold and expiry**
- Stock held for exactly **30 minutes** from order placement, not refreshed.
- Expiry cancels the order and releases stock exactly once, using an idempotent `expire_unpaid_orders` command †.
- Retrieval API lookup at expiry where possible; a failed lookup never delays the release.
- The `date` field is not treated as proof of completion time.
- Expiry never cancels an order while an in-time success notification is waiting to be processed.
- † Expiry waits a 60-second safety margin after the deadline, with a web request timeout of at most 30 seconds.
- Webhook and expiry are safe under concurrency.

**Scope: payment review**
- A review screen in the Phase 5 dashboard: flagged cases, order and payment details, review status.
- Flagged: payments first discovered after the deadline, and additional successful payments for one order.
- † Also flagged: a success for an order already cancelled by a customer or staff, wrong amount or currency, and chargebacks.
- **Shop Manager only:** restore an expired order (after verifying payment, and only if every item can be reserved atomically) or decide that a refund should be arranged.
- **Staff:** view only.
- Every privileged decision is audit logged.
- **No automatic restoration. No automatic refunds.**

**Scope: privacy (PDPA)**
- Privacy policy and terms pages.
- Consent banner and `ConsentRecord`.
- Consent checkbox at registration and checkout.
- Customer data export as JSON.
- Account anonymisation that preserves order totals.
- Management command for guest-data retention, using the `guest_data_retention_days` value in SiteSettings. It does nothing while that value is unset.
- `docs/data-inventory.md` and `docs/breach-response.md`.
- UI and docs state the privacy text is a **template, not legal advice**.

**Scope: security**
- Security headers.
- Rate limits.
- Secure production cookies.
- Deployment checks (`manage.py check --deploy`).
- `pip-audit`.

**Dependencies:** Phases 4 and 5; a PayHere sandbox account; Retrieval API App ID and App Secret; a public HTTPS address for sandbox webhooks. Live Retrieval API use also needs PayHere to whitelist the server IP.

**Testing (no test calls PayHere):**
- Hash generation; valid and forged signatures; each non-success status; wrong merchant, amount or currency.
- **On PostgreSQL:**
  - valid webhook received and processed before the deadline;
  - valid webhook received before the deadline but processed after it;
  - expiry command racing with delayed webhook processing;
  - webhook received after the deadline;
  - duplicate webhook;
  - two successful payments for one order;
  - Retrieval API failure during expiry.
- Staff cannot restore or decide refunds; Shop Manager restore succeeds, and fails cleanly when any item is unavailable; decisions are audited; no refund or restore happens on its own.
- Fee per district and at the threshold; consent recorded; export contains only that customer's data; anonymisation keeps order totals; retention command; rate limits.

**Done when:** a sandbox payment marks an order paid exactly once, unpaid orders release their stock after expiry, a Shop Manager can resolve a flagged case, a customer can export and anonymise their data, and deployment checks and `pip-audit` report no unresolved serious issue.

## Phase 7: Testing, Deployment and Documentation

**Objective:** release a tested, deployable, reusable shop.

**Scope: quality**
- Test coverage **above 80%** for `catalog`, `cart`, `orders`, `payments` and `accounts`.
- Responsive UI testing at **360px, 768px and 1280px**.
- Accessible forms.
- Loading and error states.
- Custom 404 and 500 pages.
- Lighthouse accessibility and best-practices checks, fixing the main findings.
- Dashboard: reorder and delete product images.

**Scope: deployment**
- Dockerfile, and Docker Compose with PostgreSQL.
- Deployment guide for one **verified free hosting option**.
- Production scheduling of `release_expired_reservations` and `expire_unpaid_orders`, **every minute** † or the shortest interval the host allows, with the resulting delay documented.
- † Web server request timeout of at most 30 seconds, which the payment safety margin relies on.
- Live demo.
- **v0.1.0** release.

**Scope: documentation**
- README.
- `ARCHITECTURE.md`.
- `API.md`.
- `CHANGELOG.md`.
- New-client setup guide, including PayHere and email configuration.

**Hosting requirements to verify before choosing:** PostgreSQL, HTTPS, scheduled tasks, outgoing email, and a fixed outgoing IP address for PayHere's live Retrieval API whitelist. If no free option provides all of these, record which capability is missing and do not describe that host as fully suitable.

**Dependencies:** Phases 1 to 6.

**Testing:** coverage report; layouts at the three widths; end-to-end purchase (COD and PayHere sandbox); Compose starts from a clean machine; scheduled commands run in production and recover after a missed run.

**Done when:** coverage is above 80% for the five apps, the main Lighthouse findings are fixed, the live demo works, a new client can be set up from the guide without code changes, and `v0.1.0` is released.

---

## Follow-up project: MCP server

Separate project, started after Phase 7. It uses only the `/api/v1/` API.

**Tools**

| Tool | Type |
|---|---|
| `daily_sales_summary` | Read |
| `list_low_stock` | Read |
| `list_orders` | Read |
| `update_product_price` | Write |
| `update_order_status` | Write |
| `adjust_stock` | Write |

**Safety rules**
- Read-only mode by default.
- Price changes above 20% need explicit confirmation.
- No delete tools.
- Scoped API keys.
- Audit logging of all writes.

**Dependencies:** Phase 7.

**Done when:** all six tools work within the key's scopes, the safety rules are tested, and every write appears in the audit log.

---

## Open questions

Questions 1 and 2 were confirmed by the owner on 18 December 2026 and are listed under "Confirmed decisions".

| # | Question | Proposal † | Needed by |
|---|---|---|---|
| 1 | What happens to the money when a **paid** order is cancelled? | **Confirmed 18 Dec 2026:** stays PAID, stock released, payment flagged for Shop Manager review; refund by hand, decision recorded | Phase 6 |
| 2 | How is a chargeback handled? | **Confirmed 18 Dec 2026:** CHARGED_BACK and flagged; nothing else changes automatically | Phase 6 |
| 3 | When is a COD order marked paid, and by whom? | Staff mark it paid on delivery | Phase 4 |
