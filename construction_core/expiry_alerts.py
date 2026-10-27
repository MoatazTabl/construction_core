"""Private employee-document reminders using native Desk notifications and queued email."""

from datetime import timedelta
import hashlib
from html import escape
import json

import frappe
from frappe import _, N_
from frappe.desk.doctype.notification_settings.notification_settings import (
    is_email_notifications_enabled, is_notifications_enabled,
)
from frappe.utils import getdate, nowdate
from frappe.utils.user import get_users_with_role


EXPIRY_FIELDS = {
    "custom_id_document_expiry": N_("ID Document Expiry"),
    "custom_residency_permit_expiry": N_("Residency Permit Expiry"),
    "custom_safety_document_expiry": N_("Safety Document Expiry"),
}


def send_expiry_reminders():
    """At 09:00 site time, catch up unsent reminders in the inclusive 30-day expiry window."""
    # This dedicated job only queues mail; snapshot conflicts require a fresh whole transaction.
    for attempt in range(3):
        try:
            return _send_expiry_reminders()
        except frappe.QueryDeadlockError:
            frappe.db.rollback()
            if attempt == 2:
                raise


def _send_expiry_reminders():
    """Select due documents and deliver only to managers permitted to maintain their Employee."""
    today = getdate(nowdate())
    window = [today, today + timedelta(days=30)]
    employees = set(frappe.get_all("Employee", filters={"status": "Active"},
        or_filters=[[field, "between", window] for field in EXPIRY_FIELDS], pluck="name"))
    employees.update(frappe.get_all("Employee Worker Certificate", filters={
        "parenttype": "Employee", "parentfield": "custom_worker_certificates",
        "expiry_date": ["between", window]}, pluck="parent"))
    candidates = {"Administrator", *get_users_with_role("HR Manager"), *get_users_with_role("System Manager")}
    for user in sorted(candidates):
        # Serialize the existence check and insert, including concurrent scheduler retries.
        if not frappe.db.get_value("User", user, "enabled", for_update=True) or not is_notifications_enabled(user):
            continue
        for name in sorted(employees):
            employee = frappe.get_doc("Employee", name)
            if employee.status != "Active" or not all(
                frappe.has_permission("Employee", action, doc=employee, user=user) for action in ("read", "write")
            ):
                continue
            for item in _due_documents(employee, today):
                # The notification and its email queue entry must succeed together; SMTP runs later.
                frappe.db.savepoint("employee_expiry")
                try:
                    _deliver(user, employee, item)
                except frappe.QueryDeadlockError:
                    # InnoDB may already have discarded the savepoint with the transaction.
                    raise
                except Exception:
                    frappe.db.rollback(save_point="employee_expiry")
                    frappe.log_error(title=_("Employee expiry reminder could not be queued"))


def _due_documents(employee, today):
    """Reuse certificate row identity; renewed dates receive a fresh reminder without daily repeats."""
    documents = [(field, label, employee.get(field)) for field, label in EXPIRY_FIELDS.items()]
    documents.extend((row.name, row.certificate_name, row.expiry_date)
                     for row in employee.get("custom_worker_certificates") or [])
    return [(key, label, str(getdate(expiry))) for key, label, expiry in documents
            if expiry and 0 <= (getdate(expiry) - today).days <= 30]


def _deliver(user, employee, item):
    """Create one private, localized reminder per recipient, employee, source and expiry date."""
    key, label, expiry = item
    identity = "employee-expiry-" + hashlib.sha256(
        json.dumps([user, employee.name, key, expiry]).encode()).hexdigest()[:32]
    if frappe.db.get_value("Notification Log", identity, "name", for_update=True):
        return
    language = frappe.db.get_value("User", user, "language") or "en"
    with frappe.translate.print_language(language):
        subject = _("Employee document expiry: {0}").format(employee.employee_name)
        # Translate metadata labels only; a certificate's name is user-entered business data.
        document = _(label) if key in EXPIRY_FIELDS else label
        content = "<p>" + escape(_("{0}: {1} expires on {2}.").format(
            employee.employee_name, document, expiry)) + "</p>"
        notification = frappe.get_doc({"doctype": "Notification Log", "for_user": user,
            "from_user": "Administrator", "type": "Alert", "subject": escape(subject),
            "email_content": content, "app": "construction_core",
            "document_type": "Employee", "document_name": employee.name})
        # Alert does not auto-email; the explicit queue respects the recipient's email preference.
        notification.insert(ignore_permissions=True, set_name=identity)
        if is_email_notifications_enabled(user):
            frappe.sendmail(recipients=[frappe.db.get_value("User", user, "email")],
                subject=subject, message=content, delayed=True)
