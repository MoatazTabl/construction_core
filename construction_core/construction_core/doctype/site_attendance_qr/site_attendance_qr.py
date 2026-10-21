import frappe
from frappe import _
from frappe.model.document import Document


class SiteAttendanceQR(Document):
    def before_validate(self):
        if not frappe.flags.get("site_qr_write"):
            frappe.throw(_("Use the Site QR action to change this record."), frappe.PermissionError)

    def on_trash(self):
        if not frappe.flags.get("site_qr_write"):
            frappe.throw(_("Use the Site QR action to change this record."), frappe.PermissionError)
