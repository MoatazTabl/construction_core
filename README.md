### Construction Core

Construction Managment

### Developer documentation

See [DOCUMENTATION.md](DOCUMENTATION.md) for the workspace and file guide, edit effects,
rollout notes, and change history. Follow [AGENTS.md](AGENTS.md) to keep documentation,
code comments, and all three UI languages current with every change.

### Installation

You can install this app using the [bench](https://github.com/frappe/bench) CLI:

```bash
cd $PATH_TO_YOUR_BENCH
bench get-app $URL_OF_THIS_REPO --branch version-16
bench install-app construction_core
```

### Construction units

English screens display Nos as Piece, Kg as Kilogram, and Tonne as Metric Ton. Stored identifiers,
APIs, and exports retain their original values. Unit labels and enablement apply across the site.

The installation/upgrade cleanup runs once, backs up the database, configuration, and files, then
disables unused units outside the construction list. Existing unit references and defaults are
protected. Bag and Roll allow fractions and need item-specific conversions.

Backups and `unit-changes.json` are saved under the site's private `backups/construction-units-*`
directory. The journal records previous enablement values for reversal. Administrators can remove
the Enabled filter in Units and re-enable units; later migrations preserve those choices.

### Site material purchases

Buy Site Materials opens a single-page Purchase Invoice with purchase details, materials,
taxes/totals, and payment history. Draft invoices require an active employee from the invoice
company in Bought By. Existing submitted invoices keep their original buyer information.
For a purchase paid on the spot, tick Is Paid beside Bought By and enter the cash/bank account
and actual amount paid before submitting the invoice.

Use Record Payment on a submitted invoice to record full or partial supplier payments. Each
confirmation submits a standard Payment Entry; retries of the same request do not create another
payment. The dialog supports same-currency cash/bank payments. Use Open Payment Entry for currency
conversion, payment terms, or other accounting adjustments. Bank payments require a reference.

The project dashboard lists purchases, buyers, totals including tax, and current balances. Invoice
history uses retained payment/ledger records; cancelled payments do not reduce the current balance.
Bought By records the purchaser and does not create an employee reimbursement balance.

Dashboard purchase totals, monthly costs, budget usage, and Project Cost Detail include the final
submitted invoice price after tax, discounts, and rounding, net of returns. Material rows retain
their before-tax values. The cost report adds an Invoice Taxes & Adjustments row for each invoice
that needs one. Shared invoices allocate those charges by absolute net material value (by line
count when all values are zero), with rounding reconciled across projects. Payments reduce the
amount due; they do not add the same purchase cost again.

The form customizations are installed/upgraded by the app's existing installation/migration hook.

### Branded PDFs

Project, Purchase Invoice, Purchase Order, Payment Entry, and Expense Claim use the app's
Construction print formats by default. Project Cost Detail also has a branded Print/PDF layout.
Use the normal Print or PDF action. Print previews opened in Construction retain its sidebar
and theme, including after a reload. Choosing custom report columns uses Frappe's standard grid.
Existing `/desk/printing/print/...` links for documents listed in your Construction sidebar
also open in Construction. Reload the page once to load the updated navigation script.

The header uses the document company's name and Company Logo, with the bundled Malek logo as a
fallback. Company tax ID, phone, email, and website appear when filled in on Company. All layouts
support English, Italian, and Arabic. Draft/cancelled printing still follows Print Settings.

`printing.py` installs the five defaults and prepares branding. The shared document layout and
styles live in `templates/print_formats/construction_document.html` and `construction.css`.
Project Cost Detail has its own client template beside the report's Python/JavaScript files.
These templates are app-managed: change them in the app, or duplicate a Print Format for a
separate manual variant; migrations refresh the app's formats and defaults.

The PDFs use the same permission-checked project summaries and invoice payment history as the
screens. They do not post accounting entries or recalculate invoice totals. Project summaries
include submitted purchase costs including taxes, discounts, and rounding; invoice prints show
the saved final total, payments, adjustments, and current remaining balance.

### Languages

The Construction UI supports English, Italian, and Arabic through Frappe's user language preference.
Translations live in `construction_core/translations/en.csv`, `it.csv`, and `ar.csv`. English remains
the source language; stored identifiers, filters, and business data are not translated.

Agents must keep all three languages current in every UI change, as described in `AGENTS.md`.
From the bench root, run `env/bin/python -m unittest construction_core.tests.test_translations`
to check coverage, duplicate keys, placeholders, and HTML tags. Clear the site's cache after
updating the translation files, then reload the browser.

### Contributing

This app uses `pre-commit` for code formatting and linting. Please [install pre-commit](https://pre-commit.com/#installation) and enable it for this repository:

```bash
cd apps/construction_core
pre-commit install
```

Pre-commit is configured to use the following tools for checking and formatting your code:

- ruff
- eslint
- prettier
- pyupgrade

### License

mit
