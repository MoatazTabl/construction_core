from contextlib import nullcontext
from datetime import date, timedelta
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
from uuid import uuid4

import frappe

from construction_core import expiry_alerts as alerts


class TestExpiryAlerts(TestCase):
    def setUp(self):
        self.today = date(2026, 10, 27)
        self.employee = frappe._dict(name="EMP-1", employee_name="<Worker>", status="Active",
                                    custom_worker_certificates=[])
        self.db = Mock()
        self.sent = set()
        self.db.get_value.side_effect = lambda doctype, name, field, **kwargs: (
            (name if name in self.sent else None) if doctype == "Notification Log" else
            {"language": "it", "email": "manager@example.invalid", "enabled": 1}.get(field, name))
        self.notification = Mock()
        self.notification.insert.side_effect = lambda **kwargs: self.sent.add(kwargs["set_name"])
        self.get_doc = Mock(side_effect=lambda doctype, *args: self.employee if doctype == "Employee" else self.notification)
        self.language = Mock(side_effect=lambda lang: nullcontext())
        for item in (
            patch.object(frappe, "db", self.db), patch.object(frappe, "get_doc", self.get_doc),
            patch.object(frappe, "get_all", side_effect=lambda *args, **kwargs: [self.employee.name]),
            patch.object(frappe, "sendmail"), patch.object(frappe, "log_error"),
            patch.object(frappe, "has_permission", return_value=True),
            patch("frappe.translate.print_language", self.language),
            patch.object(alerts, "_", side_effect=lambda value: value),
            patch.object(alerts, "nowdate", return_value=str(self.today)),
            patch.object(alerts, "get_users_with_role", return_value=["manager@example.invalid"]),
            patch.object(alerts, "is_notifications_enabled", side_effect=lambda user: user != "Administrator"),
            patch.object(alerts, "is_email_notifications_enabled", return_value=True),
        ):
            item.start()
            self.addCleanup(item.stop)

    def test_inclusive_window_catches_up_new_dates_and_excludes_expired_or_early_dates(self):
        for days, expected in ((-1, False), (0, True), (1, True), (29, True), (30, True), (31, False)):
            with self.subTest(days=days):
                expiry = self.today + timedelta(days=days)
                self.employee.update({field: str(expiry) for field in alerts.EXPIRY_FIELDS})
                self.employee.custom_worker_certificates = [frappe._dict(
                    name="ROW-1", certificate_name="Safety", expiry_date=expiry)]
                self.assertEqual(len(alerts._due_documents(self.employee, self.today)), 4 if expected else 0)
        self.employee = frappe._dict(custom_worker_certificates=[])
        self.assertEqual(alerts._due_documents(self.employee, self.today), [])

    def test_daily_retries_deduplicate_but_renewal_and_separate_certificates_alert(self):
        self.employee.custom_id_document_expiry = "2026-11-26"
        self.employee.custom_worker_certificates = [frappe._dict(
            name="ROW-" + str(i), certificate_name="Same certificate", expiry_date="2026-11-26") for i in range(2)]
        alerts.send_expiry_reminders()
        alerts.send_expiry_reminders()
        self.assertEqual(self.notification.insert.call_count, 3)
        self.assertEqual(frappe.sendmail.call_count, 3)
        self.employee.custom_id_document_expiry = "2026-11-25"
        alerts.send_expiry_reminders()
        self.assertEqual(self.notification.insert.call_count, 4)
        self.assertEqual(len(self.sent), 4)
        self.assertEqual(self.db.get_value.call_args_list[0].kwargs, {"for_update": True})

    def test_private_translated_notification_escapes_business_data(self):
        alerts._deliver("manager@example.invalid", self.employee, ("ROW-1", "<Safety>", "2026-11-26"))
        payload = self.get_doc.call_args.args[0]
        self.assertEqual(payload["for_user"], "manager@example.invalid")
        self.assertEqual((payload["document_type"], payload["document_name"]), ("Employee", "EMP-1"))
        self.assertEqual(payload["type"], "Alert")
        self.assertIn("&lt;Worker&gt;", payload["subject"])
        self.assertIn("&lt;Safety&gt;", payload["email_content"])
        self.assertNotIn("<Safety>", payload["email_content"])
        self.language.assert_called_with("it")
        self.assertNotIn("<Safety>", [call.args[0] for call in alerts._.call_args_list])
        self.assertTrue(frappe.sendmail.call_args.kwargs["delayed"])

    def test_disabled_users_opt_out_and_inactive_employees_are_skipped(self):
        self.employee.custom_id_document_expiry = "2026-11-26"
        for condition in ("disabled", "opt_out", "inactive"):
            with self.subTest(condition=condition):
                if condition == "disabled":
                    self.db.get_value.side_effect = lambda *args, **kwargs: 0
                elif condition == "opt_out":
                    self.db.get_value.side_effect = lambda *args, **kwargs: 1
                    alerts.is_notifications_enabled.side_effect = lambda user: False
                else:
                    alerts.is_notifications_enabled.side_effect = lambda user: True
                    self.employee.status = "Inactive"
                alerts.send_expiry_reminders()
                self.notification.insert.assert_not_called()
                frappe.sendmail.assert_not_called()

    def test_employee_read_and_write_permissions_are_both_required(self):
        self.employee.custom_id_document_expiry = "2026-11-26"
        for denied in ("read", "write"):
            with self.subTest(denied=denied):
                frappe.has_permission.side_effect = lambda doctype, action, **kwargs: action != denied
                alerts.send_expiry_reminders()
                self.notification.insert.assert_not_called()
        self.assertEqual({call.kwargs["doc"].name for call in frappe.has_permission.call_args_list}, {"EMP-1"})

    def test_email_opt_out_still_receives_desk_reminder(self):
        alerts.is_email_notifications_enabled.return_value = False
        alerts._deliver("manager@example.invalid", self.employee, ("ROW-1", "Safety", "2026-11-26"))
        self.notification.insert.assert_called_once()
        frappe.sendmail.assert_not_called()

    def test_failed_email_queue_rolls_back_notification_for_retry(self):
        self.employee.custom_id_document_expiry = "2026-11-26"
        frappe.sendmail.side_effect = RuntimeError("Queue unavailable")
        self.db.rollback.side_effect = lambda **kwargs: self.sent.clear()
        alerts.send_expiry_reminders()
        self.db.rollback.assert_called_once_with(save_point="employee_expiry")
        frappe.log_error.assert_called_once()
        frappe.sendmail.side_effect = None
        alerts.send_expiry_reminders()
        self.assertEqual(self.notification.insert.call_count, 2)

    def test_snapshot_conflict_retries_whole_transaction_without_using_lost_savepoint(self):
        self.employee.custom_id_document_expiry = "2026-11-26"
        with patch.object(alerts, "_deliver", side_effect=[frappe.QueryDeadlockError(), None]) as deliver:
            alerts.send_expiry_reminders()
        self.assertEqual(deliver.call_count, 2)
        self.db.rollback.assert_called_once_with()
        frappe.log_error.assert_not_called()

    def test_snapshot_retry_is_bounded_and_propagates_persistent_failure(self):
        with patch.object(alerts, "_send_expiry_reminders", side_effect=frappe.QueryDeadlockError()) as send:
            with self.assertRaises(frappe.QueryDeadlockError):
                alerts.send_expiry_reminders()
        self.assertEqual(send.call_count, 3)
        self.assertEqual(self.db.rollback.call_count, 3)


@skipUnless(getattr(frappe.local, "site", None), "Native expiry verification requires an initialized site")
class TestNativeExpiryAlerts(TestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.addCleanup(self.rollback_fixtures)
        self.today = date(2026, 10, 27)
        self.company = frappe.db.get_value("Company", {}, "name")
        self.manager = self.make_user("HR Manager")
        self.worker = self.make_user("Employee", website=True)
        self.employee = frappe.get_doc({"doctype": "Employee", "first_name": "Expiry verification",
            "company": self.company, "gender": "Male", "date_of_birth": "1990-01-01",
            "date_of_joining": "2026-01-01", "status": "Active", "personal_email": self.worker,
            "user_id": self.worker, "custom_id_document_expiry": "2026-11-26",
            "custom_residency_permit_expiry": "2026-11-27", "custom_safety_document_expiry": "2026-10-26",
            "custom_worker_certificates": [{"certificate_name": "Temporary safety certificate",
                "issue_date": "2026-01-01", "expiry_date": "2026-11-10"}]}).insert(ignore_permissions=True)
        frappe.get_doc({"doctype": "User Permission", "user": self.manager, "allow": "Employee",
            "for_value": self.employee.name, "apply_to_all_doctypes": 1}).insert(ignore_permissions=True)
        for item in (
            patch.object(alerts, "nowdate", return_value=str(self.today)),
            patch.object(alerts, "get_users_with_role", side_effect=lambda role: [self.manager] if role == "HR Manager" else []),
            patch.object(alerts, "is_notifications_enabled", side_effect=lambda user: user == self.manager),
            patch.object(alerts, "is_email_notifications_enabled", return_value=False),
            patch.object(frappe, "sendmail"),
        ):
            item.start()
            self.addCleanup(item.stop)

    def make_user(self, role, website=False):
        """Create isolated recipients without welcome mail; the complete transaction rolls back."""
        return frappe.get_doc({"doctype": "User", "email": "expiry-" + uuid4().hex + "@example.invalid",
            "first_name": "Expiry verification", "enabled": 1, "send_welcome_email": 0,
            "user_type": "Website User" if website else "System User", "roles": [{"role": role}]
        }).insert(ignore_permissions=True).name

    def rollback_fixtures(self):
        frappe.set_user("Administrator")
        frappe.db.rollback()
        frappe.clear_cache()

    def test_native_dates_scopes_privacy_and_retry(self):
        alerts.send_expiry_reminders()
        alerts.send_expiry_reminders()
        logs = frappe.get_all("Notification Log", filters={"for_user": self.manager,
            "document_type": "Employee", "document_name": self.employee.name}, fields=["name", "email_content"])
        self.assertEqual(len(logs), 2)
        self.assertTrue(all(row.name.startswith("employee-expiry-") for row in logs))
        self.assertIn("2026-11-26", str(logs))
        self.assertIn("Temporary safety certificate", str(logs))
        self.assertNotIn("2026-11-27", str(logs))
        self.assertNotIn("2026-10-26", str(logs))
        # The worker may read their Employee but must not see a manager's private notification.
        frappe.set_user(self.worker)
        self.assertFalse(frappe.has_permission("Notification Log", "read", doc=frappe.get_doc("Notification Log", logs[0].name)))
        frappe.set_user("Administrator")
        # A manager restricted to another employee must receive no new reminder after renewal.
        permission = frappe.get_doc("User Permission", {"user": self.manager, "allow": "Employee"})
        permission.delete(ignore_permissions=True)
        other = frappe.db.get_value("Employee", {"name": ["!=", self.employee.name]}, "name")
        self.assertTrue(other, "Native access check needs an existing employee outside the fixture")
        frappe.get_doc({"doctype": "User Permission", "user": self.manager, "allow": "Employee",
            "for_value": other, "apply_to_all_doctypes": 1}).insert(ignore_permissions=True)
        frappe.db.set_value("Employee", self.employee.name, "custom_id_document_expiry", "2026-11-25")
        self.assertFalse(frappe.has_permission("Employee", "read", doc=self.employee, user=self.manager))
        alerts.send_expiry_reminders()
        self.assertEqual(frappe.db.count("Notification Log", {
            "for_user": self.manager, "document_name": self.employee.name}), 2)
        frappe.sendmail.assert_not_called()

    def test_native_queue_failure_rolls_back_and_renewal_creates_one_new_reminder(self):
        alerts.is_email_notifications_enabled.return_value = True
        frappe.sendmail.side_effect = RuntimeError("Queue unavailable")
        with patch.object(frappe, "log_error"):
            alerts.send_expiry_reminders()
        self.assertEqual(frappe.db.count("Notification Log", {"for_user": self.manager}), 0)
        frappe.sendmail.side_effect = None
        alerts.send_expiry_reminders()
        alerts.send_expiry_reminders()
        self.assertEqual(frappe.db.count("Notification Log", {"for_user": self.manager}), 2)
        frappe.db.set_value("Employee", self.employee.name, "custom_id_document_expiry", "2026-11-25")
        alerts.send_expiry_reminders()
        self.assertEqual(frappe.db.count("Notification Log", {"for_user": self.manager}), 3)
