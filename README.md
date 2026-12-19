# ecommerce-django

A reusable e-commerce website for Sri Lankan shops, built with Django. One codebase is configured for each client shop; it is never copied per client.

> **Project status:** the roadmap is approved (14 December 2026). Phases 1 (foundation), 2 (catalog), 3 (cart and stock reservation), 4 (accounts and orders) and 5 (admin dashboard and API keys) are merged to `main` and tagged `phase-1`, `phase-2`, `phase-3`, `phase-4` and `phase-5`. Phase 6 part A (PayHere payments and delivery fees) is merged to `main` and tagged `phase-6a`; part B (privacy) is merged to `main` and tagged `phase-6b`; part C (security) is not started. The commands below work on `main`.

## Planned features

- Online storefront with categories, products, search and filters
- Customer accounts, guest checkout and cash on delivery
- Shopping cart that reserves stock for 15 minutes; unpaid PayHere orders hold stock for 30 minutes
- Stock and order management through a staff dashboard
- Staff review of late or duplicate payments; nothing is restored or refunded automatically
- Payments through PayHere (sandbox) and delivery fees by district
- Versioned REST API with documentation
- Privacy tools related to Sri Lanka's Personal Data Protection Act
- Per-shop name, logo, colours and currency (default LKR)

The privacy text supplied with this project is a template, not legal advice.

## Technology

| Part | Choice |
|---|---|
| Language | Python 3.12 |
| Framework | Django 5.2, Django REST Framework |
| API docs | drf-spectacular |
| Database | SQLite (development), PostgreSQL (production) |
| Frontend | Django templates, plain CSS, vanilla JavaScript |
| Tests | pytest, pytest-django |
| Other | django-environ, Pillow |

## Architecture

A single Django project split into apps: `core`, `catalog`, `cart`, `orders`, `accounts`, `payments` and `privacy`. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Project structure

```
.
â”œâ”€â”€ .github/workflows/ci.yml   Tests on PostgreSQL
â”œâ”€â”€ .env.example               Template for your settings
â”œâ”€â”€ .gitignore
â”œâ”€â”€ CLAUDE.md                  Project rules
â”œâ”€â”€ README.md
â”œâ”€â”€ ROADMAP.md
â”œâ”€â”€ manage.py
â”œâ”€â”€ pytest.ini
â”œâ”€â”€ requirements.txt
â”œâ”€â”€ config/                    Settings (base, dev, prod), URLs, WSGI/ASGI
â”œâ”€â”€ apps/
â”‚   â”œâ”€â”€ core/                  Site settings, audit log
â”‚   â”œâ”€â”€ accounts/              Email-based users
â”‚   â”œâ”€â”€ catalog/               Categories, products, stock service, seed_demo
â”‚   â”œâ”€â”€ cart/                  Carts and cart items
â”‚   â”œâ”€â”€ orders/                Addresses, orders, stock movements
â”‚   â”œâ”€â”€ payments/              PayHere checkout, webhook, expiry, payment review (Phase 6)
â”‚   â””â”€â”€ privacy/               Consent, data export, account anonymisation, guest-data retention (Phase 6)
â”œâ”€â”€ templates/                 Base template and pages
â”œâ”€â”€ static/                    CSS and JavaScript
â””â”€â”€ docs/
    â””â”€â”€ ARCHITECTURE.md
```

## Installation on Windows

You need [Python 3.12](https://www.python.org/downloads/) and [Git](https://git-scm.com/downloads). Run these commands in PowerShell.

### 1. Get the code

```powershell
git clone https://github.com/RanganaMunasinghe/E-CommerceV1.git
cd E-CommerceV1
```

### 2. Create and activate a virtual environment

A virtual environment keeps this project's packages separate from the rest of your computer.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Your prompt now starts with `(.venv)`. Activate it again in every new terminal.

If PowerShell says running scripts is disabled, run this once and try again:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### 3. Install dependencies

```powershell
python -m pip install -r requirements.txt
```

### 4. Configure the environment

```powershell
Copy-Item .env.example .env
```

Generate a secret key and paste it into `.env` as `DJANGO_SECRET_KEY`:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

`.env` holds your secrets. Git ignores it; never commit it.

| Variable | Meaning |
|---|---|
| `DJANGO_SECRET_KEY` | Private key used by Django |
| `DJANGO_DEBUG` | `True` locally, `False` in production |
| `DJANGO_ALLOWED_HOSTS` | Host names the site answers to |
| `DATABASE_URL` | Leave commented out to use SQLite |
| `SITE_NAME`, `SITE_URL`, `CURRENCY` | Shop details |
| `PAYHERE_SANDBOX`, `PAYHERE_MERCHANT_ID`, `PAYHERE_MERCHANT_SECRET` | PayHere checkout (Phase 6) |
| `PAYHERE_APP_ID`, `PAYHERE_APP_SECRET` | PayHere Retrieval API (Phase 6) |
| `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` | Mail server (production) |
| `DEFAULT_FROM_EMAIL` | Sender address on shop email |
| `DJANGO_BEHIND_HTTPS_PROXY`, `DJANGO_NUM_PROXIES` | Production behind a proxy (Phase 6, see below) |
| `DJANGO_SECURE_HSTS_SECONDS`, `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS`, `DJANGO_SECURE_HSTS_PRELOAD` | HSTS (production; optional) |
| `CACHE_URL` | Shared cache for rate limits (production; optional) |

#### Email in production *(from Phase 4)*

In development, emails are printed in the terminal, so no mail server is needed. In production, set the `EMAIL_*` values and `DEFAULT_FROM_EMAIL` from your email provider. Port 587 normally uses `EMAIL_USE_TLS=True`. If your provider requires port 465, use `EMAIL_USE_SSL=True` instead; never enable both.

#### PayHere *(from Phase 6)*

PayHere appears at checkout only once `PAYHERE_MERCHANT_ID` and `PAYHERE_MERCHANT_SECRET` are set and the shop currency is LKR or USD. Keep `PAYHERE_SANDBOX=True` until the shop is approved for real payments. An unpaid PayHere order holds its stock for 30 minutes; run the expiry command to cancel overdue orders and release their stock (every minute in production; nothing schedules it yet):

```powershell
python manage.py expire_unpaid_orders
```

If `PAYHERE_APP_ID` or `PAYHERE_APP_SECRET` is empty, the Retrieval API lookup after expiry is skipped.

PayHere cannot reach `127.0.0.1`, so a real sandbox payment needs a public HTTPS address (a tunnel or a staging host): set `SITE_URL` to it (the notify, return and cancel URLs are built from it), add its host to `DJANGO_ALLOWED_HOSTS`, and register that domain for your sandbox merchant. Live payment lookup needs your server's IP address whitelisted by PayHere, which affects the choice of host. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

#### Delivery fees *(from Phase 6)*

Each of the 25 districts has a delivery fee, created with example values. Change fees, or switch off delivery to a district, in Django admin under *Delivery zones*. Set *Free delivery threshold* in *Site settings* to give free delivery from that subtotal; leave it empty for none.

#### Privacy *(from Phase 6)*

The privacy policy (`/privacy/`) and terms (`/terms/`) are **templates, not legal advice**: edit `templates/privacy/` and have them checked by a qualified person, then bump `POLICY_VERSION` in `apps/privacy/consent.py` so the banner asks again. Customers download their data or delete their account from their account page. Set *Guest data retention days* in *Site settings*, then run `python manage.py anonymise_guest_data` daily (see [docs/operations.md](docs/operations.md)); it does nothing while the value is empty. Fill in [docs/data-inventory.md](docs/data-inventory.md) and [docs/breach-response.md](docs/breach-response.md) for each shop.

#### HTTPS and security in production *(from Phase 6)*

`config.settings.prod` redirects HTTP to HTTPS, sends HSTS (30 days by default), and marks the session and CSRF cookies Secure, HttpOnly and SameSite=Lax. It refuses to start unless `SITE_URL` begins with `https://`, because PayHere's notification would be lost to the HTTP redirect. Development settings stay on plain HTTP.

- **Behind a proxy** (most hosts end HTTPS at a proxy): set `DJANGO_BEHIND_HTTPS_PROXY=True` only if the proxy always sets `X-Forwarded-Proto`; otherwise the site redirects forever. Set `DJANGO_NUM_PROXIES=1` if one proxy adds the real client address to `X-Forwarded-For`, so rate limits count each visitor rather than the proxy. Leave both unset when nothing sits in front of Django.
- **HSTS:** raise `DJANGO_SECURE_HSTS_SECONDS` (for example to 31536000) once HTTPS is known to work. `DJANGO_SECURE_HSTS_INCLUDE_SUBDOMAINS` and `DJANGO_SECURE_HSTS_PRELOAD` are off by default: turn them on only when every subdomain of the shop's domain serves HTTPS, because browsers remember them and they are hard to undo. `manage.py check --deploy` warns about these two (W005, W021) until you do.
- **Rate limits:** login, registration, password reset, checkout, cart changes and guest order lookup are limited per IP address (values in `RATE_LIMITS` in `config/settings/base.py`; a blocked request gets HTTP 429). Counts are kept in the cache, which is per process by default. With more than one worker process, set `CACHE_URL=dbcache://rate_limit_cache` and run `python manage.py createcachetable`, or point it at Redis.
- **Content-Security-Policy:** set by `apps/core/security.py` from `CSP_DIRECTIVES`. Inline `<script>` tags need `nonce="{{ request.csp_nonce }}"`. If product images are served from another domain, add it to `img-src`. Set `CSP_REPORT_ONLY=True` to trial a change without blocking anything.

### 5. Set up the database *(from Phase 1)*

Development uses SQLite, so there is no database server to install.

```powershell
python manage.py migrate
python manage.py createsuperuser
python manage.py seed_demo
```

### 6. Run the development server *(from Phase 1)*

```powershell
python manage.py runserver
```

Open <http://127.0.0.1:8000>. The admin is at <http://127.0.0.1:8000/admin/>.

### 7. Run the tests *(from Phase 1)*

```powershell
pytest
python manage.py check
```

## API documentation

- OpenAPI schema *(from Phase 1)*: <http://127.0.0.1:8000/api/v1/schema/>
- Interactive docs (Swagger UI): <http://127.0.0.1:8000/api/v1/docs/>
- Storefront: <http://127.0.0.1:8000/> (products at `/products/`, filters and sorting in the query string)
- Read-only API: `/api/v1/products/`, `/api/v1/products/{slug}/`, `/api/v1/categories/`. Errors use one shape: `{code, message, details}`.

## Roadmap

Seven development phases, from foundation to deployment, followed by MCP server work as a separate project. See [ROADMAP.md](ROADMAP.md).

## Contributing

One phase at a time, on a branch named `phase-N-name`, with [Conventional Commits](https://www.conventionalcommits.org/). Tests and `manage.py check` must pass before merging.
