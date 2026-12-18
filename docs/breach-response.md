# Personal data breach response (template)

> **Template, not legal advice.** This is a starting checklist supplied with the shop software. It is not legal
> advice. Notification duties and deadlines under Sri Lanka's Personal Data Protection Act No. 9 of 2022 and any
> rules issued by the Data Protection Authority must be confirmed with a qualified person, and this plan adapted to
> the shop, before it is relied on.

**Shop:** _name_ · **Response lead:** _name, phone_ · **Backup lead:** _name, phone_ · **Technical contact:** _name, phone_ · **Last reviewed:** _date_

## 1. Contain (first hour)

- [ ] Write down what was noticed, by whom, and when (start the log in section 6).
- [ ] Stop the leak: revoke API keys in `/manage/api-keys/`, disable affected staff accounts, rotate `DJANGO_SECRET_KEY` (signs everyone out), change database and email passwords.
- [ ] If PayHere credentials may be exposed, rotate the merchant secret and app secret in the PayHere portal and in `.env`.
- [ ] Keep evidence: do not delete logs, the `AuditLog` table or server files. Take a database backup before changing anything else.

## 2. Assess (first day)

- [ ] Which data? Use [data-inventory.md](data-inventory.md) to list the tables and fields involved.
- [ ] Whose data, and roughly how many people?
- [ ] Could it cause harm (fraud, identity theft, physical risk, embarrassment)? Note: no card details are stored by this software.
- [ ] Was the data encrypted or otherwise unusable to whoever got it?
- [ ] Is it still happening?

## 3. Notify

- [ ] **Data Protection Authority of Sri Lanka:** confirm with a qualified person whether, how and by when to notify. _Deadline:_ ______
- [ ] **Affected customers:** if there is a real risk to them, tell them clearly what happened, what data, what you are doing and what they should do (for example, watch for phishing emails using their order details).
- [ ] **PayHere,** if payment data or credentials are involved.
- [ ] **Hosting provider,** if the breach involves their systems.
- [ ] **Police (CERT|CC Sri Lanka),** for criminal intrusion.

## 4. Recover

- [ ] Fix the cause (update software, close the hole, run `pip-audit` and `python manage.py check --deploy`).
- [ ] Restore from a clean backup if data was altered.
- [ ] Check the `AuditLog` for actions taken with stolen accounts or keys.

## 5. Learn (within two weeks)

- [ ] What went wrong, and what change stops it happening again?
- [ ] Update this plan and the data inventory.

## 6. Incident log

| Time | What happened / was done | By |
|---|---|---|
| | | |
