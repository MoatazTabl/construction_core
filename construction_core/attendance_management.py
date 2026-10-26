"""Permission-scoped attendance history and audited employer corrections."""

from datetime import date, datetime, timedelta
import json
import re

import frappe
from frappe import _
from frappe.utils import cint, get_datetime, now_datetime, today

from construction_core.attendance import (
    SESSION_FIELDS,
    _new_session,
    _session_payload,
    attendance_write,
    lock_employee,
    permitted_projects,
    retry_attendance_transaction,
    validate_session,
)


def _is_manager():
    return frappe.session.user == "Administrator" or bool(
        {"Projects Manager", "System Manager"}.intersection(frappe.get_roles())
    )


def _require_read():
    if frappe.session.user == "Guest" or not frappe.has_permission("Site Work Session", "read"):
        frappe.throw(_("You do not have permission to view site attendance."), frappe.PermissionError)


def _require_manager():
    _require_read()
    if not _is_manager():
        frappe.throw(_("Only an authorized project manager can correct attendance."), frappe.PermissionError)


def _project_for_write(name):
    project = frappe.get_doc("Project", name)
    project.check_permission("read")
    project.check_permission("write")
    return project


def _date_range(from_date, to_date):
    try:
        start = date.fromisoformat(from_date or today())
        end = date.fromisoformat(to_date or today())
        if end < start:
            raise ValueError
        return datetime.combine(start, datetime.min.time()), datetime.combine(end + timedelta(days=1), datetime.min.time())
    except (ValueError, TypeError, OverflowError):
        frappe.throw(_("Choose a valid attendance date range."))


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def search_employees(doctype, txt, searchfield, start, page_len, filters):
    """Offer employee identity within permitted project companies without exposing private profiles."""
    _require_read()
    if doctype != "Employee":
        return []
    try:
        filters = json.loads(filters) if isinstance(filters, str) else (filters or {})
        if not isinstance(filters, dict):
            raise ValueError
    except (ValueError, TypeError):
        frappe.throw(_("Choose valid attendance filters."))
    projects = permitted_projects()
    if filters.get("project"):
        if filters["project"] not in projects:
            frappe.throw(_("You do not have permission to view this project's attendance."), frappe.PermissionError)
        projects = [filters["project"]]
    if not projects:
        return []
    companies = frappe.db.sql("select distinct company from `tabProject` where name in %(projects)s",
                              {"projects": tuple(projects)}, pluck=True)
    if not companies:
        return []
    active = " and status = 'Active'" if cint(filters.get("active_only")) else ""
    return frappe.db.sql("""select name, employee_name from `tabEmployee`
        where company in %(companies)s and (name like %(txt)s or employee_name like %(txt)s)""" + active +
        " order by employee_name, name limit %(page_length)s offset %(start)s", {
            "companies": tuple(companies), "txt": "%" + str(txt or "")[:140] + "%",
            "page_length": min(100, max(1, cint(page_len))), "start": max(0, cint(start)),
        })


@frappe.whitelist()
def get_visits(project=None, from_date=None, to_date=None, employee=None, open_only=0, needs_review=0,
               start=0, page_length=20):
    """Return every visit overlapping the dates, independently of assigned crew."""
    _require_read()
    projects = permitted_projects()
    if project:
        if project not in projects:
            frappe.throw(_("You do not have permission to view this project's attendance."), frappe.PermissionError)
        projects = [project]
    beginning, ending = _date_range(from_date, to_date)
    can_manage = _is_manager() and any(frappe.has_permission("Project", "write", doc=name) for name in projects)
    if not projects:
        return {"rows": [], "total": 0, "present_count": 0, "can_manage": False}
    conditions = ["project in %(projects)s", "check_in < %(ending)s", "(check_out >= %(beginning)s or check_out is null)"]
    present_conditions = ["project in %(projects)s", "check_out is null"]
    values = {"projects": tuple(projects), "beginning": beginning, "ending": ending,
              "start": max(0, cint(start)), "page_length": min(100, max(1, cint(page_length)))}
    if employee:
        conditions.append("employee = %(employee)s")
        present_conditions.append("employee = %(employee)s")
        values["employee"] = employee
    if cint(open_only):
        conditions.append("check_out is null")
    if cint(needs_review):
        conditions.append("needs_review = 1")
    where = " and ".join(conditions)
    counts = frappe.db.sql("select count(*) as total from `tabSite Work Session` where " + where,
                          values, as_dict=True)[0]
    # Presence is current even when the history filters point to another date or review state.
    present = frappe.db.sql("select count(*) as present_count from `tabSite Work Session` where " +
                            " and ".join(present_conditions), values, as_dict=True)[0].present_count
    rows = frappe.db.sql("select " + ", ".join(SESSION_FIELDS) + " from `tabSite Work Session` where " + where +
        " order by check_in desc, name desc limit %(page_length)s offset %(start)s", values, as_dict=True)
    approved = set(frappe.db.sql("""select v.session from `tabSite Attendance Review Visit` v
        inner join `tabSite Attendance Review` r on r.name=v.parent
        where r.docstatus=1 and v.session in %(sessions)s""", {"sessions": tuple(row.name for row in rows)},
        pluck=True)) if rows else set()
    return {"rows": [{**_session_payload(row), "approved": row.name in approved} for row in rows], "total": int(counts.total),
            "present_count": int(present), "can_manage": bool(can_manage)}


def _reason(value):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 1000:
        frappe.throw(_("Enter an attendance correction reason of up to 1000 characters."))
    return value.strip()


def _timestamp(value):
    try:
        result = datetime.fromisoformat(value) if isinstance(value, str) else value
        if not isinstance(result, datetime) or result.tzinfo is not None:
            raise ValueError
        return result
    except (ValueError, TypeError, OverflowError):
        frappe.throw(_("Enter a valid actual attendance date and time."))


def _session_names(value):
    try:
        names = json.loads(value) if isinstance(value, str) else value
        if not isinstance(names, list) or not names or len(names) > 100 or any(
            not isinstance(name, str) or not name or len(name) > 140 for name in names
        ):
            raise ValueError
        return sorted(set(names))
    except (ValueError, TypeError):
        frappe.throw(_("Select between 1 and 100 attendance visits."))


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def end_sessions(sessions, reason, check_out=None):
    """Close selected open visits atomically; unchanged retries preserve the first recorded time."""
    _require_manager()
    reason = _reason(reason)
    names = _session_names(sessions)
    use_now = check_out in (None, "")
    timestamp = now_datetime() if use_now else _timestamp(check_out)
    if timestamp > now_datetime():
        frappe.throw(_("Actual attendance cannot be in the future."))
    identities = frappe.db.get_values("Site Work Session", {"name": ["in", names]}, ["name", "employee"], as_dict=True)
    if len(identities) != len(names):
        frappe.throw(_("One or more attendance visits no longer exist. Refresh the list."))
    # QR operations take this same lock first; sorted employees also avoid competing batch deadlocks.
    for employee in sorted({row.employee for row in identities}):
        lock_employee(employee)
    documents = [frappe.get_doc("Site Work Session", name, for_update=True) for name in names]
    changes = []
    with attendance_write():
        for doc in documents:
            _project_for_write(doc.project)
            if doc.check_out:
                same_time = use_now or get_datetime(doc.check_out) == timestamp
                if same_time and doc.reason == reason and doc.check_out_source == "Employer Entry" \
                        and doc.modified_by == frappe.session.user:
                    continue
                frappe.throw(_("A selected visit is already checked out. Refresh the list."))
            doc.check_out = timestamp
            doc.check_out_source = "Employer Entry"
            doc.reason = reason
            validate_session(doc)
            changes.append(doc)
        for doc in changes:
            doc.save(ignore_permissions=True)
    return {"closed": len(documents), "updated": len(changes), "already_closed": len(documents) - len(changes),
            "check_out": str(timestamp) if changes else None, "sessions": [_session_payload(doc) for doc in documents]}


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def add_missed_attendance(employee, project, check_in, check_out, reason, request_id):
    """Add an actual historical visit without fabricating QR/GPS evidence or duplicating retries."""
    _require_manager()
    reason = _reason(reason)
    if not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,80}", request_id):
        frappe.throw(_("Invalid attendance action. Refresh and try again."))
    start, end = _timestamp(check_in), _timestamp(check_out)
    if end < start:
        frappe.throw(_("Check-out cannot be before check-in."))
    if start > now_datetime() or end > now_datetime():
        frappe.throw(_("Actual attendance cannot be in the future."))
    project_doc = _project_for_write(project)
    lock_employee(employee)
    employee_doc = frappe.get_doc("Employee", employee, for_update=True)
    if employee_doc.company != project_doc.company or employee_doc.status != "Active":
        frappe.throw(_("Choose an active employee from this project's company."))
    existing = frappe.db.get_value("Site Work Session", {"request_id": request_id}, "name", for_update=True)
    if existing:
        doc = frappe.get_doc("Site Work Session", existing, for_update=True)
        if doc.employee != employee or doc.project != project or doc.check_in_source != "Employer Entry" \
                or get_datetime(doc.check_in) != start or get_datetime(doc.check_out) != end or doc.reason != reason:
            frappe.throw(_("This attendance request was already used. Refresh and try again."))
        return _session_payload(doc)
    if frappe.db.get_value("Site Work Session", {"checkout_request_id": request_id}, "name", for_update=True):
        frappe.throw(_("This attendance request was already used. Refresh and try again."))
    with attendance_write():
        doc = _new_session(project_doc, employee_doc, start, {}, request_id, "Employer Entry")
        doc.check_out = end
        doc.check_out_source = "Employer Entry"
        doc.reason = reason
        doc.insert(ignore_permissions=True)
    return _session_payload(doc)
