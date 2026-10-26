"""Authenticated, GPS-checked site visits with one registered browser per employee."""

from contextlib import contextmanager
from datetime import timedelta
from functools import wraps
import hashlib
import math
import re
import secrets
import time

import frappe
from frappe import _
from frappe.utils import get_datetime, now_datetime

from construction_core.site_qr import get_site_coordinates, resolve_site_token
from construction_core.attendance_shifts import snapshot_shift


DEVICE_COOKIE = "construction_attendance_device"
DEVICE_LIFETIME = 365 * 24 * 60 * 60
SESSION_FIELDS = [
    "name", "employee", "employee_name", "project", "project_name", "check_in", "check_out",
    "check_in_source", "check_out_source", "duration_hours", "needs_review", "unassigned", "reason",
    "planned_shift", "planned_start", "planned_end", "planned_grace_minutes",
]


@contextmanager
def attendance_write():
    """Only trusted server operations may mutate visits or browser registrations."""
    previous = frappe.flags.get("site_attendance_write")
    try:
        frappe.flags.site_attendance_write = True
        yield
    finally:
        frappe.flags.site_attendance_write = previous


def require_attendance_write():
    if not frappe.flags.get("site_attendance_write"):
        frappe.throw(_("Use the attendance actions to change this record."), frappe.PermissionError)


def lock_employee(employee):
    """Serialize every visit change, including manager corrections, on one stable row."""
    if not frappe.db.get_value("Employee", employee, "name", for_update=True):
        frappe.throw(_("Employee profile was not found."))


def validate_session(doc):
    """Preserve captured times and reject future or overlapping actual attendance."""
    require_attendance_write()
    lock_employee(doc.employee)
    start = get_datetime(doc.check_in)
    end = get_datetime(doc.check_out) if doc.check_out else None
    current = now_datetime()
    if start > current or (end and end > current):
        frappe.throw(_("Actual attendance cannot be in the future."))
    if end and end < start:
        frappe.throw(_("Check-out cannot be before check-in."))
    overlap = frappe.db.sql("""
        select name from `tabSite Work Session`
        where employee = %(employee)s and name != %(name)s
          and (%(end)s is null or check_in < %(end)s)
          and (check_out is null or check_out > %(start)s)
        limit 1 for update
    """, {"employee": doc.employee, "name": doc.name or "", "start": start, "end": end})
    if overlap:
        frappe.throw(_("This attendance overlaps another visit for the employee."))
    doc.original_check_in = doc.original_check_in or start
    if end:
        doc.original_check_out = doc.original_check_out or end
    doc.duration_hours = (end - start).total_seconds() / 3600 if end else 0


def permitted_projects(user=None):
    """Use Project's native role, company, user and sharing restrictions."""
    user = user or frappe.session.user
    if user == "Guest" or not frappe.has_permission("Project", "read", user=user):
        return []
    return frappe.get_list("Project", user=user, pluck="name", limit_page_length=0)


def session_query_conditions(user=None, doctype=None):
    projects = permitted_projects(user)
    if not projects:
        return "1=0"
    return "`tabSite Work Session`.`project` in ({0})".format(
        ",".join(frappe.db.escape(project) for project in projects)
    )


def session_has_permission(doc, user=None, ptype="read", **kwargs):
    return ptype in ("read", "print", "report") and bool(
        frappe.has_permission("Project", "read", doc=doc.project, user=user)
    )


def _employee_for_project(project, *, lock=False):
    if frappe.session.user == "Guest":
        frappe.throw(_("Sign in to record attendance."), frappe.PermissionError)
    employees = frappe.get_all("Employee", filters={
        "user_id": frappe.session.user, "company": project.company, "status": "Active",
    }, fields=["name", "employee_name", "company", "user_id", "custom_site_needs_setup", "default_shift"],
        limit_page_length=2)
    if len(employees) != 1:
        frappe.throw(_("An active employee profile for this company is required. Contact your employer."),
                     frappe.PermissionError)
    employee = employees[0]
    if lock:
        lock_employee(employee.name)
        # A concurrent employer update must not leave an old active/company snapshot authoritative.
        employee = frappe.db.get_value("Employee", employee.name,
            ["name", "employee_name", "company", "user_id", "status", "custom_site_needs_setup", "default_shift"], as_dict=True,
            for_update=True)
        if employee.status != "Active" or employee.company != project.company or employee.user_id != frappe.session.user:
            frappe.throw(_("An active employee profile for this company is required. Contact your employer."),
                         frappe.PermissionError)
    return employee


def _device_token(*, create=False):
    request = getattr(frappe.local, "request", None)
    token = request.cookies.get(DEVICE_COOKIE) if request else None
    if isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return token
    if create:
        token = secrets.token_urlsafe(32)
        frappe.local.cookie_manager.set_cookie(DEVICE_COOKIE, token, httponly=True,
            samesite="Lax", max_age=DEVICE_LIFETIME)
        return token
    frappe.throw(_("Open the attendance page again to register this browser."))


def _device_state(employee, token):
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    device = frappe.db.get_value("Attendance Device", {"token_hash": token_hash},
        ["name", "employee", "status"], as_dict=True, for_update=True)
    if device:
        if device.employee != employee.name:
            return token_hash, device, _("This browser is registered to another employee.")
        if device.status != "Active":
            return token_hash, device, _("This browser registration was revoked. Contact your employer.")
    elif frappe.db.get_value("Attendance Device", {"employee": employee.name, "status": "Active"}, "name", for_update=True):
        return token_hash, None, _("Another browser is registered to you. Ask your employer to reset your attendance device.")
    return token_hash, device, None


def _check_device(employee, token, *, bind=False, require_bound=False):
    token_hash, device, error = _device_state(employee, token)
    if error:
        frappe.throw(error, frappe.PermissionError)
    if not device:
        if require_bound:
            frappe.throw(_("Check in with your registered browser before checking out."), frappe.PermissionError)
        if bind:
            # The unique token hash also protects simultaneous account registrations on one browser.
            with attendance_write():
                frappe.get_doc({"doctype": "Attendance Device", "employee": employee.name,
                    "token_hash": token_hash, "status": "Active"}).insert(ignore_permissions=True)


def gps_position(project, latitude, longitude, accuracy, captured_at):
    """Validate a fresh browser fix; timestamps saved as attendance always come from the server."""
    try:
        values = (latitude, longitude, accuracy, captured_at)
        if any(isinstance(value, bool) for value in values):
            raise ValueError
        latitude, longitude, accuracy, captured_at = map(float, values)
        if not all(math.isfinite(value) for value in (latitude, longitude, accuracy, captured_at)):
            raise ValueError
        if not -90 <= latitude <= 90 or not -180 <= longitude <= 180 or not 0 <= accuracy <= 50:
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        frappe.throw(_("A valid GPS location with accuracy of 50 metres or better is required. Retry outside."))
    age = time.time() - captured_at / 1000
    if not -15 <= age <= 90:
        frappe.throw(_("Your location reading has expired. Retry to get a fresh location."))
    point = get_site_coordinates(project)
    if point is None:
        frappe.throw(_("This site has no attendance location. Contact your employer."))
    site_latitude, site_longitude = point
    delta_latitude = math.radians(latitude - site_latitude)
    delta_longitude = math.radians(longitude - site_longitude)
    haversine = math.sin(delta_latitude / 2) ** 2 + math.cos(math.radians(site_latitude)) * \
        math.cos(math.radians(latitude)) * math.sin(delta_longitude / 2) ** 2
    distance = 6371008.8 * 2 * math.asin(math.sqrt(min(1, haversine)))
    if distance > float(project.custom_attendance_radius or 100):
        frappe.throw(_("You are outside this site's attendance area. Move closer and retry."))
    return {"latitude": latitude, "longitude": longitude, "accuracy": accuracy}


def _session_payload(session):
    row = {field: session.get(field) for field in SESSION_FIELDS}
    for field in ("check_in", "check_out", "planned_start", "planned_end"):
        row[field] = str(row[field]) if row[field] else None
    row["stale"] = bool(not row["check_out"] and
        (now_datetime() - get_datetime(row["check_in"])).total_seconds() >= 12 * 3600)
    return row


def _employee_session_payload(session):
    # Employer reasons and trust markers stay in the management response only.
    return {key: value for key, value in _session_payload(session).items()
            if key not in ("needs_review", "unassigned", "reason")}


def _status(project, employee, token):
    point = get_site_coordinates(project)
    opened = frappe.db.get_value("Site Work Session", {"employee": employee.name, "check_out": ["is", "not set"]},
        SESSION_FIELDS, as_dict=True, for_update=True)
    today = now_datetime().replace(hour=0, minute=0, second=0, microsecond=0)
    visits = frappe.db.sql("""
        select {fields} from `tabSite Work Session`
        where employee = %(employee)s and check_in < %(tomorrow)s
          and (check_out >= %(today)s or check_out is null)
        order by check_in desc for update
    """.format(fields=", ".join(SESSION_FIELDS)),
        {"employee": employee.name, "today": today, "tomorrow": today + timedelta(days=1)}, as_dict=True)
    _, _, device_error = _device_state(employee, token)
    return {
        "project": {"name": project.name, "project_name": project.project_name,
            "radius": project.custom_attendance_radius or 100,
            "latitude": point[0] if point else None, "longitude": point[1] if point else None},
        "employee": {"name": employee.name, "employee_name": employee.employee_name,
            "needs_setup": bool(employee.custom_site_needs_setup)},
        "open_session": _employee_session_payload(opened) if opened else None,
        "sessions": [_employee_session_payload(visit) for visit in visits],
        "device_ready": not bool(device_error), "device_message": device_error,
        "site_open": project.status == "Open" and project.is_active == "Yes",
        "server_time": time.time(),
    }


@frappe.whitelist(methods=["POST"])
def get_status(site):
    project = resolve_site_token(site)
    employee = _employee_for_project(project, lock=True)
    token = _device_token(create=True)
    return _status(project, employee, token)


def _replayed_request(employee, project, request_id, action):
    for field, source_field, time_field in (("request_id", "check_in_source", "check_in"),
                                            ("checkout_request_id", "check_out_source", "check_out")):
        row = frappe.db.get_value("Site Work Session", {field: request_id},
            ["employee", "project", source_field, time_field], as_dict=True, for_update=True)
        if not row:
            continue
        recorded_action = "TRANSFER" if row[source_field] == "Transfer" else ("IN" if field == "request_id" else "OUT")
        if row.employee != employee.name or row.project != project.name or recorded_action != action:
            frappe.throw(_("This attendance request was already used. Refresh and try again."))
        return row[time_field]
    return None


def _locked_project(project, employee):
    """Serialize first visits with company changes before storing employee-linked project history."""
    current = frappe.get_doc("Project", project.name, for_update=True)
    if current.company != employee.company:
        frappe.throw(_("The site's company changed. Refresh and contact your employer."))
    return current


def _new_session(project, employee, timestamp, position, request_id, source):
    project = _locked_project(project, employee)
    return frappe.get_doc({
        "doctype": "Site Work Session", "employee": employee.name, "employee_name": employee.employee_name,
        "user": frappe.session.user, "company": project.company,
        "project": project.name, "project_name": project.project_name, "check_in": timestamp,
        "check_in_source": source, "request_id": request_id,
        "needs_review": int(bool(employee.custom_site_needs_setup)),
        "unassigned": int(not any(row.employee == employee.name for row in project.get("custom_project_employees") or [])),
        **snapshot_shift(project, employee, timestamp),
        **{"check_in_" + field: value for field, value in position.items()},
    })


def retry_attendance_transaction(function):
    """Use only on dedicated DB-only POST boundaries: retry requires a whole transaction rollback."""
    @wraps(function)
    def retry(*args, **kwargs):
        for attempt in range(3):
            try:
                return function(*args, **kwargs)
            except frappe.QueryDeadlockError:
                frappe.db.rollback()
                if attempt == 2:
                    frappe.throw(_("Attendance is busy. Retry to record your time."))
                time.sleep(.02 * (attempt + 1))
    return retry


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def record_attendance(site, action, request_id, latitude, longitude, accuracy, captured_at):
    return _record_attendance(site, action, request_id, latitude, longitude, accuracy, captured_at)


def _record_attendance(site, action, request_id, latitude, longitude, accuracy, captured_at):
    """Check in/out or transfer atomically; retries never toggle or duplicate attendance."""
    if action not in ("IN", "OUT", "TRANSFER") or not isinstance(request_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,80}", request_id):
        frappe.throw(_("Invalid attendance action. Refresh and try again."))
    project = resolve_site_token(site)
    employee = _employee_for_project(project, lock=True)
    project = _locked_project(project, employee)
    token = _device_token()
    replayed_at = _replayed_request(employee, project, request_id, action)
    if replayed_at:
        _check_device(employee, token, require_bound=True)
        return {**_status(project, employee, token), "saved_at": str(replayed_at)}
    position = gps_position(project, latitude, longitude, accuracy, captured_at)
    opened = frappe.db.get_value("Site Work Session", {"employee": employee.name, "check_out": ["is", "not set"]},
        "name", for_update=True)
    if action in ("IN", "TRANSFER") and (project.status != "Open" or project.is_active != "Yes"):
        frappe.throw(_("This site is closed for check-in. Contact your employer."))
    if action == "IN" and opened:
        frappe.throw(_("You are already checked in. Check out or transfer to another site."))
    if action in ("OUT", "TRANSFER") and not opened:
        frappe.throw(_("There is no open visit to check out or transfer."))
    previous = frappe.get_doc("Site Work Session", opened, for_update=True) if opened else None
    if action == "OUT" and previous.project != project.name:
        frappe.throw(_("Scan the QR for your current site to check out."))
    if action == "TRANSFER" and previous.project == project.name:
        frappe.throw(_("You are already checked in at this site."))
    _check_device(employee, token, bind=action == "IN", require_bound=action != "IN")
    timestamp = now_datetime()
    with attendance_write():
        if previous:
            previous.check_out = timestamp
            previous.check_out_source = "Transfer" if action == "TRANSFER" else "QR"
            previous.checkout_request_id = request_id
            # A transfer validates GPS at the destination; do not pretend it was a fix at the old site.
            if action == "OUT":
                previous.update({"check_out_" + field: value for field, value in position.items()})
            previous.save(ignore_permissions=True)
        if action in ("IN", "TRANSFER"):
            _new_session(project, employee, timestamp, position, request_id,
                "Transfer" if action == "TRANSFER" else "QR").insert(ignore_permissions=True)
    return {**_status(project, employee, token), "saved_at": str(timestamp)}


@frappe.whitelist(methods=["POST"])
def reset_device(employee, reason):
    """Keep revoked browser hashes as tombstones so they cannot switch employee identity."""
    if not isinstance(reason, str) or not reason.strip():
        frappe.throw(_("Enter a reason for resetting the attendance device."))
    if frappe.session.user != "Administrator" and not {"System Manager", "HR Manager"}.intersection(frappe.get_roles()):
        frappe.throw(_("Only an employee manager can reset attendance devices."), frappe.PermissionError)
    employee_doc = frappe.get_doc("Employee", employee)
    employee_doc.check_permission("write")
    lock_employee(employee)
    with attendance_write():
        names = frappe.db.sql("""select name from `tabAttendance Device`
            where employee = %s and status = 'Active' for update""", employee, pluck=True)
        for name in names:
            device = frappe.get_doc("Attendance Device", name, for_update=True)
            device.status = "Revoked"
            device.reset_reason = reason.strip()
            device.revoked_at = now_datetime()
            device.revoked_by = frappe.session.user
            device.save(ignore_permissions=True)
    return {"reset": True}
