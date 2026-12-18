# Personal data inventory (template)

> **Template, not legal advice.** This is a starting point supplied with the shop software, describing what the
> software itself stores. It is not legal advice and is not a complete record of processing under Sri Lanka's
> Personal Data Protection Act No. 9 of 2022 (PDPA). Each shop must complete it for its own business (delivery
> partners, email provider, host, backups, paper records) and have it checked by a qualified person.

**Shop:** _name_ · **Controller contact:** _name, email, phone_ · **Last reviewed:** _date_ · **Policy version:** see `POLICY_VERSION` in `apps/privacy/consent.py`

## What the software stores

| Data | Where (model) | Whose | Why | Kept for | Removed by |
|---|---|---|---|---|---|
| Email, name, password hash, join and last-login dates | `accounts.User` | Customers, staff | Account and sign-in | While the account exists | "Delete my account" (anonymised) |
| Saved addresses: name, phone, street, city, district | `orders.Address` | Customers | Faster checkout | Until removed by the customer | Customer, or "Delete my account" (deleted) |
| Order: items, prices, totals, status, dates | `orders.Order`, `OrderItem` | Customers, guests | Sales, accounting, delivery | _Set by the shop's accounting duty_ | Never deleted; personal fields anonymised |
| Order shipping copy: name, phone, street, city, district | `orders.Order` | Customers, guests | Delivery | Account: until deletion. Guest: `guest_data_retention_days` after the order is finished | "Delete my account", `anonymise_guest_data` |
| Guest email | `orders.Order` | Guests | Confirmation and order lookup | `guest_data_retention_days` after the order is finished | `anonymise_guest_data` |
| Payment reference, amount, status, method | `payments.Payment`, `PaymentNotification` | Customers, guests | Proof of payment, review | _Set by the shop's accounting duty_ | Not removed (no name, email or card data is stored) |
| Consent: purpose, granted, policy version, time, source | `privacy.ConsentRecord` | Customers, guests, visitors | Evidence of consent | Kept as evidence | Guest email and session key cleared by retention and deletion |
| Cart contents | `cart.Cart`, `CartItem` | Customers, guests | Shopping | Until checkout or expiry | Released by `release_expired_reservations` |
| Session and CSRF cookies | Django sessions | Everyone | Sign-in, cart, form protection | Browser session / Django session expiry | `python manage.py clearsessions` |
| Banner choice cookie (`privacy_consent`) | Browser | Visitors | Remember the banner answer | 1 year | Browser |
| Staff actions (email of staff user) | `core.AuditLog` | Staff | Accountability | _Set by the shop_ | Not removed by the software |
| API keys (hash only) | `accounts.ApiKey` | Staff | Admin API | Until revoked | Revocation |

Card details are never seen or stored: PayHere collects them on its own pages.

## Who else receives data

| Recipient | Data | Why | Where | Agreement in place? |
|---|---|---|---|---|
| PayHere | Name, email, phone, address, order amount | Online payment | Sri Lanka | _yes / no_ |
| Delivery partner(s) | Name, phone, address | Delivery | _fill in_ | _yes / no_ |
| Email provider | Email address, order details | Order emails | _fill in_ | _yes / no_ |
| Hosting provider | Everything in the database and backups | Hosting | _fill in (cross-border?)_ | _yes / no_ |

## Customer rights in the software

- **Access / portability:** "Download my data" on the account page (JSON, only rows linked to that account; guest orders with the same email are not included because an email alone does not prove identity).
- **Erasure:** "Delete my account", confirmed with the password. Refused while an order is still pending, processing or shipped, and for staff accounts.
- **Correction:** customers edit their name and addresses; other changes go through the shop.
- **Withdraw consent:** cookie choice by clearing the `privacy_consent` cookie (the banner returns); other requests through the shop's contact details.

## To fill in for each shop

- Lawful basis for each purpose · Data Protection Officer (if required) · Retention period for orders and audit logs · Backup retention and how deletions reach backups · Who in the shop can see customer data.
