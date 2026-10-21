import frappe
from frappe import _
from frappe.model.document import Document


class AttendanceRegistration(Document):
    def before_validate(self):
        if not frappe.flags.get("site_registration_write"):
            frappe.throw(_("Use the site registration page to change this record."), frappe.PermissionError)

    def on_trash(self):
        if not frappe.flags.get("site_registration_write"):
            frappe.throw(_("Use the site registration page to change this record."), frappe.PermissionError)
