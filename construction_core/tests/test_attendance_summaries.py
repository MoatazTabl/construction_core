from contextlib import nullcontext
from datetime import datetime
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import attendance_summaries as summaries
from construction_core.tests.test_attendance_reviews import visit


class TestAttendanceSummaries(TestCase):
    def setUp(self):
        self.db = Mock()
        self.sent = False
        self.db.get_value.side_effect = lambda doctype, name, field, **kwargs: (
            (name if self.sent else None) if doctype == "Notification Log" else
            {"language": "en", "email": "manager@example.com", "enabled": 1}.get(field, name))
        self.notification = Mock()
        self.rows = [{"employee_name": "<Worker>", "project": "SITE-A", "project_name": "Site A",
                      "arrival": datetime(2026, 10, 20, 8, 25), "planned_start": datetime(2026, 10, 20, 8),
                      "allowance_minutes": 15, "late_minutes": 10}]
        for item in [patch.object(frappe, "db", self.db), patch.object(frappe, "get_doc", return_value=self.notification),
                     patch.object(frappe, "sendmail"), patch.object(frappe, "log_error"),
                     patch.object(frappe, "has_permission", return_value=True),
                     patch("frappe.translate.print_language", side_effect=lambda lang: nullcontext()),
                     patch.object(summaries, "_", side_effect=lambda value: value),
                     patch.object(summaries, "is_notifications_enabled", return_value=True),
                     patch.object(summaries, "is_email_notifications_enabled", return_value=True)]:
            item.start()
            self.addCleanup(item.stop)

    def test_notification_and_email_use_stable_identity_and_escape_business_data(self):
        summaries._deliver("manager@example.com", "2026-10-20", self.rows)
        args = self.notification.insert.call_args.kwargs
        self.assertTrue(args["set_name"].startswith("attendance-late-"))
        self.assertIn("&lt;Worker&gt;", frappe.sendmail.call_args.kwargs["message"])
        self.assertTrue(frappe.sendmail.call_args.kwargs["delayed"])
        self.assertEqual(frappe.get_doc.call_args.args[0]["type"], "Alert")
        self.sent = True
        summaries._deliver("manager@example.com", "2026-10-20", self.rows)
        self.assertEqual(self.notification.insert.call_count, 1)
        self.assertEqual(frappe.sendmail.call_count, 1)

    def test_email_opt_out_keeps_desk_notification(self):
        summaries.is_email_notifications_enabled.return_value = False
        summaries._deliver("manager@example.com", "2026-10-20", self.rows)
        self.notification.insert.assert_called_once()
        frappe.sendmail.assert_not_called()

    def test_previous_workday_filters_recipients_and_rolls_back_failed_queue(self):
        row = visit(start=datetime(2026, 10, 20, 8, 25), planned_start=datetime(2026, 10, 20, 8), planned_grace_minutes=15)
        self.db.sql.return_value = ["EMP"]
        with patch.object(summaries, "now_datetime", return_value=datetime(2026, 10, 21, 9)), \
             patch.object(summaries, "get_users_with_role", return_value=["manager@example.com"]), \
             patch.object(summaries, "workdays", return_value={"2026-10-20": [row]}), \
             patch("construction_core.attendance.lock_employee"), \
             patch.object(summaries, "_deliver", side_effect=RuntimeError("Queue unavailable")) as deliver:
            frappe.has_permission.side_effect = lambda doctype, action, doc=None, user=None: user != "Administrator"
            summaries.send_daily_summary()
        self.assertEqual(deliver.call_count, 1)
        self.assertEqual(deliver.call_args.args[1], "2026-10-20")
        self.db.rollback.assert_called_once_with(save_point="attendance_summary")
        frappe.log_error.assert_called_once()
