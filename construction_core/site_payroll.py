"""Approved site work -> native HRMS Salary Slip, with one locked financial history."""

from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import json
import re

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, getdate, now_datetime, today

from construction_core.attendance import lock_employee, retry_attendance_transaction
from construction_core import attendance_reviews as reviews
from construction_core.overrides.employee import validate_site_pay
from construction_core.payroll_setup import COMPONENTS, structure_name


PAY_FIELDS = ["custom_site_pay_type", "custom_site_base_rate", "custom_site_overtime_multiplier",
              "custom_site_normal_days", "custom_site_needs_setup", "date_of_joining", "relieving_date", "status"]
ADJUSTMENT_FIELDS = ["name", "employee", "company", "currency", "salary_component", "amount", "payroll_date",
                     "is_recurring", "disabled", "overwrite_salary_structure_amount", "deduct_full_tax_on_selected_payroll_date",
                     "custom_site_adjustment", "custom_site_reason", "custom_site_project", "ref_doctype", "ref_docname", "modified"]
WORKDAY_FIELDS = ["review", "work_date", "regular_seconds", "overtime_seconds", "base_amount", "overtime_amount",
                  "planned_start", "arrival", "delay_minutes", "allowance_minutes", "late_minutes", "hourly_rate", "late_deduction"]


@contextmanager
def payroll_write(action="setup"):
    previous = frappe.flags.get("site_payroll_write")
    try:
        frappe.flags.site_payroll_write = action
        yield
    finally:
        frappe.flags.site_payroll_write = previous


def _require_write(action):
    if frappe.flags.get("site_payroll_write") != action:
        frappe.throw(_("Use Prepare Site Salary to change site payroll."), frappe.PermissionError)


def _manager():
    if frappe.session.user != "Administrator" and not {"HR Manager", "System Manager"}.intersection(frappe.get_roles()):
        frappe.throw(_("Only an employee manager can manage site payroll."), frappe.PermissionError)
    frappe.local.response_headers["Cache-Control"] = "no-store"


def _employee(name):
    _manager()
    lock_employee(name)
    doc = frappe.get_doc("Employee", name, for_update=True)
    doc.check_permission("read")
    doc.check_permission("write")
    frappe.has_permission("Company", "read", doc=doc.company, throw=True)
    return doc


def _number(value):
    try:
        number = Decimal(str(value or 0))
        if not number.is_finite() or isinstance(value, bool):
            raise InvalidOperation
        return number
    except (InvalidOperation, ValueError, TypeError):
        frappe.throw(_("Enter finite payroll amounts and rates."))


def _money(value, precision):
    return value.quantize(Decimal(1).scaleb(-precision), rounding=ROUND_HALF_UP)


def _date(value):
    try:
        return date.fromisoformat(str(value))
    except (ValueError, TypeError):
        frappe.throw(_("Enter a valid payroll date."))


def period_dates(value, frequency):
    """Canonical site periods are Monday-Sunday weeks and complete calendar months."""
    try:
        day = date.fromisoformat(str(value))
        if frequency == "Weekly":
            start = day - timedelta(days=day.weekday())
            return start, start + timedelta(days=6)
        if frequency == "Monthly":
            start = day.replace(day=1)
            following = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
            return start, following - timedelta(days=1)
    except (ValueError, TypeError, OverflowError):
        pass
    frappe.throw(_("Choose a valid week or calendar month."))


def calculate_pay(employee, start, end, days, precision, apply_late=False):
    """Pure money calculation: round each component once, never round time or the hourly equivalent."""
    kind = employee.custom_site_pay_type
    rate, multiplier = _number(employee.custom_site_base_rate), _number(employee.custom_site_overtime_multiplier)
    normal_days = _number(employee.get("custom_site_normal_days"))
    if kind not in ("Hourly", "Daily", "Monthly") or rate <= 0 or multiplier < 1:
        frappe.throw(_("Complete the employee's agreed pay settings before calculating salary."))
    if kind == "Monthly" and not 0 < normal_days <= 31:
        frappe.throw(_("Enter Normal Days per Month between zero and 31, excluding zero."))
    if apply_late and kind != "Monthly":
        frappe.throw(_("Hourly and daily pay already exclude unworked time; do not deduct lateness again."))
    hourly = rate if kind == "Hourly" else rate / (8 if kind == "Daily" else normal_days * 8)
    first = max(start, getdate(employee.date_of_joining))
    last = min(end, getdate(employee.relieving_date)) if employee.get("relieving_date") else end
    if last < first:
        frappe.throw(_("The employee's employment dates do not overlap this period."))
    base = _money(rate * Decimal((last - first).days + 1) / Decimal((end - start).days + 1), precision) if kind == "Monthly" else Decimal(0)
    overtime, late, result = Decimal(0), Decimal(0), []
    for source in days:
        row = dict(source)
        if not first <= getdate(row["work_date"]) <= last:
            frappe.throw(_("Recorded work falls outside the employee's employment dates."))
        regular, extra = _number(row["regular_seconds"]), _number(row["overtime_seconds"])
        if regular < 0 or regular > 28800 or extra < 0:
            frappe.throw(_("Attendance approval contains invalid payable time."))
        day_base = _money(regular / 3600 * hourly, precision) if kind != "Monthly" else Decimal(0)
        day_extra = _money(extra / 3600 * hourly * multiplier, precision)
        day_late = _money(_number(row.get("late_minutes")) / 60 * hourly, precision) if apply_late else Decimal(0)
        row.update(base_amount=float(day_base), overtime_amount=float(day_extra), late_deduction=float(day_late), hourly_rate=float(hourly))
        result.append(row)
        base += day_base
        overtime += day_extra
        late += day_late
    return {"base": float(base), "overtime": float(overtime), "late": float(late),
            "hourly_rate": float(hourly), "workdays": result}


def assert_structure(doc):
    """Fail closed if dedicated native definitions were changed; never repair user accounting settings silently."""
    if not doc.get("custom_site_payroll") or doc.docstatus != 1 or doc.is_active != "Yes" or doc.salary_slip_based_on_timesheet:
        frappe.throw(_("Site payroll configuration has changed. Review the dedicated salary structure."))
    if doc.payroll_frequency not in ("Weekly", "Monthly") or doc.get("employer_contributions"):
        frappe.throw(_("Site payroll supports only the dedicated weekly or monthly structure."))
    rows = [*(doc.get("earnings") or []), *(doc.get("deductions") or [])]
    if len(rows) != len(COMPONENTS) or {r.salary_component for r in rows} != set(COMPONENTS):
        frappe.throw(_("Use only the dedicated site payroll components."))
    definitions = []
    for row in rows:
        component = frappe.get_doc("Salary Component", row.salary_component, for_update=True)
        kind, _, formula = COMPONENTS[row.salary_component]
        if (not component.get("custom_site_payroll") or component.type != kind or component.disabled
            or bool(component.amount_based_on_formula) != bool(formula) or (component.formula or "") != formula
            or bool(row.amount_based_on_formula) != bool(formula) or (row.formula or "") != formula
            or row.get("condition") or component.get("condition") or row.amount or component.amount
            or any(row.get(f) or component.get(f) for f in ("depends_on_payment_days", "is_tax_applicable",
                "variable_based_on_taxable_salary", "is_flexible_benefit", "statistical_component", "accrual_component",
                "do_not_include_in_total", "do_not_include_in_accounts"))):
            frappe.throw(_("Site payroll component rules have changed. Restore the agreed calculation rules."))
        definitions.append([component.name, component.modified, row.as_dict()])
    return definitions


def _assignment(employee, start, end):
    actual_start = max(start, getdate(employee.date_of_joining))
    assignments = frappe.db.sql("""select name, from_date from `tabSalary Structure Assignment`
        where employee=%s and docstatus=1 and from_date<=%s order by from_date desc for update""",
        (employee.name, end), as_dict=True)
    effective = [row for row in assignments if getdate(row.from_date) <= actual_start]
    if not effective or any(actual_start < getdate(row.from_date) <= end for row in assignments):
        frappe.throw(_("Set up a native site payroll assignment covering the whole period."))
    assignment = frappe.get_doc("Salary Structure Assignment", effective[0].name, for_update=True)
    structure = frappe.get_doc("Salary Structure", assignment.salary_structure, for_update=True)
    if assignment.company != employee.company or structure.company != employee.company:
        frappe.throw(_("The payroll assignment must belong to the employee's company."))
    definition = assert_structure(structure)
    return assignment, structure, definition


def _reviewed_days(employee, start, end):
    """Compare submitted review snapshots with the complete current workday before using payable seconds."""
    days = reviews.workdays(employee.name)
    result, sources = [], []
    for day, visits in sorted(days.items()):
        if not start <= getdate(day) <= end:
            continue
        reviews._access(visits)
        if any(row.company != employee.company for row in visits):
            frappe.throw(_("Attendance and payroll must belong to the same company."))
        review_name = frappe.db.get_value("Site Attendance Review", {"employee": employee.name, "work_date": day, "docstatus": 1}, "name", for_update=True)
        if not review_name or any(not row.check_out for row in visits):
            frappe.throw(_("Review all attendance before preparing salary. Workday {0} is not approved.").format(day))
        review = frappe.get_doc("Site Attendance Review", review_name, for_update=True)
        expected = reviews.calculate(visits, [row.as_dict() for row in review.visits])
        snapshots = {row.session: row for row in review.visits}
        if len(snapshots) != len(expected) or len(review.visits) != len(expected):
            frappe.throw(_("Attendance changed. Refresh and review the workday before payroll."))
        for row in expected:
            saved = snapshots.get(row["session"])
            for field, value in row.items():
                actual = saved.get(field) if saved else None
                if field in ("check_in", "check_out", "planned_start", "planned_end", "source_modified"):
                    value = get_datetime(value) if value else None
                    actual = get_datetime(actual) if actual else None
                elif field.endswith("_seconds") and actual is not None:
                    # Native Float snapshots have nine decimals; compare their storage precision, not binary noise.
                    value, actual = _money(_number(value), 9), _money(_number(actual), 9)
                if actual != value:
                    frappe.throw(_("Attendance changed. Refresh and review the workday before payroll."))
        regular = sum(row["regular_seconds"] for row in expected)
        extra = sum(row["overtime_seconds"] for row in expected)
        if (_money(_number(regular), 9) != _money(_number(review.regular_seconds), 9)
            or _money(_number(extra), 9) != _money(_number(review.overtime_seconds), 9)
            or (review.overtime_seconds and not review.approve_overtime)):
            frappe.throw(_("Attendance approval contains invalid payable time."))
        late = reviews.lateness(visits) or {}
        result.append({"review": review.name, "work_date": day, "regular_seconds": review.regular_seconds, "overtime_seconds": review.overtime_seconds,
                       "arrival": visits[0].check_in, "planned_start": late.get("planned_start"),
                       **{key: late.get(key, 0) for key in ("delay_minutes", "allowance_minutes", "late_minutes")}})
        sources.append([review.name, review.modified, visits, expected])
    return result, sources


def _adjustments(employee, start, end, currency, slip=None):
    names = frappe.db.sql("""select name from `tabAdditional Salary` where employee=%s and docstatus=1 and disabled=0
        and ((is_recurring=0 and payroll_date between %s and %s)
             or (is_recurring=1 and from_date<=%s and to_date>=%s)) order by name for update""",
        (employee.name, start, end, end, end), pluck=True)
    result = []
    for name in names:
        doc = frappe.get_doc("Additional Salary", name, for_update=True)
        doc.check_permission("read")
        if (not doc.get("custom_site_adjustment") or not doc.custom_site_reason
            or doc.salary_component not in ("Site Adjustment Credit", "Site Adjustment Deduction")
            or doc.company != employee.company or doc.currency != currency or doc.is_recurring
            or doc.overwrite_salary_structure_amount or doc.deduct_full_tax_on_selected_payroll_date
            or _number(doc.amount) <= 0):
            frappe.throw(_("Review incompatible Additional Salary records before preparing site payroll."))
        used = frappe.db.sql("""select s.name from `tabSalary Slip` s inner join `tabSalary Detail` d on d.parent=s.name
            and d.parenttype='Salary Slip' where s.docstatus=1 and d.additional_salary=%s and s.name!=%s limit 1 for update""",
            (name, slip or ""))
        if used:
            frappe.throw(_("An adjustment has already been included in submitted salary."))
        result.append({field: doc.get(field) for field in ADJUSTMENT_FIELDS})
    return result


def _adjustment_sites(employee, day):
    """An adjustment affects the complete assigned pay period, even before attendance is approved."""
    assigned = frappe.db.sql("""select s.payroll_frequency from `tabSalary Structure Assignment` a
        inner join `tabSalary Structure` s on s.name=a.salary_structure where a.employee=%s and a.docstatus=1
        and a.from_date<=%s order by a.from_date desc limit 1 for update""", (employee, day))
    if not assigned:
        frappe.throw(_("Set up a native site payroll assignment covering the whole period."))
    start, end = period_dates(str(day), assigned[0][0])
    for date_value, visits in reviews.workdays(employee).items():
        if start <= getdate(date_value) <= end:
            reviews._access(visits)


def _overlap(employee, start, end, ignore=None):
    rows = frappe.db.sql("""select name, docstatus, custom_site_payroll, start_date, end_date from `tabSalary Slip`
        where employee=%s and docstatus!=2 and start_date<=%s and end_date>=%s and name!=%s order by name for update""",
        (employee, end, start, ignore or ""), as_dict=True)
    if len(rows) == 1 and rows[0].custom_site_payroll and not rows[0].docstatus and getdate(rows[0].start_date) == start and getdate(rows[0].end_date) == end:
        return rows[0].name
    if rows:
        frappe.throw(_("Another Salary Slip overlaps this employee's period. Review it before continuing."))


def _build(employee, period, frequency, apply_late=False, slip=None):
    validate_site_pay(employee)
    if employee.custom_site_needs_setup or not employee.custom_site_pay_type:
        frappe.throw(_("Complete and confirm this employee's pay setup before calculating salary."))
    start, end = period_dates(period, frequency)
    if employee.custom_site_pay_type == "Monthly" and frequency != "Monthly":
        frappe.throw(_("Monthly employees require calendar-month salary slips."))
    if not employee.date_of_joining or employee.status == "Inactive":
        frappe.throw(_("A valid joining date and eligible employee status are required for payroll."))
    assignment, structure, definitions = _assignment(employee, start, end)
    currency = frappe.db.get_value("Company", employee.company, "default_currency", for_update=True)
    if structure.payroll_frequency != frequency or assignment.currency != currency or structure.currency != currency:
        frappe.throw(_("The selected period must match the native assignment's frequency and company currency."))
    from hrms.utils.holiday_list import get_holiday_list_ranges_for_employee
    calendars = get_holiday_list_ranges_for_employee(employee.name, start, end, raise_exception=True)
    calendar_sources = [frappe.get_doc("Holiday List", row.holiday_list, for_update=True).as_dict() for row in calendars]
    draft = _overlap(employee.name, start, end, slip)
    days, sources = _reviewed_days(employee, start, end)
    adjustments = _adjustments(employee, start, end, currency, slip or draft)
    from frappe.model.meta import get_field_precision
    precision = get_field_precision(frappe.get_meta("Salary Slip").get_field("gross_pay"), currency=currency)
    pay = calculate_pay(employee, start, end, days, precision, bool(apply_late))
    credits = sum((_number(row["amount"]) for row in adjustments if row["salary_component"] == "Site Adjustment Credit"), Decimal(0))
    deductions = sum((_number(row["amount"]) for row in adjustments if row["salary_component"] == "Site Adjustment Deduction"), Decimal(0))
    credits, deductions = _money(credits, precision), _money(deductions, precision)
    net = _number(pay["base"]) + _number(pay["overtime"]) + credits - _number(pay["late"]) - deductions
    if net < 0:
        frappe.throw(_("Deductions exceed earnings. Resolve the pending adjustments; negative net pay is not allowed."))
    snapshot = {"rule": "site-pay-v1", "rounding": "ROUND_HALF_UP", "precision": precision,
        "employee": employee.name, "company": employee.company, "currency": currency,
        "start_date": str(start), "end_date": str(end), "frequency": frequency,
        "assignment": assignment.name, "structure": structure.name, "apply_late": bool(apply_late),
        "settings": {field: employee.get(field) for field in PAY_FIELDS}, **pay,
        "credits": float(credits), "deductions": float(deductions), "net": float(net),
        "adjustments": [{field: row[field] for field in ("name", "salary_component", "amount", "custom_site_project")} for row in adjustments]}
    from construction_core.site_labor import build
    snapshot["labor_allocations"] = build(snapshot, sources)
    fingerprint = reviews._digest([snapshot, sources, adjustments, assignment.as_dict(), structure.as_dict(), definitions,
        calendars, calendar_sources, frappe.get_doc("Payroll Settings").as_dict()])
    return {**snapshot, "fingerprint": fingerprint, "draft": draft}


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def preview_salary(employee, period, frequency="Monthly", apply_late=0):
    return _build(_employee(employee), period, frequency, bool(cint(apply_late)))


def _request(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,80}", value):
        frappe.throw(_("Invalid payroll request. Refresh and try again."))


def _fill_slip(doc, employee, data):
    """Only server-owned snapshots feed native component formulas; component rows are rebuilt by HRMS."""
    for key in ("company", "currency", "start_date", "end_date"):
        doc.set(key, data[key])
    doc.update({"employee": employee.name, "employee_name": employee.employee_name,
                "joining_date": employee.date_of_joining, "relieving_date": employee.relieving_date,
                "payroll_frequency": data["frequency"], "salary_structure": data["structure"], "exchange_rate": 1})
    doc.custom_site_payroll = 1
    doc.custom_site_assignment = data["assignment"]
    doc.custom_site_apply_late = data["apply_late"]
    doc.custom_site_pay_type = employee.custom_site_pay_type
    doc.custom_site_base_rate = employee.custom_site_base_rate
    doc.custom_site_normal_days = employee.custom_site_normal_days
    doc.custom_site_overtime_multiplier = employee.custom_site_overtime_multiplier
    doc.custom_site_hourly_rate = data["hourly_rate"]
    doc.custom_site_base_earnings, doc.custom_site_overtime_earnings, doc.custom_site_late_deduction = data["base"], data["overtime"], data["late"]
    doc.custom_site_precision, doc.custom_site_fingerprint = data["precision"], data["fingerprint"]
    doc.custom_site_snapshot = frappe.as_json({key: value for key, value in data.items() if key not in ("draft", "fingerprint")})
    doc.set("custom_site_workdays", data["workdays"])
    doc.custom_site_confirmed = 0
    doc.custom_site_reviewed_by = None
    doc.custom_site_reviewed_at = None
    for field in ("earnings", "deductions", "employer_contributions", "timesheets", "loans"):
        if doc.meta.has_field(field):
            doc.set(field, [])
    # A row (even zero) prevents native first-load mapping from replacing the selected structure.
    doc.append("earnings", {"salary_component": "Site Base Pay", "abbr": "CCBASE", "amount": data["base"],
                            "depends_on_payment_days": 0, "is_tax_applicable": 0})


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def prepare_salary(employee, period, frequency, fingerprint, request_id, apply_late=0):
    _request(request_id)
    emp = _employee(employee)
    data = _build(emp, period, frequency, bool(cint(apply_late)))
    if fingerprint != data["fingerprint"]:
        frappe.throw(_("Payroll inputs changed. Preview the period again."))
    previous = frappe.db.get_value("Salary Slip", {"custom_site_request_id": request_id},
                                  ["name", "employee", "custom_site_fingerprint", "docstatus"], as_dict=True, for_update=True)
    if previous and (previous.employee != employee or previous.custom_site_fingerprint != fingerprint or previous.docstatus == 2):
        frappe.throw(_("This payroll request was already used. Preview again."))
    if previous:
        return {"salary_slip": previous.name}
    frappe.has_permission("Salary Slip", "create", throw=True)
    doc = frappe.get_doc("Salary Slip", data["draft"], for_update=True) if data["draft"] else frappe.new_doc("Salary Slip")
    if not doc.is_new():
        doc.check_permission("write")
    else:
        doc.amended_from = frappe.db.get_value("Salary Slip", {"employee": employee, "docstatus": 2,
            "custom_site_payroll": 1, "start_date": data["start_date"], "end_date": data["end_date"]}, "name", order_by="modified desc")
    _fill_slip(doc, emp, data)
    doc.custom_site_request_id = doc.custom_site_request_id or request_id
    with payroll_write("prepare"):
        doc.save()
    return {"salary_slip": doc.name}


def _is_site_slip(doc):
    previous = doc.get_doc_before_save()
    if doc.get("custom_site_payroll") or doc.get("custom_site_workdays") or (previous and previous.get("custom_site_payroll")):
        return True
    if doc.get("salary_structure") and frappe.db.get_value("Salary Structure", doc.salary_structure, "custom_site_payroll"):
        return True
    if doc.get("employee") and doc.get("start_date"):
        assignment = frappe.db.sql("""select s.custom_site_payroll from `tabSalary Structure Assignment` a
            inner join `tabSalary Structure` s on s.name=a.salary_structure
            where a.employee=%s and a.docstatus=1 and a.from_date<=%s order by a.from_date desc limit 1""",
            (doc.employee, max(getdate(doc.start_date), getdate(doc.get("joining_date") or doc.start_date))))
        return bool(assignment and assignment[0][0])
    return False


def guard_slip(doc, method=None):
    if not _is_site_slip(doc):
        return
    if frappe.flags.get("site_payroll_write") not in ("prepare", "submit") or not doc.get("custom_site_payroll"):
        frappe.throw(_("Use Prepare Site Salary to change site payroll."), frappe.PermissionError)
    _employee(doc.employee)
    if doc.get("payroll_entry") or doc.salary_slip_based_on_timesheet:
        frappe.throw(_("Submit site salary slips individually and use Pay Employees for accounting."))


def validate_slip(doc, method=None):
    """Run after HRMS calculation: reject injected components and any changed native amounts/flags."""
    if not _is_site_slip(doc):
        # An ordinary native slip must not double-count a site period after an assignment/frequency change.
        if doc.get("employee") and doc.get("start_date") and doc.get("end_date"):
            lock_employee(doc.employee)
            if frappe.db.sql("""select name from `tabSalary Slip` where employee=%s and custom_site_payroll=1
                and docstatus!=2 and start_date<=%s and end_date>=%s and name!=%s limit 1 for update""",
                (doc.employee, doc.end_date, doc.start_date, doc.name or "")):
                frappe.throw(_("Another Salary Slip overlaps this employee's period. Review it before continuing."))
        return
    guard_slip(doc)
    snapshot = json.loads(doc.custom_site_snapshot)
    expected = {"Site Base Pay": _number(snapshot["base"]), "Site Overtime": _number(snapshot["overtime"]),
                "Site Late Deduction": _number(snapshot["late"])}
    adjustments = {row["name"]: row for row in snapshot["adjustments"]}
    seen, extra_seen = set(), set()
    for table in ("earnings", "deductions", "employer_contributions"):
        for row in doc.get(table) or []:
            if (row.salary_component not in COMPONENTS or row.depends_on_payment_days
                or row.is_tax_applicable or row.variable_based_on_taxable_salary or row.do_not_include_in_total
                or row.get("do_not_include_in_accounts") or row.get("statistical_component") or row.get("accrual_component")
                or table == "employer_contributions"
                or (COMPONENTS[row.salary_component][0] == "Earning") != (table == "earnings")):
                frappe.throw(_("Unexpected payroll components or deductions require review before submission."))
            if row.additional_salary:
                adjustment = adjustments.get(row.additional_salary)
                if not adjustment or adjustment["salary_component"] != row.salary_component or row.additional_salary in extra_seen:
                    frappe.throw(_("Unexpected payroll components or deductions require review before submission."))
                amount = _number(adjustment["amount"])
                extra_seen.add(row.additional_salary)
            else:
                if row.salary_component not in expected or row.salary_component in seen:
                    frappe.throw(_("Unexpected payroll components or deductions require review before submission."))
                amount = expected[row.salary_component]
                seen.add(row.salary_component)
            if _number(row.amount) != amount:
                frappe.throw(_("HRMS recalculation differs from the approved preview. Preview again."))
    if extra_seen != set(adjustments) or any(amount and name not in seen for name, amount in expected.items()):
        frappe.throw(_("HRMS recalculation differs from the approved preview. Preview again."))
    gross = _number(snapshot["base"]) + _number(snapshot["overtime"]) + _number(snapshot["credits"])
    deductions = _number(snapshot["late"]) + _number(snapshot["deductions"])
    precision = snapshot["precision"]
    if (_money(_number(doc.net_pay), precision) != _number(snapshot["net"])
        or _money(_number(doc.gross_pay), precision) != gross
        or _money(_number(doc.total_deduction), precision) != deductions or doc.get("total_loan_repayment")):
        frappe.throw(_("HRMS recalculation differs from the approved preview. Preview again."))
    doc.gross_pay, doc.total_deduction, doc.net_pay = float(gross), float(deductions), snapshot["net"]
    # Site pay rounds to currency units once; native whole-unit rounding must not lose cents in future payments/prints.
    doc.rounded_total, doc.base_rounded_total = doc.net_pay, doc.base_net_pay
    doc.set_net_total_in_words()


def before_submit(doc, method=None):
    if not _is_site_slip(doc):
        return
    _require_write("submit")
    emp = _employee(doc.employee)
    current = _build(emp, str(doc.start_date), doc.payroll_frequency, bool(doc.custom_site_apply_late), doc.name)
    if current["fingerprint"] != doc.custom_site_fingerprint or not doc.custom_site_confirmed:
        frappe.throw(_("Payroll inputs changed. Preview the period again."))
    if current["labor_allocations"]["unallocated_count"]:
        frappe.throw(_("Resolve the missing or invalid labor cost centers before finalizing salary."))
    if getdate(doc.end_date) >= getdate(today()):
        frappe.throw(_("Only completed payroll periods can be submitted."))
    doc.custom_site_reviewed_by, doc.custom_site_reviewed_at = frappe.session.user, now_datetime()


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def submit_salary(salary_slip, fingerprint, request_id, confirm_period=0, confirm_rates=0):
    _request(request_id)
    identity = frappe.db.get_value("Salary Slip", salary_slip, "employee")
    _employee(identity)
    doc = frappe.get_doc("Salary Slip", salary_slip, for_update=True)
    doc.check_permission("read")
    signature = reviews._digest([salary_slip, fingerprint, request_id, bool(cint(confirm_period)), bool(cint(confirm_rates))])
    if doc.docstatus == 1 and doc.custom_site_submission_hash == signature:
        return {"salary_slip": doc.name}
    if not doc.custom_site_payroll or doc.docstatus != 0:
        frappe.throw(_("This salary submission has already been processed. Refresh the record."))
    if not cint(confirm_period) or not cint(confirm_rates):
        frappe.throw(_("Confirm the complete period and the current rates before submitting salary."))
    if doc.custom_site_fingerprint != fingerprint:
        frappe.throw(_("Payroll inputs changed. Preview the period again."))
    doc.custom_site_confirmed = 1
    doc.custom_site_submission_hash = signature
    with payroll_write("submit"):
        doc.submit()
    return {"salary_slip": doc.name}


def _reason(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 1000:
        frappe.throw(_("Enter a payroll reason of up to 1000 characters."))
    return value.strip()


def before_cancel(doc, method=None):
    if not _is_site_slip(doc):
        return
    _require_write("cancel")
    _employee(doc.employee)
    _reason(doc.custom_site_cancellation_reason)
    if doc.get("journal_entry") or doc.get("payroll_entry"):
        frappe.throw(_("Linked payroll or accounting protects this salary. Record a financial adjustment instead."))
    for row in doc.custom_site_workdays:
        reviews._access(frappe.get_doc("Site Attendance Review", row.review).visits)


def protect_submitted_slip(doc, method=None):
    previous = doc.get_doc_before_save()
    if previous and previous.get("custom_site_payroll"):
        # Accounting may update native links; historical calculation fields never change.
        if any(doc.get(field.fieldname) != previous.get(field.fieldname) for field in doc.meta.fields
               if field.fieldname.startswith("custom_site_") and field.fieldtype != "Table"):
            frappe.throw(_("Submitted site salary calculations cannot be changed."))
        if reviews._digest([[r.name, *[r.get(f) for f in WORKDAY_FIELDS]] for r in doc.custom_site_workdays]) != reviews._digest(
                [[r.name, *[r.get(f) for f in WORKDAY_FIELDS]] for r in previous.custom_site_workdays]):
            frappe.throw(_("Submitted site salary calculations cannot be changed."))


def protect_payroll_trash(doc, method=None):
    """Finalized and cancelled payroll remain auditable through their native documents."""
    site = _is_site_slip(doc) if doc.doctype == "Salary Slip" else doc.get("custom_site_adjustment")
    if not site:
        return
    if doc.docstatus != 0 and frappe.flags.get("site_payroll_write") != "delete":
        frappe.throw(_("Site payroll history cannot be deleted. Cancel and amend the record."))
    _employee(doc.employee)
    for row in doc.get("custom_site_workdays") or []:
        reviews._access(frappe.get_doc("Site Attendance Review", row.review).visits)


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def cancel_salary(salary_slip, reason):
    reason = _reason(reason)
    identity = frappe.db.get_value("Salary Slip", salary_slip, "employee")
    _employee(identity)
    doc = frappe.get_doc("Salary Slip", salary_slip, for_update=True)
    doc.check_permission("read")
    if not doc.custom_site_payroll:
        frappe.throw(_("Use the native payroll workflow for this Salary Slip."))
    if doc.docstatus == 1:
        doc.custom_site_cancellation_reason = reason
        with payroll_write("cancel"):
            doc.cancel()
    elif doc.docstatus != 2:
        frappe.throw(_("Only submitted salary slips can be cancelled."))
    return {"salary_slip": doc.name}


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def setup_employee_payroll(employee, frequency, from_date, holiday_list):
    """Explicit native onboarding; never replace an existing calendar or salary assignment."""
    emp = _employee(employee)
    if frequency not in ("Weekly", "Monthly") or (emp.custom_site_pay_type == "Monthly" and frequency != "Monthly"):
        frappe.throw(_("Choose a payroll frequency compatible with this employee's pay type."))
    date_value = _date(from_date)
    holiday = frappe.get_doc("Holiday List", holiday_list)
    holiday.check_permission("read")
    if not getdate(holiday.from_date) <= date_value <= getdate(holiday.to_date):
        frappe.throw(_("The selected holiday calendar must cover the assignment start date."))
    existing = frappe.db.sql("""select name, from_date, salary_structure from `tabSalary Structure Assignment`
        where employee=%s and docstatus=1 order by from_date for update""", employee, as_dict=True)
    name = structure_name(emp.company, frequency)
    if existing and date_value != getdate(emp.date_of_joining):
        start, _ = period_dates(str(date_value), frequency)
        if start != date_value:
            frappe.throw(_("Change payroll frequency only at the start of a complete pay period."))
        previous = [r for r in existing if getdate(r.from_date) < date_value]
        if previous:
            old_frequency = frappe.db.get_value("Salary Structure", previous[-1].salary_structure, "payroll_frequency")
            if period_dates(str(date_value), old_frequency)[0] != date_value:
                frappe.throw(_("Change payroll frequency only at the start of a complete pay period."))
    same_day = [r for r in existing if getdate(r.from_date) == date_value]
    if same_day and same_day[0].salary_structure != name:
        frappe.throw(_("An existing salary assignment conflicts with this setup. Review it in HRMS."))
    calendars = frappe.db.sql("""select name, holiday_list from `tabHoliday List Assignment`
        where applicable_for='Employee' and assigned_to=%s and docstatus=1 order by from_date for update""", employee, as_dict=True)
    if calendars and any(row.holiday_list != holiday_list for row in calendars):
        frappe.throw(_("Existing holiday assignments are preserved. Review calendar changes in HRMS."))
    with payroll_write():
        if not calendars:
            calendar = frappe.get_doc({"doctype": "Holiday List Assignment", "applicable_for": "Employee",
                "assigned_to": employee, "holiday_list": holiday_list, "from_date": date_value})
            calendar.insert()
            calendar.submit()
        if not same_day:
            from hrms.payroll.doctype.salary_structure.salary_structure import create_salary_structure_assignment
            assignment_name = create_salary_structure_assignment(employee, name, emp.company,
                frappe.db.get_value("Company", emp.company, "default_currency"), date_value, base=0)
        else:
            assignment_name = same_day[0].name
    return {"assignment": assignment_name}


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def add_adjustment(employee, payroll_date, amount, reason, request_id, deduction=0, original_salary_slip=None, project=None):
    _request(request_id)
    reason = _reason(reason)
    emp = _employee(employee)
    if project:
        from construction_core.site_labor import check_project
        check_project(project, emp.company)
    amount = _number(amount)
    day = _date(payroll_date)
    _adjustment_sites(employee, day)
    component = "Site Adjustment Deduction" if cint(deduction) else "Site Adjustment Credit"
    currency = frappe.db.get_value("Company", emp.company, "default_currency")
    from frappe.model.meta import get_field_precision
    precision = get_field_precision(frappe.get_meta("Salary Slip").get_field("gross_pay"), currency=currency)
    amount = _money(amount, precision)
    if amount <= 0:
        frappe.throw(_("Enter a positive adjustment amount."))
    if original_salary_slip:
        original = frappe.get_doc("Salary Slip", original_salary_slip)
        original.check_permission("read")
        if original.employee != employee or original.company != emp.company or original.currency != currency or original.docstatus != 1:
            frappe.throw(_("The correction reference must be this employee's submitted Salary Slip."))
        for row in original.get("custom_site_workdays") or []:
            reviews._access(frappe.get_doc("Site Attendance Review", row.review).visits)
    values = {"employee": employee, "company": emp.company, "currency": currency, "payroll_date": day,
              "salary_component": component, "amount": float(amount), "custom_site_reason": reason,
              "custom_site_adjustment": 1, "custom_site_request_id": request_id, "is_recurring": 0,
              "custom_site_project": project or None,
              "overwrite_salary_structure_amount": 0, "ref_doctype": "Salary Slip" if original_salary_slip else None,
              "ref_docname": original_salary_slip}
    previous = frappe.db.get_value("Additional Salary", {"custom_site_request_id": request_id}, "name", for_update=True)
    if previous:
        doc = frappe.get_doc("Additional Salary", previous, for_update=True)
        if doc.docstatus != 1 or any(str(doc.get(key) or "") != str(value or "") for key, value in values.items()):
            frappe.throw(_("This payroll request was already used. Preview again."))
        return {"adjustment": doc.name}
    if frappe.db.sql("""select name from `tabSalary Slip` where employee=%s and docstatus=1
        and start_date<=%s and end_date>=%s limit 1 for update""", (employee, day, day)):
        frappe.throw(_("Submitted salary protects this period. Date the adjustment in an unsettled period."))
    with payroll_write("adjustment"):
        doc = frappe.get_doc({"doctype": "Additional Salary", **values})
        doc.insert()
        doc.submit()
    return {"adjustment": doc.name}


def guard_adjustment(doc, method=None):
    previous = doc.get_doc_before_save()
    assigned_site = False
    if doc.get("employee") and (doc.get("payroll_date") or doc.get("from_date")):
        assigned = frappe.db.sql("""select s.custom_site_payroll from `tabSalary Structure Assignment` a
            inner join `tabSalary Structure` s on s.name=a.salary_structure
            where a.employee=%s and a.docstatus=1 and a.from_date<=%s order by a.from_date desc limit 1""",
            (doc.employee, doc.get("payroll_date") or doc.get("from_date")))
        assigned_site = bool(assigned and assigned[0][0])
    if (assigned_site or doc.get("custom_site_adjustment") or (previous and previous.get("custom_site_adjustment"))
        or doc.get("salary_component") in ("Site Adjustment Credit", "Site Adjustment Deduction")):
        _require_write("adjustment")
        employee = _employee(doc.employee)
        if doc.get("custom_site_project"):
            from construction_core.site_labor import check_project
            check_project(doc.custom_site_project, employee.company)
        _reason(doc.custom_site_reason)


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def cancel_adjustment(adjustment, reason):
    reason = _reason(reason)
    identity = frappe.db.get_value("Additional Salary", adjustment, "employee")
    _employee(identity)
    doc = frappe.get_doc("Additional Salary", adjustment, for_update=True)
    doc.check_permission("read")
    if not doc.custom_site_adjustment:
        frappe.throw(_("Use the native payroll workflow for this adjustment."))
    _adjustment_sites(doc.employee, doc.payroll_date)
    if doc.docstatus == 1:
        with payroll_write("adjustment"):
            doc.add_comment("Comment", reason)
            # Native HRMS reserves cancellation for System Manager; this guarded action also authorizes HR Manager.
            doc.flags.ignore_permissions = True
            doc.cancel()
    return {"adjustment": doc.name}


def protect_attendance(doc, deleting=False):
    """Freeze whole finalized periods, including newly entered days and transfer regrouping."""
    lock_employee(doc.employee)
    periods = frappe.db.sql("""select start_date, end_date from `tabSalary Slip`
        where employee=%s and docstatus=1 and custom_site_payroll=1 for update""", doc.employee, as_dict=True)
    if not periods:
        return
    current = [row for visits in reviews.workdays(doc.employee).values() for row in visits]
    previous = doc.get_doc_before_save()
    after = [r for r in current if not deleting or r.name != doc.name]
    before = [r for r in current if r.name != doc.name]
    if deleting:
        before = current
    elif previous:
        before.append(frappe._dict({field: previous.get(field) for field in reviews.SOURCE_FIELDS}))
    old, new = reviews.group_workdays(before), reviews.group_workdays(after)
    changed = {day for day in set(old) | set(new) if reviews._digest(old.get(day, [])) != reviews._digest(new.get(day, []))}
    if any(getdate(p.start_date) <= getdate(day) <= getdate(p.end_date) for p in periods for day in changed):
        frappe.throw(_("Submitted salary protects this attendance period. Cancel eligible salary or record a financial adjustment."))


def slip_has_permission(doc, user=None, ptype="read", **kwargs):
    if not doc.get("custom_site_payroll"):
        return None
    user = user or frappe.session.user
    if ptype in ("read", "print") and frappe.db.get_value("Employee", doc.employee, "user_id") == user:
        return True
    if user != "Administrator" and not {"HR Manager", "System Manager"}.intersection(frappe.get_roles(user)):
        return False
    if not all(frappe.has_permission(dt, "read", doc=name, user=user) for dt, name in (("Employee", doc.employee), ("Company", doc.company))):
        return False
    from construction_core.site_labor import allocations
    labor = allocations(doc.custom_site_snapshot) if doc.get("custom_site_snapshot") else None
    if labor is not None:
        projects = {row["project"] for row in labor["rows"] if row["project"]}
    else:
        projects = {v.project for row in doc.get("custom_site_workdays") or []
                    for v in frappe.get_doc("Site Attendance Review", row.review).visits}
    return all(frappe.has_permission("Project", "read", doc=project, user=user) for project in projects)


def slip_query_conditions(user=None, doctype=None):
    user = user or frappe.session.user
    own = "exists (select 1 from `tabEmployee` e where e.name=`tabSalary Slip`.employee and e.user_id=" + frappe.db.escape(user) + ")"
    condition = "coalesce(`tabSalary Slip`.custom_site_payroll,0)=0 or " + own
    if user == "Administrator" or {"HR Manager", "System Manager"}.intersection(frappe.get_roles(user)):
        from construction_core.attendance import permitted_projects
        projects = permitted_projects(user)
        allowed = ",".join(frappe.db.escape(name) for name in projects) or "''"
        condition += (" or not exists (select 1 from `tabSite Payroll Workday` w inner join `tabSite Attendance Review Visit` v "
                      "on v.parent=w.review where w.parent=`tabSalary Slip`.name and v.project not in (" + allowed + "))"
                      " and not exists (select 1 from `tabSalary Detail` d inner join `tabAdditional Salary` a "
                      "on a.name=d.additional_salary where d.parent=`tabSalary Slip`.name and d.parenttype='Salary Slip' "
                      "and coalesce(a.custom_site_project,'')!='' and a.custom_site_project not in (" + allowed + "))")
    return "(" + condition + ")"


def adjustment_has_permission(doc, user=None, ptype="read", **kwargs):
    if not doc.get("custom_site_adjustment"):
        return None
    user = user or frappe.session.user
    references = [("Employee", doc.employee), ("Company", doc.company)]
    if doc.get("custom_site_project"):
        references.append(("Project", doc.custom_site_project))
    return (user == "Administrator" or bool({"HR Manager", "System Manager"}.intersection(frappe.get_roles(user)))) and all(
        frappe.has_permission(dt, "read", doc=name, user=user) for dt, name in references)


def adjustment_query_conditions(user=None, doctype=None):
    user = user or frappe.session.user
    if user == "Administrator" or {"HR Manager", "System Manager"}.intersection(frappe.get_roles(user)):
        from construction_core.attendance import permitted_projects
        allowed = ",".join(frappe.db.escape(name) for name in permitted_projects(user)) or "''"
        return "(coalesce(`tabAdditional Salary`.custom_site_project,'')='' or `tabAdditional Salary`.custom_site_project in (" + allowed + "))"
    return "coalesce(`tabAdditional Salary`.custom_site_adjustment,0)=0"
