"""Private salary-period labor costs, including approved company non-site costs."""

import frappe
from frappe import _

from construction_core.site_labor import get_rows, legacy_warning


def execute(filters=None):
    filters = frappe._dict(filters or {})
    if not filters.company:
        frappe.throw(_("Please select a company."))
    rows, legacy = get_rows(filters.company, filters.project, filters.employee, filters.from_date, filters.to_date)
    columns = [
        {"fieldname": "end_date", "label": _("Period End"), "fieldtype": "Date", "width": 110},
        {"fieldname": "salary_slip", "label": _("Salary Slip"), "fieldtype": "Link", "options": "Salary Slip", "width": 180},
        {"fieldname": "employee", "label": _("Employee"), "fieldtype": "Link", "options": "Employee", "width": 145},
        {"fieldname": "employee_name", "label": _("Employee Name"), "fieldtype": "Data", "width": 160},
        {"fieldname": "project", "label": _("Project"), "fieldtype": "Link", "options": "Project", "width": 150},
        {"fieldname": "cost_center", "label": _("Cost Center"), "fieldtype": "Link", "options": "Cost Center", "width": 160},
        {"fieldname": "regular_hours", "label": _("Approved regular hours"), "fieldtype": "Float", "width": 130},
        {"fieldname": "overtime_hours", "label": _("Approved overtime hours"), "fieldtype": "Float", "width": 130},
        *[{"fieldname": field, "label": label, "fieldtype": "Currency", "options": "currency", "width": 145}
          for field, label in (("base", _("Site Base Pay")), ("overtime", _("Site Overtime")),
                              ("late", _("Site Late Deduction")), ("credits", _("Site Adjustment Credit")),
                              ("deductions", _("Site Adjustment Deduction")), ("net", _("Labor Cost")))],
        {"fieldname": "accounting_status", "label": _("Accounting Status"), "fieldtype": "Data", "width": 115},
        {"fieldname": "currency", "label": _("Currency"), "fieldtype": "Link", "options": "Currency", "hidden": 1},
    ]
    currency = frappe.get_cached_value("Company", filters.company, "default_currency")
    summary = [{"label": _("Labor Cost"), "value": sum(r.net for r in rows), "datatype": "Currency", "currency": currency},
               {"label": _("Company non-site cost"), "value": sum(r.net for r in rows if not r.project), "datatype": "Currency", "currency": currency}]
    message = _("Labor uses finalized salary at period end, including unpaid and unposted earnings.") + " " + _("Rows without a project are company non-site costs.")
    if legacy:
        message += " " + legacy_warning(legacy)
    return columns, rows, message, None, summary
