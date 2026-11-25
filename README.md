### Construction Core

Construction Managment

### Client showcase and operating guide

Share the [client PDF](docs/CLIENT_GUIDE.pdf), or open the self-contained
[browser guide](docs/CLIENT_GUIDE.html). It covers the implemented features, setup and access,
daily operating instructions, worked examples, troubleshooting and a 20-minute client showcase.
The guide is in English; it explains the app's English, Italian and Arabic interfaces and clearly
separates current features from the remaining roadmap. Examples are fictional. No demo records
are installed and no accounting configuration is changed by opening the guide.

### Developer documentation

See [DOCUMENTATION.md](DOCUMENTATION.md) for the workspace and file guide, edit effects,
rollout notes, and change history. Follow [AGENTS.md](AGENTS.md) to keep documentation,
code comments, and all three UI languages current with every change.

The planned employee-pay work is tracked in [EMPLOYEE_PAY_TASKS.md](EMPLOYEE_PAY_TASKS.md).
It records the next task, agreed behavior, and completion notes; unchecked features are not yet
implemented. QR attendance, planned shifts, workday approval, and employee My Work are available.
Native HRMS Salary Slips calculate earnings from approved work. Pay Employees records salary
payments and advances through native accounting. Finalized salary supplies private project labor costs;
private employee-document expiry reminders and branded internal employee statements are available.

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

### Construction site types

The Project form offers New Build, Renewal / Renovation, Finishing, and Maintenance. These
choices are displayed and searchable in English, Italian, and Arabic. Existing projects keep
their saved type, including older generic types; the picker limits new selections to these four.
After installation or migration, reload the browser to receive the updated labels and settings.

The Project form hides From Template, keeps Timeline expanded, and requires Estimated Project
Cost (Budget). Existing projects with no budget must have one before they can be saved again;
the budget is informational and does not block spending.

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
Employee Advance Account is also hidden; configure **Company → Default Employee Advance Account**
once as an Asset / Receivable account. Existing employee account overrides are retained.

Open **Employee → Certificates** for an overview with **Name**, **Certificate**, **End Date**,
and **Days Left**. Name is the employee's name. The overview combines the configured ID/residency/
safety dates and Worker Certificates, sorted by earliest expiry, including expired records first.
Days Left uses the site's calendar day: blue at 30 days or more, blending toward red as expiry
approaches; today and overdue items stay red and are explicitly labelled. Dates use your display
format, and the table scrolls horizontally on smaller screens. Counts recalculate on form refresh
and date edits; they are not stored. Unconfigured dates are omitted.

Use **Employee → Certificates → Worker Certificates** to add one row per certificate: Certificate
Name, Issue Date, and Expiry Date. Expand Worker Certificates to edit the rows. The section is optional, but all three values are required for
each added row. Expiry cannot be before issue; expired certificates can be retained as history.
Normal form duplication omits certificates so they are not carried to another worker. Expiry
reminders reuse these rows automatically. The table sorts by earliest expiry, including expired
certificates first, when opened or when an expiry date changes. Saving retains that order, including
API/import saves; equal dates keep their existing order. New rows without dates stay last until completed.

Use **Employee → Certificates → Document Expiry** for optional ID Document Expiry, Residency Permit
Expiry, and Safety Document Expiry. The section starts collapsed; blank dates remain unconfigured.
No document numbers or uploads are required, and existing passport information is retained.

At **09:00 site time**, enabled HR/System Managers with both read and write access to the Employee
receive a private Desk reminder and queued email according to their notification preferences.
The first reminder is due 30 days before expiry. Dates entered later or missed runs are caught up
through the expiry date; already-expired history and inactive employees are skipped. Each recipient
receives one reminder per date and document/certificate row. Renewing the date allows a new reminder;
repeated or simultaneous runs do not duplicate it. No employee reminders or daily-screen widgets are added.
Email requires an outgoing Email Account. A queue failure rolls back the reminder for retry.
After fixing mail setup, rerun `construction_core.expiry_alerts.send_expiry_reminders`.

For an existing installation, execute `construction_core.setup.setup_employee_pay`, synchronize jobs
with `frappe.core.doctype.scheduled_job_type.scheduled_job_type.sync_jobs`, then clear the intended
site's cache and reload. Keep the scheduler and workers running. No employee dates are backfilled.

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
These fields supply the agreed rates for site salary preparation below. Payments use the separate
Pay Employees screen. The existing designation and default shift remain in use.

Use **Project → Project Team → Assigned Employees** for crew assignments. The picker shows
active employees from the project's company. New/replaced assignments require an active, open
project and cannot duplicate an employee on that project. A worker may belong to multiple sites.
Unchanged historical rows can be retained or removed even if a worker later becomes inactive;
changing the project's company rechecks its retained assignments.

Installation/migration applies the employee fields through the existing setup hook. For a
targeted rollout on an already-installed site, run `construction_core.setup.setup_employee_pay`
and `construction_core.setup.setup_construction_workspace` with `bench --site <site> execute`,
then clear that site's cache and reload the forms. No employee values need backfilling.

### Attendance approval and My Work

In **Employees → General Attendance** or a Project's **Site Attendance** tab, select
**Review workday** beside a visit. The dialog includes the employee's complete workday across
sites; the reviewer must be a Projects Manager/System Manager with read/write access to every
affected site. Closed visits show Pending or Approved in the list.

Enter actual unpaid break minutes per visit; nothing is deducted automatically. The first eight
eligible hours across sites are regular time. Additional time requires explicit overtime approval;
unresolved overtime holds the entire day. Excluding disputed minutes requires an exclusion reason.
Employer entries and unassigned/review-marked visits require acknowledgement and a review reason.
Open visits and incomplete Employee pay setup must be resolved before approval.

Transfers remain continuously paid against the departing site. Overnight work and connected
transfers stay on the starting workday, using the first saved shift start or actual arrival date.
**Recalculate** previews the entered breaks/exclusions. **Correct visit** requires an actual start,
finish, and reason. Corrections preserve scan provenance, original times, and audit history.
Changing or adding attendance reopens affected approval; **Reopen workday** also requires a reason.
Submitted review snapshots remain in history. Finalized site Salary Slips link those reviews and
protect the whole attendance period; settled history requires explicit financial adjustments.

Employees can sign in at **`/my-work`**, also linked from the QR attendance page, without scanning
a QR or providing GPS. Work shows current-month history by default, review status, breaks,
excluded minutes, approved regular/overtime hours, and overtime awaiting review. Pay shows the
agreed rate/multiplier and existing submitted payslips, including earnings/deductions and net pay.
Pay also shows finalized net earnings and saved site-pay calculations. Net pay does not confirm
payment; the separate site salary payment totals come from Task 5 accounting records.
Profile shows the employee's captured details, assigned sites, default shift, and certificates.
Everything is read-only and limited to the signed-in employee; private employer notes stay private.

Daily late-arrival summaries run at **09:00 in the site's configured timezone**, for the previous
workday. Only the first arrival beyond its saved allowance is reported; transfers create no new
lateness. No plan means no inferred late time, and no money is deducted. Each manager receives
only permitted-site information through Desk and queued email, subject to notification preferences.
An outgoing Email Account is required when email is enabled. A queue failure rolls back that
recipient's summary so a retry cannot leave duplicate deliveries; fix the mail setup and rerun
`construction_core.attendance_summaries.send_daily_summary` the same day. WhatsApp is not included.

Setup installs the review definitions through `construction_core.attendance_setup.setup_site_attendance`.
Synchronize scheduler jobs with `frappe.core.doctype.scheduled_job_type.scheduled_job_type.sync_jobs`,
then clear the site's cache and reload open tabs. Existing attendance is not automatically approved.

### Salary from approved site work

HR/System Managers use **Employee → Set up site payroll** to select Weekly/Monthly frequency,
an assignment start date, and an existing native Holiday List. Create the business calendar in
HRMS first; setup preserves existing calendars/assignments and creates no employee rates in bulk.
The Company needs its native Default Payroll Payable Account. Monthly employees also need
**Normal Days per Month** in Site Pay, greater than zero and no more than 31.

Open **Employees → Prepare Site Salary**, choose the employee and date in the pay period,
then **Preview** and **Prepare draft Salary Slip**. Weekly periods run Monday–Sunday; monthly
workers use calendar months. The assigned native structure determines the employee's frequency.
Every recorded workday must be closed and approved, including all connected overnight transfers.
Current Employee rates apply to the whole period and are saved with the calculation.

Hourly base is approved regular hours × rate. Daily base is regular hours ÷ 8 × daily rate.
Monthly base stays fixed, prorated only for joining/leaving using inclusive calendar days.
Monthly overtime/deductions use monthly rate ÷ agreed normal days ÷ 8. Approved overtime uses
the agreed multiplier. Monetary day components round half-up to currency precision; time does not.
Site slips retain cents in net pay, rounded total and amount in words; ordinary HRMS rounding is unchanged.
Monthly lateness deductions start off; enabling them deducts only delay beyond the saved allowance.
The saved explanation includes arrival, plan, allowance and rate. Hourly/daily pay already excludes
unworked time, so it never receives an additional automatic late deduction.

**Add salary adjustment** creates a native, one-time Additional Salary credit/deduction with a
required reason. Use credits for paid non-site time and deductions for reviewed unpaid absences;
do not charge the same absence twice. Corrections may reference an original submitted Salary Slip
and use a date in an unsettled period. Excessive deductions remain unresolved and block salary
preparation; they are not silently capped or carried forward. Pending adjustments can be cancelled
with a reason from their native form until submitted salary protects them.

On the native Salary Slip, **Finalize salary** confirms review of the complete period and current
rates. Only completed periods can be submitted. Source/rate/adjustment changes require a new
preview; overlapping Salary Slips are blocked. Finalized salary protects the linked reviews and
the entire attendance period, including newly entered historical days. **Cancel site salary**
requires a reason and preserves native cancellation restrictions; **Prepare replacement** creates
a native amendment. Linked accounting/payroll or later financial records require adjustments.

Only the five dedicated site components are accepted. Unexpected native tax, benefit, loan, or
Additional Salary amounts require configuration review rather than being silently added or removed.
Native payroll outside this workflow retains its existing behavior. The slips are internal earnings
records; this feature supplies no Italian statutory payroll calculations. Submission follows native
salary-email preferences, so an outgoing Email Account is needed when payroll email is enabled.
Salary finalization creates no accounting entry or payment. Use Pay Employees below for accounting;
project labor allocation is available to authorized payroll managers.

Targeted installation: run `construction_core.payroll_setup.setup_site_payroll`, then
`construction_core.setup.setup_construction_workspace`, clear the site's cache, and reload open
tabs. No historical payslips or employee assignments are generated automatically.

### Salary payments and advances

Open **Employees → Pay Employees**, or use **Pay Employees** on an Employee or submitted site Salary
Slip. Payers need HR/System Manager access and native Journal Entry permissions. Recording or cancelling
advances also requires native Employee Advance approval/cancellation permissions, such as Expense Approver.
The app grants no accounting permissions automatically.

Configure the assignment's Payroll Payable Account as a company-currency **Payable** liability account,
the Company main cost center, and company-currency expense accounts for all used site Salary Components.
The five components represent earnings and reductions of earnings, not tax or statutory liabilities.
For advances, set **Company → Default Employee Advance Account** to an **Asset / Receivable** account.
Existing employee-specific account overrides still take precedence. Choose an
enabled company-currency Cash/Bank account; bank payments require a transaction reference. Missing or
incompatible configuration blocks posting without choosing or changing accounts for you.

**Post earnings** records the submitted slip's saved earnings and deductions once, normally dated at
period end, and links a native accrual Journal Entry. **Record salary payment** suggests the available
salary advances and lets you reduce recovery and enter a full or partial cash/bank payment. Preview and
confirm the amounts before posting. Cash payment plus recovery cannot exceed the latest salary balance.
Recovery may cover the whole settlement with no cash payment. A completely zero-value slip needs no entry.

**Record salary advance** creates and funds a native Employee Advance together. Only these salary
advances participate in this screen; ordinary expense advances remain separate. Recovery uses the oldest
available advances first, never deducts salary earnings again, and leaves unused amounts for later salaries.
The native Employee Advance shows payroll recoveries in its returned amount. All actions record money
already paid; they do not initiate a bank transfer. If a response is interrupted, retry the same dialog
so its request ID and confirmed amounts stay unchanged.

The screen shows earned, paid, recovered and remaining amounts. **Salary accounting history** opens the
native journals and provides reasoned cancellation. Reverse settlements before cancelling their earnings
entry, and reverse recoveries before cancelling an advance payment. Cancellation restores the native salary
and advance balances. To correct earnings, reverse dependent accounting first, then use the existing salary
cancellation/amendment flow or a reasoned financial adjustment. Native editing, reconciliation, amendment,
automatic repeats and unreconciliation cannot bypass the controlled workflow for managed references.

**My Work → Pay** shows the employee's own site salary paid, advances applied, remaining salary balance and
available salary advances. Ordinary HRMS payslips remain visible without a tracked payment claim. No
historical earnings, payments or expense advances are imported into this flow automatically.

### Internal employee statements

For a finalized site salary, select **Internal Employee Statement** from **Pay Employees**, the
**Salary Slip**, or an expanded payslip in **My Work → Pay**. The branded statement shows the saved
base pay, overtime, adjustment credits/deductions, late deduction, net earned, advances applied,
salary paid and remaining balance. It uses the current English, Italian or Arabic interface language;
native Salary Slip print preview also offers the format and a Language selector. Print or save as PDF.

Statements are explicitly **for internal use**, not official Italian payslips. Earnings belong to
the displayed salary period; payments and applied advances reflect currently recorded site salary
transactions at printing, including reversals. Unused advances are not deducted from salary.
Both native Salary Slip read and print permissions are required. Employees can print their own
submitted site salary only; managers retain company, employee and project restrictions. Draft,
cancelled and ordinary HRMS slips cannot use this format. Private review notes, bank references and
account details are omitted. Printing creates no salary or accounting entry and retains the ordinary
HRMS default print format.

### Project labor costs

HR Managers and System Managers with the existing employee, company, project and salary permissions
can see **Labor Cost** on the Project dashboard and Project Cost Detail, or open **Employees →
Site Labor Detail**. Other project users retain the materials/expenses view without labor costs.
Labor appears after salary finalization, dated at the salary period end, even before accrual or payment.
The detail report shows approved hours, saved component allocations, and whether earnings are posted.

Hourly/daily base and overtime follow approved time at each site. Monthly base is split across all
approved regular and overtime hours for the whole pay period; no site hours means company non-site cost.
Each late deduction belongs to the first-arrival site. **Add salary adjustment → Labor Project** is
optional: blank assigns the adjustment to the Company's main cost center. A selected project can be
closed but must belong to the salary company and be readable by the manager.

Expand **Labor allocation** in salary preview to review the split, company non-site costs and unresolved
amounts. Fix missing/invalid project or company cost centers before finalizing. Allocations reconcile
exactly to salary; later rates or cost-center changes do not rewrite them. **Post earnings** uses these
saved project/cost-center dimensions; payments and advances never add labor expense again. Cancelling
accrual keeps finalized labor cost, while cancelling salary removes it and an amendment replaces it.

Old salaries without allocations retain their accounting behavior and show an allocation-unavailable
warning rather than guessed project costs. There is no automatic financial backfill.

Targeted installation: execute `construction_core.payroll_setup.setup_site_payroll` and
`construction_core.payroll_setup.setup_site_payments`, then
`construction_core.setup.setup_construction_workspace` and
`construction_core.printing.setup_construction_print_formats`. Clear the intended site's cache and reload
open tabs. This installs metadata/navigation/printing only and posts no financial records.

### Site material purchases

Buy Site Materials opens a single-page Purchase Invoice with purchase details, materials,
taxes/totals, and payment history. Draft invoices require an active employee from the invoice
company in Bought By. Existing submitted invoices keep their original buyer information.
Items are selected through the standard purchasing picker without a site-specific allowed list.
Existing site material rows and buying price lists are retained. When a project has a saved
buying price list, the purchase form uses it as the default.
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
checkouts, deductions, overtime or salary. Workday review controls payable hours; site salary
preparation calculates earnings separately. Refresh open forms after rollout. Removing the map pin disables location-based attendance
until a site location is saved again.
