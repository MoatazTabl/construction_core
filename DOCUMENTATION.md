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
| `setup.py` | Creates custom fields, seeds project types, simplifies forms, and invokes other setup functions. | Database-backed configuration applied on installation and migration. |
| `purchase_invoice_setup.py` | Defines material-purchase sections, buyer fields, payment-history area, and item-column visibility. | Purchase Invoice and item form structure when setup runs. |
| `printing.py` | Registers five default print formats and prepares company branding and document data. | Print setup, default formats, and data supplied to templates. |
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
| `project.py` | Project validation creates a cost center when needed and synchronizes material prices. Shared helpers calculate dashboard/report costs. Changes can affect project saves, pricing, and historical cost displays. |
| `buying.py` | Validates site selection, allowed materials, and invoice buyers; assigns project/cost center to purchase rows; supplies material search. Changes affect what users can purchase and save. |
| `purchase_invoice.py` | Creates supplier payments through standard Payment Entries, validates payment requests, prevents duplicate retries, and supplies purchase/payment history. Changes can affect actual accounting records and displayed balances. |
| `expense_claim.py` | Implements quick expenses, resolves defaults/fallback employee, and configures auto-approved, paid Expense Claims. Changes affect actual expense creation and submission. |
| `item.py` | Forces Items to non-stock during validation. This applies to Item saves across the site. |

The folder name does not mean every file replaces an ERPNext class. Most functions are
additional document event handlers or callable APIs connected through hooks and browser scripts.
Server validation must protect business rules even when users bypass the browser through APIs/imports.

Purchase costs include submitted invoice totals after relevant tax, discount, and rounding
adjustments, net of returns. Payments reduce amounts due without adding the same cost again.
The allowed-material estimated quantity is stored, but the buying validator currently checks
material membership rather than enforcing that quantity as a purchase cap.

### Browser assets: `public/`

| File | Responsibility and edit effects |
| --- | --- |
| `js/project.js` | Project dashboard cards, spending chart, tabs, purchase history, and buttons to buy materials or log expenses. Changes affect the Project screen. |
| `js/buying.js` | Project material selection, price-list/cost-center values, invoice field visibility, payment history, and payment dialog. Changes affect purchase-form interactions. |
| `js/construction_core.js` | Construction theme/favicon activation, sidebar translations, and retaining the Construction sidebar on print routes. Changes affect navigation and branding. |
| `js/uom_list.js` | Defaults the Units list to enabled units. Changes affect initial list filtering. |
| `css/construction_core.css` | Construction colors, sidebar, cards, dashboards, and dark-theme adjustments. Changes affect screen appearance. |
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

A DocType defines fields and document behavior. Both custom DocTypes are child tables embedded
in a Project; their actual material/employee rows are stored in the database.

| File | Responsibility and edit effects |
| --- | --- |
| `project_allowed_item/project_allowed_item.json` | Material, name, unit, agreed rate, and estimated quantity fields. Changes affect Allowed Site Materials row structure after synchronization. |
| `project_allowed_item/project_allowed_item.py` | Currently a minimal controller with generated type annotations. Add server behavior here if needed; preserve the generated block. |
| `project_employee/project_employee.json` | Employee link and fetched employee-name fields. Changes affect Assigned Employees row structure. |
| `project_employee/project_employee.py` | Currently a minimal controller for employee rows. |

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
| `test_material_purchase.py` | Buyer validation, payments, accounts, permissions, duplicate requests, and history. |
| `test_units.py` | Referenced-unit protection, backup failures, reversal journal, and completed cleanup. |
| `test_printing.py` | Print defaults, logos, permissions, and shared data helpers. |
| `test_translations.py` | Coverage, matching translation keys, placeholders, and integrity. |
| `test_branding.cjs` | Theme, favicon, sidebar translations, and print-route branding. |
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
