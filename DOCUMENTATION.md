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
| `docs/CLIENT_GUIDE.html` | Self-contained English client showcase and operating guide, with navigation, workflow instructions, fictional examples, demo runbook and current limits. No scripts, external assets or site data. |
| `docs/CLIENT_GUIDE.pdf` | Shareable A4 export of the client guide. Regenerate after editing the HTML; use background graphics and disable browser headers/footers. Check pagination, links and text against the source. |
| `DOCUMENTATION.md` | This guide and the maintained change history. |
| `EMPLOYEE_PAY_TASKS.md` | Ordered employee-pay checklist, agreed rules, completion notes and remaining operational limits. Tasks 1–8 are implemented. |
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
| `setup.py` | Creates custom fields including optional Employee Site Pay, Document Expiry and Worker Certificates, seeds translated construction project types, simplifies forms, and invokes other setup functions. | Database-backed configuration applied on installation and migration. |
| `purchase_invoice_setup.py` | Defines material-purchase sections, buyer fields, payment-history area, and item-column visibility. | Purchase Invoice and item form structure when setup runs. |
| `printing.py` | Registers five default construction formats plus an optional internal Salary Slip statement; prepares branding and authorized persisted data. | Print setup, permission checks and template data; native salary print default is retained. |
| `attendance_setup.py` | Installs Project map/radius and private QR definitions; invoked during app setup. | Metadata/schema only; existing records are not backfilled. |
| `site_qr.py` | Validates one site point, creates/rotates private QR credentials, and renders A4/PDF/SVG posters. | Poster access checks Project read/print; rotation also requires manager/write access. |
| `attendance_reviews.py` | Derives whole workdays, allocates eight regular hours, snapshots approval, and invalidates reviews on source changes. | Manager approval/correction APIs, review permissions, and history protection. |
| `employee_portal.py` | Serves allowlisted profile, work history, and submitted payslip data for the current employee. | Read-only self-service; never accepts a client-selected employee. |
| `expiry_alerts.py` | Sends private document/certificate reminders to permitted employee managers, with native Desk/email delivery. | Scheduled at 09:00 site time; inclusive 30-day catch-up window, stable per-date identities and recipient row locks; email needs an outgoing account. |
| `attendance_summaries.py` | Builds private previous-workday lateness summaries and deduplicates Desk/email creation. | Scheduled at 09:00 site time; requires outgoing email when recipient email is enabled. |
| `payroll_setup.py` | Installs payroll definitions and native salary-accounting fields/Pay Employees Page. | No financial, employee/rate/calendar backfills or account/role changes; preserves existing definitions and rejects conflicts. |
| `site_payroll.py` | Calculates reviewed work into native Salary Slips, manages native assignments/adjustments, and protects history. | Employee-locked manager APIs, native lifecycle guards, permission hooks, and attendance-period protection. |
| `site_payments.py` | Posts native salary accrual/settlement journals, funds native Employee Advances, derives balances and reverses postings. | Employee-locked accounting APIs, native permissions, request replay and native-route/reference guards. |
| `site_labor.py` | Allocates saved salary components to sites/company costs and reads permitted finalized snapshots. | Exact rounding, frozen cost-center dimensions, payroll-only dashboard/report costs and legacy warnings. |
| `public/js/site_payments.js`, `construction_core/page/pay_employees/` | Standard Pay Employees page, confirmation dialogs and accounting history. | Records existing money movements; never initiates bank transfers. |
| `units.py` | Updates unit labels and performs a guarded, one-time cleanup with backup and reversal journal. | Site-wide unit labels and availability. |
| `modules.txt` | Registers the Construction Core module. | Framework module discovery and organization. |
| `__init__.py` | Python package initialization and app version. | Package/version metadata. |
| `config/` | Currently only an empty `__init__.py`. | No custom configuration logic currently lives here. |

`hooks.py` runs `units.install_units` and `setup.after_install` on installation.
Its `after_migrate` hook calls `setup.after_install` again. Consequently, migrations reapply
app-managed custom fields, form properties, navigation, labels, and print defaults. Manual UI
changes to the same app-managed settings may be replaced. Editing `setup.py` alone does not
immediately apply its definitions to the database.

Project Type is a translated DocType, so its Link labels and searches use the active language.
The Project form limits its picker to New Build, Renewal / Renovation, Finishing, and Maintenance;
existing generic types and project references are retained. This picker restriction does not
change API/import validation or delete other Project Type records.
Project setup hides From Template, keeps Timeline expanded, and requires Estimated Project Cost
(Budget). Existing projects missing a budget need one when next saved; no values are backfilled.
The former site-material table and the app-managed Project link to its buying price list are
hidden while their stored values remain. A saved buying price list is used as the purchase default.
Purchase Orders and Purchase Invoices use the standard item picker without checking the old
site-specific list; existing project, buyer, cost-center and standard purchase validation remains.

### Server business rules: `overrides/`

| File | Responsibility and edit effects |
| --- | --- |
| `project.py` | Project validation checks new/reassigned crew before creating a cost center and synchronizing material prices. Shared helpers calculate dashboard/report costs. Changes can affect project saves, pricing, and historical cost displays. |
| `employee.py` | Enforces automatic User creation on Employee insert and validates optional Site Pay/certificate date ranges and orders certificates by expiry on saves, including API/import requests. Does not calculate or post salaries. |
| `buying.py` | Validates site selection and invoice buyers; assigns project/cost center to purchase rows; retains the old material search endpoint for compatibility. |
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
table is under `custom_worker_certificates_section` in the Certificates tab. Each row requires Certificate
Name, Issue Date, and Expiry Date; expiry may equal but cannot precede issue. Expired certificates
are permitted as history. The table is marked No Copy for normal form duplication. Employee
permissions govern its child rows. No file upload is required; `expiry_alerts.py` reuses these dates for private reminders.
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
| `js/employee.js` | Filters Employee Gender choices to Male/Female and sorts Worker Certificates and renders the four-column expiry overview with live days-left badges on opening/date changes without marking an unchanged form dirty. Keeps native editing and row identity. |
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
| `project_allowed_item/project_allowed_item.json` | Legacy material, name, unit, agreed rate, and estimated quantity fields; existing rows are retained. |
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

`construction_core/report/site_labor_detail/` registers a payroll-manager-only Script Report with
company/project/employee and period-end date filters. Its Python file reads `site_labor.get_rows`;
its JavaScript defines the filters. It includes company non-site costs when no project is selected.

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
| `print_formats/employee_statement.html` | Internal employee statement from persisted finalized salary components and live settlement totals, with company branding, EN/IT/AR labels and isolated bidirectional amounts. |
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
| `test_employee_pay.py` | Optional/invalid pay settings, user creation, certificate date ranges/order/identity, crew permissions/duplicates/history, multi-site assignments, and validation before accounting side effects. |
| `test_material_purchase.py` | Buyer validation, payments, accounts, permissions, duplicate requests, and history. |
| `test_units.py` | Referenced-unit protection, backup failures, reversal journal, and completed cleanup. |
| `test_printing.py` | Print defaults, logos, permissions, and shared data helpers. |
| `test_employee_statements.py` | Persisted-only print data, exact component totals, read/print gates and finalized-only scope; rollback-only native translated print, payment reversal and own/restricted/guest access checks. |
| `test_expiry_alerts.py` | Inclusive timing boundaries, renewal/retry identities, manager permissions, opt-outs, escaping and failed email rollback. Includes rollback-only native date-query, notification-privacy and restricted-manager checks. |
| `test_translations.py` | Coverage, matching translation keys, placeholders, and integrity. |
| `test_site_payments.py`, `test_site_payments.cjs` | Amount/precision, FIFO, balance, permission/reference guards, request replay, rollback and browser retry/route behavior. |
| `test_site_labor.py`, `test_site_labor_native.py` | Exact allocation, manager privacy, saved dimensions, multi-site salary, native ledger/cancellation/amendment and adjustment-only project permissions. Native fixtures roll back. |
| `test_site_payments_native.py` | Native salary/GL/advance integration, partial and advance-only settlements, carry-forward, cancellation and failed-posting atomicity. Requires an initialized site; fixtures roll back. |
| `test_employee_certificates.cjs` | Stable expiry ordering, expired/blank dates, date edits, row identity/no dirty flag, merged four-column overview, safe escaping, blue/red boundaries, intermediate colours, singular/overdue/today text and empty state. |
| `test_branding.cjs` | Theme, favicon, sidebar translations, and print-route branding. |
| `test_project_types.cjs` | Project form's construction-type filter and selection-only picker. |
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

### Workday review and employee self-service

`attendance_reviews.py` groups visits by the first saved planned-start date, otherwise arrival date;
transfer request/checkout IDs carry that date across sites and midnight. Legacy records use the same
derivation without a backfill. It currently reads one employee's full visit history under the Employee
lock; persist/index workdays if long histories become costly. Equal-timestamp transfers retain the
original arrival for lateness. Only that first arrival is compared with its saved allowance.

Review subtracts explicit unpaid-break/excluded minutes from captured seconds, then allocates 28,800
regular seconds chronologically. Positive excess must be explicitly approved as overtime. Exclusions
need reasons; exceptions need acknowledgement/reason, open visits cannot be approved, and Employee pay
setup must be complete. Rates are not used to calculate money in this phase.

Private submittable `Site Attendance Review` and child `Site Attendance Review Visit` store source
times, plans, provenance, source reasons, deductions, allocations, reviewer, and approval time. Only
trusted review actions can mutate these records. Manager APIs are `preview_workday`, `approve_workday`,
`reopen_workday`, and `correct_visit`; their selected visit determines employee/workday on the server.
Every affected project requires read/write access before details are returned. Review lists/documents
also enforce project visibility. General/Project attendance displays an approved boolean for visible
visits without returning a cross-site review document or its details.

Approval rechecks source/setup fingerprints and one-active-review status using current database reads
under the same Employee lock as QR writes. Request IDs/signatures protect retries. The Site Work
Session controller invalidates submitted reviews in the source transaction on insertion, correction,
or trusted deletion. Original scan times/provenance and Version audit remain intact. Cancelled review
snapshots are retained. Cancellation deliberately keeps Frappe backlink checks enabled: submitted
site Salary Slips link these reviews and corrections then require eligible cancellation or financial adjustments.

`www/my-work.html`, `www/my_work.py`, `public/js/my_work.js`, and `public/css/my_work.css` provide the
no-cache mobile page with Work/Pay/Profile sections. Its controller supplies the app translation
catalog before JavaScript runs because website pages lack Desk's translation boot dictionary.
`employee_portal.py` resolves and rechecks the active Employee from the current User under lock.
Allowlisted responses omit employer notes, trust flags, GPS/device data, and bank details. Payslips
require matching employee/company, submitted status, and native read permissions. Existing Salary
Slips include Task 4 site salary calculations and finalized earned totals. Task 5 adds own site salary
payments, advance recovery and remaining balances; employee editing remains absent.

The `attendance_summaries.py` cron hook runs at 09:00 site time. It reports only beyond-grace first
arrivals from the previous workday, scoped to each enabled manager's project read/write permissions.
The recipient User lock and deterministic Notification Log name protect concurrent/repeated dispatch.
Native Alert avoids implicit duplicate email; the explicit Email Queue creation and Desk record share
a transaction/savepoint. Failure rolls both back for that recipient and logs an error; retry the
method the same day after resolving mail configuration. Existing notification preferences are respected.

Tests `test_attendance_reviews.py`, `test_employee_portal.py`, and `test_attendance_summaries.py` cover
allocation, grouping, grace, trust/permission boundaries, snapshots, retries, privacy, and dispatch
failure handling. Setup loads child/parent review definitions; scheduler synchronization registers
the cron hook. No financial posting or automatic historical approval/backfill occurs.

GPS is captured only at attendance actions; these browser controls do not prove physical-device
identity or prevent forged browser GPS. Production requires HTTPS and reachable map tiles.
First-scan registration uses regular email and password setup without requiring email verification.
No offline attendance is stored. Targeted rollout uses
`bench --site impresamalek.localhost execute construction_core.attendance_setup.setup_site_attendance`
and a site cache clear; no historical pay, attendance, or employee backfill is performed.

## Site salary calculation (Task 4)

`payroll_setup.setup_site_payroll` reloads the `Site Payroll Workday` child and
`prepare-site-salary` Page, creates Employee/Salary Slip/Additional Salary metadata, enables native
Salary Slip Versions, and adds System Manager document permissions without replacing the standard
HRMS permissions. Private Salary Slip snapshots, fingerprints, request identities and cancellation
reasons use permission level 1 for HR/System Managers; employee responses remain explicit allowlists.
It seeds five dedicated Salary Components and Weekly/Monthly Salary Structures per existing Company.
Existing conflicting definitions fail validation instead of being overwritten. No employees, rates,
calendars, assignments, payslips, payments or accounting entries are backfilled.

`site_payroll.calculate_pay` uses Decimal arithmetic and approved seconds, with eight-hour daily
proration, fixed monthly base, inclusive calendar-day joining/leaving proration, and agreed monthly
normal-days divisors. Time is never converted through rounded display hours. Each monetary day
component is rounded half-up once to native currency precision. Native review Float snapshots retain
nine decimal places, so consistency checks compare seconds at that storage precision; timestamps are
compared exactly and money uses the saved approval totals. Source/rate/allowance/calculation snapshots
are immutable after submission. Current Employee Site Pay settings apply to the full period; native
Salary Structure Assignments select frequency/eligibility and intentionally do not add another rate.

Native component formulas consume read-only calculated Salary Slip fields. Depends On Payment Days,
tax, benefits and accrual flags are disabled for the dedicated components. `validate_slip` runs after
HRMS and rejects unexpected rows, changed amounts, double payment-day proration, loans, or other
incompatible calculations. Native payroll settings and unrelated structures/slips are preserved.
Site slips normalize native float totals to the snapshotted currency precision and retain that
amount in net_pay, rounded_total and amount in words, avoiding an additional whole-unit rounding
loss in later payments/prints. Ordinary HRMS rounding settings/behavior remain unchanged.

Manager POST methods in `construction_core.site_payroll` are `setup_employee_payroll`,
`preview_salary`, `prepare_salary`, `submit_salary`, `cancel_salary`, `add_adjustment` and
`cancel_adjustment`. Mutations reuse Employee row locks and the attendance transaction retry helper.
The preparation/submit APIs use source fingerprints and request identities; submission reruns complete
workday review, employment, assignment, adjustment, permission, overlap and monetary checks. Ordinary
native save/submit/cancel, REST and Payroll Entry paths cannot bypass site payroll lifecycle guards.
Ordinary native slips also reject overlapping site slips after an assignment/frequency change;
their other payroll behavior is preserved.
Current periods may be previewed but only completed periods may be submitted. Native joining/leaving
and Inactive validation remain intact. Weekly periods are Monday-Sunday and monthly periods are
calendar months; a frequency transition requires a boundary valid for both schedules.

The Employee setup action creates native Holiday List Assignments and Salary Structure Assignments
only through an explicit manager action; it preserves existing calendars and assignments. Native
payroll calendar, company payable-account and monthly normal-days prerequisites must be entered by
the employer. No holidays, weekly rest days, contract rates or effective dates are invented.

Adjustments use one-time native Additional Salary records with dedicated credit/deduction components,
a required private reason, no overwrite, and optional native reference to the original Salary Slip.
Only compatible submitted records in the selected period are consumed; native links protect consumed
adjustments and referenced history. Amounts cannot be negative: the component type supplies direction.
Excessive deductions block preparation and remain pending without automatic capping/carry-forward.
Native cancellation restrictions and native net-pay >= 0 validation remain in force. Unsettled salary
may be cancelled with a reason and prepared again as a native amendment; downstream accounting/payroll
references require financial adjustments instead of changing finalized history.
Cancelled Salary Slips and Additional Salary records cannot be deleted through native/API actions;
their snapshots and Versions remain available. Draft salary removal still requires employee and
whole-workday management access. The guarded pending-adjustment cancellation API authorizes HR
Managers in addition to the native System Manager role without changing ordinary HRMS cancellation
permissions or bypassing native backlink checks.

The shared attendance invalidation path invokes `protect_attendance` before changing approval. It
compares original/resulting workday groupings against submitted site salary periods, including new
historical days, deletions, moved visits and connected transfers. A protected change rolls back the
whole source transaction; cancelling an eligible salary releases the period. Each submitted slip also
has native Link fields to its attendance reviews and native payroll assignment.

UI: Employee actions load `public/js/site_payroll.js`; the new Page uses its standard Frappe controls.
`site_salary_slip.js` provides preview, final confirmation, cancellation and amendment navigation;
`site_additional_salary.js` cancels pending adjustments with a reason. Asset loading uses the native
unversioned frappe.require path because the installed loader adds its own version and rejects query
strings when detecting file extensions. Page route options are captured before async asset loading,
and absent values are omitted so Frappe cannot serialize undefined dates into the URL.

My Work reuses submitted Salary Slips and adds safe saved workday/calculation details and
`employee_portal.get_earned_totals`, grouped by currency with native permissions and authenticated
ownership filters. It does not combine a second earnings ledger, expose manager notes/internal flags,
claim payment from salary submission alone. Task 5 adds separately derived payment/balance totals.
All new labels/messages are kept in en/it/ar CSV.

## Internal employee statements (Task 7)

The optional `Internal Employee Statement` Print Format is installed by the existing
`printing.setup_construction_print_formats` hook. The five existing construction print defaults
are retained; Salary Slip's native default is not changed. Entry points are Pay Employees,
submitted site Salary Slip and the expanded own payslip in My Work. Native print preview also
offers this format with its Language selector; direct links use the active EN/IT/AR language.

`construction_print_context` dispatches salary printing to `employee_statement_context`, which
reloads the persisted Salary Slip before checking both native read and print permissions and
requiring a submitted site salary. Client JSON cannot supply another company or altered amounts.
Existing salary permission hooks enforce employee ownership and manager company/employee/project
scope. My Work only advertises the link when native print permission is present.

The template reuses `company_print_branding` and `construction.css`, showing saved native base,
overtime, credit adjustments, late/adjustment deductions and net earned. `site_payments.salary_balance`
supplies live paid/recovered/balance totals, excluding cancelled journals and unused advances.
The timestamp and translated notice explain that earnings cover the salary period while settlement
totals are current at printing. Money uses the saved calculation precision; negative deduction
rows explain the net. Arabic inherits native RTL and isolates money, identifiers and mixed names.
Only allowlisted fields reach the statement context; notes, flags, snapshots and bank/account
references are omitted. No accounting records are posted and no emails are sent by printing.

Targeted rollout runs the existing print setup, clears the site's cache and reloads open pages;
no schema migration, historical backfill or account changes are required.

## Salary accounting, payments and advances (Task 5)

`payroll_setup.setup_site_payments` installs the `pay-employees` Page and read-only native Journal Entry
kind, employee, Salary Slip, unique request identity, payload fingerprint and cancellation-reason fields.
Employee Advance receives a hidden salary-advance marker and unique request identity. Installation adds
no accounting roles, accounts, mappings, financial records or historical imports. The standard installation
hook calls this setup; targeted rollout also synchronizes the grouped workspace/sidebar and clears cache.
The Employee form hides Employee Advance Account; new employees use the Company's Default Employee
Advance Account. Existing employee-specific values are retained and continue to take precedence.

Manager POST APIs in `site_payments` are `get_balances`, `get_history`, `post_earnings`, `record_advance`,
`preview_payment`, `record_payment` and `cancel_posting`. Writes require native Journal Entry permissions;
advance creation/cancellation additionally requires native Employee Advance permissions. Employee, Company
and Salary Slip scopes remain enforced. Financial mutations reuse Employee locks and the bounded transaction
retry helper. Financial source reads use locking reads after acquiring the Employee lock: an earlier MariaDB
snapshot must not hide a concurrent winner's journal, settlement or updated advance amount. Each native posting
and its related changes use a savepoint, so an internally caught exception still rolls back the complete action.

Earnings post independently of Task 4 finalization: debit saved native earning components, credit saved
deductions, and credit the assigned employee payable for net salary. All five site component accounts must
be enabled company-currency Expense accounts; the payable must be a Liability/Payable account. Entries use
the saved project cost centers for Task 6 allocations and the Company main cost center for non-site costs,
retaining native mandatory-dimension/fiscal-period validation. Older slips without allocations keep their
original company-cost behavior. The Salary Slip's
native `journal_entry` link identifies its sole active accrual. Zero-net slips with nonzero components can post
a balanced accrual; completely zero-value slips create no journal.

Advance issuance atomically submits a marked native Employee Advance and a journal debiting its Receivable
asset and crediting Cash/Bank. Settlement debits the employee payable against the accrual, then credits Cash/Bank
and/or advance receivables with native Employee Advance references and `is_advance=Yes`. Native advance-payment
ledger hooks maintain funded/returned amounts, including cancellation; payroll recovery appears as returned
amount, not an Additional Salary deduction. Expense is recorded once by accrual, never again by payment or recovery.

Amounts use Decimal at saved currency precision; negative, non-finite, sub-precision and zero-value transactions
are rejected. Salary payment plus recovery cannot exceed the latest remaining salary. FIFO recovery cannot exceed
funded, unclaimed, unreturned salary-only advances available by the posting date. Unused advances carry forward
across salary periods; ordinary expense advances are excluded. Dates cannot be future, accrual cannot precede period
end, and settlement cannot precede accrual or its advance funding. Bank payments require a reference. Account
currency conversion, payment batches, bank transfer execution and statutory payroll are excluded.

One Journal Entry represents each logical action. A unique UUID and payload fingerprint return the same submitted
entry on matching retries; changed payloads or cancelled requests require a new request. Settlement confirmation
fingerprints cover balance, allocations, date and payment details and are rechecked under lock. The UI preserves
confirmed inputs/request IDs after an interrupted response. Manager listing batches native journal rows before
balance filtering/pagination, rather than loading every salary as a document. History shows the latest 100 native
entries for the selected employee; older entries remain in native Journal Entry lists.

Native save/submit/update/cancel/trash, amended-from and Auto Repeat paths cannot modify managed journals/advances
or reuse their references outside the controlled APIs. Payment Entry, Expense Claim, Additional Salary and
Unreconcile Payment guards block alternate payment/recovery/reference removal; native reconciliation saves are
guarded too. Unreferenced employee payable movements cannot silently settle an active tracked accrual. Native
accounting unrelated to these records remains unchanged. Cancel settlements before accrual; cancel recoveries before
advance payment. Cancellation retains history and restores native balances. After reversal, native Salary Slip
cancellation/amendment remains available; active accounting continues to protect finalized earnings and attendance.

`employee_portal.get_site_payment_totals` and site payslip details expose ownership-filtered totals only: salary paid,
advances applied, remaining balance and available salary advances, grouped by currency. Ordinary HRMS slips remain
visible without payment tracking. The private site marker is inspected after permission-filtered own-slip lookup,
not used as an employee query filter. Journal references, manager reasons and request fingerprints remain private.

## Project labor costs (Task 6)

`site_labor.calculate` divides saved payroll components without recalculating earnings. Hourly/daily
base and overtime split per workday using their respective approved seconds. Monthly base uses all
approved regular plus overtime seconds across the whole period; a period without site hours assigns
base to company non-site cost. Late deductions follow each workday's first-arrival project. Reasoned
Additional Salary adjustments have an optional protected `custom_site_project` Link; blank means
company non-site cost. Closed projects are valid for corrections, but company and read access are checked.

The existing private Salary Slip JSON snapshot stores `labor_allocations` version 1: per-project
approved seconds, cost center, base/overtime/late/credit/deduction amounts and net cost, plus company
and unresolved totals/count. Largest-remainder allocation operates in integer currency units, with
stable project-name tie breaks, so component totals and net reconcile exactly without negative
rounding leftovers. Net project adjustments can be negative. No second earnings ledger/table is added.
Missing/group/disabled/wrong-company centers remain visibly unresolved; even a zero-net unresolved
row blocks finalization. Preview fingerprints include destinations, so changed centers require a new
preview. Native submitted-snapshot guards freeze the complete allocation thereafter.

`site_payroll.add_adjustment` appends optional `project=None`, preserving existing callers. It checks
company/project access and request retries include attribution. Salary and Additional Salary permission
hooks include adjustment-only projects. Report reads use native permission-filtered Salary Slip queries
plus employee/company/project checks; they do not load current rates or consult current cost-center
mappings. Only Administrator, HR Manager and System Manager can see labor. Other project users receive
no labor amounts or labor-inclusive totals, including through direct report calls and exports.

Project dashboard, Project Cost Detail (including print), and Site Labor Detail share saved submitted
salary allocations, dated at salary period end. Draft/cancelled salary contributes no cost. Accrual
posting status is separate: cancelling accrual does not remove finalized labor, while cancelling salary
does; a submitted amendment replaces it. Existing component account mappings still govern native
accrual, now split by the saved project/center. Payment/advance rows retain Company main cost center
and never create labor expense. Invalid saved centers block posting rather than being remapped.

Legacy snapshots are never backfilled or rewritten. Manager views warn that missing allocations are
excluded from labor totals; legacy accrual retains its original company-cost path. Rollout runs targeted
payroll metadata and workspace/report synchronization, print-format refresh, and cache clear; no broad
migration, financial posting or new account mappings are needed. Read-only local inventory before
implementation found zero site Salary Slips.

## Employee document expiry (Task 8)

`setup_employee_pay` groups Document Expiry and Worker Certificates in a dedicated **Certificates**
tab before Dashboard. A read-only HTML overview precedes the collapsed editing sections,
showing Name (the employee), Certificate, End Date and Days Left across configured identity,
residency and safety dates plus worker certificate rows. Dates are sorted together; absent dates
are omitted. Display values are escaped, date formatting follows the user, and calendar days
follow site time to agree with the reminder scheduler. Days Left is computed on refresh/edits,
never persisted: blue (#2563eb) at 30+ days, interpolating in RGB toward red (#dc2626) at zero;
overdue stays red. Text also distinguishes expiry today and overdue, with a focusable scroll
region on mobile and native table light/dark styling. The saved field-order Property Setter explicitly moves the complete group
because an existing field-order override takes precedence over changed `insert_after` values.
Other Employee fields retain their relative order. Document Expiry remains collapsible.
Three optional Date fields store `custom_id_document_expiry`,
`custom_residency_permit_expiry` and `custom_safety_document_expiry`; all use No Copy and have no
default/backfill. Native Date validation and Employee permissions apply. Existing native passport
fields and all employee/certificate data are retained. Certificates keep their existing required
name/issue/expiry and parent date-range validation; no duplicate certificate dates are introduced.
Certificate rows display earliest expiry first,
including expired history, and blanks last while editing. Stable sorting preserves ties and row
identities. The form sorts on opening/date changes without marking an unchanged form dirty; parent
validation saves the same order and consecutive indices for form/API/import requests. Existing
records are not rewritten in bulk; saved ordering takes effect on their next authorized save.

`expiry_alerts.send_expiry_reminders` runs at 09:00 in site time. It selects dates from today through
30 days ahead, including certificates, and rechecks active Employee status. This sends at the
30-day boundary and catches up newly entered dates or missed jobs up to and including expiry day;
already-expired history is skipped. Recipients are enabled Administrator/HR Manager/System Manager
users with notifications enabled and both read/write permission on that Employee. No employee
recipient flow, dashboard widget, document number, upload or statutory compliance workflow is added.

Each Notification Log is private to its recipient, references its Employee, and uses an escaped,
localized subject/body. Certificate names remain user data. A deterministic hash of recipient,
Employee, source field/certificate row and expiry date identifies the log. The recipient User row
lock serializes concurrent runs before checking/inserting the identity, while a locking log lookup
sees another run's committed result. MariaDB snapshot conflicts retry the whole dedicated job
transaction up to three times; a discarded transaction cannot use its old savepoint. A changed
expiry receives a new reminder; unchanged dates do
not send daily repeats. Native 180-day log retention exceeds the entire 30-day reminder window.
Manually deleting a log while its date is still in the window permits that reminder to be recreated.

Desk Alert and explicit delayed email queue creation share a savepoint; the Alert type does not
also auto-email. Email follows the recipient's notification preference and needs a configured
outgoing Email Account. Queue failure rolls back that reminder, logs an error, and allows retry;
SMTP happens separately through native workers. Scheduler retries use
`construction_core.expiry_alerts.send_expiry_reminders`. No mail account or saved user preference
is changed by setup.

For an existing site, run `construction_core.setup.setup_employee_pay`, synchronize jobs with
`frappe.core.doctype.scheduled_job_type.scheduled_job_type.sync_jobs`, clear cache and reload.
Do not run the reminder job as a rollout check against real recipients; use isolated fixtures and
mocked mail. The test module supports site-independent tests and rollback-only native checks.

## Change history

This history starts with the documentation task below. The file guide describes existing code;
it is not a claim that this task implemented or verified all existing features.
Append future entries using the same fields, recording actual checks and rollout status.

### 2026-10-27 — Simplify Project creation and material purchasing

- **Files:** `construction_core/setup.py`, `construction_core/overrides/buying.py`,
  `construction_core/public/js/buying.js`, `construction_core/tests/test_material_purchase.py`,
  `construction_core/tests/test_purchase_invoice_actions.cjs`, `construction_core/translations/{en,it,ar}.csv`,
  `README.md`, `DOCUMENTATION.md`, `docs/CLIENT_GUIDE.html`, `docs/CLIENT_GUIDE.pdf`.
- **Change and reason:** Hid From Template and the site-material table, kept Timeline expanded,
  made the budget mandatory, and removed the old project-specific material picker and purchase
  validation. Removed the unused validation message in all languages and updated the guides.
- **Behavior:** The standard purchasing item picker and validation remain; saved site-material rows,
  site price lists, project assignments, cost centers, and buyer checks are retained. The required
  budget accepts zero under standard Frappe Currency validation and does not prevent spending.
  Existing projects without a budget need one to save changes; no budget values were backfilled.
- **Validation:** The translation and material-purchase Python suites passed (14 tests); Node
  purchase-action and project-type suites passed. On the local site, all five Project properties,
  missing-budget validation, preserved material-row count, and purchase validation with an item
  outside an existing list were checked. The regenerated A4 guide has 15 pages; its updated site
  and purchasing pages were visually checked. `git diff --check` passed. Browser form interaction
  and submitted purchasing transactions were not tested.
- **Rollout and limits:** Applied Project properties and cleared Project/translation caches locally.
  Other sites need app code deployment, normal migration, process reload, and a browser refresh.

### 2026-10-27 — Translate and focus construction site types

- **Files:** `construction_core/setup.py`, `construction_core/public/js/project.js`,
  `construction_core/translations/{en,it,ar}.csv`, `construction_core/tests/test_project_types.cjs`,
  `README.md`, `DOCUMENTATION.md`.
- **Change and reason:** Marked Project Type as translated, added translations for the four
  seeded construction types, and limited the Project picker to those types.
- **Behavior:** New Build, Renewal / Renovation, Finishing, and Maintenance are displayed and
  searchable in the active language. Existing Project Type records and references are retained;
  API/import validation is unchanged.
- **Validation:** The Node picker test and Python translation integrity test passed. On the local
  site, all four choices and searches passed in English, Italian, and Arabic. `git diff --check`
  passed. A browser interaction test was not run.
- **Rollout and limits:** Applied the translation property and cleared translation and Project Type
  caches on `impresamalek.localhost`. Other sites require normal app migration and a browser reload.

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

### 2026-10-25 — Task 3: whole-workday approval, My Work, and private late summaries

- **Files:** `attendance_reviews.py`, `attendance_summaries.py`, `employee_portal.py`, new Site Attendance
  Review/Review Visit DocTypes and controllers, Site Work Session controller, attendance payloads,
  management/setup/hooks, shared management JS, My Work website/controller/JS/CSS, attendance-page
  link, all three translation catalogs, review/portal/summary and management tests, README, task
  checklist, and this guide.
- **Change and reason:** Added explicit whole-day approval before future payroll, preserving source
  attendance and submitted snapshots. Reused Employee locks, native permissions, Versions, document
  cancellation checks, Notification Log, Email Queue, login, and branded controls. Added employee
  self-service without requiring QR/GPS. Website JavaScript receives the app translation catalog;
  visual verification caught untranslated dynamic labels before that payload was added.
- **Behavior:** Supervisors enter unpaid break/exclusion minutes, approve eight regular hours across
  sites and explicit overtime, acknowledge exceptions, and make reasoned corrections/reopenings.
  Overnight transfers stay together; new/changed attendance invalidates affected approval. Employees
  see their own history/approval totals, current agreed pay, existing submitted payslips, profile,
  assignments, and certificates. Manager lists show Pending/Approved without leaking cross-site review
  details. Daily summaries report first-arrival delay beyond the saved allowance at permitted sites.
  No new salary calculation, payroll posting, payments, advances, balances, WhatsApp, or profile editing.
- **Validation:** All 154 app Python tests passed, including the required translation integrity test.
  Branding (6), purchase actions (3), and print-template JavaScript checks passed; changed JS syntax
  checks passed. The existing palette suite passes 5/6: its primary-button token assertion fails in
  the unchanged attendance stylesheet; both that stylesheet and palette test match HEAD. Native
  rollback checks passed for review/submission/replay, worker denial, own profile/history/payslips,
  source correction, original times, Version audit, and preserved cancelled snapshots. Two independent
  connections verified identical request retries create one approval and competing requests leave
  one active approval. A simulated finalized-earnings backlink exercised native cancellation failure
  and rollback of the source correction. Native restricted Project permissions denied incomplete-day
  access; another employee could not read the synthetic payslip. Native Notification Log creation
  deduplicated the suppressed email-queue call; unit tests covered queue failure rollback/preferences.
  Browser checks passed for approved/pending work, break recalculation/approval, profile, synthetic
  submitted payslip details, missing pay/payslips, keyboard focus, mobile width, Italian, and Arabic
  RTL with translated dynamic labels and no runtime exceptions. Screenshots were visually reviewed.
  Test-harness issues (returning a jQuery object and not awaiting native field setters) were corrected
  before the passing browser runs. Exact temporary business fixtures and test sessions were removed.
- **Rollout and limits:** Applied targeted review/attendance definitions, synchronized scheduler jobs,
  and cleared `impresamalek.localhost` cache. The cron is registered/enabled at 09:00 Europe/Rome,
  the existing site timezone, with the scheduler enabled. No outgoing Email Account exists locally;
  with email enabled, dispatch rolls back the recipient's Desk/email summary until mail is configured.
  Real SMTP delivery was not attempted; no test email was sent. Existing tabs need reload. No full
  migration, historical attendance approval/backfill, upstream-app edits, or new dependencies. Workday
  derivation currently reads one employee's visit history; index persisted workdays if that becomes
  costly. Task 4 must link finalized earnings to submitted reviews before using them for payroll.

### 2026-10-26 — Task 4: approved site work through native HRMS Salary Slips

- **Files:** Added `site_payroll.py`, `payroll_setup.py`, the Site Payroll Workday child/controller,
  Prepare Site Salary Page, shared payroll/Salary Slip/Additional Salary scripts, and Python/JS payroll
  tests. Updated setup/hooks, Employee pay validation/actions, attendance-review invalidation,
  employee portal/My Work script/template/tests, sidebar/workspace, en/it/ar catalogs, README,
  task checklist, and this guide. Task 3 working changes were preserved; no upstream app edits.
- **Change and reason:** Reused native Salary Components, Salary Structures, assignments, Additional
  Salary, Salary Slips, permissions, Versions and native cancellation/backlink checks. No parallel
  earnings document, dependency or payroll engine was introduced. Standard formulas read protected
  server-calculated inputs. Native float totals are checked at currency precision; site slips retain
  cents in net/rounded totals and amount in words without changing ordinary payroll rounding.
- **Behavior:** HR/System Managers explicitly set up native payroll/calendar assignments, preview
  whole approved weeks/months, add reasoned one-time credits/deductions, and confirm complete periods
  and current rates before submission. Daily pay prorates against eight hours; monthly base remains
  fixed with inclusive calendar-day joining/leaving proration. Monthly overtime/deductions use agreed
  normal days; late deductions start off and never duplicate hourly/daily unworked-time reductions.
  Snapshots preserve rates, approvals, plans, allowances, calculations and private source fingerprints.
  Employee locks, complete-site access, stale-preview checks, overlap checks in both site/native
  directions, request replay, native cancellation protections and immutable cancelled history guard
  financial records. New/moved/deleted attendance cannot enter a finalized period. My Work shows own
  submitted slips, saved explanations and finalized earnings without claiming payment. English,
  Italian and Arabic RTL include translated component labels and isolated currency/formula direction.
- **Validation:** All **182 app Python tests** passed, including the explicit translation test.
  Payroll JavaScript regression checks, branding/purchase-action suites, print-template checks,
  changed-script syntax and CRLF-aware whitespace checks passed. Native rollback checks covered
  hourly/monthly/weekly/zero-work amounts, breaks and chronological multi-site transfers, lateness
  25 − 15 = 10 at €12 = €2, sub-second snapshots, fractional-euro rounding, Additional Salary,
  prepare/submit replay, stale rates/source, negative-net blocking, real restricted-manager and
  cross-employee denials, original-slip backlinks, attendance locks, cancellation/amendment,
  preserved Versions/snapshots and deletion protection. Two connections verified identical requests
  return one submitted slip and distinct competitors cannot submit twice. A separate native ordinary
  HRMS structure/assignment/Additional Salary/slip still calculated/submitted 1,020 correctly, with
  SMTP suppressed; native controls remain intact and site fields are conditional at the form's end.
  Browser checks with real temporary HR Manager/employee sessions passed setup, native draft and
  submission, linked adjustment creation/cancellation, own earnings/explanations, empty pay/slips,
  390px mobile width, keyboard focus, Italian and Arabic RTL with no runtime exceptions. Visual review
  caught cached-script/component labels and RTL currency ordering; the final asset revision and bidi
  isolation were rechecked. No test email was queued and no Salary Slip GL entry was posted.
- **Rollout and limits:** Applied targeted payroll definitions and grouped navigation to
  `impresamalek.localhost`, repeated setup to verify preservation, and cleared its cache. Five native
  components and two company Weekly/Monthly structures are installed; no real employee assignments,
  holiday calendars or historical salary were generated. All marked browser business fixtures,
  accounts and sessions were removed; rollback-only checks left no business records. Setup uses the
  employer's explicit native calendar/payable account and requires monthly normal days before real
  monthly calculation. Outgoing email is still absent while native payroll email is enabled; configure
  mail (or use the native preference) before real salary-email submission. SMTP delivery, statutory
  payroll, payments/advances, project labor posting and statements were not implemented/tested here.
  The known unrelated palette assertion from Task 3 was not changed or rerun; no CSS changed in Task 4.
  No full migration or asset build was required. Reload open tabs. Task 5 is next.

### 2026-10-26 — Task 5: salary payments and advances through native accounting

- **Files:** Added `site_payments.py`, `public/js/site_payments.js`, the Pay Employees Page and
  Python/native/JavaScript payment tests. Updated payroll metadata/setup/hooks, grouped workspace/sidebar,
  Employee/Salary Slip actions, employee portal/My Work script/template, en/it/ar catalogs, README and
  employee-pay checklist. Existing Task 3–4 work was retained.
- **Change and reason:** Separated finalized earnings from accounting and settlement. One native accrual
  Journal Entry records the saved components and employee payable; native Employee Advances and journals
  record advances, cash/bank payments and recovery without adding expense or another earnings ledger.
  Required native accounting permissions remain in force; account definitions, mappings and roles are not
  silently changed. Employee locking, current locking reads, unique request payloads, confirmed allocation
  fingerprints and savepoints protect retries/concurrency and failed postings. Native reference, amendment,
  reconciliation/unreconciliation and automatic-repeat paths cannot bypass the controlled workflow.
- **Behavior:** Pay Employees filters submitted site salaries and shows earnings, accounting status,
  paid amounts, advances applied, available salary advances and balance. Recovery is suggested, editable and
  FIFO; unused amounts carry forward. Confirmation supports partial cash payments and advance-only settlement.
  Reasoned cancellation reverses dependencies and restores native balances. My Work exposes own safe totals
  without claiming ordinary HRMS payment tracking. Standalone controls initialize their defaults, ignore
  equivalent late Link-title changes and refresh actual filter changes, preventing disappearing/stale cards.
  English, Italian and Arabic stay current.
- **Validation:** All **197 site-independent Python tests** passed; three native integration tests also
  passed against the initialized local site (those three are skipped by site-independent discovery).
  The explicit translation integrity check passed. The payment, payroll, branding and supplier-payment
  JavaScript suites passed; the new payment suite includes four route/retry/filter regression cases.
  Changed Python/JavaScript syntax and CRLF-aware `git diff --check` passed. Native rollback checks covered
  cent precision, deductions, salary amendment/accrual, full/partial/advance-only settlements, multiple
  advances, cross-period carry-forward, duplicate and cancelled requests, employee deactivation replay,
  cancellation/restored references, closed-period rejection and failure after journal posting. Two ordinary
  native expense advances and their journals still funded correctly and stayed excluded from salary recovery.
  Two independent DB connections verified that identical requests fund once, competing payments cannot
  overpay, and different salary periods cannot recover the same advance twice. Browser checks covered a
  real permitted manager's advance/partial payment, previews/refreshed totals, safe own My Work, mobile width
  and keyboard use, Italian and Arabic RTL; Arabic also covered recovery-only posting and reasoned history
  cancellation. A manager without accounting permissions received native PermissionError. Passing browser
  runs had no runtime exceptions. Full upstream ERPNext/HRMS suites, SMTP and bank-transfer execution were
  not run; no CSS changed and the unrelated palette suite was not rerun.
- **Rollout and limits:** Applied `setup_site_payments` twice to verify repeatability, synchronized the
  workspace/sidebar and cleared `impresamalek.localhost` cache. No migration, asset build, historical import,
  real payment, role grant or rate change. Exact temporary financial/payroll/attendance/project/account/
  calendar/employee/user/session fixtures were removed after native reversal; Company settings and Salary
  Component mappings match their original snapshots. Real use remains blocked until valid company-currency
  payroll Payable and advance Receivable accounts and component Expense mappings are explicitly configured.
  The local payroll payable currently lacks its required type, the default advance account is typed Payable,
  and the five site component mappings are empty; these were preserved. History lists the latest 100 entries,
  with older records available in native accounting. Reload open tabs. Task 6 is next.

### 2026-10-26 — Add client showcase and operating guide

- **Files:** Added `docs/CLIENT_GUIDE.html` and its matching `docs/CLIENT_GUIDE.pdf`; linked both
  from README and added them to this guide's repository map.
- **Change and reason:** Created a shareable English client handout covering the implemented
  app, role/setup prerequisites, navigation and daily operation. Instructions cover site/material/
  crew setup, purchasing and supplier payments, quick expenses, cost reporting/printing, employee
  setup/certificates, QR/GPS attendance, review, salary calculation, native salary payments/advances,
  My Work, notifications and languages. Fictional examples and a prepared 20-minute demonstration
  help present the workflows without implying missing features are available.
- **Behavior:** The self-contained browser guide has internal navigation, responsive layout and
  print styles; the matching A4 PDF has 15 pages, clickable contents and page numbers. Roadmap and
  troubleshooting explain labor-allocation/statement/expiry-alert limits, account/access/mail setup,
  and the distinction between earnings, payment and project cost. No scripts, external assets,
  credentials or client records are embedded. This is an English document, not new runtime UI text;
  the existing en/it/ar application catalogs remain unchanged.
- **Validation:** Checked feature descriptions against current source, navigation, README and task
  checklist. HTML structure/internal targets and offline-asset checks passed. Verified all 15 PDF
  chapters start on their intended pages; visually reviewed the cover, overview, payment, demo and
  help pages. Local Chrome desktop (1280px) and phone (390px) checks passed without horizontal
  overflow; keyboard activation of guide navigation passed. Translation integrity and CRLF-aware
  whitespace checks passed. Full application/accounting suites were not rerun for documentation-only
  changes; live payer permissions, account mappings and email delivery were not revalidated.
- **Rollout and limits:** Open/share the PDF or standalone HTML; no installation, migration, cache
  refresh, business-data change or demo-fixture creation is needed. Regenerate the PDF whenever the
  HTML changes. Examples require an isolated, configured demo site if performed; the handout itself
  does not execute any workflow. Existing Task 3–5 source work and configuration are preserved.

### 2026-10-27 — Reveal the material unit price

- **Files:** `construction_core/purchase_invoice_setup.py`, `construction_core/tests/test_purchase_invoice_layout.py`.
- **Change and behavior:** Keep the standard item section containing Rate and Amount visible. Previously
  the section was hidden even though its fields were enabled, so users could not enter the unit price
  in an expanded material row. Standard invoice calculations and existing amounts are unchanged.
- **Validation:** The purchase layout, material purchase and translation unit suites passed (15 tests).
  Local Property Setters confirmed Rate, Amount and their section are visible. Browser validation was not run.
- **Rollout and limits:** Applied the section visibility Property Setter to `impresamalek.localhost`;
  its DocType cache was cleared by the setter. Reload open invoice forms. Other sites receive the fix
  when the app's existing setup runs after migration.

### 2026-10-27 — Use the company employee-advance account

- **Files:** `construction_core/setup.py`, `README.md`, and this guide.
- **Change and behavior:** Hide Employee Advance Account from the Employee form, retaining the field
  and any stored overrides. New employees use Company → Default Employee Advance Account through the
  existing native and site-payment fallback; account creation is not added to installation hooks.
- **Local configuration:** Reused the existing `Employee Advances - IM` account and existing Impresa
  Malek company default. Corrected its account type from Payable to Receivable after confirming no GL
  entries, Payment Ledger entries or Employee Advance records used it. The account remains an active,
  non-group EUR asset under Loans and Advances (Assets). No employee account overrides existed.
- **Validation:** Employee and translation unit suites passed (16 tests). Local metadata confirmed the
  field is hidden, the company default is correct, and native Employee Advance account-type and currency
  validation passes. No payment was posted; browser and full payroll workflow checks were not run.
- **Rollout and limits:** Applied only the Employee visibility Property Setter and account correction
  on `impresamalek.localhost`; Employee metadata cache was cleared. Reload open Employee forms.
  The existing setup hook preserves the hidden field on later migrations; other sites still need their
  own compatible company advance account. No new UI messages require translation.

### 2026-10-27 — Complete employee-pay Task 6: private project labor costs

- **Files:** New `construction_core/site_labor.py`, `construction_core/construction_core/report/site_labor_detail/`,
  and `construction_core/tests/test_site_labor{,_native}.py`; updated `site_payroll.py`, `site_payments.py`,
  `payroll_setup.py`, workspace synchronization in `setup.py`, `overrides/project.py`, existing Project
  Cost Detail Python/JS/HTML, Project/payroll browser scripts, Project print template, workspace/sidebar,
  focused payroll/payment/project/print tests, all three translation CSVs, README, task checklist,
  client guide HTML/PDF and this guide. Existing purchase/form/documentation edits were preserved.
- **Change and behavior:** Save component-reconciled labor allocations in the private Salary Slip
  snapshot. Split monthly base by all approved site hours; use saved daily regular/overtime weights
  for hourly/daily pay. Late deductions follow first arrival; optional project adjustments otherwise
  use company non-site cost. Missing centers remain visible and block finalization. Snapshots freeze
  project/cost-center dimensions and native accrual posts those saved allocations once, including
  several adjustments for the same component. Payments/recovery add no expense. Manager-only project
  dashboards, cost report/print and Site Labor Detail recognize finalized salary at period end;
  accounting status stays separate. Cancelling salary removes cost; amendment replaces it. Native
  record permissions include adjustment-only sites, with no labor payloads for other project users.
- **Validation:** Local initialized-site `bench run-tests --app construction_core --skip-before-tests
  --lightmode` passed 218 tests, including six native payment/labor tests. The final three native labor
  tests also passed using `--module construction_core.tests.test_site_labor_native` without `--app`,
  covering multiple adjustments and frozen dimensions at posting. A final own-payslip/project-access
  guard passed its focused tests and the three native labor tests. Isolated Python discovery passed
  (219 tests, six native skips); translation coverage passed. Six JS files passed; the broader run has
  one pre-existing `test_palette.cjs` attendance primary-token assertion failure. That test and
  `public/css/site_attendance.css` match HEAD and were not changed. Branded report compiler tests include
  labor totals and escaping. Real manager/project-reader browser checks passed for totals, both direct
  labor report denial paths, keyboard focus, Italian and Arabic RTL/mobile allocation views, with no
  uncaught JS exceptions. Native Project print included Labor Cost; the regenerated client PDF has
  15 A4 pages and updated Task 6 text. Whitespace checks passed with existing CSV CRLF endings allowed.
- **Rollout and limits:** Applied targeted payroll metadata, report/workspace/sidebar and print-format
  setup to `impresamalek.localhost`, cleared cache and verified repeatability twice. Business counts,
  Company defaults and Salary Component account mappings were unchanged by setup. Native fixtures
  rolled back; exact temporary browser fixture/session/audit records were removed. No historical
  financial records were rewritten/backfilled; legacy snapshots warn and retain company-cost accrual.
  Reports scan permitted company snapshots; add an index if history volume justifies it. Reload open
  forms. Tasks 7–8, real bank transfers and SMTP delivery remain outside this change.

### 2026-10-27 — Complete Task 8 employee document expiry alerts

- **Files:** `construction_core/setup.py`, `construction_core/hooks.py`, new
  `construction_core/expiry_alerts.py`, `construction_core/tests/test_expiry_alerts.py`,
  `construction_core/translations/{en,it,ar}.csv`, `EMPLOYEE_PAY_TASKS.md`, `README.md`,
  `DOCUMENTATION.md`, `docs/CLIENT_GUIDE.html`, `docs/CLIENT_GUIDE.pdf`.
- **Change and reason:** Added three optional No Copy expiry dates in a collapsible Employee
  Overview section and reused existing certificate dates. Registered a private manager reminder
  job at 09:00 site time. The inclusive 30-day window handles on-time, late-entry and missed-run
  reminders without historical expired-document spam. Employee read/write permissions, enabled
  manager roles and notification preferences control delivery. Stable source/date identities and
  User row locks prevent repeated/concurrent notices. A native concurrency check exposed MariaDB
  snapshot conflicts; bounded whole-transaction retries recover without using discarded savepoints.
- **Behavior:** One reminder per recipient/Employee/document/date, localized and escaped, with an
  Employee link. Renewed dates can remind again. Active employees only; no daily-screen widgets,
  document numbers, uploads, duplicate certificate fields or existing-data backfills. Native Desk
  Alert and explicit delayed email queue creation share a savepoint; failed queues remain retryable.
  All three UI catalogs and current operating/client guides describe the available feature.
- **Validation:** Site-independent discovery passed (230 tests, eight native tests skipped),
  including required translation coverage. Two native expiry tests passed using an initialized
  local site with rollback-only employee/user/notification fixtures and mocked mail. Verified real
  due-date queries, first/last-day and expired/outside boundaries, certificate reuse, renewal and
  repeated delivery, restricted-manager access, employee denial to manager Notification Logs,
  email opt-outs, queue rollback and bounded snapshot retries. Two simultaneous database connections
  produced exactly four unique reminders and four mocked email calls for four due fixture documents.
  Repeated targeted setup preserved all existing Employee/certificate values and field order;
  optional Date/No Copy metadata and the registered cron job were verified. Real browser checks
  passed in EN/IT/AR with the section collapsed by default, readable translated date fields and
  Arabic mobile RTL; no uncaught runtime errors. Client PDF regenerated and inspected at 15 A4
  pages, including the revised employee instructions. Whitespace checks passed with the existing
  CSV CRLF convention (`git -c core.whitespace=cr-at-eol diff --check`).
- **Rollout and limits:** Targeted `setup_employee_pay`, scheduler job synchronization and cache
  refresh applied locally to `impresamalek.localhost`; repeatability checked. Native fixtures rolled
  back; committed concurrency/browser fixtures, exact notifications and session removed. The site's
  persistent disabled Bench test setting was retained: native verification used an initialized-site
  unittest runner instead of enabling `bench run-tests`. No existing employee values, saved user
  language preferences or accounting mappings changed. No outgoing Email Account is configured;
  configure it or opt out of notification email for Desk-only reminders. SMTP and actual scheduled
  dispatch were not tested, and no test email was sent. Scheduler/workers must be running. Manual
  deletion of a reminder during its 30-day window allows recreation. Task 7 remains pending.

### 2026-10-27 — Group and sort Employee certificates

- **Files:** `construction_core/setup.py`, `construction_core/overrides/employee.py`,
  `construction_core/public/js/employee.js`, `construction_core/tests/test_employee_pay.py`, new
  `construction_core/tests/test_employee_certificates.cjs`, the three translation catalogs,
  `README.md`, `EMPLOYEE_PAY_TASKS.md`, `DOCUMENTATION.md`, `docs/CLIENT_GUIDE.{html,pdf}`.
- **Change and reason:** Grouped the existing document expiry dates and Worker Certificates into
  one Certificates tab before Dashboard. Explicitly moved the complete group in the existing
  field-order Property Setter so upgrades cannot leave fields behind in Overview. Certificate
  rows sort by expiry ascending (expired first; blanks last while editing), stably for equal dates.
  Form opening and date edits update the grid; native Employee validation persists matching order
  and consecutive row indices for normal/API/import saves. Existing date-range/required-field
  validation remains in force. Row identities and dates retain the existing reminder keys.
- **Behavior:** No duplicate fields or bulk business-data rewrite; old records sort on opening
  without marking the form dirty and persist the order on their next save. Reminders still use
  the existing private manager flow. Updated EN/IT/AR help, operating paths and client HTML/PDF.
- **Validation:** Python discovery passed (231 tests; eight site-dependent tests skipped).
  The required translation integrity check and new Node sorting test passed, covering expired,
  future, equal and blank dates, stable identities, immediate date changes and no dirty flag on
  opening. Two native expiry/privacy/queue-rollback tests passed with mocked email and fixtures
  rolled back. Targeted setup repeated without changing existing Employee/certificate values;
  native metadata confirmed a contiguous tab group before Dashboard, and native save/reload
  confirmed expiry ordering. Browser checks passed in EN/IT/AR, including the new tab,
  historical unsorted rows, immediate date edits, saved order, stable identities, clean initial
  form state and Arabic mobile RTL, with no runtime exceptions. Changed JavaScript syntax and whitespace checks passed, honoring
  the existing CSV CRLF convention. Client PDF regenerated at 15 A4 pages.
- **Rollout and limits:** Targeted Employee setup and cache refresh applied to
  `impresamalek.localhost`. Temporary browser employee/certificates/user/session removed; native
  reminder fixtures rolled back. No historical row backfill or change to reminder timing/delivery.
  SMTP delivery was not tested; Gmail activation still requires its owner's App Password.

### 2026-10-27 — Prepare the requested Gmail sender

- **Files/configuration:** Local native Email Account only; this history records the configuration
  change without storing its address or any credentials in the repository.
- **Change and behavior:** Created the requested sender using the native GMail service and Basic
  authentication with Gmail App Passwords. Prepared `smtp.gmail.com:587` with TLS, SMTP
  authentication and the account's own sender address. Incoming mail, outgoing sending and default
  outgoing remain disabled; Awaiting password is enabled until the owner enters the App Password
  directly in Frappe, clears that flag, enables outgoing/default outgoing and saves.
- **Validation:** Verified the saved non-secret settings through native document validation and
  reload. Current Google SMTP documentation and App Password requirements checked using Context7
  and Google Help. No password retrieved, stored in source, logged or requested through chat.
- **Rollout and limits:** Account prepared locally. No SMTP authentication or message delivery
  test was possible without authorization credentials; no test email was sent. Existing accounts,
  passwords and user notification preferences were not changed.

### 2026-10-27 — Show certificate expiry days and blue-to-red status

- **Files:** `construction_core/setup.py`, `construction_core/public/js/employee.js`,
  `construction_core/tests/test_employee_certificates.cjs`, all three translation catalogs,
  `README.md`, `EMPLOYEE_PAY_TASKS.md`, `DOCUMENTATION.md`, `docs/CLIENT_GUIDE.{html,pdf}`.
- **Change and reason:** Added a read-only HTML overview in Employee → Certificates with Name
  (the employee), Certificate, End Date and Days Left. It merges configured identity/residency/
  safety dates and worker certificates and sorts all dates together, earliest first. Days Left
  uses native site-calendar date differences and is calculated on form refresh/date/name changes
  and certificate removal; no stale count is stored. Native entry controls remain below in
  collapsed Document Expiry/Worker Certificates sections.
- **Behavior:** White-text badges are blue at 30+ days and interpolate through purple to red at
  expiry; expired items stay red. Today and overdue dates have explicit translated text, including
  singular-day wording. Labels and empty state are current in EN/IT/AR. Business names are escaped
  rather than translated, dates use native display formatting, and an accessible focusable region
  allows horizontal scrolling on small screens. Blank dates are omitted. Reminder identities,
  permissions, dispatch rules and stored financial/employee data are unchanged.
- **Validation:** Translation integrity and Employee tests passed (17 tests); both JavaScript
  tests passed when executed directly with Node. Tests cover merged chronological rows, safe
  escaping, empty/unconfigured dates, red overdue/today, intermediate 15-day colour, blue 30/31-day
  boundaries, live date changes and singular text, plus existing stable sorting/row identities.
  Repeated native setup preserved existing Employee/certificate values and confirmed the new HTML
  field inside the contiguous Certificates group and collapsible editors. Real browser checks
  passed for all four headings, six merged fixture rows, stable identities, date edits/save,
  colours and white foreground, clean initial form state, EN/IT/AR, Arabic mobile RTL and dark mode,
  with no runtime exceptions. JavaScript syntax and whitespace checks passed (existing CSV CRLF
  convention retained). Updated client PDF was regenerated at 15 A4 pages and visually reviewed.
- **Rollout and limits:** Targeted Employee setup and cache refresh applied to
  `impresamalek.localhost`. Temporary employee/certificates/user/browser session removed; no
  historical business rows rewritten. Counts update on form refresh or editing, rather than a
  background timer. No notification/email changes or SMTP tests; Gmail activation was explicitly
  deferred by the user and the prepared account remains disabled pending its App Password.

### 2026-10-27 — Complete Task 7 branded internal employee statements

- **Files:** `printing.py`, new `templates/print_formats/employee_statement.html`, `employee_portal.py`,
  `public/js/{my_work,site_payments,site_salary_slip}.js`, new `tests/test_employee_statements.py`,
  updated print/portal/payroll JS tests, all three translation catalogs, README, task checklist,
  client HTML/PDF and this guide (application paths are under `construction_core/`).
- **Change and behavior:** Added an optional native Salary Slip print format using company branding
  and shared print CSS. Pay Employees, submitted site Salary Slip and own My Work link to it.
  Reload the saved document before native read/print checks, rejecting draft/cancelled/ordinary
  slips and ignoring client-supplied financial values. Display saved base/overtime, late and
  adjustment credits/deductions, net earned and current shared settlement totals. Salary remaining
  equals earned minus paid minus advances applied; cancelled journals restore balances and unused
  advances are not deducted. Saved monetary precision, translated internal-use/statutory-payslip
  notice, printing timestamp and payment-scope explanation are included. Arabic inherits RTL and
  isolates amounts/mixed names. Private manager/accounting fields are omitted. Ordinary HRMS
  salary print defaults and existing five construction defaults remain intact.
- **Validation:** Site-independent Python discovery passed (236 tests, 10 native skips), including
  translation integrity. Two initialized-site rollback-only native statement tests passed: exact
  printed totals in EN/IT/AR, partial payment/advance recovery, cancellation restoration, employee
  own access, ordinary Employee/Guest denial, restricted-manager scope and cancelled-salary gate.
  Focused unit checks also cover altered client JSON, nonzero credit/deduction cents and denial
  before financial reads. Three relevant JavaScript suites, changed-script syntax and CRLF-aware
  whitespace checks passed. Real browser checks passed for manager entry points, keyboard focus,
  employee My Work/Arabic mobile link, escaped mixed names, logo, translated labels/RTL, nine
  totals and direct unauthorized print requests; no uncaught JS exceptions. Followed the actual
  Get PDF links and verified one-page A4 EN/IT/AR PDFs; visually inspected Italian and Arabic
  native PDFs. Regenerated the client guide at 15 A4 pages and inspected its statement chapter.
- **Rollout and limits:** Started missing local Redis/web services, applied the existing print
  setup twice and refreshed `impresamalek.localhost` cache. Repeated setup preserved Salary Slip's
  default and Employee/Salary Slip/Journal Entry/Employee Advance counts. Native fixtures rolled
  back; exact committed browser fixtures, sessions, related audit rows and generated Employee
  permission were removed. Reload open pages. No schema migration, historical backfill, account
  mapping, real business transaction, bank transfer or email delivery change. Statements cover
  one finalized site salary and current recorded site settlements; official statutory payroll
  remains outside scope. Task 7 and the full eight-task checklist are complete.

### 2026-11-25 — Restore the Project buying price list field

- **Files** `construction_core/setup.py`, `construction_core/tests/test_material_purchase.py`,
  `construction_core/translations/{en,it,ar}.csv`, `README.md`, and `DOCUMENTATION.md`.
- **Change and reason** Purchase forms read a Project buying price list field that the app did
  not install. Setup now registers the optional, hidden Link to Price List. Projects with a
  saved price list keep that value. Projects without one use standard purchasing defaults.
- **Validation** The material-purchase and translation suites passed (15 tests), as did the
  Node purchase-action suite. On the local test site, a purchase order and both an on-account
  and a paid-at-purchase invoice submitted through native lifecycle methods. A partial payment
  left the expected balance, and Playwright submitted the final payment through the invoice
  dialog. Both invoices reconciled to zero due, project totals matched, and native purchase
  order, invoice, and payment voucher PDFs rendered. The browser logged a chart deprecation
  warning and an SVG sizing error while loading the project.
- **Rollout and limits** Backed up the local database, ran
  `construction_core.setup.create_custom_fields_on_core`, and cleared the site cache. Other sites
  receive the field on installation or normal migration. This metadata change does not
  backfill price lists or change accounting rules.
