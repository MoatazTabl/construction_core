from datetime import date
from math import isfinite

import frappe
from frappe import _
from frappe.utils import flt, getdate


def enable_employee_user_creation(doc, method=None):
    """Enforce automatic user creation on insert, including API/import requests disabling it."""
    doc.create_user_automatically = 1
    doc.validate_auto_user_creation()


def validate_worker_certificates(doc, method=None):
    """Validate and save certificates in earliest-expiry order, including API/import saves."""
    rows = doc.get("custom_worker_certificates") or []
    for row in rows:
        row.validate_from_to_dates("issue_date", "expiry_date")
    rows.sort(key=lambda row: getdate(row.expiry_date) if row.expiry_date else date.max)
    for index, row in enumerate(rows, 1):
        row.idx = index


def validate_site_pay(doc, method=None):
    """Allow unconfigured employees; require complete, valid pay settings once entered."""
    pay_type = doc.get("custom_site_pay_type")
    rate = flt(doc.get("custom_site_base_rate"))
    multiplier = flt(doc.get("custom_site_overtime_multiplier"))
    normal_days = doc.get("custom_site_normal_days")
    if normal_days not in (None, "", 0) and (not isfinite(flt(normal_days)) or not 0 < flt(normal_days) <= 31):
        frappe.throw(_("Normal Days per Month must be greater than zero and at most 31."))
    if not pay_type and not rate and not multiplier:
        return

    if pay_type not in ("Hourly", "Daily", "Monthly"):
        frappe.throw(_("Select Hourly, Daily, or Monthly as the Site Pay type."))
    if not isfinite(rate) or rate <= 0:
        frappe.throw(_("Site Pay base rate must be a positive number."))
    if not isfinite(multiplier) or multiplier < 1:
        frappe.throw(_("Site Pay overtime multiplier must be a number of at least 1."))


def protect_attendance_setup_flags(doc, method=None):
    """Only registration and the reviewed-setup action may change attendance trust markers."""
    if frappe.flags.get("site_attendance_write") or frappe.flags.get("site_registration_write"):
        return
    fields = ["custom_qr_registered", "custom_site_needs_setup"]
    previous = frappe.db.get_value("Employee", doc.name, fields, as_dict=True) if not doc.is_new() else {}
    if any(bool(doc.get(field)) != bool((previous or {}).get(field)) for field in fields):
        frappe.throw(_("Use Confirm employee setup to change the review status."), frappe.PermissionError)


def assert_salary_ready(employee):
    """QR-created workers can record work while employer-owned pay settings remain incomplete."""
    doc = frappe.get_doc("Employee", employee)
    if doc.get("custom_qr_registered"):
        if doc.get("custom_site_needs_setup") or not doc.get("custom_site_pay_type"):
            frappe.throw(_("Complete and confirm this employee's pay setup before calculating salary."))
        validate_site_pay(doc)


def guard_salary_setup(doc, method=None):
    if doc.get("employee"):
        assert_salary_ready(doc.employee)


@frappe.whitelist(methods=["POST"])
def confirm_employee_setup(employee):
    """Confirm an employer-reviewed profile without exposing this flag as a general edit."""
    from construction_core.attendance import attendance_write

    doc = frappe.get_doc("Employee", employee, for_update=True)
    doc.check_permission("write")
    if not {"HR Manager", "System Manager"}.intersection(frappe.get_roles()):
        frappe.throw(_("Only an employee manager can confirm employee setup."), frappe.PermissionError)
    if not doc.get("custom_site_pay_type"):
        frappe.throw(_("Enter the employee's pay type, base rate, and overtime multiplier first."))
    validate_site_pay(doc)
    with attendance_write():
        doc.custom_site_needs_setup = 0
        doc.save()
    return {"employee": doc.name}
