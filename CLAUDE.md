# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project

EiDiV is a Django 5.2 app (SQLite, server-rendered templates) for a German volunteer fire brigade. It records operations (`Einsatz`) and service/training sessions (`Dienst`), renders each one as a PDF with WeasyPrint, and emails the PDF to the configured recipients. The code, UI, commit messages and comments are in German: keep new identifiers, labels and messages in German to match.

## Commands

Local development uses the venv in `.venv/` (production installs use `env/`, see `scripts/install.sh`).

```bash
.venv/bin/pip install -r requirements.txt
.venv/bin/python manage.py migrate
.venv/bin/python manage.py runserver            # needs DEBUG=1 in .env (see Configuration); mails go to the console
.venv/bin/python manage.py test                 # all tests (core, einsatz, dienst)
.venv/bin/python manage.py test einsatz.tests.StichwortOptionsTests.test_option_labels_are_html_escaped  # one test
.venv/bin/python manage.py makemigrations
.venv/bin/python manage.py ensure_superuser     # idempotent; reads ADMIN_USERNAME/ADMIN_EMAIL/ADMIN_PASSWORD
.venv/bin/python manage.py email_test [--with-pdf]  # sends a test mail to the active MailEmpfaenger
scripts/build-css.sh                            # rebuilds static/css/app.css (Tailwind) after changing classes
```

No linter or formatter is configured. After a WeasyPrint upgrade, compare the PDFs visually before and after (`pydyf` 0.11 once broke WeasyPrint 62.x). WeasyPrint needs the system libraries cairo, pango and gdk-pixbuf (`scripts/install.sh` lists the apt packages). The views import `weasyprint` when the module loads, so without these libraries even `manage.py test` fails with `OSError: cannot load library 'pango-1.0-0'`.

## Configuration

`eidiv/settings.py` loads `.env` with python-dotenv (template: `.env.example`). Key variables: `DEBUG` (`"1"`/`"0"`, default 0: local development needs `DEBUG=1` in `.env`), `SECRET_KEY` (required when `DEBUG=0`, otherwise startup fails with `ImproperlyConfigured`), `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS` (comma-separated), `SITE_URL` (an https URL turns on secure cookies unless `USE_SECURE_COOKIES=0`), and the SMTP settings `EMAIL_*`, which apply only when `DEBUG=0`. The version shown in the page header comes from `core.__version__`; the `GIT_TAG` or `VERSION` environment variables override it (`eidiv/context_processors.py`). Bump `core/__init__.py` for a release.

## Architecture

Apps:
- `core`: master and lookup data shared by both record types: `Mitglied` (members, with the flags `agt`, `jugendfeuerwehr` and others), `Fahrzeug`, `Anhaenger`, `Abrollbehaelter`, `Einsatzstichwort` (each with a `kategorie`: brand/thl/abc/info/sonstig) and many small `typ` lookup tables, plus `MailEmpfaenger` (the mail recipients). Data is maintained through Django admin. It also holds the shared mail service (`core/services/mail.py`), `safe_filename`, the attendance formset (`core/forms.py`), the login form and `index`.
- `einsatz`: the operation record. `Einsatz` links to many `core` lookups and has several M2M relations through explicit models (`EinsatzFahrzeug`, `EinsatzTeilnahme`, …). Its forms and inline formsets are in `einsatz/forms.py`.
- `dienst`: the same pattern for service sessions, but smaller. Its `DienstForm` and inline formsets are defined directly in `dienst/views.py`, not in a forms.py.
- `pdfs`: an empty placeholder app.

Patterns that run across the apps:
- **Running numbers per year and Kennung.** Records have the non-editable fields `year`, `seq` and `kennung`. `seq/year` displays as `nummer_formatiert` (`001/2026`) and counts the non-cancelled records of a year: new `seq` = highest non-cancelled `seq` + 1, so cancelling or deleting the newest record frees its number (`year`+`seq` is unique only among non-cancelled records). `kennung` (`E-2026-0012`, `D-2026-0005`) comes from `core.Nummernzaehler`, is never reused and is shown small in the PDF, lists, detail and dashboard. Both are assigned by `core/services/nummern.py:vergib_nummern`, called through each app's `assign_running_number` before the first save (views and `save_model` in the admin). The year comes from `start_dt` in local time; afterwards `start_dt` can only change within that year (`pruefe_jahr_unveraendert` in `clean()`). SQLite runs with `transaction_mode=IMMEDIATE` so concurrent saves cannot compute the same number.
- **Users.** `core/admin.py` replaces the default `UserAdmin` with `BenutzerAdmin`: an `is_active` column plus bulk actions to deactivate/activate accounts; a user cannot deactivate their own account.
- **Audit fields.** `created_by`/`created_at` on `Einsatz` and `Dienst` are set by the create views and `save_model`, and shown only in the admin (empty for records created before they existed).
- **Person details** (`EinsatzPerson`) are optional: the create view saves them only if `EinsatzPersonForm.hat_angaben()`; a Begründung is not required for `kostenbefreit`.
- **Cancellation (`storniert`).** Records are cancelled through admin actions instead of deleted (only superusers may delete). Outside the admin, always query `Einsatz/Dienst.objects.nicht_storniert()`: lists, counts, detail and PDF hide cancelled records. Lifting a cancellation fails if its number has been reused meanwhile.
- **Create view flow** (`einsatz_neu`, `dienst_neu`): the main form, one prefixed inline formset per related list (`lw`, `em`, `vf`, `ab`, `an`, `of`, `zs`) and the attendance formset `tn` are validated together and then saved in a single transaction. Next, `<app>/pdf.html` is rendered to a PDF and emailed through `send_mail_with_pdf_to_active` (BCC to the active `MailEmpfaenger`). A failed PDF or mail (or no active recipient) only adds a warning message (rendered in `base.html`): the record stays saved. Records have no edit view after creation, only list, detail and PDF.
- **Attendance (`tn`)** is not an inline formset. `static/js/teilnahme.js` also keeps the live count of selected people in the save bar (`data-teilnehmer-zaehler`) up to date. It is a plain `formset_factory` over all members, with active members first and `jugendfeuerwehr` members after them; only members with `aktiv=True` are listed (`core.forms.teilnahme_mitglieder`), and departed members stay in existing records. After a validation error the rows are matched to the forms by the submitted `mitglied_id` (`teilnahme_zeilen_aus_formset`). The view reconciles it by hand into `EinsatzTeilnahme`/`DienstTeilnahme` rows; `agt_minuten` is kept only for members with `agt`. Changing the member ordering breaks the alignment between forms and members (`_build_grouped_rows`).
- **Member status per attendance.** `EinsatzTeilnahme`/`DienstTeilnahme` inherit from `core.models.TeilnahmeStatus`, which copies `agt`, `hauptamtlich` and `jugendfeuerwehr` from the member when the row is created (and again only if the row gets a different member). Reports, PDFs and counts must read these fields from the attendance row, not from `mitglied`, so existing reports do not change with the member. `bulk_create` and `update` bypass the copy.
- **Enter never submits** the create forms: a `keydown` handler in `app.js` blocks it inside `form[data-disable-on-submit]` (except in textareas, links and non-submit buttons). A disabled default button does not work, Chromium submits anyway.
- **HTMX row adding.** "+ Zeile hinzufügen" buttons `hx-get` the `htmx_add_*` endpoints, sending `<prefix>-TOTAL_FORMS`. The view builds the next form with `fs._construct_form(idx)` and renders the matching `_<name>_row.html` partial. Rows deleted before a validation error are rendered hidden with their `DELETE` input, so every row partial must keep both `form.DELETE.value` checks. A new related list needs a formset, a prefix, a row partial, an htmx view, a URL and a section in `form.html`. - **Frontend assets, no inline JS.** HTMX 1.9 is vendored in `static/vendor/`. Tailwind is prebuilt into `static/css/app.css` (committed) from `assets/tailwind.css` and `tailwind.config.js` by `scripts/build-css.sh`; rerun it after adding Tailwind classes to templates, form widgets or JS, or the classes will have no styles. `core.middleware.ContentSecurityPolicyMiddleware` sends `script-src 'self'`, so JavaScript must live in `static/js/` (`app.js` for all pages, `teilnahme.js`, `einsatz-form.js`): no `<script>` blocks or `on…=` attributes in templates; pass values through `data-` attributes. Reusable UI classes (`btn`, `btn-primary`, `btn-secondary`, `pill`, `detail-card`, `detail-label`, `stat-tile`, `save-bar`, `kat-<kategorie>` …) are defined with `@apply` in `assets/tailwind.css`.
- **PDF rendering.** `einsatz/pdf.html` shows the Brand and THL sections only for matching categories (`Einsatz.zeigt_brand`/`zeigt_thl`, same rule as `static/js/einsatz-form.js`); other values stay stored and visible on the detail page. In the admin, PDFs of cancelled records open only for superusers. `render_html_to_pdf_bytes` is duplicated in `einsatz/services.py` and `dienst/services.py`. It always applies `static/css/print.css`, found through the staticfiles finders; the PDF templates must not link it themselves (that would be an HTTP request to the own server). Downloads use `safe_filename`, because `nummer_formatiert` contains a `/`.
- **Start page statistics.** `core/services/statistik.py:jahresstatistik(jahr)` counts the non-cancelled Einsätze per `stichwort.kategorie` and sums the Helferstunden (duration × participants, like `gesamtstunden`) for Einsätze, Dienste and Jugenddienste (`Dienst.jugenddienst`, filterable in the Dienst list via `?art=jugend|aktive`). The category donut is a server-rendered SVG (paths computed in Python, tooltips via `<title>`); its colors in `KATEGORIE_FARBEN` match the `kat-*` hues.
- `einsatz/services.py:send_mail_with_pdf` is legacy and unused. New code uses `core/services/mail.py`.

## Deployment

`scripts/install.sh` (first install: apt packages, venv, `.env` with a generated `SECRET_KEY`, migrate, collectstatic, `ensure_superuser`, systemd unit running gunicorn on :8000 behind a reverse proxy) and `scripts/update.sh` (`CHECKOUT_REF` is required in both scripts and must be a git tag, branches are rejected; backs up the SQLite DB to `$APP_DIR/backups/` before migrating, then restarts the service). Both scripts add a missing `SECRET_KEY` to `.env`, restrict the database and backups to the app user (`chmod 600`/`700`) and run the service with `UMask=0077` (`update.sh` adds it to existing installs as a systemd drop-in). Both are driven by the variables `APP_USER`, `APP_DIR`, `VENV_DIR`, `SERVICE_NAME` and `CHECKOUT_REF`. Static files are served by WhiteNoise.
