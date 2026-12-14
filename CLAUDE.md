# Project: ecommerce-django

A complete e-commerce site for Sri Lankan shops: Django storefront, admin side,
versioned REST API (/api/v1/), PayHere sandbox payments, PDPA features.
It is a portfolio project and a reusable template: ONE codebase, configured per
client (site name, logo, colours, currency, payment keys) — never copied per client.
A separate MCP server will later wrap this API so Claude can run a shop from chat.

## Stack
Python 3.12, Django 5.x, Django REST Framework, drf-spectacular, pytest-django,
django-environ, Pillow. SQLite in dev, PostgreSQL in CI/production.
Frontend: Django templates + plain CSS + small vanilla JS (fetch). No build step.

## Layout
config/ (settings/base.py, dev.py, prod.py, urls.py)
apps/core, catalog, cart, orders, accounts, payments, privacy
templates/, static/, docs/, tests live in each app's tests/ folder

## Rules
- Work only inside this repo folder. Never hardcode secrets; use .env (see .env.example).
- One phase per session. Follow ROADMAP.md for the current phase; do not start later phases.
- Branch per phase: phase-N-name. Small commits, Conventional Commits (feat:, fix:, test:, docs:).
- Run `pytest` and `python manage.py check` before every merge. Do not merge on red.
- Stock changes ONLY through the atomic F()-based helpers in apps/catalog/stock.py.
  Never read-modify-write stock in Python.
- No delete endpoints for products or orders; deactivate or cancel instead.
- Every write made through an API key is recorded in the audit log.
- All money is Decimal, currency from site settings (default LKR). Never float.
- Write tests for every new behaviour; keep coverage on core apps above 80% by Phase 7.
- Privacy text is a template, not legal advice; say so in the UI and docs.
- Prefer simple, readable code over clever code. Explain non-obvious decisions in comments.

## Definition of done for a phase
Tests pass, `manage.py check` clean, README/ROADMAP updated, merged to main, pushed, tagged phase-N.