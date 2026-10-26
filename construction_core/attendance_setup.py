"""Install the site's optional attendance fields without rewriting business records."""

import frappe
from frappe import N_
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields


def setup_site_attendance():
    frappe.reload_doc("construction_core", "doctype", "site_attendance_qr")
    for doctype in ("site_work_session", "attendance_device", "attendance_registration",
                    "site_attendance_review_visit", "site_attendance_review"):
        frappe.reload_doc("construction_core", "doctype", doctype)
    frappe.reload_doc("construction_core", "page", "general_attendance")
    # Existing Project metadata hides required Company; leave it intact while installing trusted fields.
    create_custom_fields({
        "Employee": [
            {
                "fieldname": "custom_site_needs_setup", "label": N_("Needs employer review"),
                "fieldtype": "Check", "read_only": 1, "in_standard_filter": 1,
                "insert_after": "custom_site_overtime_multiplier",
                "description": N_("Complete the employee's pay details and confirm setup before calculating salary."),
                "no_copy": 1,
            },
            {
                "fieldname": "custom_qr_registered", "label": N_("Registered through site QR"),
                "fieldtype": "Check", "hidden": 1, "read_only": 1,
                "insert_after": "custom_site_needs_setup", "no_copy": 1,
            },
        ],
        "Project": [
            {
                "fieldname": "custom_site_location_section",
                "label": N_("Site Location & QR"),
                "fieldtype": "Section Break",
                "insert_after": "custom_project_employees",
            },
            {
                "fieldname": "custom_site_location",
                "label": N_("Site Location"),
                "fieldtype": "Geolocation",
                "description": N_("Place one pin at the site entrance. Save before opening the site QR."),
                "insert_after": "custom_site_location_section",
                "no_copy": 1,
            },
            {
                "fieldname": "custom_attendance_radius",
                "label": N_("Allowed Distance (metres)"),
                "fieldtype": "Int",
                "default": "100",
                "description": N_("Employees must be within this distance of the pin to record attendance."),
                "insert_after": "custom_site_location",
            },
            {
                "fieldname": "custom_site_qr_actions",
                "fieldtype": "HTML",
                "insert_after": "custom_site_shift_summary",
            },
            {
                "fieldname": "custom_site_shift", "label": N_("Site Shift"), "fieldtype": "Link",
                "options": "Shift Type", "hidden": 1, "read_only": 1, "no_copy": 1,
                "insert_after": "custom_attendance_radius",
            },
            {
                "fieldname": "custom_site_shift_summary", "fieldtype": "HTML",
                "insert_after": "custom_site_shift",
            },
            {
                "fieldname": "custom_site_attendance_tab", "label": N_("Site Attendance"),
                "fieldtype": "Tab Break", "insert_after": "custom_site_qr_actions",
            },
            {
                "fieldname": "custom_site_attendance", "fieldtype": "HTML",
                "insert_after": "custom_site_attendance_tab",
            },
        ],
    }, update=True, ignore_validate=True)
