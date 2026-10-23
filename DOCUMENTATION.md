# Construction Core developer guide

Construction Core extends ERPNext and HRMS with construction sites, material pricing,
purchases, supplier payments, site expenses, budgets, cost reports, and branded printing.
This guide maps the custom app's source files and explains what editing them affects.
The larger upstream applications are summarized at the workspace level.

## Keeping this guide current

Follow [AGENTS.md](AGENTS.md). Update the relevant sections and append a change-history entry
with each completed logical change. Explain non-obvious decisions beside the changed code.
Use the history for what changed and why; use the sections below for the current behavior.
See [README.md](README.md) for user-facing behavior and operating notes.

## Workspace map

The containing `frappe-bench16/` directory is a Bench environment that runs applications and sites.

| Path from the Bench root | Responsibility and edit effects |
| --- | --- |
| `apps/frappe/` | Framework: documents, forms, permissions, APIs, jobs, and printing. Changes affect shared framework behavior. |
| `apps/erpnext/` | Standard projects, purchases, suppliers, items, payments, and accounting. Changes affect the underlying business application. |
| `apps/hrms/` | Employee and HR features, including Expense Claims. Changes affect the underlying HR application. |
| `apps/construction_core/` | This custom application. Start here for construction-specific changes. |
| `sites/` | Site configuration, uploads, backups, and exposed/generated application assets. Business documents primarily live in the site's database. |
| `env/` | Installed Python environment. Manage dependencies through packaging/tooling rather than editing installed packages. |
| `config/` | Redis configuration and runtime process bookkeeping. Changes affect supporting services. |
| `logs/` | Runtime and error output. Reading logs helps debugging; editing them does not fix application behavior. |
| `chromium/` | Local browser distribution for browser tooling. |
| `Procfile` | Development web, Redis, Socket.IO, watcher, scheduler, and worker processes. Changes affect development startup. |
| `patches.txt` | Bench upgrade patches, separate from this app's patch list. |
| `.git/` | Version-control metadata location; manage through Git. |
| `.agents/`, `.codex/`, `.aws/` | Workspace tooling/configuration locations, separate from application features. |

Prefer implementing construction changes in this app. Changes to upstream applications must
be maintained across their upgrades. These folders describe available source; they do not prove
which applications are installed on a particular site's database.

### Site files

The local site folder is `sites/impresamalek.localhost/`.

| Path | Purpose |
| --- | --- |
| `site_config.json` | Site-specific connection settings and secrets. Never copy secrets into documentation or Git. |
| `public/` | Public site files/uploads. |
| `private/` | Private files and backups. Unit-cleanup backups include a reversal journal here. |
| `logs/`, `indexes/`, `locks/` | Site logs, generated search indexes, and runtime coordination files. |
| `touched_tables.json` | Framework-maintained database table bookkeeping. |

At the parent `sites/` level, `apps.txt` lists available Bench apps, `apps.json` records app
metadata, and `common_site_config.json` holds shared configuration. `assets/` contains asset
maps, generated files, and links to app public folders. Locally, `assets/construction_core`
links to this app's `construction_core/public/`; editing through that link edits the same files.

## Understanding the repeated folder name

```text
apps/construction_core/                     Repository and development configuration
  construction_core/                       Python application package
    construction_core/                     Frappe module and document definitions
```

Paths in the next table are relative to the repository root, `apps/construction_core/`.

| File | Purpose and edit effects |
| --- | --- |
| `README.md` | User-facing behavior, installation, and operating notes. |
| `DOCUMENTATION.md` | This guide and the maintained change history. |
| `EMPLOYEE_PAY_TASKS.md` | Ordered employee-pay checklist, agreed rules, planned QR integration, next task, and completion notes. Tasks 1 and 2A–2D are implemented; later pay tasks remain planned. |
| `AGENTS.md` | Instructions for agents editing this app; guidance rather than an automated enforcement mechanism. |
| `pyproject.toml` | Python package metadata, version requirement, build backend, and lint/format settings. |
| `.editorconfig` | Editor whitespace and formatting defaults. |
| `.eslintrc` | JavaScript lint rules and known globals. |
| `.pre-commit-config.yaml` | Development checks configured for pre-commit. |
| `.gitignore` | Files excluded from Git tracking by default. |
| `license.txt` | App licensing terms. |

## Application files

All remaining source paths are relative to `apps/construction_core/construction_core/`.

### Wiring and setup

| File | Responsibility | Editing it affects |
| --- | --- | --- |
| `hooks.py` | Connects scripts, styles, document events, setup functions, and print helpers to Frappe. | When and where custom code runs; invalid paths can break loading or document actions. |
| `setup.py` | Creates custom fields including optional Employee Site Pay and Worker Certificates, seeds project types, simplifies forms, and invokes other setup functions. | Database-backed configuration applied on installation and migration. |
| `purchase_invoice_setup.py` | Defines material-purchase sections, buyer fields, payment-history area, and item-column visibility. | Purchase Invoice and item form structure when setup runs. |
| `printing.py` | Registers five default print formats and prepares company branding and document data. | Print setup, default formats, and data supplied to templates. |
| `attendance_setup.py` | Installs Project map/radius and private QR definitions; invoked during app setup. | Metadata/schema only; existing records are not backfilled. |
| `site_qr.py` | Validates one site point, creates/rotates private QR credentials, and renders A4/PDF/SVG posters. | Poster access checks Project read/print; rotation also requires manager/write access. |
| `units.py` | Updates unit labels and performs a guarded, one-time cleanup with backup and reversal journal. | Site-wide unit labels and availability. |
| `modules.txt` | Registers the Construction Core module. | Framework module discovery and organization. |
| `__init__.py` | Python package initialization and app version. | Package/version metadata. |
| `config/` | Currently only an empty `__init__.py`. | No custom configuration logic currently lives here. |

`hooks.py` runs `units.install_units` and `setup.after_install` on installation.
Its `after_migrate` hook calls `setup.after_install` again. Consequently, migrations reapply
app-managed custom fields, form properties, navigation, labels, and print defaults. Manual UI
changes to the same app-managed settings may be replaced. Editing `setup.py` alone does not
immediately apply its definitions to the database.

### Server business rules: `overrides/`

| File | Responsibility and edit effects |
| --- | --- |
| `project.py` | Project validation checks new/reassigned crew before creating a cost center and synchronizing material prices. Shared helpers calculate dashboard/report costs. Changes can affect project saves, pricing, and historical cost displays. |
| `employee.py` | Enforces automatic User creation on Employee insert and validates optional Site Pay/certificate date ranges on saves, including API/import requests. Does not calculate or post salaries. |
| `buying.py` | Validates site selection, allowed materials, and invoice buyers; assigns project/cost center to purchase rows; supplies material search. Changes affect what users can purchase and save. |
| `purchase_invoice.py` | Creates supplier payments through standard Payment Entries, validates payment requests, prevents duplicate retries, and supplies purchase/payment history. Changes can affect actual accounting records and displayed balances. |
| `expense_claim.py` | Implements quick expenses, resolves defaults/fallback employee, and configures auto-approved, paid Expense Claims. Changes affect actual expense creation and submission. |
| `item.py` | Forces Items to non-stock during validation. This applies to Item saves across the site. |

The folder name does not mean every file replaces an ERPNext class. Most functions are
additional document event handlers or callable APIs connected through hooks and browser scripts.
Server validation must protect business rules even when users bypass the browser through APIs/imports.

Employee `validate` calls `overrides.employee.validate_site_pay`. The optional fields are
`custom_site_pay_type`, `custom_site_base_rate`, and `custom_site_overtime_multiplier`, grouped
under `custom_site_pay_section` in Salary. Once configured, pay type must be Hourly/Daily/Monthly,
rate must be finite and positive, and multiplier must be finite and at least 1. Unconfigured
records retain a blank pay type and empty/zero numeric values. Rate currency follows Company;
Employee permissions, designation, and HRMS default shift are reused. `setup_employee_pay` adds
or updates field definitions without employee backfills. Its HRMS custom-field anchor keeps the
section inside Salary despite Frappe 16's section-ordering behavior.
The same validation event also calls `validate_worker_certificates` on all certificate rows;
the parent hook is required because child controller validation does not run automatically on
parent saves. It reuses the standard date-range validator. The optional `custom_worker_certificates`
table is under `custom_worker_certificates_section` on Overview. Each row requires Certificate
Name, Issue Date, and Expiry Date; expiry may equal but cannot precede issue. Expired certificates
are permitted as history. The table is marked No Copy for normal form duplication. Employee
permissions govern its child rows. No file upload or expiry-notification workflow is added.
`setup_employee_pay` reloads the child definition before creating its Table field, preserving
existing Employee values. It applies through the existing install/migrate hook and targeted setup.
The same setup uses Property Setters to hide Employee's Joining/Exit/Profile tabs, Salutation, Company
Details section, email/preferences (including Unsubscribed), accommodation-type fields, permanent
address, and Emergency Contact section. Address & Contacts retains Mobile and Current Address.
Company remains required and uses standard new-document defaults. This applies across the site
and all interface languages; fields and saved values remain intact. Installation/migration
reapplies the visibility settings.
Employee Family Background, Health Details, Health Insurance section, CTC, and Payroll Cost
Center are also hidden. `payroll_cost_center` now fetches `company.cost_center` with
`fetch_if_empty=1`, using the existing Company default rather than a new settings document or
per-worker choice. Native link validation applies the default for form/API saves; existing
explicit values are preserved. CTC is not replaced with a common salary amount: each worker's
agreed rate remains in Site Pay. This does not change project cost centers or posted entries.

Create User Automatically is hidden with a default of 1. Employee `before_insert` calls
`enable_employee_user_creation`, enforcing 1 and rerunning the standard email requirement even
when an API/import explicitly sends 0. ERPNext's normal `after_insert` creates the User, assigns
its Employee role, links it, and handles standard permissions/notifications. No custom account
creation code or role grants are added. Existing Employee settings are not backfilled because
this standard checkbox is set-only-once and account creation belongs to insertion.

The standard `personal_email` field is relabeled Login Email, required/visible on new records,
and placed immediately after `user_id` in User Details through an Employee field-order Property
Setter. Other fields retain their current order. This lets ERPNext's own `before_insert` read
the email without a duplicate custom field or JavaScript-only synchronization. Its short help
explains account creation on save. Existing email values remain unchanged and Address & Contacts
keeps its simplified layout.
User ID and Create User Permission are hidden controls, not removed fields. ERPNext still writes
the linked `user_id` and uses its existing enabled `create_user_permission` default for new
employees. Existing links and permission values are retained; no permission grants are changed
by hiding these controls. User Details therefore only needs Login Email when creating employees.

`validate_project_employees` compares child row names and employee links with the saved Project.
New/reassigned rows require an active, open site, an active employee from the same company,
Employee select permission, and no duplicate assignment on that site. Unchanged historical rows,
including old duplicates, remain intact and may be removed; company changes revalidate all rows.
Only new/reassigned rows refresh the fetched employee name. This check runs before the existing
project accounting/pricing side effects. No employee pay amounts are exposed on the crew list.

Purchase costs include submitted invoice totals after relevant tax, discount, and rounding
adjustments, net of returns. Payments reduce amounts due without adding the same cost again.
The allowed-material estimated quantity is stored, but the buying validator currently checks
material membership rather than enforcing that quantity as a purchase cap.

### Browser assets: `public/`

`branding.py`, connected by the `update_website_context` hook, sets the initial splash image
for `/desk/construction-management` and `/desk/construction-core` (including subroutes).
This runs during server rendering, before browser scripts, preventing the ERPNext loading-logo
flash on refresh. Other routes retain their existing splash; no Website Settings are changed.
Clear the site cache to load the hook. No asset build, migration, or translation changes needed.

| File | Responsibility and edit effects |
| --- | --- |
| `js/project.js` | Project dashboard, purchase/expense actions, active same-company crew picker, and short crew help. Changes affect the Project screen. |
| `js/employee.js` | Filters Employee Gender choices to Male/Female and removes new-Gender creation from that picker. Keeps the standard Gender Link and master records. |
| `js/buying.js` | Project material selection, price-list/cost-center values, invoice field visibility, payment history, and payment dialog. Changes affect purchase-form interactions. |
| `js/construction_core.js` | Construction theme/favicon activation, sidebar translations, and retaining the Construction sidebar on print routes. Changes affect navigation and branding. |
| `js/uom_list.js` | Defaults the Units list to enabled units. Changes affect initial list filtering. |
| `css/construction_core.css` | Construction colors, sidebar, cards, dashboards, child-table headers/rows/empty states/actions, and dark-theme adjustments. Changes affect screen appearance. |
| `images/construction.svg` | Bundled construction artwork; affects references to that asset. |
| `images/malek-icon.webp` | App icon and construction favicon. |
| `images/malek-print-logo.png` | Fallback print logo when Company has no logo. |
| `.gitkeep` | Directory placeholder with no runtime behavior. |

Browser scripts handle interaction and presentation. Hiding fields or filtering choices in
JavaScript does not enforce a server-side restriction.

Print navigation retains Construction when entered from its sidebar. For an existing shared
Printing URL or an unscoped print URL, the browser resolves the document to a Construction
sidebar only when that sidebar is present in the user's permitted boot data and lists that
DocType. The framework then updates the URL without adding a browser-history entry. Explicit
routes from other business apps and unrelated Printing documents retain their normal behavior.
The plain navigation script URL is versioned in `hooks.py` so a normal reload fetches this
correction even when the older script is cached. Document/PDF permissions still apply normally.

### Document definitions: `construction_core/doctype/`

A DocType defines fields and document behavior. Materials/crew and worker certificates are child
tables on Project/Employee. Standalone attendance DocTypes hold visits and private credentials or
pending registrations. Rows live in the database.

| File | Responsibility and edit effects |
| --- | --- |
| `project_allowed_item/project_allowed_item.json` | Material, name, unit, agreed rate, and estimated quantity fields. Changes affect Allowed Site Materials row structure after synchronization. |
| `project_allowed_item/project_allowed_item.py` | Currently a minimal controller with generated type annotations. Add server behavior here if needed; preserve the generated block. |
| `project_employee/project_employee.json` | Employee link and fetched employee-name fields. Changes affect Assigned Employees row structure. |
| `project_employee/project_employee.py` | Currently a minimal controller for employee rows. |
| `employee_worker_certificate/employee_worker_certificate.json` | Required certificate name, issue date, and expiry date columns for Employee's optional certificate table. |
| `employee_worker_certificate/employee_worker_certificate.py` | Minimal child controller; parent Employee validation enforces the date range. |
| `site_attendance_qr/` | Private encrypted site-token record; guarded internal writes, no ordinary role permissions. |
| `attendance_registration/` | Private pending signup details until native email/password verification. |
| `attendance_device/` | Unique credential hashes and revocation history; guarded internal writes. |
| `site_work_session/` | Project-linked actual periods, GPS/source evidence, review flags and immutable planned-hour snapshots; read access follows Project. |

The allowed-material field definitions also appear in initial-creation code in `setup.py`.
Keep those definitions consistent when changing fields. Renaming a field requires considering
existing data, scripts, reports, and API callers; changing a JSON identifier alone is insufficient.

### Cost report: `construction_core/report/project_cost_detail/`

| File | Responsibility and edit effects |
| --- | --- |
| `project_cost_detail.json` | Report registration, type, reference DocType, and roles. |
| `project_cost_detail.py` | Report filters, columns, rows, summaries, and explanatory message; reuses `overrides/project.py` for cost data. |
| `project_cost_detail.js` | Browser filters and print-branding preparation. |
| `project_cost_detail.html` | Branded report print/PDF layout. |

Change shared cost calculations in `overrides/project.py`, report columns in the report Python
file, browser controls in its JavaScript, and printed layout in its HTML.

### Navigation definitions

| File | Responsibility and edit effects |
| --- | --- |
| `construction_core/workspace/construction_management/construction_management.json` | Construction Hub content, shortcuts, and grouped links on the landing page. |
| `construction_core/sidebar/construction_core/construction_core.json` | Sidebar sections and destinations. |
| `construction_core/.frappe` | Empty Frappe module marker. |

Setup explicitly reloads the workspace, sidebar, and report definitions. Adding a navigation
link exposes a destination; it does not implement that feature or grant access to its records.
Employees has its own group/card in both navigation definitions, with Employee Profiles and
General Attendance. The Employee form retains its standard permissions. General Attendance and each Project attendance tab share permission-scoped visit data.

### Templates: `templates/`

| File | Responsibility and edit effects |
| --- | --- |
| `print_formats/construction_document.html` | Shared Jinja template for Project, Purchase Invoice, Purchase Order, Payment Entry, and Expense Claim. Changes affect those printed layouts. |
| `print_formats/construction.css` | Shared print fonts, spacing, tables, totals, and branding. |
| `pages/__init__.py` | Empty placeholder; no custom page implementation currently lives here. |

Printing uses data prepared by `printing.py` and shared helpers. Template changes affect output;
the templates do not themselves post accounting entries. Use a separately named Print Format
for manual variants because app-managed format definitions are refreshed by setup.

### Translations: `translations/`

`en.csv`, `it.csv`, and `ar.csv` contain English, Italian, and Arabic display translations.
English also contains unit-label overrides. Keep all three files current with user-facing text
changes, following `AGENTS.md`. Translate displayed labels, not identifiers or business data.

### Upgrade patches

`patches.txt` registers `patches/simplify_construction_units.py`, which calls
`units.cleanup_units()`. Cleanup protects referenced units, requires a complete backup, and
writes a reversal journal before changing enablement. Completed patches are tracked in Patch Log;
editing an already-completed patch does not automatically rerun it.

### Tests: `tests/`

| File | Coverage |
| --- | --- |
| `test_project_dashboard.py` | Totals, returns, taxes, shared invoices, dates, permissions, and report consistency. |
| `test_employee_pay.py` | Optional/invalid pay settings, user creation, certificate date ranges, crew permissions/duplicates/history, multi-site assignments, and validation before accounting side effects. |
| `test_material_purchase.py` | Buyer validation, payments, accounts, permissions, duplicate requests, and history. |
| `test_units.py` | Referenced-unit protection, backup failures, reversal journal, and completed cleanup. |
| `test_printing.py` | Print defaults, logos, permissions, and shared data helpers. |
| `test_translations.py` | Coverage, matching translation keys, placeholders, and integrity. |
| `test_branding.cjs` | Theme, favicon, sidebar translations, and print-route branding. |
| `test_splash.py` | Server-rendered Construction splash on workspace and scoped routes; preserves other routes and background contexts. |
| `test_purchase_invoice_actions.cjs` | Invoice actions and payment-history actions. |
| `test_print_templates.cjs` | Print-template checks. |

Except for the top-level package version, the app's other `__init__.py` files are package
markers with no custom behavior. Generated `__pycache__/` files are disposable Python bytecode;
edit source files instead. Tests validate behavior; editing them does not change running features.

## Applying and checking edits

| Change | Usual application step |
| --- | --- |
| Plain public JS/CSS | Reload; refresh browser cache if stale. |
| Hook-loaded form scripts | Clear site cache and reload the form if stale. |
| Python behavior | Development reload or restart the relevant server/worker processes. |
| DocType JSON or setup/navigation definitions | Migrate the intended site to synchronize/apply definitions. |
| Translations | Clear the intended site's cache and reload; no migration solely for translation files. |
| Bundled frontend assets | Rebuild affected assets. |
| Documentation only | No site rollout required. |

From the Bench root, the local site commands are:

```bash
# Refresh cached site metadata/translations when needed.
bench --site impresamalek.localhost clear-cache

# Apply schema, pending patches, and app setup only when the change requires it.
bench --site impresamalek.localhost migrate

# Required translation integrity check; also run checks relevant to changed behavior.
env/bin/python -m unittest construction_core.tests.test_translations
```

Migration changes the database and reapplies app-managed settings. Confirm the intended site
and understand pending patches before running it. A source change can alter historical report
calculations without rewriting submitted ledger records; changing payment/submission code can
instead affect actual accounting documents.

## Frappe site attendance

`attendance_setup.py` installs the optional Project map/radius, private QR, device, registration,
and work-session DocTypes plus Employee review markers. `setup.after_install` invokes it, so
migrations reapply definitions. Attendance records belong to this app; native HRMS daily Attendance
and automatic payroll stay independent. Site sessions are the later project-costing source.

- `site_qr.py` validates map/radius and owns encrypted poster tokens. Site Attendance QR has no
  ordinary role permissions; mutations require a request-local trusted scope. Poster download GETs
  never create tokens. Project read/print protects poster actions and manager/write protects rotation.
- `registration.py` owns site-scoped signup and authenticated completion. Attendance Registration
  is a private pending record. New Website Users are created directly with their chosen password,
  bypassing emailed verification links, and gain Employee linkage/role upon sign-in. Existing emails
  are not reassigned or modified. Manager notifications are deduplicated after commit and restricted
  by Employee/Project access.
- `attendance.py` owns status, GPS checks, browser hashes, sessions, atomic transfers, and resets.
  Site Work Session stores captured times/GPS/source, original times and Versions; Attendance
  Device stores unique credential hashes and revoked history. Employee row locks plus current-read
  queries protect transitions; dedicated DB-only mutation requests retry deadlocks up to three times.
  Neither DocType permits ordinary create/write/delete, even through a normal form/import route.
- `attendance_shifts.py` protects Project shift selection and reuses native Shift Types without
  editing shared rows. New visits snapshot concrete planned dates/allowance through the shared
  session creator, including manual entries. Project override precedes Employee.default_shift;
  no configured shift yields an empty optional plan. Overnight end times move to the next day.
- `attendance_management.py` supplies filtered/paginated history, current presence, company-scoped
  employee identity search, missed visits and atomic bulk closure. `public/js/attendance_management.js`
  is shared by the Project tab and General Attendance Desk page. Historical company changes are
  blocked once a site has visits; record creation rechecks the locked current Project company.
- `www/site-attendance.html` and `www/site_attendance.py` render the no-cache QR landing/signup
  page. `public/js/site_attendance.js` and `public/css/site_attendance.css` provide the mobile flow.
  Device credentials are HttpOnly/SameSite cookies, Secure on HTTPS. Revoked browser credentials
  stay blocked; a replacement browser or cleared site data is required after an employer reset.
- Employee JS/list JS expose review guidance, setup confirmation and a Needs setup queue.
  `overrides/employee.py` protects QR/review markers and requires employer-completed pay setup
  before QR workers enter Salary Slip calculation. Existing non-QR payroll stays unchanged.

GPS is captured only at attendance actions; these browser controls do not prove physical-device
identity or prevent forged browser GPS. Production requires HTTPS and reachable map tiles.
First-scan registration uses regular email and password setup without requiring email verification.
No offline attendance is stored. Targeted rollout uses
`bench --site impresamalek.localhost execute construction_core.attendance_setup.setup_site_attendance`
and a site cache clear; no historical pay, attendance, or employee backfill is performed.

## Change history

This history starts with the documentation task below. The file guide describes existing code;
it is not a claim that this task implemented or verified all existing features.
Append future entries using the same fields, recording actual checks and rollout status.

### 2026-10-21 — Add developer guide and change-documentation rules

- **Files:** `DOCUMENTATION.md`, `AGENTS.md`, `README.md`.
- **Change and reason:** Added the workspace/file guide and edit-effect explanations so developers
  can locate behavior. Added requirements to maintain documentation, record each logical change,
  and explain non-obvious decisions in comments/docstrings. Linked the guide from the README.
- **Behavior:** Documentation and agent instructions only; application behavior is unchanged.
- **Validation:** Reviewed the guide against the app's file inventory and active hooks. Local
  Markdown links, code fences, and whitespace checks passed. From the Bench root,
  `env/bin/python -m unittest construction_core.tests.test_translations` passed (1 test).
  Runtime/accounting tests were not run because this change only edits documentation.
- **Rollout and limits:** No migration, cache clear, or restart needed. Agent instructions guide
  future work but do not automatically enforce documentation or retrofit comments across old code.

### 2026-10-21 — Repair existing Printing URLs for Construction documents

- **Files:** `construction_core/public/js/construction_core.js`, `construction_core/hooks.py`,
  `construction_core/tests/test_branding.cjs`, `README.md`, `DOCUMENTATION.md`.
- **Change and reason:** The prior navigation fix only retained an existing Construction context.
  Old `/desk/printing/print/...` bookmarks still selected the shared Printing app. Resolve these
  and unscoped print URLs through a permitted Construction sidebar that lists the document type.
  Versioned the plain browser script URL to avoid reusing the cached previous implementation.
- **Behavior:** Existing construction print links return to the Construction sidebar/theme and
  use its URL. New Print actions, reloads, return-to-form navigation, and PDF downloads work.
  Explicit other-app contexts, unrelated print documents, and users without a Construction
  sidebar keep the standard resolver behavior. No business documents or translations changed.
- **Validation:** The new old-bookmark regression failed before the fix, then all six branding
  tests passed using the installed sidebar resolver. JavaScript syntax and translation integrity
  checks passed (one translation test). Chromium checks with browser caching enabled passed for
  the exact legacy URL pattern, normal reload, unscoped print link, return to Project, another
  Print action, branded preview, and PDF download, with no console exceptions. Visually reviewed
  the dark-theme preview. Repository whitespace checks passed.
- **Rollout and limits:** Cleared `impresamalek.localhost` cache to reload the versioned script
  hook; no migration needed. Existing tabs need one normal reload. Browser checks used a
  temporary Administrator session that was removed afterward; other roles were covered by
  permitted-sidebar test fixtures, not separate live logins. Physical printing and the full
  accounting suite were not rerun because the change only affects browser navigation/loading.

### 2026-10-21 — Save the employee-pay task checklist

- **Files:** `EMPLOYEE_PAY_TASKS.md`, `DOCUMENTATION.md`, `README.md`.
- **Change and reason:** Saved the agreed work as a sequential checklist with Employee pay setup
  marked next. Recorded manual salary amounts, payments/advances, project allocations, statements,
  expiry alerts, deferred QR attendance, and the visible 25 − 15 = 10 minute deduction example.
  Added instructions for recording completion and keeping the next task current.
- **Behavior:** Documentation only; no employee-pay features, database changes, or UI changes.
- **Validation:** Reviewed the checklist against the agreed scope and checked local documentation
  links. `env/bin/python -m unittest construction_core.tests.test_translations` passed (1 test).
  Repository and new-file whitespace checks passed. Runtime/accounting tests were skipped
  because this change only adds planning documentation.
- **Rollout and limits:** No migration, cache clear, or restart needed. All feature tasks remain
  unchecked. Later tasks need their individual implementation details resolved before coding.

### 2026-10-21 — Complete employee-pay Task 1

- **Files:** `construction_core/setup.py`, `construction_core/hooks.py`,
  `construction_core/overrides/{employee,project}.py`, `construction_core/public/js/project.js`,
  `construction_core/construction_core/sidebar/construction_core/construction_core.json`,
  `construction_core/construction_core/workspace/construction_management/construction_management.json`,
  `construction_core/tests/test_employee_pay.py`, `construction_core/translations/{en,it,ar}.csv`,
  `EMPLOYEE_PAY_TASKS.md`, `README.md`, `DOCUMENTATION.md`.
- **Change and reason:** Added three optional Site Pay inputs to Employee with short practical
  help, and an Employees link in the existing Construction Projects navigation group. Reused
  crew assignments, added a filtered picker/help, and enforced new-assignment rules on the
  server without invalidating unchanged historical rows. Recorded the user's preference for
  uncluttered screens and useful contextual help in the ongoing checklist; Task 2 is next.
- **Behavior:** Employers can store agreed pay settings; project users can select permitted
  active workers from the same company. No default employee rates, salary calculations,
  payment entries, or attendance capture were introduced. Existing employee/crew data remains
  unchanged. All new labels, help, and validation messages have English/Italian/Arabic entries.
- **Validation:** 33 Python tests passed across employee pay, project costs, material purchases,
  and translation coverage; 6 branding JavaScript tests and Project script syntax passed.
  Targeted local setup ran twice without changing field definitions or existing employee/crew
  values. Live Employee validation accepted unconfigured/valid pay and rejected a negative rate.
  Browser checks covered optional/required fields, contextual help, filtered crew selection,
  desktop/mobile layout, and translated Italian/Arabic rendering using temporary dictionaries
  and RTL assets without changing saved user languages. Construction navigation remained active
  on the Employee form, and the browser reported no runtime errors. Whitespace checks passed,
  preserving the existing CSV line endings. An initial material-test invocation from the Bench
  root could not find the upstream logger path; rerunning from `sites/` passed.
- **Rollout and limits:** Applied the targeted employee-field and navigation setup on
  `impresamalek.localhost` and cleared its cache. No full migration or unrelated setup was run.
  Reload existing forms. The browser check uses a temporary Administrator session removed on
  exit; restricted Employee selection is unit-tested, not checked with separate live role
  accounts. QR attendance, calculated salaries, payments/advances, and other checklist tasks
  remain deferred. Full upstream ERPNext/HRMS suites were not run.

### 2026-10-21 — Hide Employee Joining and Exit tabs

- **Files:** `construction_core/setup.py`, `README.md`, `DOCUMENTATION.md`, `EMPLOYEE_PAY_TASKS.md`.
- **Change and reason:** Added two Employee tab visibility Property Setters to the existing
  employee setup so site staff have fewer tabs to navigate. Kept the underlying fields and data.
- **Behavior:** Joining and Exit are hidden across the site's Employee forms and all UI languages.
  No labels or messages were added, so translation catalogs require no new entries.
- **Validation:** Required translation integrity test passed (1 test), and whitespace checks
  passed. Local Chrome verified both tabs hidden, Salary still visible, underlying fields
  retained, unchanged Employee records, and no browser errors. Temporary admin session removed.
  Salary/accounting suites were not rerun because only tab visibility changed.
- **Rollout and limits:** Ran targeted `setup_employee_pay` on `impresamalek.localhost` and cleared
  its cache; reload open forms. This visibility setting applies site-wide. No salary or attendance
  behavior changes; the next planned task remains Task 2.

### 2026-10-21 — Simplify Employee contact and company details

- **Files:** `construction_core/setup.py`, `README.md`, `DOCUMENTATION.md`, `EMPLOYEE_PAY_TASKS.md`.
- **Change and reason:** Extended the existing Employee visibility settings to hide email and
  email preferences, accommodation-type fields, permanent address, Emergency Contact section,
  Company Details section, Salutation, and Profile tab. Address & Contacts retains Mobile and
  Current Address.
- **Behavior:** Existing values are preserved. Company remains required with standard defaults.
  No labels or messages were added; the same field identifiers hide controls in every language.
- **Validation:** Required translation integrity test passed (1 test) and whitespace checks
  passed. Chrome verified hidden tabs/sections/fields, visible Mobile and Current Address,
  unchanged existing Employee records, and required Company defaults on a new unsaved Employee.
  Visually reviewed the simplified contact screen; no browser errors. Temporary admin session
  removed. Accounting tests were skipped because only form visibility changed.
- **Rollout and limits:** Ran targeted `setup_employee_pay` on `impresamalek.localhost` and cleared
  its cache. Reload open forms. Visibility applies site-wide; standard company defaults must
  remain configured for new employees. No full migration required. Task 2 remains next.

### 2026-10-21 — Enable automatic accounts for new employees

- **Files:** `construction_core/setup.py`, `construction_core/hooks.py`,
  `construction_core/overrides/employee.py`, `construction_core/tests/test_employee_pay.py`,
  `construction_core/translations/{en,it,ar}.csv`, `README.md`, `DOCUMENTATION.md`,
  `EMPLOYEE_PAY_TASKS.md`.
- **Change and reason:** Enabled and hid Create User Automatically for new employees, with
  server enforcement for API/import inserts. At the user's selected location, moved the existing
  Personal Email control into User Details as Login Email, required when creating an employee,
  with short translated help. Reused native ERPNext validation and account creation.
- **Behavior:** New employees create linked User accounts through the standard flow. Existing
  links and historical checkbox/email values remain unchanged; there is no bulk account creation.
  Address & Contacts retains only Mobile and Current Address. New text covers all three languages.
- **Validation:** All 13 employee-pay/user-creation tests and the required translation integrity
  test passed; whitespace checks passed. Repeated local setup preserved field order and existing
  employee values. A real Employee insert with an explicit disabled flag created the linked,
  enabled User with Employee role and employee-specific permissions; the transaction was rolled
  back and Employee/User counts and existing employee values verified unchanged. Test mail methods
  were suppressed. Missing email was rejected despite a disabled input flag. Chrome verified the
  hidden/on checkbox, required Login Email/help inside User Details, simplified contacts, and no
  browser errors; visually reviewed the new form. Temporary browser session removed.
- **Rollout and limits:** Applied targeted `setup_employee_pay` and cleared local site cache;
  no full migration. Standard User creation permissions and email/duplicate checks still apply.
  Live test account creation suppresses messages and rolls back all Employee/User changes.
  Existing employee flags remain set-only-once; enforcement applies to creation, not historical
  backfills. Full accounting/upstream suites and real welcome-email delivery were not checked.

### 2026-10-21 — Hide manual Employee user controls

- **Files:** `construction_core/setup.py`, `README.md`, `DOCUMENTATION.md`, `EMPLOYEE_PAY_TASKS.md`.
- **Change and reason:** Hid User ID and Create User Permission beside the already-hidden
  automatic-creation switch so the new Employee form only asks for Login Email in User Details.
- **Behavior:** Account linking and default access restrictions remain automatic. Underlying
  links, permission values, and existing accounts are retained; no fields or access rules removed.
  No new labels/messages were added, so translation catalogs need no new entries.
- **Validation:** Required translation integrity test passed (1 test); whitespace checks passed.
  Chrome verified Login Email as the only visible User Details input on a new employee, hidden
  User ID/permission controls, automatic-creation and permission defaults still 1, unchanged
  existing Employee records, and no browser errors. Temporary browser session removed.
  Account-creation/accounting suites were not rerun for this visibility-only change.
- **Rollout and limits:** Applied targeted `setup_employee_pay` on `impresamalek.localhost` and
  cleared site cache; reload open forms. No new users or access grants created. Task 2 remains next.

### 2026-10-21 — Simplify Employee gender, health, and accounting inputs

- **Files:** `construction_core/setup.py`, `construction_core/hooks.py`,
  `construction_core/public/js/employee.js`, `README.md`, `DOCUMENTATION.md`, `EMPLOYEE_PAY_TASKS.md`.
- **Change and reason:** Limited the Employee Gender picker to Male/Female without deleting
  Gender master records. Hid Family Background, Health Details, Health Insurance, CTC, and
  Payroll Cost Center. Reused Company Default Cost Center as the native fetch-if-empty default
  for payroll cost center, retaining existing explicit values and individual Site Pay rates.
- **Behavior:** Fewer Employee controls and one shared accounting default per company. No data
  deletion, accounting posting, or new settings document. No new display strings; gender filter
  identifiers remain untranslated and other Gender values are retained for historical records/APIs.
- **Validation:** Required translation test passed (1 test), Employee script syntax and whitespace
  checks passed. Native link validation fetched the Company main cost center for an empty
  employee field and retained an explicit alternative. Verified the default is a valid leaf
  cost center. Chrome's real Gender search returned only Female/Male, disabled new-Gender
  creation from the picker, and confirmed requested health/pay controls hidden while Site Pay
  and account defaults remain available. Visually reviewed Salary; no browser errors or Employee
  record changes. Temporary browser session removed. No accounting entries were created.
- **Rollout and limits:** Applied targeted employee setup and cleared `impresamalek.localhost`
  cache. No full migration. Existing explicit payroll allocations are not overwritten; this
  default does not replace project cost centers. Task 2 remains next.
  Full payroll/accounting suites were not rerun; existing API/historical Gender values remain
  allowed because the requested restriction applies to Employee's picker.

### 2026-10-21 — Add employee worker certificates and dates

- **Files:** `construction_core/setup.py`, `construction_core/hooks.py`,
  `construction_core/overrides/employee.py`, `construction_core/tests/test_employee_pay.py`,
  `construction_core/construction_core/doctype/employee_worker_certificate/{__init__.py,employee_worker_certificate.py,employee_worker_certificate.json}`,
  `construction_core/translations/{en,it,ar}.csv`, `README.md`, `DOCUMENTATION.md`, `EMPLOYEE_PAY_TASKS.md`.
- **Change and reason:** Added an optional Worker Certificates section to Employee Overview
  with a repeatable table of Certificate Name, Issue Date, and Expiry Date. All added rows require
  the three values. Parent validation reuses Frappe's date-range check and rejects expiry before
  issue for form/API/import saves. No Copy prevents normal duplication from carrying certificates
  to another worker. Added concise help and English/Italian/Arabic translations.
- **Behavior:** Employees may have multiple certificates, including expired history. Existing
  profiles need no new data. No new tab, file-upload feature, accounting changes, or alerts.
- **Validation:** 15 employee tests and required translation integrity test passed; whitespace
  checks passed. Browser confirmed the Overview section, help, column order, editable rows,
  preserved simplified controls, and no runtime errors; visually reviewed the certificate grid.
  Repeated targeted setup retained field order and existing Employee values. Live Employee saves
  persisted/reloaded two certificate rows, rejected reversed dates and each missing required
  field, and omitted certificates when copying with No Copy respected. All test record changes
  were rolled back and existing Employee/certificate rows verified unchanged. Temporary browser
  session removed. Accounting and real reminder-delivery tests were not run.
- **Rollout and limits:** Applied targeted `setup_employee_pay` on `impresamalek.localhost` to
  synchronize the new child DocType and Employee fields, then cleared cache. No full migration.
  Automatic expiry reminders remain pending in Task 6; Task 2 is still the next salary task.

### 2026-10-21 — Bring QR attendance into the employee-pay plan

- **Files:** `EMPLOYEE_PAY_TASKS.md`, `README.md`, `DOCUMENTATION.md`.
- **Change and reason:** Replaced the deferred QR phase with sequential pending tasks for QR
  check-in/out, shift/attendance review, and calculated earnings before payments and site costing.
  Retained completed Task 1, simple screens, manual adjustments, and the explicit late-deduction
  explanation. Renumbered later tasks through Task 8 and preserved historical completion notes.
- **Behavior:** Planning documentation only. QR capture is now the next task; no attendance,
  salary, accounting, permissions, or database behavior changed.
- **Validation:** Required translation integrity test passed (1 test). Task-order, next-task,
  deduction-example, and plan whitespace checks passed; repository whitespace check passed.
  Runtime/browser/accounting tests were skipped because no application code changed.
- **Rollout and limits:** No migration or cache clear needed. QR scan workflow/site-presence
  controls and pay conversion rules must be resolved within their respective tasks before rollout;
  the plan does not claim these features are implemented.

### 2026-10-21 — Match child tables to Construction's warm theme

- **Files:** `construction_core/public/css/construction_core.css`, `construction_core/hooks.py`,
  `README.md`, `DOCUMENTATION.md`.
- **Change and reason:** Replaced generic child-grid colors with scoped theme variables, warm
  accented headers, alternating row shading, readable empty states, and a rounded action area.
  Styled the native Add row button using its existing Espresso variables. Editable cells use
  the theme's card background so they remain compatible with dark mode. Versioned the plain CSS
  hook so browsers retrieve this revision on a normal reload.
- **Behavior:** Certificates, crew, materials, and other child tables share Construction's style
  while that app is active. Native grid controls, required/error indicators, dimensions for
  filtered headers, row editors, permissions, and scrolling remain in place. No data, schema,
  calculations, or display strings changed; existing English/Italian/Arabic labels are reused.
- **Validation:** Translation integrity passed (1 test); all 6 branding JavaScript tests passed.
  Local Chrome checks covered empty/populated certificate grids, native add/edit/expand/remove,
  alternating rows, button keyboard focus, desktop light/dark, mobile RTL without page overflow,
  reduced motion, translated native empty/action labels and certificate name in all three
  languages, and removing the theme on app exit. Visually reviewed desktop and mobile captures;
  no browser runtime exceptions. Draft edits were not saved; temporary sessions were removed.
  Repository whitespace checks passed. Full accounting/HRMS suites were not rerun for CSS changes.
- **Rollout and limits:** Cleared `impresamalek.localhost` cache; existing tabs need a reload.
  No build, migration, new dependency, or framework edit. Styling uses Frappe's current grid
  markup and Espresso variables; check these selectors after framework upgrades. Native narrow
  tables retain horizontal scrolling rather than squeezing date columns into unreadable widths.


### 2026-10-21 — Show Construction branding during refresh

- **Files:** `construction_core/branding.py`, `construction_core/hooks.py`,
  `construction_core/tests/test_splash.py`, `README.md`, `DOCUMENTATION.md`.
- **Change and reason:** Added a scoped server-rendering context hook to replace the inherited
  ERPNext splash image before Desk scripts execute. Reused the existing Malek icon and framework
  splash template rather than hiding the logo after it has already appeared.
- **Behavior:** Construction workspace and scoped list/form/print URLs show the Malek loading
  logo on initial load and refresh. Other apps retain their existing splash. No settings, data,
  display strings, or translation catalogs changed.
- **Validation:** Two splash regression tests, the required translation test, and all six existing
  browser-branding JavaScript tests passed. Local Chrome with page JavaScript disabled verified
  workspace/list/print splash images and normal cached reloads, plus the unchanged Accounts
  splash. Visually reviewed the initial logo capture; no browser exceptions. Temporary session
  removed. Changed-file whitespace checks passed; the whole working-tree check reports existing
  CRLF translation rows outside this change, which were left intact. Full accounting suites and
  separate restricted-role logins were not checked because this only changes a public image.
- **Rollout and limits:** Cleared `impresamalek.localhost` cache; refresh existing tabs. No build,
  migration, or framework edit. Unscoped legacy URLs use their original splash until the browser
  resolves them into Construction; subsequent canonical Construction reloads use the new logo.

### 2026-10-21 — Complete QR Task 2A: site location, poster, and employee navigation

- **Files:** `attendance_setup.py`, `site_qr.py`, setup/hooks, Project JS, private Site Attendance QR
  DocType, General Attendance page scaffold, sidebar/workspace, QR poster template, translations,
  `tests/test_site_qr.py`, README, task checklist, and this guide.
- **Change and reason:** Added an optional single map pin/radius to Project, an explicit Site QR
  action, open/PDF/SVG/print options, replaceable encrypted credentials, a branded A4 poster,
  and independent Employees navigation. Site QR URLs identify projects without exposing credentials
  on the Project API. Parent row locks serialize creation/rotation; GET downloads do not mutate.
- **Behavior:** Existing projects remain usable without locations. Saved configured sites produce
  large 175 mm QRs. Manager replacement invalidates previous posters. No attendance capture yet.
- **Validation:** Ten QR unit tests and translation integrity test passed. JS syntax passed.
  A live local check verified encrypted credential creation/reuse/rotation, old-token rejection,
  scalable SVG, and exactly one A4 PDF page. All test record changes were rolled back; the poster
  was visually reviewed without clipping. Local phone-camera scanning remains for later rollout.
- **Rollout and limits:** Applied targeted attendance setup and workspace reload locally. Existing
  Project metadata hides mandatory Company without a schema default; native custom-field metadata
  validation failed on that unrelated setting. Installation now uses Frappe's trusted-definition
  ignore_validate option for these app-owned field definitions only, preserving business-record
  validation and Company settings. No full migration. Clear cache/reload before browser use.

### 2026-10-21 — Complete QR Task 2B: verified registration and phone attendance

- **Files:** `attendance.py`, `registration.py`, private Attendance Device/Registration and Site
  Work Session DocTypes/controllers, `attendance_setup.py`, Employee overrides/scripts/list script,
  hooks, website page/controller/CSS/JS, translation catalogs, new attendance/registration/employee
  setup tests, README and task checklist.
- **Change and reason:** Added first-scan native email/password verification, reviewed Employee
  setup, privacy-scoped attendance, fresh GPS/radius checks, single-browser bindings, IN/OUT and
  atomic site transfers. Added request replay handling and current database reads under Employee
  locks; a real concurrent first-check-in deadlock led to bounded request-boundary retries.
- **Behavior:** Verified workers may record attendance before pay setup; profiles/visits are flagged,
  pay remains blank, and salary calculation is blocked until employer confirmation. Unassigned
  same-company workers are accepted. Old device hashes are retained and remain revoked on reset.
- **Validation:** 57 QR/attendance/registration/employee unit tests passed before the extra setup
  guard tests; those eight additional guard tests also passed. Translation integrity passed for
  B source/UI. Live native signup/password/linking/permissions/notification deduplication passed
  with delivery suppressed and transaction rollback. Browser guest form, mobile IN/transfer/OUT,
  saved confirmations/history and mobile width passed without runtime errors. Live GPS/device,
  generic-API restrictions and project-restricted manager checks passed. Two database connections
  verified identical retries create one visit/device and different employees both succeed.
  Temporary fixture cleanup encountered a naming-series deadlock during parallel verification;
  completed cleanup separately and verified browser accounts/projects/visits/sessions absent.
- **Rollout and limits:** Applied targeted local definitions and cleared cache. No full migration or
  payroll/accounting entries. Real SMTP delivery, physical QR scanning and real-phone GPS are not
  verified. Project/general employer views and shifts continue in Tasks 2C/2D.

### 2026-10-21 — Complete QR Task 2C: employer attendance and corrections

- **Files:** `attendance_management.py`, General Attendance page JS, shared attendance-management JS,
  Project/Employee scripts, attendance setup/hooks, site/company guard, translations, management
  tests and employee setup/company tests, README and task checklist.
- **Change and reason:** Added one employer view across permitted sites and a Project tab using
  the same records. Added date/employee/project/open/review filters, pagination, current presence,
  unassigned/stale labels, manager bulk closure and missed-work entry with reasons and Version audit.
  Identity lookup exposes only names within permitted project companies. Browser reset is on Employee.
- **Behavior:** Managers may close forgotten visits now or at actual past times and add complete
  missed intervals. Overlap/future/reversed times and unauthorized corrections are rejected. Generic
  writes remain protected. No attendance is inferred from planned hours or crew membership.
- **Validation:** Twelve management and eleven setup/company guard tests passed. Live rollback
  tests covered manual entries/retries, overlap rejection, stale/current/historical views, atomic
  bulk closure and unchanged retries, failed mixed batches, Version audit, identity lookup through
  native link search, manager correction and ordinary-worker denial. Browser verified General and
  Project lists, bulk closure and missed-work dialog with no runtime errors; screenshots reviewed.
  Test-harness navigation/object-serialization waits were corrected; all test fixtures removed.
- **Rollout and limits:** Applied the Project attendance tab through targeted setup and cleared
  local cache. Company edits with historical attendance are forbidden; current Project locking
  closes the concurrent first-visit/company-change race. Real phone/SMTP/physical print remain
  unchecked; planned-shift setup continues in Task 2D. No financial entries created.

### 2026-10-21 — Complete QR Task 2D and final end-to-end verification

- **Files:** `attendance_shifts.py`, attendance session creation/serialization and schema,
  attendance setup/hooks, Project/mobile/employer UI, site map validator, QR and shift tests,
  translation catalogs, README and task checklist.
- **Change and reason:** Added optional Project planned start/end and editable grace through
  native Shift Type reuse/creation. Protected the server-owned Project link, retained native
  shift-duration validation, supported overnight/zero-allowance/default/empty plans, and snapshot
  concrete planned dates on new visits. Fixed map-pin removal to normalize an empty optional
  collection and canonicalized pin properties for safe native Leaflet rendering. Versioned website
  assets; Desk uses Frappe's own asset versioning because this loader rejects explicit URL queries.
- **Behavior:** Planned/actual times appear together. Existing shared shifts and saved visit plans
  retain their values after a different site plan is selected. No attendance, payroll, deductions,
  or accounting entries are inferred from shifts. The checklist now points to attendance approval
  and payable-time rules before salary calculations.
- **Validation:** All 131 app Python tests passed after final changes; required translation integrity
  test passed from Bench root; all three JavaScript suites and script syntax checks passed. Native
  rollback checks verified Shift Type creation/reuse, Project guards, employee fallback, zero grace,
  long/overnight plans, pure Project Manager permissions and historical snapshot preservation.
  Real two-connection attendance checks passed with current Project locking. Final browser flow
  passed for signup form, mobile GPS simulation/IN/transfer/OUT, employer closure/manual entry,
  project/general views, visible default dates, actual map/QR/PDF/SVG/print HTTP actions, saved
  planned hours, Italian text and Arabic RTL; no runtime errors. Screenshots visually reviewed.
  Earlier browser runs caught stale website assets and an incompatible manual Desk URL version;
  both were corrected before the final pass. Temporary fixtures and test shifts were removed.
- **Rollout and limits:** Applied targeted local attendance schema/setup and cleared site cache;
  no full migration, production deployment, historical backfill or financial posting. Existing tabs
  require reload. Real outgoing-email delivery, physical phone GPS/camera and physical printer
  checks were not performed. Browser binding cannot identify a phone across cleared data/browsers,
  and browser GPS is not tamper-proof. HTTPS/outgoing email are required for production use.

- **Optional cleanup review:** Automatic approval review rejected a later orphan-artifact cleanup
  because broad deletion predicates did not sufficiently prove ownership. No deletion ran. Active
  temporary business records were removed; unverified orphan credential/audit metadata remains
  untouched. This does not block attendance features. A read-only reference list is at
  `/tmp/attendance-cleanup-review.json` for a separate cleanup decision; it contains no credentials.

### 2026-10-24 — Apply 8-token brand color palette globally across Frappe Desk

- **Files:** `construction_core/public/css/construction_core.css`, `construction_core/public/css/site_attendance.css`, `construction_core/hooks.py`, `construction_core/tests/test_palette.cjs`, `DOCUMENTATION.md`.
- **Change and reason:** Applied the brand's 8-token color palette (`primary: #12223C`, `secondary: #FC811B`, `accent: #FFB21B`, `background: #FFFFFF`, `surface: #F6F6F6`, `textPrimary: #12223C`, `textOnDark: #FFFFFF`, `border: #E5E5E5`) globally across Frappe Desk at `:root` and `[data-theme="light"]`, rather than restricting styling only when the active sidebar app is `construction_core`. Added comprehensive styling for standard HTML tables (`table.table`), child tables (`.form-grid`), and report datatables (`.datatable`) with safety-orange header accent borders, soft gray headers, zebra striping, and cell dividers. Bumped asset cache versions to `?v=20261024.2` in `hooks.py`. Provided dark mode mappings for `[data-theme="dark"]`.
- **Behavior:** All Desk modules, forms, child tables, reports, lists, buttons, inputs, and sidebar navigation share the cohesive brand palette. Construction-specific workspace components (header gradient, cost cards, shortcuts) retain their customized layout while adopting the new navy/orange/gold tokens. Native Frappe core files remain 100% untouched.
- **Validation:** 16 Node.js unit tests passed across all suites (`test_palette.cjs`, `test_branding.cjs`, `test_print_templates.cjs`, `test_purchase_invoice_actions.cjs`). Token HEX codes, table rules, and framework variable mappings verified.
- **Rollout and limits:** Bumped asset query versions in `hooks.py`. Changes apply on browser reload or bench cache-clear. No schema changes or data migrations required.
