# Employee pay tasks

Last updated: 2026-10-27

**Next task: None — Tasks 1–8 are implemented.**

Status: Tasks 1–8 implemented and applied locally. Daily/payroll/expiry email delivery requires an
enabled outgoing Email Account and running scheduler/workers; mail activation is separate from Task 7.
Complete one task at a time. Do not implement the entire list in one change.

## Agreed scope

- Keep the same simple forms, project actions, accounting documents, and branding already used
  by Construction Core. Reuse Employee records and project crew assignments.
- Integrate QR attendance before salary calculation and site labor allocation. Track approved
  work, earnings, payments, and advances through one connected flow.
- Keep QR use simple on a phone, with a clear site, action, and saved-time confirmation.
  Keep corrections and payroll review in the supervisor/admin workflow. No separate bulk
  Log Site Work screen is planned.
- Retain authorized manual earnings adjustments with a reason for exceptions; do not require
  duplicate manual entry of earnings already calculated from approved work.
- Use native HRMS Salary Slips as the sole salary record, with Construction Core supplying approved
  site calculations and review links. Native Additional Salary supplies reasoned credits/deductions.
- Keep tax and statutory payroll calculations out of scope. Employee statements are internal
  records, not replacements for official Italian payslips. Use traceable salary payments.
- Keep English, Italian, and Arabic current for every implemented UI change.
- Provide read-only employee My Work for own attendance/approval status, existing salary information,
  and captured profile details. Finalized earnings and tracked site salary paid/balance totals are available.
- Keep screens uncluttered. Use short, practical help beside fields and actions where it helps
  site staff understand what to enter or what a result means; avoid unnecessary screens or fields.
- Hide Employee Joining, Exit, and Profile tabs while retaining their stored information.
- Keep Address & Contacts to Mobile and Current Address. Hide email/preferences, accommodation
  details, permanent address, Emergency Contact, Company Details, and Salutation; retain all data.
- Enable and hide automatic User creation for new employees. Show one required Login Email in
  User Details, reusing Personal Email; keep Address & Contacts uncluttered and existing links intact.
- Hide manual User ID and Create User Permission controls; retain automatic account linking and
  the standard enabled permission default for new employees.
- Offer only Male/Female in Employee's Gender picker. Hide Family Background, Health Details,
  Health Insurance, CTC, and Payroll Cost Center. Use Company Default Cost Center when an employee
  has no explicit payroll cost center; keep individual pay in Base Rate.
- Employee Certificates includes an expiry overview (Name, Certificate, End Date, Days Left) and
  an optional Worker Certificates table with certificate name,
  issue date, and expiry date. Each added row requires all three fields; expiry cannot precede issue.

## Checklist

- [x] **Task 1 — Employee pay setup**
  - Add a compact Site Pay section to Employee: Hourly/Daily/Monthly pay type, base rate, and
    overtime multiplier. Reuse name, designation/trade, company, and HRMS default shift.
  - Leave existing employees' pay settings empty until configured. Configured rates must be
    positive and overtime multipliers must be at least 1.
  - Reuse Project → Assigned Employees for multiple-site assignments. Validate newly added
    employees for active status, matching company, and duplicates within the project.
  - Preserve existing records and assignments. Keep customizations in `construction_core`
    through its existing setup hooks; do not edit upstream applications.
  - Check valid/invalid pay settings, assignment validation, existing-record preservation,
    repeatable setup, and translation coverage. Update README and developer documentation.

- [x] **Task 2A — Project location, QR, and employee navigation**
  - Separate Employees navigation with Employee Profiles and General Attendance.
  - Project map with one pin and editable radius (100 metres initially); saved locations unlock QR.
  - Open, download PDF/SVG, and print a branded A4 poster with a 175 mm QR and white border.
  - Replace QR invalidates previous posters; credential records stay private.

- [x] **Task 2B — Registration and phone attendance**
  - First scan offers sign-in or account registration with name, email, Male/Female, birth date,
    joining date, and company resolved from QR. Verify email using Frappe's password-setup flow.
  - Create linked Employee after verified login; flag profile/visits for employer review and leave
    pay settings blank. Notify employee managers once; no payroll until setup is confirmed.
  - Fresh GPS inside the radius, accuracy at most 50 metres. Auto-register first browser, one
    active browser per employee and one employee per registered browser; employer reset required.
  - Accept unassigned active same-company workers and label them without changing crew.
  - Check-in/out confirmation and today's visits; atomic transfers close old/open new at one time.
  - Require site GPS for normal checkout. Server identity, permissions, request idempotence,
    employee row locks, protected records, and clear failure/offline handling apply throughout.

- [x] **Task 2C — Project and General Attendance**
  - One source of site visits for project views and employer-wide General Attendance.
  - Today default, date/employee/project/open/review filters and pagination; include unassigned.
  - Manager End Shift now/past time for one/several visits and Add Missed Attendance start/end,
    with reasons/audit history; prohibit overlaps, reversed dates, and future actual attendance.
  - Flag open visits after 12 hours. Employee managers can reset attendance device with a reason.

- [x] **Task 2D — Optional planned shifts**
  - Optional Project shift (start/end and editable grace, initially 15 minutes), otherwise employee
    default shift, otherwise no plan. Reuse matching HRMS shifts; never edit a shared shift silently.
  - Snapshot planned hours/allowance per visit; support overnight shifts and actual/planned display.
  - Planned hours do not create attendance. Pay calculations remain in Task 4.

- [x] **Task 3 — Attendance approval and pay rules**
  - Planned shifts, recorded site periods, employer corrections and private review flags are
    implemented in Tasks 2A–2D. Task 4 requires submitted reviews before using these periods for pay.
  - Define paid/unpaid breaks, regular working hours, travel time during site transfers, and
    overtime approval before using recorded elapsed durations as payable time.
  - Add the supervisor's review/approval workflow for closed visits and unresolved exceptions.
    Keep corrections after finalized pay as explicit adjustments rather than rewriting history.
  - Calculate late minutes from snapshotted planned times/allowances and start with a private
    daily late summary to the permitted site manager/admin, with duplicate protection.
  - Check grace boundaries, overnight/multi-site work, missing scans, approval and recipient access.
  - Implemented rules: explicit unpaid break/exclusion minutes, eight regular hours across sites,
    explicit overtime approval, paid transfer time at the departing site, and intact overnight workdays.
  - Added whole-day approval/correction history, Desk/email late summaries, and read-only employee
    My Work with existing submitted payslips. WhatsApp remains excluded. Outgoing mail is not configured
    locally; summaries with email enabled require that setup before dispatch can succeed.

- [x] **Task 4 — Calculate and record salary earned**
  - Prepare weekly/monthly earnings from approved attendance and Hourly/Daily/Monthly settings;
    show base pay, approved overtime, optional late deduction, adjustments, and net earned.
  - Define daily-rate partial-day rules, monthly proration, paid leave/non-working days, the normal
    hourly equivalent for overtime/deductions, and currency rounding before enabling calculations.
    Do not assume monthly salary is simply hours multiplied by a rate.
  - Implement the expandable late-deduction explanation below, including 25 − 15 = 10 minutes.
    Avoid deducting the same late time twice when base earnings already exclude unworked time.
  - Permit authorized manual adjustments with a reason. Preview and approve the run before
    finalization; unresolved attendance must be flagged for review.
  - Preserve the attendance, rates, allowance, and calculation rules used for finalized earnings.
    Define/test overlapping-period protection, duplicate submissions, and correction/reversal rules.
  - Link finalized earnings to submitted Site Attendance Review records and preserve native
    cancellation protection; integrate earned totals into My Work without estimating paid balances.
  - Implemented with native Salary Slips/structures/assignments and one-time Additional Salary;
    no parallel earnings ledger. Daily pay prorates against eight hours. Monthly salary stays fixed,
    uses inclusive calendar-day joining/leaving proration and an agreed employee normal-days divisor.
    Current rates apply to the whole period after explicit confirmation. Monthly late deductions
    start off; hourly/daily pay has no additional late deduction. Paid non-site time and unpaid
    absences use reasoned adjustments. Money rounds half-up once to currency precision, retaining cents.
  - Finalized periods and cancelled financial snapshots are protected; unsettled slips may be
    cancelled and natively amended. Excessive deductions remain pending without silent recovery.

- [x] **Task 5 — Salary payments and advances**
  - Reuse submitted native Salary Slips as earnings; choose the native accrual/payment flow without
    introducing another earnings record or counting labor expense twice.
  - Provide a Pay Employees screen showing earnings, advances applied, salary paid, and balance.
  - Record full/partial payments and advances through standard accounting entries.
  - Apply an advance only once when settling salary; carry any unused advance forward.
  - Prevent duplicate submissions and concurrent overpayment or double recovery. Verify that
    cancellation/correction restores the proper balance and accounting references.
  - Implemented as separate native accrual/settlement journals and funded native salary-only Employee
    Advances. Suggested recovery is editable, unused advances carry forward, native accounting permissions
    apply, and My Work shows own tracked payments/balances. Real posting requires explicit account mappings.

- [x] **Task 6 — Project labor costs**
  - Allocate finalized regular pay and overtime to the project where approved work was recorded.
    Split monthly salary proportionally by approved site hours, consistently across the pay period.
  - Define allocation of paid non-site time and adjustments; show any unallocated amount for review.
    Use the company main cost center for approved non-site costs and project cost centers for site
    costs. Allocations including rounding must reconcile exactly to recorded earnings.
  - Add Labor Cost to the Project dashboard and Site Labor Detail to reporting.
  - Count earnings as labor cost once. Salary payments and advances must not add the expense
    again. Verify totals, allocations, permissions, and corrections across dashboard/report.
  - Implemented with versioned allocations in the existing private Salary Slip snapshot. Monthly
    base follows approved regular plus overtime hours; optional adjustment projects otherwise use
    the company main cost center. Exact component rounding, unresolved-center finalization guards,
    saved accounting dimensions, manager-only dashboard/report/print totals and Site Labor Detail
    are available. Labor is recognized at salary period end once finalized, independently of posting
    or payment. Legacy salary is not backfilled. Tasks 7–8 remain pending.

- [x] **Task 7 — Employee statements**
  - Reuse company branding for English, Italian, and Arabic statements showing base pay,
    overtime, late deductions, adjustments, advances applied, payments, and remaining balance.
  - Label them as internal statements. Check printed totals, permissions, and Arabic layout.
  - Implemented as an optional native Salary Slip print format linked from Pay Employees,
    submitted site Salary Slip and own My Work payslip. Company branding, EN/IT/AR, persisted
    components, current settlement totals, saved precision and explicit internal-use notices are
    included. Native read/print gates and manager record restrictions apply; Arabic RTL and
    one-page A4 native PDFs were verified. Ordinary HRMS print defaults are retained.

- [x] **Task 8 — Expiry alerts**
  - Worker certificate name/issue/expiry capture is available in the Employee Certificates tab; reminder dates
    reuse these rows. Optional identity, residency and safety-document dates are available.
  - Store employee ID, residency, and safety-document expiry dates; reuse the existing Worker
    Certificates table for certificate reminders rather than duplicating its date fields.
  - Send private admin reminders 30 days before expiry without cluttering daily screens.
  - Check reminder timing, recipient access, and protection against duplicate reminders.
  - Implemented at 09:00 site time for active employees, with an inclusive 30-day catch-up window.
    Enabled HR/System Managers need Employee read/write access; Desk and preference-controlled
    queued email share one transaction. Stable recipient/employee/source/date identities and User
    row locks prevent repeated/concurrent delivery. Renewed dates can remind again. Task 7 remains pending.

## Required late-deduction explanation

Deduct only the time beyond the allowance, at the normal hourly rate. The allowance is editable
per shift. Arrival within the allowance produces no deduction.

Each deduction must provide an expandable **How this was calculated** explanation:

| Detail | Example |
| --- | ---: |
| Shift starts | 08:00 |
| Recorded arrival | 08:25 |
| Total delay | 25 minutes |
| Allowed delay — not deducted | 15 minutes |
| **Deductible time: 25 − 15** | **10 minutes** |
| Normal hourly rate — example only | €12.00 |
| **Deduction: 10 ÷ 60 × €12.00** | **€2.00** |

Preserve the times, allowance, and rate used for each finalized calculation so later settings
changes do not rewrite historical explanations. Validate exact-boundary and within-allowance
arrivals as well as the 25-minute/15-minute example when implementing this phase.

## How to continue

1. Read this file, `AGENTS.md`, and the relevant parts of `DOCUMENTATION.md`.
2. Work only on the task named in **Next task**. Resolve that task's remaining implementation
   details against the existing code before editing; later tasks are an ordered backlog.
3. Run the checks relevant to the change and the required translation test. Update documentation
   and record any required site rollout without claiming unperformed checks or deployment.
4. Mark a task complete only when its implementation and checks are finished. Add a completion
   note below with the date, changed files, check results, rollout status, and remaining limits.
5. Update **Next task** to the next unfinished task. Tasks 2A–2D implement the accepted Frappe-only QR flow before the remaining pay tasks.

Task numbers below reflect the plan at the time of each historical completion note. The current
checklist above is authoritative; expiry alerts moved from Task 6 to Task 8.

## Completion notes

- 2026-10-21: Saved the agreed task breakdown only. No feature task completed; no runtime or
  database behavior changed. Task 1 remains next. Documentation checks are recorded in
  `DOCUMENTATION.md`.
- 2026-10-21: Completed Task 1. Added optional Employee Site Pay settings, Construction Employees
  navigation, short field/crew help, and server validation for new/reassigned crew. Updated setup,
  hooks, project script, employee/project validators, sidebar/workspace definitions, translations,
  tests, and documentation. Python tests: 33 passed; branding JavaScript tests: 6 passed; Project
  script syntax passed. Repeated local setup preserved existing employee and crew values.
  Desktop/mobile and translated UI checks passed; targeted setup and cache clear applied to
  `impresamalek.localhost`. No salary amounts, payments, or attendance were created. Full rollout
  evidence and test limitations are recorded in `DOCUMENTATION.md`. Task 2 is next.
- 2026-10-21: Simplified Employee by hiding Joining and Exit tabs through the existing setup.
  Stored information is retained; Task 2 remains next. Validation and rollout details are in
  `DOCUMENTATION.md`.
- 2026-10-21: Further simplified Employee contact/address fields and hid Company Details,
  Salutation, and Profile. Mobile and Current Address remain visible; all stored information
  is retained. See `DOCUMENTATION.md` for checks and rollout. Task 2 remains next.
- 2026-10-21: Enabled and hid automatic user creation for new employees and added the required
  Login Email under User Details using the existing email field. Standard ERPNext creates the
  linked account; no historical accounts are created in bulk. Checks/rollout are recorded in
  `DOCUMENTATION.md`. Task 2 remains next.
- 2026-10-21: Hid User ID and Create User Permission to leave Login Email as the new employee's
  sole User Details input. Links and standard access restrictions remain in place. Checks and
  rollout are recorded in `DOCUMENTATION.md`; Task 2 remains next.
- 2026-10-21: Limited Employee Gender choices to Male/Female and hid family, health, insurance,
  CTC, and payroll-cost-center controls. Reused the Company main cost center as an empty-field
  default, preserving explicit allocations and individual Site Pay rates. See `DOCUMENTATION.md`
  for checks and rollout; Task 2 remains next.
- 2026-10-21: Added optional Worker Certificates on Employee Overview with name, issue date,
  expiry date, multiple rows, and server date validation. Translations/help cover all three
  languages. Live test changes are rolled back; expiry reminders are still pending in Task 6.
  Validation/rollout evidence is recorded in `DOCUMENTATION.md`; Task 2 remains next.
- 2026-10-21: Updated the plan at the user's request to include QR now. Task 1 remains complete;
  Task 2 is now QR check-in/out, followed by attendance review, salary calculation, payments,
  site costing, statements, and expiry alerts. Kept the simple UI and late-deduction explanation.
  Planning only: no QR, attendance, payroll, or database behavior implemented by this revision.
- 2026-10-21: Saved the accepted implementation breakdown as Tasks 2A–2D. First-scan signup
  collects required personal basics, verified workers may record attendance before employer review,
  and salary setup remains employer-only. Both planned shifts and corrected actual work are included.
  General Attendance and Project attendance share site sessions; native HRMS summaries remain separate.
- 2026-10-21: Completed Task 2A. Added Project map/radius and QR actions, private encrypted
  replaceable QR credentials, separate Employees navigation, and branded A4 PDF/SVG/print output.
  Ten QR tests and translation test passed. Real encrypted rotation and single-page A4 generation
  passed with test changes rolled back; poster visually reviewed. Targeted setup/navigation applied
  locally. Mobile attendance and General Attendance are completed in following subtasks.
- 2026-10-21: Completed Task 2B. First-scan registration uses a private pending record and
  native email/password setup before Employee creation, leaves pay blank, flags employer setup,
  and queues one employer notification. GPS/device-checked site sessions support IN/OUT/transfers,
  retries, unassigned same-company workers, private own history, setup confirmation and salary guard.
  Core QR/registration/employee tests passed; live native registration and mobile browser attendance
  checks passed. Two-connection checks verified retry safety and simultaneous employees after a
  bounded deadlock retry fix. All temporary fixtures removed. Real SMTP/phone GPS remain unchecked.
- 2026-10-21: Completed Task 2C. Project Site Attendance and employer General Attendance share
  filtered/paginated site sessions; employer End Shift and Add Missed Attendance preserve source,
  reason and Version audit. Twelve management tests and eleven setup/company guard tests passed;
  real rollback checks covered batch atomicity, retries, scopes and overlap rejection. Browser
  bulk closure/manual entry and matching Project/general lists passed without runtime errors;
  desktop/mobile views reviewed and all temporary browser fixtures removed. Shift setup is next.
- 2026-10-21: Completed Task 2D and final QR verification. Employers can set optional start/end
  and grace, reuse native HRMS Shift Types, and fall back to employee default shifts. New visits
  snapshot their plan; overnight work and zero allowance are supported without automatic payroll.
  All 131 app Python tests, required translation check and three JavaScript suites passed. Native
  shift/registration/attendance/manager rollback checks and two-connection concurrency passed.
  Final browser pass covered map, actual PDF/SVG/print HTTP responses, planned hours, IN/OUT/transfer,
  employer corrections, project/general lists, mobile width and Italian/Arabic RTL with no runtime
  errors. All temporary browser accounts/projects/visits/sessions were removed; unverified orphan metadata
  was retained after automated cleanup review (see developer guide). Targeted
  local setup/cache refresh applied. Next is Task 3; live email delivery/physical GPS/printing remain
  unchecked, and browser device/GPS limits still apply.
- 2026-10-25: Completed Task 3 and the requested employee My Work page. Added whole-day submitted
  approval snapshots, explicit break/exclusion minutes, eight-hour regular allocation across sites,
  overtime acceptance, overnight transfer grouping, corrected/reopened history, private daily late
  summaries, and employee-only work/pay/profile views with existing submitted payslips. All 154 app
  Python tests, translation integrity, three relevant JavaScript suites, and changed-script syntax
  passed. Native permission/history/rollback, two-connection approval races, mobile/browser manager
  actions, missing salary data, and Italian/Arabic RTL passed. The unchanged palette suite has one
  existing primary-button-token assertion failure. Targeted schema/setup and scheduler synchronization
  applied locally; all temporary business fixtures and sessions removed. Daily dispatch is registered
  for 09:00 Europe/Rome; outgoing email is not configured, so recipients with email enabled require
  mail setup before their Desk/email summary can be saved. SMTP was not tested; no test email sent.
  New earnings, payments, advances, balances, and statements remain future tasks. Task 4 is next;
  finalized earnings must link submitted reviews and protect them from cancellation.
- 2026-10-26: Completed Task 4 with native HRMS Salary Slips as the sole earnings record. Added
  dedicated native components/structures, explicit employee/calendar assignment setup, whole-period
  approval calculations and snapshots, reasoned native Additional Salary adjustments, protected
  finalized attendance and cancelled payroll history, and own calculation/earned totals in My Work.
  All 182 Python tests, required translation check, payroll/related JavaScript suites, syntax and
  whitespace checks passed. Native rollback, two-connection submission, ordinary HRMS compatibility,
  real manager/employee browser, mobile/keyboard and Italian/Arabic RTL checks passed. Targeted local
  setup/navigation/cache applied; temporary records/accounts/sessions removed. No real payslips,
  accounting entries or test emails remain. Native payroll email is enabled without an outgoing
  account; live delivery remains untested. Configure native calendars/assignments and monthly normal
  days before real payroll. No parallel earnings ledger, statutory payroll, payments, advances or
  project-cost postings were added. Task 5 is next and must reuse submitted Salary Slips.
- 2026-10-26: Completed Task 5. Added Pay Employees, shared native journal/advance posting and
  cancellation, transaction/reference guards, native permission checks, employee-locked current financial
  reads, stable request/preview retries, and own payment/advance/balance totals in My Work. Updated
  setup/hooks/navigation, Employee/Salary Slip actions, English/Italian/Arabic translations, tests and
  documentation. All 197 site-independent Python tests and three native integration tests passed;
  the required translation check and four relevant JavaScript suites passed. Native checks covered
  partial/full/advance-only settlement, FIFO/carry-forward, deductions, amendment, reversal, closed periods,
  failure rollback and ordinary accounting compatibility. Two-connection duplicate funding/overpayment/
  cross-salary recovery checks passed. Real manager/employee browser flows, mobile/keyboard, Italian and
  Arabic RTL, recovery-only confirmation/cancellation and denial without accounting permissions passed.
  Targeted metadata/setup/navigation/cache applied locally and repeatability checked. Temporary financial,
  payroll, attendance, project, account, calendar, employee, user and session fixtures were removed; Company
  settings and component mappings match their original snapshots. Before real use, configure a valid
  payroll Payable liability, employee advance Receivable asset and the site component Expense mappings;
  existing configuration was not changed. No bank transfer or SMTP delivery was performed. Task 6 is next.

- **2026-10-27 — Task 6 completed:** Native local run passed all 218 Python tests, including salary
  allocation, posting, settlement/recovery, reversal/amendment and real-manager restricted-project
  permissions. The final three native labor tests also passed after adding the multiple-adjustment
  posting assertion and own-payslip/project-access guard. Isolated Python run passed (219 tests, six native
  tests skipped), and translation coverage
  passed. Relevant JS suites and branded labor print totals passed. The broader JS run retains one
  pre-existing attendance palette assertion failure; its test and CSS are unchanged. Browser checks
  passed for manager/non-manager payloads and views, direct report denial, matching totals, keyboard
  focus, Italian and Arabic RTL/mobile allocation tables, with no uncaught JS exceptions. Targeted
  payroll/report/navigation/printing setup was applied and repeated without changing business counts
  or company/component account mappings. Temporary browser fixtures/sessions and associated audit
  records were removed; native fixtures rolled back. The client HTML/PDF and operating/developer
  guides were updated. No historical financial backfill, bank transfer or SMTP delivery. Task 7 is next.

- **2026-10-27 — Task 8 completed:** Added optional ID/residency/safety expiry dates in a collapsed
  Employee Overview section and reused Worker Certificates for private 30-day reminders. Enabled
  HR/System Managers need Employee read/write permission; native Desk alerts and preference-controlled
  queued email use stable date identities, row locking and bounded whole-transaction snapshot retries.
  Updated `setup.py`, `hooks.py`, new `expiry_alerts.py` / `tests/test_expiry_alerts.py`, all three
  translation catalogs, README, developer guide and client HTML/PDF. The Python suite passed
  (230 tests, eight native tests skipped in the site-independent run); two rollback-only native expiry tests
  and a two-connection concurrency check passed. Timing, renewal, permissions, notification privacy,
  failure rollback, repeated setup/data preservation and EN/IT/AR browser checks passed, including
  Arabic mobile RTL with no runtime exceptions. Targeted employee setup, scheduler synchronization
  and cache refresh applied to `impresamalek.localhost`. Temporary fixtures and sessions removed.
  The site still has no outgoing Email Account: configure mail or disable recipient notification
  email for Desk-only delivery. SMTP and actual scheduled delivery were not tested; no test email
  sent. Task 7 remains the next unfinished task.

- **2026-10-27 — Certificate tab follow-up:** Moved document expiry dates and Worker Certificates
  into Employee → Certificates, and sorted rows by earliest expiry (expired first), updating on
  opening/date changes and persisting on form/API/import saves. Stable row identities retain
  reminder duplicate protection. Updated setup, Employee server/browser code, tests, three-language
  help and guides; applied targeted local setup/cache refresh. Python suite passed (231 tests,
  eight native skips); two native reminder tests and the new JS sorting test passed. Prepared the
  requested Gmail account separately; sending awaits its owner's App Password. Task 7 remains next.

- **2026-10-27 — Expiry overview follow-up:** Added Name, Certificate, End Date and live Days Left
  to Employee → Certificates, combining document dates and certificate rows in expiry order.
  Days Left blends blue (30+ days) toward red (today/overdue), with translated status text.
  Entry sections remain available collapsed below. Updated metadata/Employee JS, tests, EN/IT/AR
  and guides; targeted local setup/cache applied. Seventeen Python checks, two JS tests and
  EN/IT/AR/mobile/dark browser checks passed. Temporary fixtures removed. Reminder logic is
  unchanged; Gmail activation is deferred at the user's request. Task 7 remains next.

- **2026-10-27 — Task 7 completed:** Added the optional branded Internal Employee Statement for
  each submitted site Salary Slip, with links from Pay Employees, Salary Slip and own My Work.
  Statements show saved base/overtime/adjustment/late components, net earned, advances applied,
  payments and remaining balance as of printing. Persisted-document reload prevents client JSON
  from supplying salary values; native read and print permissions, employee ownership and manager
  record restrictions apply. All 236 site-independent Python tests passed (10 native skips),
  including translation coverage; two rollback-only native statement tests passed. Three relevant
  JavaScript suites, changed-script syntax and whitespace checks passed. EN/IT/AR browser and
  native PDF checks passed, including one-page A4 output, Arabic RTL, isolated amounts, escaped
  mixed employee names, own My Work/mobile access, keyboard focus and unauthorized direct URLs.
  Reversal restores printed balances. Targeted print setup/cache refresh applied locally and
  repeated without changing salary defaults or business counts. Browser fixtures, their sessions,
  audit rows and generated Employee permission were removed; native fixtures rolled back. Updated
  README/developer guide and regenerated the client PDF at 15 A4 pages. No real salary/accounting
  records or email delivery were created. Tasks 1–8 are complete; real bank transfers, SMTP and
  official statutory payslips remain outside the implemented flow.
