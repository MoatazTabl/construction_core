"""Whole-workday review; captured attendance and submitted approval snapshots stay separate."""

from contextlib import contextmanager
import hashlib
import json
import math
import re

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from construction_core.attendance import attendance_write, lock_employee, retry_attendance_transaction
from construction_core.attendance_management import _reason, _require_manager, _timestamp
from construction_core.overrides.employee import validate_site_pay


SOURCE_FIELDS = ["name", "employee", "company", "project", "project_name", "check_in", "check_out",
                 "check_in_source", "check_out_source", "planned_shift", "planned_start", "planned_end",
                 "planned_grace_minutes", "unassigned", "needs_review", "reason", "request_id",
                 "checkout_request_id", "modified"]
SNAPSHOT_FIELDS = ["project", "project_name", "check_in", "check_out", "check_in_source", "check_out_source",
                   "planned_shift", "planned_start", "planned_end", "planned_grace_minutes", "unassigned",
                   "needs_review"]


def workdays(employee):
    """Derive legacy and new workdays identically, including chains crossing midnight/sites."""
    # shortcut: reads one employee's history, persist/index workdays if long histories become costly.
    rows = frappe.db.sql("select " + ", ".join(SOURCE_FIELDS) + " from `tabSite Work Session` "
                         "where employee=%s order by check_in, name for update", employee, as_dict=True)
    return group_workdays(rows)


def group_workdays(rows):
    days, resolved = {}, {}
    transfers = {row.checkout_request_id: row for row in rows if row.checkout_request_id}

    def work_date(row, visiting):
        if row.name in resolved:
            return resolved[row.name]
        previous = transfers.get(row.request_id) if row.check_in_source == "Transfer" else None
        if previous and previous.name != row.name and previous.name not in visiting:
            day = work_date(previous, visiting | {row.name})
        else:
            day = str(get_datetime(row.planned_start or row.check_in).date())
        resolved[row.name] = day
        return day

    for row in rows:
        day = work_date(row, set())
        days.setdefault(day, []).append(row)
    for visits in days.values():
        # A zero-duration transfer can share its predecessor's timestamp; arrival still comes first.
        visits.sort(key=lambda row: (get_datetime(row.check_in), row.check_in_source == "Transfer", row.name))
    return days


def lateness(rows):
    """Only the first arrival is late; another site's transfer does not restart the shift."""
    first = rows[0]
    if not first.planned_start:
        return None
    delay = max(0, (get_datetime(first.check_in) - get_datetime(first.planned_start)).total_seconds() / 60)
    allowance = first.planned_grace_minutes or 0
    return {"planned_start": first.planned_start, "arrival": first.check_in,
            "delay_minutes": delay, "allowance_minutes": allowance,
            "late_minutes": max(0, delay - allowance)}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str, allow_nan=False).encode()).hexdigest()


def _adjustments(value, rows):
    try:
        value = json.loads(value) if isinstance(value, str) else value
        if value is None:
            value = []
        if not isinstance(value, list) or len(value) > len(rows):
            raise ValueError
        names = {row.name for row in rows}
        result = {}
        for item in value:
            if not isinstance(item, dict) or item.get("session") not in names or item["session"] in result:
                raise ValueError
            parsed = {}
            for field in ("unpaid_break_minutes", "excluded_minutes"):
                raw = item.get(field, 0)
                if isinstance(raw, bool):
                    raise ValueError
                number = float(raw or 0)
                if not math.isfinite(number) or number < 0:
                    raise ValueError
                parsed[field] = number
            parsed["exclusion_reason"] = _reason(item.get("exclusion_reason")) if parsed["excluded_minutes"] else ""
            result[item["session"]] = parsed
        return result
    except (ValueError, TypeError, OverflowError):
        frappe.throw(_("Enter valid unpaid break and excluded minutes for these visits."))


def calculate(rows, adjustments=None):
    """Allocate the first eight eligible hours chronologically, without rounding captured seconds."""
    values = _adjustments(adjustments, rows)
    remaining = 8 * 3600
    details = []
    for row in rows:
        changed = values.get(row.name, {})
        seconds = (get_datetime(row.check_out) - get_datetime(row.check_in)).total_seconds() if row.check_out else 0
        unpaid = changed.get("unpaid_break_minutes", 0)
        excluded = changed.get("excluded_minutes", 0)
        eligible = seconds - (unpaid + excluded) * 60
        if eligible < 0:
            frappe.throw(_("Unpaid breaks and excluded time cannot exceed the recorded visit."))
        regular = min(remaining, eligible)
        remaining -= regular
        details.append({"session": row.name, **{field: row.get(field) for field in SNAPSHOT_FIELDS},
            "attendance_reason": row.reason,
            "source_modified": row.modified, "recorded_seconds": seconds, "unpaid_break_minutes": unpaid,
            "excluded_minutes": excluded, "exclusion_reason": changed.get("exclusion_reason", ""),
            "regular_seconds": regular, "overtime_seconds": eligible - regular})
    return details


def _access(rows, user=None):
    """Check the entire day before returning any project, employee or review detail."""
    if not rows or any(not frappe.has_permission("Project", action, doc=row.project, user=user)
                       for row in rows for action in ("read", "write")):
        frappe.throw(_("You need access to every site in this workday to review it."), frappe.PermissionError)


def _selected(session):
    _require_manager()
    employee = frappe.db.get_value("Site Work Session", session, "employee")
    if not employee:
        frappe.throw(_("Attendance visit was not found."))
    lock_employee(employee)
    days = workdays(employee)
    for day, rows in days.items():
        if any(row.name == session for row in rows):
            _access(rows)
            return employee, day, rows
    frappe.throw(_("Attendance changed. Refresh the workday."))


def _fingerprint(employee, rows):
    fields = ["custom_site_needs_setup", "custom_site_pay_type", "custom_site_base_rate", "custom_site_overtime_multiplier"]
    return _digest({"rows": rows, "setup": frappe.db.get_value("Employee", employee, fields, as_dict=True, for_update=True)})


@frappe.whitelist(methods=["POST"])
def preview_workday(session, adjustments=None):
    employee, day, rows = _selected(session)
    active = frappe.db.get_value("Site Attendance Review", {"employee": employee, "work_date": day, "docstatus": 1}, "name", for_update=True)
    details = calculate(rows, adjustments)
    if active and adjustments is None:
        details = [row.as_dict() for row in frappe.get_doc("Site Attendance Review", active, for_update=True).visits]
    return {"employee": employee, "work_date": day, "fingerprint": _fingerprint(employee, rows),
            "visits": details, "review": active, "lateness": lateness(rows),
            "has_open_visits": any(not row.check_out for row in rows),
            "has_exceptions": any(row.unassigned or row.needs_review or "Employer Entry" in
                (row.check_in_source, row.check_out_source) for row in rows),
            "regular_seconds": sum(row["regular_seconds"] for row in details),
            "overtime_seconds": sum(row["overtime_seconds"] for row in details)}


@contextmanager
def review_write():
    previous = frappe.flags.get("site_review_write")
    try:
        frappe.flags.site_review_write = True
        yield
    finally:
        frappe.flags.site_review_write = previous


def require_review_write():
    if not frappe.flags.get("site_review_write"):
        frappe.throw(_("Use Review workday to change attendance approval."), frappe.PermissionError)


def validate_approval(doc):
    """Submission rechecks current attendance under the same lock used by QR and corrections."""
    require_review_write()
    lock_employee(doc.employee)
    employee = frappe.get_doc("Employee", doc.employee, for_update=True)
    if employee.get("custom_site_needs_setup") or not employee.get("custom_site_pay_type"):
        frappe.throw(_("Complete and confirm this employee's pay setup before approving work."))
    validate_site_pay(employee)
    rows = workdays(doc.employee).get(str(doc.work_date), [])
    _access(rows)
    if any(not row.check_out for row in rows):
        frappe.throw(_("Close all visits before approving this workday."))
    if doc.source_fingerprint != _fingerprint(doc.employee, rows):
        frappe.throw(_("Attendance changed. Refresh the workday."))
    if frappe.db.get_value("Site Attendance Review", {"employee": doc.employee, "work_date": doc.work_date, "docstatus": 1}, "name", for_update=True):
        frappe.throw(_("This workday is already approved. Reopen it before changing approval."))
    exceptions = any(row.unassigned or row.needs_review or "Employer Entry" in
                     (row.check_in_source, row.check_out_source) for row in rows)
    if exceptions and (not doc.acknowledge_exceptions or not doc.reason):
        frappe.throw(_("Acknowledge the attendance exceptions and enter a review reason."))
    details = calculate(rows, [row.as_dict() for row in doc.visits])
    if any(row["overtime_seconds"] for row in details) and not doc.approve_overtime:
        frappe.throw(_("Approve overtime or resolve the extra time before approving this workday."))
    doc.set("visits", details)
    for field in ("recorded_seconds", "regular_seconds", "overtime_seconds"):
        doc.set(field, sum(row[field] for row in details))
    doc.company = rows[0].company
    doc.reviewed_by, doc.reviewed_at = frappe.session.user, now_datetime()


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def approve_workday(session, fingerprint, request_id, adjustments=None, acknowledge_exceptions=0,
                    approve_overtime=0, reason=None):
    employee, day, rows = _selected(session)
    if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,80}", request_id):
        frappe.throw(_("Invalid attendance action. Refresh and try again."))
    details = calculate(rows, adjustments)
    from frappe.utils import cint
    acknowledged, overtime = bool(cint(acknowledge_exceptions)), bool(cint(approve_overtime))
    reason = _reason(reason) if reason else ""
    signature = _digest([employee, day, fingerprint, details, acknowledged, overtime, reason])
    previous = frappe.db.get_value("Site Attendance Review", {"request_id": request_id},
                                  ["name", "submission_hash", "docstatus"], as_dict=True, for_update=True)
    if previous:
        if previous.submission_hash != signature or previous.docstatus != 1:
            frappe.throw(_("This attendance request was already used. Refresh and try again."))
        return {"review": previous.name}
    with review_write():
        doc = frappe.get_doc({"doctype": "Site Attendance Review", "employee": employee, "work_date": day,
            "source_fingerprint": fingerprint, "request_id": request_id, "submission_hash": signature,
            "acknowledge_exceptions": acknowledged, "approve_overtime": overtime, "reason": reason,
            "visits": details})
        doc.insert(ignore_permissions=True)
        doc.submit()
    return {"review": doc.name}


def _cancel(doc, reason):
    # Native backlink checks must run: future finalized earnings link this submitted review.
    with review_write():
        doc.reopen_reason = reason
        doc.flags.ignore_permissions = True
        doc.cancel()


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def reopen_workday(review, reason):
    _require_manager()
    reason = _reason(reason)
    identity = frappe.db.get_value("Site Attendance Review", review, "employee")
    if not identity:
        frappe.throw(_("Attendance review was not found."))
    lock_employee(identity)
    doc = frappe.get_doc("Site Attendance Review", review, for_update=True)
    _access(doc.visits)
    if doc.docstatus == 1:
        _cancel(doc, reason)
    return {"review": doc.name}


def invalidate_session(doc, deleting=False):
    """Invalidate all affected approved days in the source transaction, including moved visits."""
    previous = doc.get_doc_before_save()
    if not deleting and previous and all(doc.get(field) == previous.get(field) for field in SOURCE_FIELDS
                                        if field not in ("modified", "name")):
        return
    from construction_core.site_payroll import protect_attendance
    protect_attendance(doc, deleting=deleting)
    days = workdays(doc.employee)
    affected = [day for day, rows in days.items() if any(row.name == doc.name for row in rows)]
    reviews = frappe.db.sql("select name from `tabSite Attendance Review` where employee=%s and docstatus=1 for update",
                            doc.employee, pluck=True)
    for name in reviews:
        review = frappe.get_doc("Site Attendance Review", name, for_update=True)
        if str(review.work_date) in affected or any(row.session == doc.name for row in review.visits):
            _cancel(review, _("Attendance changed; a new review is required."))


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def correct_visit(session, check_in, check_out, reason):
    employee, _, _ = _selected(session)
    reason = _reason(reason)
    start, end = _timestamp(check_in), _timestamp(check_out)
    doc = frappe.get_doc("Site Work Session", session, for_update=True)
    if not doc.check_out:
        frappe.throw(_("Close all visits before correcting this workday."))
    if get_datetime(doc.check_in) == start and get_datetime(doc.check_out) == end and doc.reason == reason:
        return {"session": doc.name}
    doc.check_in, doc.check_out, doc.reason = start, end, reason
    # Preserve QR/transfer provenance; the reason, review marker and Version identify this correction.
    doc.needs_review = 1
    # Include the destination workday in the access check before moving an interval.
    rows = [row for visits in workdays(employee).values() for row in visits if row.name != doc.name]
    rows.append(frappe._dict({field: doc.get(field) for field in SOURCE_FIELDS}))
    for visits in group_workdays(sorted(rows, key=lambda row: (get_datetime(row.check_in), row.name))).values():
        if any(row.name == doc.name for row in visits):
            _access(visits)
    with attendance_write():
        doc.save(ignore_permissions=True)
    return {"session": doc.name}


def review_has_permission(doc, user=None, ptype="read", **kwargs):
    if ptype not in ("read", "print", "report"):
        return False
    return bool(doc.visits) and all(frappe.has_permission("Project", "read", doc=row.project, user=user)
                                    for row in doc.visits)


def review_query_conditions(user=None, doctype=None):
    from construction_core.attendance import permitted_projects
    projects = permitted_projects(user)
    if not projects:
        return "1=0"
    allowed = ",".join(frappe.db.escape(name) for name in projects)
    return ("not exists (select 1 from `tabSite Attendance Review Visit` v where "
            "v.parent=`tabSite Attendance Review`.name and v.project not in (" + allowed + "))")
