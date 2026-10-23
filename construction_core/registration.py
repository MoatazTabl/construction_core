"""Site-scoped registration using regular email/password authentication."""

from contextlib import contextmanager
from datetime import date
import re

import frappe
from frappe import _
from frappe.desk.doctype.notification_log.notification_log import enqueue_create_notification
from frappe.rate_limiter import rate_limit
from frappe.utils import escape_html, getdate, now_datetime, strip_html, today, validate_email_address
from frappe.utils.user import get_users_with_role

from construction_core.site_qr import resolve_site_token


@contextmanager
def _registration_write():
    """Only this validated flow may consume registrations or set protected employee flags."""
    previous_registration = frappe.flags.get("site_registration_write")
    previous_attendance = frappe.flags.get("site_attendance_write")
    try:
        frappe.flags.site_registration_write = True
        frappe.flags.site_attendance_write = True
        yield
    finally:
        frappe.flags.site_registration_write = previous_registration
        frappe.flags.site_attendance_write = previous_attendance


def _active_site(site):
    project = resolve_site_token(site)
    if project.status != "Open" or project.is_active != "Yes":
        frappe.throw(_("This site is closed for attendance."))
    return project


def _details(first_name, last_name, email, password, gender, date_of_birth, date_of_joining, confirm_password=None):
    """Accept only the public identity fields; company and all pay fields stay server-owned."""
    names = []
    for value in (first_name, last_name):
        if not isinstance(value, str) or strip_html(value) != value:
            frappe.throw(_("Enter a valid employee name."))
        names.append(" ".join(value.split()))
    if not names[0] or len(" ".join(names).strip()) > 140:
        frappe.throw(_("Enter a valid employee name."))
    if not isinstance(email, str) or len(email) > 140:
        frappe.throw(_("Enter one valid login email address."))
    email = email.strip().lower()
    if not email or validate_email_address(email, throw=True) != email or "," in email:
        frappe.throw(_("Enter one valid login email address."))
    if not isinstance(password, str) or len(password) < 6:
        frappe.throw(_("Password must be at least 6 characters."))
    if len(password) > 140:
        frappe.throw(_("Password is too long."))
    if confirm_password is not None and password != confirm_password:
        frappe.throw(_("Passwords do not match."))
    if gender not in ("Male", "Female"):
        frappe.throw(_("Choose Male or Female."))
    dates = []
    for value in (date_of_birth, date_of_joining):
        if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
            frappe.throw(_("Enter valid birth and joining dates."))
        try:
            dates.append(date.fromisoformat(value))
        except (ValueError, TypeError, OverflowError):
            frappe.throw(_("Enter valid birth and joining dates."))
    birth, joining = dates
    if birth >= joining or joining > getdate(today()):
        frappe.throw(_("Birth date must be before joining date, and joining date cannot be in the future."))
    return dict(first_name=names[0], last_name=names[1], email=email, password=password, gender=gender,
                date_of_birth=birth, date_of_joining=joining)


def _registration_message():
    # Existing emails receive the same response without changing accounts or exposing their details.
    return {"message": _("If this email is already registered, please sign in with your password. Otherwise, your account has been created.")}


def _login_registered_user(email):
    try:
        login_manager = getattr(frappe.local, "login_manager", None)
        if not login_manager:
            from frappe.auth import LoginManager
            login_manager = LoginManager()
        login_manager.login_as(email)
    except Exception:
        pass


@frappe.whitelist(allow_guest=True, methods=["POST"])
@rate_limit(limit=20, seconds=3600)
def register_employee(site, first_name, last_name, email, password, gender, date_of_birth, date_of_joining, confirm_password=None):
    """Create a Website User and linked registration with email and password."""
    if frappe.session.user != "Guest":
        frappe.throw(_("You are already signed in. Use your existing employee account."))
    project = _active_site(site)
    details = _details(first_name, last_name, email, password, gender, date_of_birth, date_of_joining, confirm_password)
    # The email limiter sees the canonical address, so casing cannot bypass its limit.
    frappe.form_dict.email = details["email"]
    return _register(project, site, details)


@rate_limit(key="email", limit=3, seconds=3600, ip_based=False)
def _register(project, site, details):
    email = details["email"]
    password = details.pop("password")
    if frappe.db.exists("User", email) or frappe.db.exists("Employee", {
        "personal_email": email,
    }) or frappe.db.exists("Employee", {"company_email": email}):
        return _registration_message()

    frappe.db.savepoint("site_registration")
    try:
        user = frappe.get_doc({
            "doctype": "User", "email": email, "first_name": details["first_name"],
            "last_name": details["last_name"], "enabled": 1, "user_type": "Website User",
            "send_welcome_email": 0, "new_password": password,
        })
        user.insert(ignore_permissions=True)
        with _registration_write():
            frappe.get_doc({
                "doctype": "Attendance Registration", "project": project.name,
                "company": project.company, **details,
            }).insert(ignore_permissions=True)
        _login_registered_user(email)
        return {"logged_in": True, "message": _("Account created successfully.")}
    except frappe.DuplicateEntryError:
        # Database uniqueness is the final guard when two first-scan requests race.
        frappe.db.rollback(save_point="site_registration")
        return _registration_message()


@frappe.whitelist(methods=["POST"])
@rate_limit(limit=30, seconds=60)
def finish_registration(site):
    """Create the linked employee once, after registration succeeds."""
    project = _active_site(site)
    user_name = frappe.session.user
    if user_name == "Guest":
        frappe.throw(_("Sign in before recording attendance."), frappe.PermissionError)
    # Lock the existing User row to serialize finalization, including simultaneous browser retries.
    user = frappe.get_doc("User", user_name, for_update=True)
    if not user.enabled:
        frappe.throw(_("Your employee account is inactive. Contact your employer."), frappe.PermissionError)
    employee_name = frappe.db.get_value("Employee", {"user_id": user_name}, "name")
    if employee_name:
        employee = frappe.get_doc("Employee", employee_name)
        _check_employee(employee, project)
        return {"employee": employee.name}

    name = frappe.db.get_value("Attendance Registration", {"email": user_name}, "name")
    if not name:
        return None
    registration = frappe.get_doc("Attendance Registration", name, for_update=True)
    if registration.company != project.company:
        frappe.throw(_("Your employee account belongs to another company."), frappe.PermissionError)
    if registration.employee:
        frappe.throw(_("Your employee registration needs employer review."), frappe.PermissionError)

    # The verified account is linked before insert, so native Employee hooks never create a second User.
    employee = frappe.get_doc({
        "doctype": "Employee", "first_name": registration.first_name,
        "last_name": registration.last_name, "gender": registration.gender,
        "date_of_birth": registration.date_of_birth, "date_of_joining": registration.date_of_joining,
        "company": registration.company, "personal_email": user_name, "user_id": user_name,
        "status": "Active", "create_user_permission": 1,
        "custom_site_needs_setup": 1, "custom_qr_registered": 1,
    })
    if frappe.db.get_single_value("HR Settings", "emp_created_by") == "Employee Number":
        employee.employee_number = "QR-" + frappe.generate_hash(length=10)
    with _registration_write():
        employee.insert(ignore_permissions=True)
        registration.employee = employee.name
        registration.completed_on = now_datetime()
        registration.save(ignore_permissions=True)
    _notify_employer(employee, project)
    return {"employee": employee.name}


def _check_employee(employee, project):
    if employee.status != "Active":
        frappe.throw(_("Your employee account is inactive. Contact your employer."), frappe.PermissionError)
    if employee.company != project.company:
        frappe.throw(_("Your employee account belongs to another company."), frappe.PermissionError)


def _notify_employer(employee, project):
    """Notify managers who can review this employee without exposing another company's profile."""
    candidates = {"Administrator", *get_users_with_role("HR Manager"), *get_users_with_role("System Manager")}
    users = [user for user in candidates
             if frappe.has_permission("Employee", "write", doc=employee, user=user)
             and frappe.has_permission("Project", "read", doc=project, user=user)]
    if users:
        enqueue_create_notification(users, {
            "type": "Alert", "document_type": "Employee", "document_name": employee.name,
            "subject": _("Employee {0} needs setup").format(escape_html(employee.employee_name)),
            "from_user": frappe.session.user,
        }, dedupe_on=["document_type", "document_name", "subject"])
