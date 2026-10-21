### Construction Core

Construction Managment

### Developer documentation

See [DOCUMENTATION.md](DOCUMENTATION.md) for the workspace and file guide, edit effects,
rollout notes, and change history. Follow [AGENTS.md](AGENTS.md) to keep documentation,
code comments, and all three UI languages current with every change.

The planned employee-pay work is tracked in [EMPLOYEE_PAY_TASKS.md](EMPLOYEE_PAY_TASKS.md).
It records the next task, agreed behavior, and completion notes; unchecked features are not yet
implemented. QR registration/attendance, employer controls and optional planned shifts are available.
The next task defines attendance approval and payable-time rules before salary and site costing.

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

### Employee site pay and crew assignments

Open **Construction → Projects → Employees**, select an employee, then open **Salary → Site Pay**.
The compact section contains Pay Type (Hourly, Daily, or Monthly), Base Rate in the company's
currency, and Overtime Multiplier. Short help explains each value; a multiplier of 1 means the
normal rate and 1.5 means one and a half times that rate. Existing Employee permissions apply.
The Joining, Exit, and Profile tabs are hidden to keep the form focused; stored information is retained.
Address & Contacts shows Mobile and Current Address. Email/preferences, accommodation details,
permanent address, Emergency Contact, Company Details, and Salutation are hidden. Company remains
required and uses the normal company defaults for new employees. Saved information is retained.
Gender offers Male and Female. Family Background, Health Details, Health Insurance, Cost to
Company (CTC), and Payroll Cost Center are hidden. Keep each worker's agreed pay in Site Pay's
Base Rate. The hidden payroll cost center inherits **Company → Default Cost Center** when empty,
so the shared default is maintained once per company. Existing explicit cost centers are retained.

Use **Employee → Overview → Worker Certificates** to add one row per certificate: Certificate
Name, Issue Date, and Expiry Date. The section is optional, but all three values are required for
each added row. Expiry cannot be before issue; expired certificates can be retained as history.
Normal form duplication omits certificates so they are not carried to another worker. Expiry
reminders remain part of the later alerts task.

Construction tables share warm headers, alternating row shading, softer empty states, and
accented Add row buttons in light and dark mode. These styles apply while Construction is active;
standard table editing, validation, scrolling, and translated labels remain available.

Refreshing a Construction page shows the Malek loading logo immediately, before the app starts.
Other apps keep their existing loading logos. Clear the site cache after installing this change;
no asset build or migration is required.

For a new employee, **User Details → Login Email** is required. Saving the employee automatically
creates and links the standard ERPNext user account. Create User Automatically is enabled and
hidden; imports/API inserts cannot turn it off. Login Email reuses the standard Personal Email
field and appears only during creation, outside Address & Contacts. Existing profiles and linked
accounts are retained; this setup does not create accounts for historical employees in bulk.
User ID and Create User Permission are also hidden. The account link is stored automatically,
and the standard enabled permission default restricts new users to their own employee records.

Leave pay settings unconfigured until needed. Once a pay type is selected, the base rate must
be positive and the overtime multiplier must be at least 1. To clear the configuration, clear
Pay Type and reset both numbers to zero. Existing employees are not assigned default rates.
These fields store agreed pay rules; salary entry, payments, and automatic calculations belong
to later tasks in the checklist. The existing designation and default shift remain in use.

Use **Project → Project Team → Assigned Employees** for crew assignments. The picker shows
active employees from the project's company. New/replaced assignments require an active, open
project and cannot duplicate an employee on that project. A worker may belong to multiple sites.
Unchanged historical rows can be retained or removed even if a worker later becomes inactive;
changing the project's company rechecks its retained assignments.

Installation/migration applies the employee fields through the existing setup hook. For a
targeted rollout on an already-installed site, run `construction_core.setup.setup_employee_pay`
and `construction_core.setup.setup_construction_workspace` with `bench --site <site> execute`,
then clear that site's cache and reload the forms. No employee values need backfilling.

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

### Site location and QR

Employees has its own Construction navigation section. In Project, open Project Team (Site & Team
on newly synchronized forms), place one pin under Site Location & QR, set Allowed Distance, and save.
Open Site QR to preview, download an A4 PDF or SVG, or print. The poster uses a large 175 mm QR.
Replace QR invalidates previous posters and requires manager access plus Project write permission.
Location is optional until QR attendance is needed; its radius starts at 100 metres.

### Employee phone attendance

Scan a saved site's poster to open `/site-attendance` on this Frappe site. First-time workers enter
name, login email, Male/Female, birth date and joining date, then use the emailed password link.
After verification they can check in immediately; their profile appears under Employee Profiles →
Needs setup. An employee manager completes Site Pay and selects Confirm employee setup before salary
calculation. Existing accounts sign in without creating another profile.

Each attendance action checks fresh GPS inside the site's radius with accuracy at most 50 metres.
The first successful check-in registers that browser. Scanning another site offers a transfer, which
closes the previous visit and opens the next at one time. Unassigned same-company workers are accepted
and labeled. Check-out needs the current site's QR/GPS; employers correct missed scans.

A manager can reset the attendance device on Employee. The previous browser credential remains
revoked; use the replacement browser or clear this site's browser data and sign in again. An existing
open visit must be closed by the employer before a replacement browser's first check-in.
Use HTTPS and configured outgoing email in production. Browser/device and GPS checks reduce misuse
but do not establish physical-device identity or prove location; offline capture is unavailable.

### Employer attendance

Open Employees → General Attendance for visits across projects you can read, or Project → Site
Attendance for that site. Use date, employee, project, open and review filters; unassigned workers
remain visible. Current presence is independent of historical date filters. The lists are paginated.
Select open visits and End shift now or at the actual past finish time, or Add missed attendance
with actual start/end. Project managers need Project write access; every correction requires a
reason and retains audit history. Open visits older than 12 hours are flagged without being closed.

### Planned site hours

Under Project → Site Location & QR, select Set planned shift and enter the start, end and allowed
late minutes (initially 15). Overnight shifts and zero allowance are supported. Matching HRMS Shift
Types are reused; existing shared definitions are not edited. Select Use employee default shift to
remove the site's override. Without a site or employee default, attendance still works without a plan.

Each new visit saves its planned start/end and allowance. Workers and employers see planned hours
beside actual attendance; later changes preserve those saved plans. Planned hours do not create
checkouts, deductions, overtime or salary. Attendance approval, breaks and payable-time rules are the
next task. Refresh open forms after rollout. Removing the map pin disables location-based attendance
until a site location is saved again.
