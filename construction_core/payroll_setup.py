"""Install site payroll metadata and dedicated native HRMS structures; never backfill pay."""

import frappe
from frappe import N_
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter


# Formula inputs are Salary Slip numeric fields; HRMS also seeds them as zero when evaluating an assignment.
COMPONENTS = {
    N_("Site Base Pay"): ("Earning", "CCBASE", "custom_site_base_earnings"),
    N_("Site Overtime"): ("Earning", "CCOT", "custom_site_overtime_earnings"),
    N_("Site Late Deduction"): ("Deduction", "CCLATE", "custom_site_late_deduction"),
    N_("Site Adjustment Credit"): ("Earning", "CCPLUS", ""),
    N_("Site Adjustment Deduction"): ("Deduction", "CCMINUS", ""),
}


def setup_site_payroll():
    """Add private snapshots and native configuration without changing existing assignments/calendars."""
    frappe.reload_doc("construction_core", "doctype", "site_payroll_workday")
    frappe.reload_doc("construction_core", "page", "prepare_site_salary")
    fields = [
        ("custom_site_payroll", N_("Calculated from site attendance"), "Check", {"hidden": 1}),
        ("custom_site_pay_section", N_("Approved Site Work"), "Section Break", {"depends_on": "eval:doc.custom_site_payroll"}),
        ("custom_site_assignment", N_("Site Payroll Assignment"), "Link", {"options": "Salary Structure Assignment"}),
        ("custom_site_pay_type", N_("Pay Type"), "Data", {}),
        ("custom_site_base_rate", N_("Agreed Base Rate"), "Currency", {"options": "currency"}),
        ("custom_site_normal_days", N_("Normal Days per Month"), "Float", {"precision": "9"}),
        ("custom_site_overtime_multiplier", N_("Overtime Multiplier"), "Float", {"precision": "9"}),
        ("custom_site_hourly_rate", N_("Normal Hourly Rate"), "Float", {"precision": "9"}),
        ("custom_site_base_earnings", N_("Site Base Pay"), "Currency", {"options": "currency"}),
        ("custom_site_overtime_earnings", N_("Site Overtime"), "Currency", {"options": "currency"}),
        ("custom_site_apply_late", N_("Apply monthly lateness deductions"), "Check", {}),
        ("custom_site_late_deduction", N_("Site Late Deduction"), "Currency", {"options": "currency"}),
        ("custom_site_workdays", N_("Reviewed Workdays"), "Table", {"options": "Site Payroll Workday"}),
        ("custom_site_calculation_details", N_("How this was calculated"), "HTML", {}),
        ("custom_site_confirmed", N_("Period and current rates confirmed"), "Check", {}),
        ("custom_site_reviewed_by", N_("Reviewed By"), "Link", {"options": "User"}),
        ("custom_site_reviewed_at", N_("Reviewed At"), "Datetime", {}),
        ("custom_site_cancellation_reason", N_("Cancellation Reason"), "Small Text", {"allow_on_submit": 1}),
        ("custom_site_precision", N_("Calculation Currency Precision"), "Int", {"hidden": 1}),
        ("custom_site_snapshot", N_("Site Payroll Snapshot"), "Long Text", {"hidden": 1, "print_hide": 1}),
        ("custom_site_fingerprint", N_("Source fingerprint"), "Data", {"hidden": 1}),
        ("custom_site_request_id", N_("Payroll Request ID"), "Data", {"hidden": 1, "unique": 1}),
        ("custom_site_submission_hash", N_("Submission fingerprint"), "Data", {"hidden": 1}),
    ]
    # Append after the last native section so hiding site fields cannot hide native bank/leave controls.
    slip_fields, anchor = [], "leave_details"
    for name, label, kind, properties in fields:
        slip_fields.append({"fieldname": name, "label": label, "fieldtype": kind,
                            "insert_after": anchor, "read_only": 1, "no_copy": 1, **properties})
        anchor = name
    for field in slip_fields:
        if field.get("hidden") or field["fieldname"] == "custom_site_cancellation_reason":
            field["permlevel"] = 1
    create_custom_fields({
        "Salary Slip": slip_fields,
        "Salary Structure": [{"fieldname": "custom_site_payroll", "label": N_("Site Payroll Structure"),
                              "fieldtype": "Check", "read_only": 1, "hidden": 1, "insert_after": "company"}],
        "Salary Component": [{"fieldname": "custom_site_payroll", "label": N_("Site Payroll Component"),
                              "fieldtype": "Check", "read_only": 1, "hidden": 1, "insert_after": "type"}],
        "Employee": [{"fieldname": "custom_site_normal_days", "label": N_("Normal Days per Month"),
                      "fieldtype": "Float", "precision": "9", "insert_after": "custom_site_overtime_multiplier",
                      "depends_on": "eval:doc.custom_site_pay_type=='Monthly'",
                      "description": N_("Agreed monthly divisor for overtime and deductions, up to 31 days. Required before monthly salary calculation.")}],
        "Additional Salary": [
            {"fieldname": "custom_site_adjustment", "label": N_("Site Pay Adjustment"), "fieldtype": "Check",
             "read_only": 1, "hidden": 1, "insert_after": "amount"},
            {"fieldname": "custom_site_reason", "label": N_("Adjustment Reason"), "fieldtype": "Small Text",
             "read_only": 1, "insert_after": "custom_site_adjustment", "depends_on": "custom_site_adjustment"},
            {"fieldname": "custom_site_request_id", "label": N_("Payroll Request ID"), "fieldtype": "Data",
             "unique": 1, "read_only": 1, "hidden": 1, "no_copy": 1, "insert_after": "custom_site_reason"},
            {"fieldname": "custom_site_project", "label": N_("Labor Project"), "fieldtype": "Link",
             "options": "Project", "read_only": 1, "no_copy": 1, "insert_after": "custom_site_reason",
             "depends_on": "custom_site_adjustment"},
        ],
    }, update=True)
    make_property_setter("Salary Slip", None, "track_changes", 1, "Check", for_doctype=True)
    # Keep native user/company permissions; System Manager needs the same document actions as HR Manager.
    from frappe.permissions import add_permission
    for doctype in ("Salary Slip", "Salary Structure", "Salary Structure Assignment"):
        add_permission(doctype, "System Manager", 0)
        permission = frappe.db.get_value("Custom DocPerm", {"parent": doctype, "role": "System Manager", "permlevel": 0}, "name")
        if permission:
            frappe.db.set_value("Custom DocPerm", permission,
                                {key: 1 for key in ("read", "write", "create", "submit", "cancel", "amend", "print", "report", "select")})
            frappe.clear_cache(doctype=doctype)
    for role in ("HR Manager", "System Manager"):
        add_permission("Salary Slip", role, 1)
        permission = frappe.db.get_value("Custom DocPerm", {"parent": "Salary Slip", "role": role, "permlevel": 1}, "name")
        if permission:
            frappe.db.set_value("Custom DocPerm", permission, {"read": 1, "write": 1})
    frappe.clear_cache(doctype="Salary Slip")
    seed_payroll_definitions()


def seed_payroll_definitions():
    """Create dedicated native records once; an existing conflicting record is never overwritten."""
    from construction_core.site_payroll import payroll_write, assert_structure

    with payroll_write():
        for name, (kind, abbreviation, formula) in COMPONENTS.items():
            if not frappe.db.exists("Salary Component", name):
                frappe.get_doc({"doctype": "Salary Component", "salary_component": name,
                    "salary_component_abbr": abbreviation, "type": kind, "custom_site_payroll": 1,
                    "depends_on_payment_days": 0, "is_tax_applicable": 0,
                    "amount_based_on_formula": bool(formula), "formula": formula,
                    "remove_if_zero_valued": 1}).insert(ignore_permissions=True)
        for company in frappe.get_all("Company", fields=["name", "default_currency"]):
            for frequency in ("Weekly", "Monthly"):
                name = structure_name(company.name, frequency)
                if not frappe.db.exists("Salary Structure", name):
                    doc = frappe.get_doc({"doctype": "Salary Structure", "name": name,
                        "company": company.name, "currency": company.default_currency,
                        "payroll_frequency": frequency, "custom_site_payroll": 1,
                        "is_active": "Yes", "salary_slip_based_on_timesheet": 0})
                    for component, (kind, _, formula) in COMPONENTS.items():
                        doc.append("earnings" if kind == "Earning" else "deductions", {
                            "salary_component": component, "amount_based_on_formula": bool(formula),
                            "formula": formula, "amount": 0, "depends_on_payment_days": 0})
                    doc.insert(ignore_permissions=True)
                    doc.submit()
                assert_structure(frappe.get_doc("Salary Structure", name))


def structure_name(company, frequency):
    return f"Site Payroll - {frequency} - {company}"


def setup_site_payments():
    """Install native accounting references only; never post or backfill financial records."""
    frappe.reload_doc("construction_core", "page", "pay_employees")
    fields = [
        ("custom_site_payment_kind", N_("Site Salary Transaction"), "Select",
         {"options": "\n" + "\n".join((N_("Accrual"), N_("Settlement"), N_("Advance")))}),
        ("custom_site_employee", N_("Salary Employee"), "Link", {"options": "Employee"}),
        ("custom_site_salary_slip", N_("Site Salary Slip"), "Link", {"options": "Salary Slip"}),
        ("custom_site_request_id", N_("Salary Payment Request ID"), "Data", {"unique": 1}),
        ("custom_site_request_hash", N_("Salary Payment Fingerprint"), "Data", {}),
        ("custom_site_cancellation_reason", N_("Cancellation Reason"), "Small Text", {"allow_on_submit": 1}),
    ]
    journals, anchor = [], "user_remark"
    for name, label, kind, properties in fields:
        journals.append({"fieldname": name, "label": label, "fieldtype": kind, "insert_after": anchor,
                         "read_only": 1, "hidden": 1, "no_copy": 1, **properties})
        anchor = name
    create_custom_fields({"Journal Entry": journals, "Employee Advance": [
        {"fieldname": "custom_site_salary_advance", "label": N_("Salary Advance"), "fieldtype": "Check",
         "insert_after": "purpose", "read_only": 1, "hidden": 1, "no_copy": 1},
        {"fieldname": "custom_site_request_id", "label": N_("Salary Payment Request ID"), "fieldtype": "Data",
         "insert_after": "custom_site_salary_advance", "read_only": 1, "hidden": 1, "no_copy": 1, "unique": 1},
    ]}, update=True)
