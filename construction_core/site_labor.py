"""One saved allocation of site salary, shared by cost reports and native accrual."""

from collections import defaultdict
from decimal import Decimal, ROUND_FLOOR
import json

import frappe
from frappe import _, N_

from construction_core import site_payroll as payroll


COMPONENT_FIELDS = {
    "Site Base Pay": "base", "Site Overtime": "overtime", "Site Late Deduction": "late",
    "Site Adjustment Credit": "credits", "Site Adjustment Deduction": "deductions",
}


def can_view():
    return frappe.session.user == "Administrator" or bool(
        {"HR Manager", "System Manager"}.intersection(frappe.get_roles()))


def check_project(project, company):
    """Adjustments may target a closed site, but never another company or an inaccessible site."""
    doc = frappe.get_doc("Project", project)
    doc.check_permission("read")
    if doc.company != company:
        frappe.throw(_("Labor projects must belong to the salary company."))
    return doc


def cost_center(name, company):
    """Return a permitted transactional center, leaving missing/invalid configuration unresolved."""
    if not name or not frappe.db.exists("Cost Center", name):
        return None
    doc = frappe.get_doc("Cost Center", name)
    doc.check_permission("read")
    return name if doc.company == company and not doc.is_group and not doc.get("disabled") else None


def split(amount, weights, precision):
    """Largest remainders preserve cents without assigning negative rounding leftovers to a site."""
    amount = payroll._number(amount)
    weights = {key: payroll._number(value) for key, value in weights.items()}
    weights = {key: value for key, value in weights.items() if value}
    if not amount:
        return {}
    if amount < 0 or any(value < 0 for value in weights.values()) or not weights:
        frappe.throw(_("Labor allocation contains invalid amounts or approved time."))
    quantum = Decimal(1).scaleb(-precision)
    units = amount / quantum
    if units != units.to_integral_value():
        frappe.throw(_("Labor allocation contains invalid amounts or approved time."))
    total = sum(weights.values())
    exact = {key: units * value / total for key, value in weights.items()}
    rounded = {key: value.to_integral_value(rounding=ROUND_FLOOR) for key, value in exact.items()}
    remaining = int(units - sum(rounded.values()))
    for key in sorted(exact, key=lambda key: (-(exact[key] - rounded[key]), key))[:remaining]:
        rounded[key] += 1
    return {key: value * quantum for key, value in rounded.items()}


def calculate(data, visits, centers):
    """Allocate saved pay components, never recalculate earnings from rates or display hours."""
    precision = data["precision"]
    rows = {}

    def row(project):
        if project not in rows:
            rows[project] = {"project": project, "cost_center": centers.get(project),
                "regular_seconds": Decimal(0), "overtime_seconds": Decimal(0),
                **{field: Decimal(0) for field in COMPONENT_FIELDS.values()}}
        return rows[project]

    for day in data["workdays"]:
        details = visits[day["review"]]
        weights = {"regular_seconds": defaultdict(Decimal), "overtime_seconds": defaultdict(Decimal)}
        for visit in details:
            for field in weights:
                seconds = payroll._number(visit[field])
                if seconds < 0:
                    frappe.throw(_("Labor allocation contains invalid amounts or approved time."))
                weights[field][visit["project"]] += seconds
                row(visit["project"])[field] += seconds
        if data["settings"]["custom_site_pay_type"] != "Monthly":
            for project, amount in split(day["base_amount"], weights["regular_seconds"], precision).items():
                row(project)["base"] += amount
        for project, amount in split(day["overtime_amount"], weights["overtime_seconds"], precision).items():
            row(project)["overtime"] += amount
        if day["late_deduction"]:
            row(details[0]["project"])["late"] += payroll._number(day["late_deduction"])
    if data["settings"]["custom_site_pay_type"] == "Monthly":
        weights = {project: value["regular_seconds"] + value["overtime_seconds"] for project, value in rows.items()}
        for project, amount in split(data["base"], weights if any(weights.values()) else {"": 1}, precision).items():
            row(project)["base"] += amount
    for adjustment in data["adjustments"]:
        row(adjustment.get("custom_site_project") or "")[COMPONENT_FIELDS[adjustment["salary_component"]]] += payroll._number(adjustment["amount"])
    result = []
    for project, values in sorted(rows.items()):
        values["net"] = values["base"] + values["overtime"] + values["credits"] - values["late"] - values["deductions"]
        result.append({key: float(value) if isinstance(value, Decimal) else value for key, value in values.items()})
    # Compare each component too: offsetting allocation errors must not hide inside a balanced net.
    for field in (*COMPONENT_FIELDS.values(), "net"):
        if payroll._money(sum((payroll._number(r[field]) for r in result), Decimal(0)), precision) != payroll._number(data[field]):
            frappe.throw(_("Labor allocation does not reconcile to the saved salary."))
    unresolved = [r for r in result if not r["cost_center"]]
    return {"version": 1, "rows": result,
        "company_cost": float(sum((payroll._number(r["net"]) for r in result if not r["project"]), Decimal(0))),
        "unallocated_amount": float(sum((payroll._number(r["net"]) for r in unresolved), Decimal(0))),
        "unallocated_count": len(unresolved)}


def build(data, sources):
    """Resolve current permitted destinations before preview hashing; saved allocations never resolve again."""
    visits = {source[0]: source[3] for source in sources}
    projects = {visit["project"] for details in visits.values() for visit in details}
    projects.update(item.get("custom_site_project") for item in data["adjustments"] if item.get("custom_site_project"))
    centers = {project: cost_center(check_project(project, data["company"]).cost_center, data["company"]) for project in sorted(projects)}
    centers[""] = cost_center(frappe.db.get_value("Company", data["company"], "cost_center"), data["company"])
    return calculate(data, visits, centers)


def allocations(snapshot):
    """Missing allocations identify legacy salary; unknown saved formats must never become zero cost."""
    data = json.loads(snapshot) if isinstance(snapshot, str) and snapshot else snapshot or {}
    labor = data.get("labor_allocations")
    if labor is not None and labor.get("version") != 1:
        frappe.throw(_("This salary's labor allocation version is not supported."))
    return labor


def get_rows(company, project=None, employee=None, from_date=None, to_date=None):
    """Read permitted submitted snapshots in one parent query; reports never consult current pay settings."""
    payroll._manager()
    frappe.has_permission("Salary Slip", "read", throw=True)
    frappe.has_permission("Company", "read", doc=company, throw=True)
    if project:
        check_project(project, company)
    if employee:
        frappe.has_permission("Employee", "read", doc=employee, throw=True)
    filters = {"company": company, "custom_site_payroll": 1, "docstatus": 1}
    if employee:
        filters["employee"] = employee
    if from_date:
        filters["end_date"] = [">=", payroll._date(from_date)]
    if to_date:
        last = payroll._date(to_date)
        if from_date and payroll._date(from_date) > last:
            frappe.throw(_("From Date cannot be after To Date."))
        filters["end_date"] = ["between", [filters["end_date"][1], last]] if from_date else ["<=", last]
    # shortcut: scans permitted company snapshots; index saved project allocations if long histories become slow.
    slips = frappe.get_list("Salary Slip", filters=filters,
        fields=["name", "employee", "employee_name", "company", "currency", "start_date", "end_date",
                "custom_site_payroll", "custom_site_snapshot", "journal_entry"],
        order_by="end_date desc, employee, name", limit_page_length=0)
    rows, legacy = [], 0
    for slip in slips:
        if not payroll.slip_has_permission(slip):
            continue
        labor = allocations(slip.custom_site_snapshot)
        # Own-slip access serves My Work; manager cost reporting still requires every source project's access.
        references = [("Employee", slip.employee)]
        if labor:
            references.extend(("Project", name) for name in {r["project"] for r in labor["rows"] if r["project"]})
        if any(not frappe.has_permission(dt, "read", doc=name) for dt, name in references):
            continue
        if labor is None:
            legacy += 1
            continue
        for allocation in labor["rows"]:
            if project and allocation["project"] != project:
                continue
            rows.append(frappe._dict(**allocation, salary_slip=slip.name, employee=slip.employee,
                employee_name=slip.employee_name, company=company, currency=slip.currency,
                start_date=slip.start_date, end_date=slip.end_date,
                regular_hours=allocation["regular_seconds"] / 3600,
                overtime_hours=allocation["overtime_seconds"] / 3600,
                accounting_status=_("Posted") if slip.journal_entry else _("Not posted")))
    return rows, legacy


def legacy_warning(count):
    return _("Labor allocation unavailable for {0} older salary slips. Their costs are excluded; review them separately.").format(count) if count else ""


def project_entries(project, company, from_date=None, to_date=None):
    if not can_view():
        return [], ""
    rows, legacy = get_rows(company, project=project, from_date=from_date, to_date=to_date)
    return [frappe._dict(posting_date=r.end_date, cost_type=N_("Labor"), voucher_type="Salary Slip",
        voucher_no=r.salary_slip, party=r.employee, description=_("Finalized site salary"),
        category="", item_code="", qty=None, uom="", amount=r.net, currency=r.currency,
        accounting_status=r.accounting_status) for r in rows], legacy_warning(legacy)
