# Operations

Commands that must run on a schedule, outside the request/response cycle.

## release_expired_reservations

Returns stock held by cart reservations whose `expires_at` has passed. The
hold expires logically at that timestamp; this command is what physically
releases the stock, so release is not instantaneous (see
[ARCHITECTURE.md](ARCHITECTURE.md), "Expiry and cleanup").

```bash
python manage.py release_expired_reservations
```

- Idempotent: running it twice, or two overlapping runs, releases each item
  at most once.
- Each cart item is handled in its own transaction. One item failing is
  reported on stderr and does not stop the rest.
- In development and in tests it is run by hand or called directly; nothing
  schedules it before Phase 7.

### Scheduling in production

Run it **every minute**, or at the shortest interval your host allows,
whichever is longer; document the interval you actually use, since it is the
longest a reservation can outlive its 15-minute window before the stock is
physically returned.

**Linux cron**, from the project's virtual environment:

```cron
* * * * * cd /path/to/project && /path/to/.venv/bin/python manage.py release_expired_reservations >> /var/log/release_expired_reservations.log 2>&1
```

**PythonAnywhere** (or another host without cron access): use its scheduled
tasks feature to run the same command at the shortest interval it offers
(PythonAnywhere's free tier offers once a day, which is too slow for a
15-minute reservation window; a paid tier or another host is needed for a
useful interval). Record whatever interval the chosen host actually allows in
this file once Phase 7 picks a host.

A missed or failed run needs no repair: the next run picks up everything
still overdue.

## expire_unpaid_orders

Added in Phase 6, for unpaid PayHere orders. Documented here once it exists.

## anonymise_guest_data

Guest-data retention (Phase 6 part B). Anonymises guest orders that are
DELIVERED or CANCELLED and older than `SiteSettings.guest_data_retention_days`
(name, phone, street and city replaced, guest email replaced with
`guest-order-<id>@anonymised.invalid`; items, totals and district kept), and
clears the guest email and session key on consent records older than that.

```bash
python manage.py anonymise_guest_data --dry-run   # count only
python manage.py anonymise_guest_data
```

- **Does nothing while the retention days value is empty** (the default).
  Set it in Django admin, *Site settings*.
- Idempotent: already anonymised orders are skipped.
- Orders still pending, processing or shipped are never touched.
- Once a day is enough. Nothing schedules it before Phase 7.
