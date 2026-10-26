"""Private, deduplicated daily lateness notifications through native Desk and Email Queue."""

from datetime import timedelta
import hashlib
from html import escape

import frappe
from frappe import _
from frappe.utils import getdate, now_datetime
from frappe.utils.user import get_users_with_role
from frappe.desk.doctype.notification_settings.notification_settings import (
    is_email_notifications_enabled, is_notifications_enabled,
)

from construction_core.attendance_reviews import lateness, workdays


def send_daily_summary():
    """Cron runs at 09:00 site time; retries share a recipient/workday notification identity."""
    day = str(getdate(now_datetime()) - timedelta(days=1))
    employees = frappe.db.sql("""select distinct employee from `tabSite Work Session`
        where date(coalesce(planned_start, check_in))=%s""", day, pluck=True)
    late = []
    for employee in sorted(employees):
        # Same lock order as review/source edits; notifications are committed per recipient below.
        from construction_core.attendance import lock_employee
        lock_employee(employee)
        rows = workdays(employee).get(day, [])
        timing = lateness(rows) if rows else None
        if timing and timing["late_minutes"] > 0:
            late.append({"employee_name": frappe.db.get_value("Employee", employee, "employee_name"),
                         "project": rows[0].project, "project_name": rows[0].project_name, **timing})
    candidates = {"Administrator", *get_users_with_role("Projects Manager"), *get_users_with_role("System Manager")}
    for user in sorted(candidates):
        if not frappe.db.get_value("User", user, "enabled") or not is_notifications_enabled(user) \
                or not frappe.has_permission("Site Work Session", "read", user=user):
            continue
        permitted = [row for row in late if all(frappe.has_permission("Project", action, doc=row["project"], user=user)
                                              for action in ("read", "write"))]
        if not permitted:
            continue
        # Both the notification and queued email belong to one transaction; SMTP runs later.
        frappe.db.savepoint("attendance_summary")
        try:
            _deliver(user, day, permitted)
        except Exception:
            frappe.db.rollback(save_point="attendance_summary")
            frappe.log_error(title=_("Attendance summary could not be queued"))


def _deliver(user, day, rows):
    frappe.db.get_value("User", user, "name", for_update=True)
    identity = "attendance-late-" + hashlib.sha256((user + "/" + day).encode()).hexdigest()[:32]
    if frappe.db.get_value("Notification Log", identity, "name", for_update=True):
        return
    language = frappe.db.get_value("User", user, "language") or "en"
    with frappe.translate.print_language(language):
        subject = _("Late arrivals for {0}").format(day)
        lines = [_("{0} · {1}: arrival {2}; planned {3}; allowance {4} min; excess {5} min.").format(
            row["employee_name"], row["project_name"] or row["project"], row["arrival"], row["planned_start"],
            row["allowance_minutes"], round(row["late_minutes"], 2)) for row in rows]
        content = "<p>" + "</p><p>".join(escape(line) for line in lines) + "</p>"
        notification = frappe.get_doc({"doctype": "Notification Log", "for_user": user,
            "from_user": "Administrator", "type": "Alert", "subject": subject,
            "email_content": content, "app": "construction_core", "link": "/desk/general-attendance"})
        # Alert deliberately has no automatic email, so the explicit queue below cannot double-send.
        notification.insert(ignore_permissions=True, set_name=identity)
        if is_email_notifications_enabled(user):
            email = frappe.db.get_value("User", user, "email")
            frappe.sendmail(recipients=[email], subject=subject, message=content, delayed=True)
