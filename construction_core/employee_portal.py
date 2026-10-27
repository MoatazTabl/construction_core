"""Read-only employee data; identity always comes from the current login."""

from datetime import date
from decimal import Decimal

import frappe
from frappe import _
from frappe.utils import cint, getdate, today

from construction_core.attendance import lock_employee
from construction_core.attendance_management import _date_range
from construction_core.attendance_reviews import calculate, workdays


PROFILE_FIELDS = ["name", "employee_name", "company", "designation", "cell_number", "current_address",
                  "gender", "date_of_birth", "date_of_joining", "default_shift", "custom_site_pay_type",
                  "custom_site_base_rate", "custom_site_overtime_multiplier"]
PROFILE_FIELDS.append("custom_site_normal_days")
SLIP_FIELDS = ["name", "start_date", "end_date", "currency", "gross_pay", "total_deduction", "net_pay"]


def _employee():
    if frappe.session.user == "Guest":
        frappe.throw(_("Sign in to view My Work."), frappe.PermissionError)
    frappe.local.response_headers["Cache-Control"] = "no-store"
    employees = frappe.get_all("Employee", filters={"user_id": frappe.session.user, "status": "Active"},
                               pluck="name", limit_page_length=2)
    if len(employees) != 1:
        frappe.throw(_("An active linked employee profile is required to view My Work."), frappe.PermissionError)
    lock_employee(employees[0])
    doc = frappe.get_doc("Employee", employees[0], for_update=True)
    # Recheck after acquiring the identity lock, including relinking/deactivation races.
    if doc.user_id != frappe.session.user or doc.status != "Active":
        frappe.throw(_("An active linked employee profile is required to view My Work."), frappe.PermissionError)
    return doc


def _range(from_date, to_date):
    current = getdate(today())
    start, end = _date_range(from_date or str(current.replace(day=1)), to_date or str(current))
    return start.date(), end.date()


@frappe.whitelist(methods=["POST"])
def get_profile():
    employee = _employee()
    profile = {field: employee.get(field) for field in PROFILE_FIELDS}
    profile["login_email"] = frappe.session.user
    profile["currency"] = frappe.db.get_value("Company", employee.company, "default_currency")
    profile["certificates"] = [{field: row.get(field) for field in ("certificate_name", "issue_date", "expiry_date")}
                               for row in employee.get("custom_worker_certificates") or []]
    profile["assigned_sites"] = frappe.db.sql("""select distinct p.name, p.project_name from `tabProject` p
        inner join `tabProject Employee` crew on crew.parent=p.name
        where crew.parenttype='Project' and crew.parentfield='custom_project_employees'
          and crew.employee=%s and p.company=%s order by p.project_name, p.name""",
        (employee.name, employee.company), as_dict=True)
    return profile


@frappe.whitelist(methods=["POST"])
def get_work_history(from_date=None, to_date=None, start=0, page_length=20):
    employee = _employee()
    first, end = _range(from_date, to_date)
    days = workdays(employee.name)
    matching = sorted((day for day in days if first <= date.fromisoformat(day) < end), reverse=True)
    offset, length = max(0, cint(start)), min(100, max(1, cint(page_length)))
    rows = []
    for day in matching[offset:offset + length]:
        visits = days[day]
        active = frappe.db.get_value("Site Attendance Review",
            {"employee": employee.name, "work_date": day, "docstatus": 1}, "name", for_update=True)
        reopened = not active and frappe.db.get_value("Site Attendance Review",
            {"employee": employee.name, "work_date": day, "docstatus": 2}, "name", for_update=True)
        details = frappe.get_doc("Site Attendance Review", active, for_update=True).visits if active else calculate(visits)
        safe_visits = []
        for visit in details:
            safe_visits.append({key: visit.get(key) for key in (
                "project_name", "project", "check_in", "check_out", "planned_start", "planned_end",
                "recorded_seconds", "unpaid_break_minutes", "excluded_minutes", "regular_seconds", "overtime_seconds")})
        rows.append({"work_date": day, "status": "Approved" if active else ("Reopened" if reopened else "Pending"),
            "recorded_seconds": sum(visit["recorded_seconds"] for visit in safe_visits),
            "unpaid_break_minutes": sum(visit["unpaid_break_minutes"] for visit in safe_visits) if active else None,
            "excluded_minutes": sum(visit["excluded_minutes"] for visit in safe_visits) if active else None,
            "regular_seconds": sum(visit["regular_seconds"] for visit in safe_visits) if active else None,
            "overtime_seconds": sum(visit["overtime_seconds"] for visit in safe_visits) if active else None,
            "pending_overtime_seconds": sum(visit["overtime_seconds"] for visit in safe_visits) if not active else 0,
            "visits": safe_visits})
    return {"rows": rows, "total": len(matching), "start": offset, "page_length": length}


@frappe.whitelist(methods=["POST"])
def get_payslips(start=0, page_length=20):
    employee = _employee()
    # Native read/user permissions still apply in addition to the server-owned employee filter.
    filters = {"employee": employee.name, "company": employee.company, "docstatus": 1}
    offset, length = max(0, cint(start)), min(100, max(1, cint(page_length)))
    rows = frappe.get_list("Salary Slip", filters=filters, fields=SLIP_FIELDS,
                          order_by="end_date desc, name desc", start=offset, page_length=length + 1)
    return {"rows": rows[:length], "has_more": len(rows) > length}


@frappe.whitelist(methods=["POST"])
def get_payslip(name):
    employee = _employee()
    slip = frappe.get_doc("Salary Slip", name)
    if slip.employee != employee.name or slip.company != employee.company or slip.docstatus != 1:
        frappe.throw(_("You do not have access to this submitted payslip."), frappe.PermissionError)
    slip.check_permission("read")
    result = {field: slip.get(field) for field in SLIP_FIELDS}
    for table in ("earnings", "deductions"):
        result[table] = [{"salary_component": row.salary_component, "amount": row.amount}
                         for row in slip.get(table) or []]
    if slip.get("custom_site_payroll"):
        from construction_core.site_payments import salary_balance
        balance = salary_balance(slip)
        result["site_payment"] = {field: balance[field] for field in ("salary_paid", "advances_applied", "balance")}
        result["can_print_statement"] = frappe.has_permission("Salary Slip", "print", doc=slip)
        # Only calculation evidence is public; reviewer notes, flags and source hashes stay private.
        from construction_core.site_payroll import WORKDAY_FIELDS
        result["site_calculation"] = {
            "pay_type": slip.custom_site_pay_type, "base_rate": slip.custom_site_base_rate,
            "normal_days": slip.custom_site_normal_days, "overtime_multiplier": slip.custom_site_overtime_multiplier,
            "hourly_rate": slip.custom_site_hourly_rate, "precision": slip.custom_site_precision,
            "apply_late": bool(slip.custom_site_apply_late),
            "workdays": [{field: row.get(field) for field in WORKDAY_FIELDS if field != "review"}
                         for row in slip.custom_site_workdays],
        }
    return result


@frappe.whitelist(methods=["POST"])
def get_earned_totals():
    employee = _employee()
    return frappe.get_list("Salary Slip", filters={"employee": employee.name, "company": employee.company, "docstatus": 1},
        fields=["currency", {"SUM": "net_pay", "as": "net_earned"}], group_by="currency", order_by="currency")


@frappe.whitelist(methods=["POST"])
def get_site_payment_totals():
    """Own tracked salary only; ordinary HRMS slips make no claim about payment status."""
    from construction_core.site_payments import salary_balance, _advances
    employee = _employee()
    totals = {}
    names = frappe.get_list("Salary Slip", filters={"employee": employee.name, "company": employee.company,
        "docstatus": 1}, pluck="name", limit_page_length=0)
    for name in names:
        slip = frappe.get_doc("Salary Slip", name)
        slip.check_permission("read")
        # The site marker is private metadata, so employee-facing queries must not filter by it.
        if not slip.get("custom_site_payroll"):
            continue
        balance = salary_balance(slip)
        row = totals.setdefault(slip.currency, {"currency": slip.currency, "salary_paid": Decimal(0),
            "advances_applied": Decimal(0), "balance": Decimal(0)})
        for field in ("salary_paid", "advances_applied", "balance"):
            row[field] += Decimal(str(balance[field]))
    currency = frappe.db.get_value("Company", employee.company, "default_currency")
    totals.setdefault(currency, {"currency": currency, "salary_paid": Decimal(0), "advances_applied": Decimal(0), "balance": Decimal(0)})
    for currency, row in totals.items():
        row["available_advances"] = float(sum((Decimal(str(a["available"])) for a in
            _advances(employee.name, employee.company, currency, getdate(today()))), Decimal(0)))
        for field in ("salary_paid", "advances_applied", "balance"):
            row[field] = float(row[field])
    return list(totals.values())
