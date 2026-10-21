from datetime import date
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import registration
from construction_core.construction_core.doctype.attendance_registration.attendance_registration import (
    AttendanceRegistration,
)


class TestRegistration(TestCase):
    def setUp(self):
        self.details = dict(first_name="Ada", last_name="Worker", email="ada@example.com", gender="Female",
                            date_of_birth="1990-01-01", date_of_joining="2026-10-21")
        self.project = frappe._dict(name="SITE-A", company="Company A", status="Open", is_active="Yes")
        self.user = Mock(name="User")
        self.user.name = self.details["email"]
        self.user.flags = frappe._dict(email_sent=1)
        self.user.enabled = 1
        self.user.last_password_reset_date = "2026-10-21"
        self.user.reset_password_key = ""
        self.pending = Mock(name="Registration")
        for key, value in self.details.items():
            setattr(self.pending, key, value)
        self.pending.name = "REG-1"
        self.pending.company = self.project.company
        self.pending.employee = None
        self.employee = Mock(name="Employee")
        self.employee.name = "EMP-1"
        self.employee.employee_name = "Ada Worker"
        self.employee.status = "Active"
        self.employee.company = self.project.company
        self.db = Mock()
        self.db.exists.return_value = False
        self.db.get_value.return_value = None
        self.db.get_single_value.return_value = "Naming Series"
        self.flags = frappe._dict(site_registration_write="registration before", site_attendance_write="before")
        self.session = frappe._dict(user="Guest")
        self.created = []
        self.notify_employer = registration._notify_employer

        def get_doc(doctype, name=None, **kwargs):
            if isinstance(doctype, dict):
                self.created.append(doctype)
                doctype = doctype["doctype"]
            return {"User": self.user, "Attendance Registration": self.pending, "Employee": self.employee}[doctype]

        def throw(message, exc=frappe.ValidationError, **kwargs):
            raise exc(message)

        for item in [
            patch.object(frappe, "db", self.db),
            patch.object(frappe, "session", self.session),
            patch.object(frappe, "flags", self.flags),
            patch.object(frappe, "request", None),
            patch.object(frappe, "form_dict", frappe._dict()),
            patch.object(frappe, "get_doc", side_effect=get_doc),
            patch.object(frappe, "throw", side_effect=throw),
            patch.object(registration, "resolve_site_token", return_value=self.project),
            patch.object(registration, "today", return_value="2026-10-21"),
            patch.object(registration, "now_datetime", return_value="2026-10-21 10:00:00"),
            patch.object(registration, "_", side_effect=lambda text: text),
            patch.object(registration, "_notify_employer"),
        ]:
            item.start()
            self.addCleanup(item.stop)

    def register(self, **changes):
        return registration.register_employee("site-token", **{**self.details, **changes})

    def sign_in_pending(self):
        self.session.user = self.user.name
        self.db.get_value.side_effect = lambda doctype, filters, field: (
            "REG-1" if doctype == "Attendance Registration" else None
        )

    def test_signup_creates_only_pending_website_account_without_known_password(self):
        result = self.register(email=" Ada@Example.com ")
        self.assertIn("Check your email", result["message"])
        user, pending = self.created
        self.assertEqual(user["email"], "ada@example.com")
        self.assertEqual(user["user_type"], "Website User")
        self.assertEqual(user["send_welcome_email"], 1)
        self.assertNotIn("new_password", user)
        self.assertNotIn("roles", user)
        self.assertEqual(user["redirect_url"], "/site-attendance?site=site-token")
        self.assertEqual(pending["company"], self.project.company)
        self.assertEqual(pending["date_of_birth"], date(1990, 1, 1))
        self.assertEqual(frappe.form_dict.email, "ada@example.com")
        self.employee.insert.assert_not_called()
        self.assertEqual(self.flags.site_registration_write, "registration before")
        self.assertEqual(self.flags.site_attendance_write, "before")

    def test_existing_email_has_identical_response_without_account_or_employee_changes(self):
        new_result = self.register()
        for exists in [(True,), (False, True), (False, False, True)]:
            self.created.clear()
            self.db.exists.side_effect = list(exists)
            self.assertEqual(self.register(), new_result)
            self.assertEqual(self.created, [])
        registration._notify_employer.assert_not_called()

    def test_signup_race_rolls_back_before_returning_generic_message(self):
        self.user.insert.side_effect = frappe.DuplicateEntryError("User", self.user.name)
        self.assertIn("Check your email", self.register()["message"])
        self.db.rollback.assert_called_once_with(save_point="site_registration")
        self.pending.insert.assert_not_called()

    def test_failed_welcome_email_never_claims_registration_succeeded(self):
        self.user.flags.email_sent = 0
        with self.assertRaisesRegex(frappe.ValidationError, "outgoing email"):
            self.register()
        self.pending.insert.assert_not_called()

    def test_identity_validation_rejects_html_multiple_emails_invalid_dates_and_gender(self):
        invalid = [
            {"first_name": ""}, {"first_name": "<script>Ada</script>"}, {"last_name": 1},
            {"first_name": "A" * 141}, {"email": "a@example.com,b@example.com"},
            {"email": "Ada <ada@example.com>"}, {"gender": "Other"},
            {"date_of_birth": "2026-10-21"}, {"date_of_birth": "2026-02-30"},
            {"date_of_birth": ""}, {"date_of_joining": "2026-10-22"},
            {"date_of_joining": "2026-00-01"},
        ]
        for values in invalid:
            with self.subTest(values=values), self.assertRaises(frappe.ValidationError):
                self.register(**values)
        self.assertEqual(self.created, [])

    def test_signed_in_signup_or_inactive_site_is_rejected(self):
        self.session.user = self.user.name
        with self.assertRaisesRegex(frappe.ValidationError, "already signed in"):
            self.register()
        self.session.user = "Guest"
        for field, value in [("status", "Completed"), ("is_active", "No")]:
            previous = self.project[field]
            self.project[field] = value
            with self.assertRaisesRegex(frappe.ValidationError, "closed"):
                self.register()
            self.project[field] = previous
        self.assertEqual(self.created, [])

    def test_finish_requires_verified_email_and_company_match(self):
        self.sign_in_pending()
        for field, value in [("last_password_reset_date", None), ("reset_password_key", "unused-key")]:
            previous = getattr(self.user, field)
            setattr(self.user, field, value)
            with self.assertRaisesRegex(frappe.PermissionError, "email link"):
                registration.finish_registration("site-token")
            setattr(self.user, field, previous)
        self.pending.company = "Company B"
        with self.assertRaisesRegex(frappe.PermissionError, "another company"):
            registration.finish_registration("site-token")
        self.employee.insert.assert_not_called()

    def test_finish_links_verified_user_and_blanks_all_pay_fields(self):
        self.sign_in_pending()
        self.assertEqual(registration.finish_registration("site-token"), {"employee": "EMP-1"})
        frappe.get_doc.assert_any_call("User", self.user.name, for_update=True)
        frappe.get_doc.assert_any_call("Attendance Registration", "REG-1", for_update=True)
        payload = self.created[0]
        self.assertEqual(payload["user_id"], self.user.name)
        self.assertEqual(payload["personal_email"], self.user.name)
        self.assertEqual(payload["create_user_permission"], 1)
        self.assertEqual(payload["custom_site_needs_setup"], 1)
        self.assertEqual(payload["custom_qr_registered"], 1)
        self.assertFalse(any("pay" in key or "salary" in key or "rate" in key for key in payload))
        self.employee.insert.assert_called_once_with(ignore_permissions=True)
        self.assertEqual(self.pending.employee, "EMP-1")
        self.pending.save.assert_called_once_with(ignore_permissions=True)
        registration._notify_employer.assert_called_once_with(self.employee, self.project)
        self.assertEqual(self.flags.site_registration_write, "registration before")
        self.assertEqual(self.flags.site_attendance_write, "before")

    def test_finish_retry_reuses_employee_and_does_not_notify_again(self):
        self.session.user = self.user.name
        self.db.get_value.return_value = self.employee.name
        self.assertEqual(registration.finish_registration("site-token"), {"employee": "EMP-1"})
        self.employee.insert.assert_not_called()
        self.pending.save.assert_not_called()
        registration._notify_employer.assert_not_called()
        for field, value in [("status", "Inactive"), ("company", "Company B")]:
            previous = getattr(self.employee, field)
            setattr(self.employee, field, value)
            with self.assertRaises(frappe.PermissionError):
                registration.finish_registration("site-token")
            setattr(self.employee, field, previous)

    def test_finish_does_not_enroll_existing_accounts_without_pending_registration(self):
        self.session.user = self.user.name
        self.assertIsNone(registration.finish_registration("site-token"))
        self.employee.insert.assert_not_called()

    def test_registration_record_requires_trusted_server_scope(self):
        self.flags.site_registration_write = None
        for action in [AttendanceRegistration.before_validate, AttendanceRegistration.on_trash]:
            with patch("construction_core.construction_core.doctype.attendance_registration.attendance_registration._",
                       side_effect=lambda text: text), self.assertRaises(frappe.PermissionError):
                action(None)
        with registration._registration_write():
            AttendanceRegistration.before_validate(None)
        self.assertIsNone(self.flags.site_registration_write)

    def test_notifications_only_reach_managers_with_employee_and_project_permission(self):
        with patch.object(registration, "get_users_with_role", side_effect=[
            ["manager@example.com", "other-company@example.com"], ["sys@example.com"],
        ]), patch.object(frappe, "has_permission", side_effect=lambda doctype, ptype, doc, user:
                        user in ("Administrator", "manager@example.com")
                        or (user == "sys@example.com" and doctype == "Employee")), \
                patch.object(registration, "enqueue_create_notification") as notify:
            self.notify_employer(self.employee, self.project)
        self.assertEqual(set(notify.call_args.args[0]), {"Administrator", "manager@example.com"})
        self.assertEqual(notify.call_args.args[1]["document_name"], self.employee.name)
        self.assertEqual(notify.call_args.kwargs["dedupe_on"], ["document_type", "document_name", "subject"])
