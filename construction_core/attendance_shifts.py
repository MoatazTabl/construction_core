"""Optional Project-owned shift selection with immutable planned hours on new visits."""

from contextlib import contextmanager
from datetime import datetime, time, timedelta
import hashlib
import math
import re

import frappe
from frappe import _
from frappe.utils import get_datetime, get_timedelta


@contextmanager
def _shift_write():
    previous = frappe.flags.get("site_shift_write")
    try:
        frappe.flags.site_shift_write = True
        yield
    finally:
        frappe.flags.site_shift_write = previous


def _time(value):
    if isinstance(value, time) and value.tzinfo is None:
        value = value.isoformat()
    if isinstance(value, str):
        parts = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2})(?:\.\d{1,6})?)?", value)
        if not parts or int(parts[1]) > 23 or int(parts[2]) > 59 or int(parts[3] or 0) > 59:
            frappe.throw(_("Choose valid shift start and end times."))
    if not isinstance(value, (str, timedelta)):
        frappe.throw(_("Choose valid shift start and end times."))
    try:
        result = get_timedelta(value)
    except (ValueError, TypeError, OverflowError):
        frappe.throw(_("Choose valid shift start and end times."))
    if result is None or not timedelta() <= result < timedelta(days=1):
        frappe.throw(_("Choose valid shift start and end times."))
    return result


def _grace(value):
    try:
        number = float(value)
        if isinstance(value, bool) or not math.isfinite(number) or not number.is_integer() or not 0 <= number <= 2147483647:
            raise ValueError
        return int(number)
    except (ValueError, TypeError, OverflowError):
        frappe.throw(_("Late allowance must be a non-negative whole number of minutes."))


def _clock(value):
    return (datetime.min + _time(value)).time().isoformat()


def _can_manage(project):
    manager = frappe.session.user == "Administrator" or bool(
        {"Projects Manager", "System Manager"}.intersection(frappe.get_roles())
    )
    return manager and bool(frappe.has_permission("Project", "write", doc=project))


def _shift_values(name, *, lock=False):
    shift = frappe.db.get_value("Shift Type", name,
        ["name", "start_time", "end_time", "late_entry_grace_period"], as_dict=True, for_update=lock)
    if not shift:
        frappe.throw(_("The planned shift was not found. Ask your employer to set it again."))
    return shift


def _project_plan(project):
    name = project.get("custom_site_shift")
    shift = _shift_values(name) if name else None
    return {"shift": name or None,
            "start_time": _clock(shift.start_time) if shift else None,
            "end_time": _clock(shift.end_time) if shift else None,
            "grace_minutes": _grace(shift.late_entry_grace_period or 0) if shift else 15,
            "can_manage": _can_manage(project)}


@frappe.whitelist()
def get_project_shift(project):
    doc = frappe.get_doc("Project", project)
    doc.check_permission("read")
    return _project_plan(doc)


def protect_project_shift(doc, method=None):
    """Keep the hidden Project link protected on generic saves and imports too."""
    previous = doc.get_doc_before_save()
    before = previous.get("custom_site_shift") if previous else None
    if (doc.get("custom_site_shift") or None) != (before or None) and not frappe.flags.get("site_shift_write"):
        frappe.throw(_("Use Set Planned Shift to change the project's shift."), frappe.PermissionError)


def _matching_shift(start, end, grace):
    filters = {"start_time": _clock(start), "end_time": _clock(end), "late_entry_grace_period": grace}
    existing = frappe.db.get_value("Shift Type", filters, "name", order_by="name asc")
    if existing:
        return existing
    name = "Site Shift " + hashlib.sha256((filters["start_time"] + "/" + filters["end_time"] + "/" + str(grace)).encode()).hexdigest()[:20]
    frappe.db.savepoint("site_shift_creation")
    try:
        # Planned-only records need no buffers that would reduce HRMS's allowed shift duration.
        frappe.get_doc({"doctype": "Shift Type", "name": name, **filters,
            "enable_auto_attendance": 0, "enable_late_entry_marking": 1,
            "begin_check_in_before_shift_start_time": 0,
            "allow_check_out_after_shift_end_time": 0}).insert(ignore_permissions=True)
    except frappe.DuplicateEntryError:
        frappe.db.rollback(save_point="site_shift_creation")
        # Another project's request can create the same deterministic name after our initial read.
        current = frappe.db.get_value("Shift Type", name,
            ["name", "start_time", "end_time", "late_entry_grace_period"], as_dict=True, for_update=True)
        if not current or _time(current.start_time) != start or _time(current.end_time) != end \
                or _grace(current.late_entry_grace_period or 0) != grace:
            frappe.throw(_("This saved shift has changed. Ask your HR manager to review it."))
    return name


@frappe.whitelist(methods=["POST"])
def set_project_shift(project, start_time, end_time, grace_minutes=15):
    """Reuse or create a Shift Type without modifying any existing shared definition."""
    doc = frappe.get_doc("Project", project, for_update=True)
    doc.check_permission("read")
    if not _can_manage(doc):
        frappe.throw(_("Only an authorized project manager can set planned shifts."), frappe.PermissionError)
    doc.check_permission("write")
    clear = start_time in (None, "") and end_time in (None, "")
    if clear:
        name = None
    else:
        start, end = _time(start_time), _time(end_time)
        if start == end:
            frappe.throw(_("Shift start and end times must be different."))
        name = _matching_shift(start, end, _grace(grace_minutes))
    if (doc.get("custom_site_shift") or None) != name:
        with _shift_write():
            doc.custom_site_shift = name
            doc.save()
    return _project_plan(doc)


def snapshot_shift(project, employee, timestamp):
    """Resolve Project first, then employee default; store concrete dates only at visit creation."""
    name = project.get("custom_site_shift") or employee.get("default_shift")
    if not name:
        return {"planned_shift": None, "planned_start": None, "planned_end": None, "planned_grace_minutes": 0}
    # Project/Employee were read under locks; use a current read for definitions created during that wait.
    shift = _shift_values(name, lock=True)
    start, end = _time(shift.start_time), _time(shift.end_time)
    if start == end:
        frappe.throw(_("Shift start and end times must be different."))
    timestamp = get_datetime(timestamp)
    midnight = timestamp.replace(hour=0, minute=0, second=0, microsecond=0)
    overnight = end < start
    if overnight and timestamp - midnight <= end:
        midnight -= timedelta(days=1)
    return {"planned_shift": name, "planned_start": midnight + start,
            "planned_end": midnight + end + (timedelta(days=1) if overnight else timedelta()),
            "planned_grace_minutes": _grace(shift.late_entry_grace_period or 0)}
