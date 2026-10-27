from datetime import datetime
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import employee_portal as portal
from construction_core.tests.test_attendance_reviews import visit


class TestEmployeePortal(TestCase):
    def setUp(self):
        self.employee = frappe._dict(name="EMP-A", user_id="worker@example.com", status="Active", company="Company A")
        self.db = Mock()
        self.db.get_value.return_value = None
        for item in [patch.object(frappe, "db", self.db),
                     patch.object(frappe, "local", frappe._dict(response_headers={})),
                     patch.object(frappe, "session", frappe._dict(user="worker@example.com")),
                     patch.object(frappe, "get_all", return_value=["EMP-A"]),
                     patch.object(frappe, "get_doc", return_value=self.employee),
                     patch.object(frappe, "throw", side_effect=lambda message, exc=frappe.ValidationError: (_ for _ in ()).throw(exc(message))),
                     patch.object(portal, "_", side_effect=lambda value: value), patch.object(portal, "lock_employee"),
                     patch.object(portal, "today", return_value="2026-10-25")]:
            item.start()
            self.addCleanup(item.stop)

    def test_identity_comes_from_login_and_is_rechecked_under_lock(self):
        self.assertIs(portal._employee(), self.employee)
        frappe.get_all.assert_called_once_with("Employee", filters={"user_id": "worker@example.com", "status": "Active"},
                                               pluck="name", limit_page_length=2)
        frappe.get_doc.assert_called_with("Employee", "EMP-A", for_update=True)
        self.assertEqual(frappe.local.response_headers["Cache-Control"], "no-store")
        self.employee.user_id = "another@example.com"
        with self.assertRaises(frappe.PermissionError):
            portal._employee()

    def test_guest_missing_and_ambiguous_employee_are_denied(self):
        frappe.session.user = "Guest"
        with self.assertRaises(frappe.PermissionError):
            portal._employee()
        frappe.get_all.assert_not_called()
        frappe.session.user = "worker@example.com"
        for names in ([], ["EMP-A", "EMP-B"]):
            frappe.get_all.return_value = names
            with self.assertRaises(frappe.PermissionError):
                portal._employee()

    def test_profile_has_only_own_captured_fields_and_no_private_flags(self):
        self.employee.update(custom_site_needs_setup=1, bank_ac_no="PRIVATE", custom_worker_certificates=[])
        self.db.sql.return_value = []
        result = portal.get_profile()
        self.assertEqual(result["login_email"], "worker@example.com")
        self.assertNotIn("custom_site_needs_setup", result)
        self.assertNotIn("bank_ac_no", result)
        self.assertEqual(self.db.sql.call_args.args[1], ("EMP-A", "Company A"))

    def test_pending_history_hides_manager_flags_reasons_and_unapproved_totals(self):
        row = visit(reason="Private correction", unassigned=1, needs_review=1)
        with patch.object(portal, "workdays", return_value={"2026-10-20": [row]}):
            result = portal.get_work_history()
        day = result["rows"][0]
        self.assertEqual(day["status"], "Pending")
        self.assertIsNone(day["regular_seconds"])
        for field in ("reason", "needs_review", "unassigned", "source_modified"):
            self.assertNotIn(field, day["visits"][0])
        self.assertEqual(result["total"], 1)

    def test_payslip_list_adds_ownership_and_submitted_filters_to_native_get_list(self):
        with patch.object(frappe, "get_list", return_value=[]) as listing:
            self.assertEqual(portal.get_payslips(), {"rows": [], "has_more": False})
        self.assertEqual(listing.call_args.kwargs["filters"], {"employee": "EMP-A", "company": "Company A", "docstatus": 1})

    def test_payslip_detail_denies_other_employees_drafts_and_permission_failures(self):
        slip = frappe._dict(employee="EMP-A", company="Company A", docstatus=1, check_permission=Mock(), earnings=[], deductions=[])
        original = frappe.get_doc.side_effect
        frappe.get_doc.side_effect = lambda doctype, name, **kwargs: self.employee if doctype == "Employee" else slip
        self.assertIn("earnings", portal.get_payslip("SLIP"))
        slip.check_permission.assert_called_with("read")
        for field, value in (("employee", "EMP-B"), ("company", "Company B"), ("docstatus", 0), ("docstatus", 2)):
            before = slip[field]
            slip[field] = value
            with self.assertRaises(frappe.PermissionError):
                portal.get_payslip("SLIP")
            slip[field] = before
        slip.check_permission.side_effect = frappe.PermissionError
        with self.assertRaises(frappe.PermissionError):
            portal.get_payslip("SLIP")

    def test_site_calculation_exposes_saved_money_and_times_without_manager_evidence(self):
        slip = frappe._dict(employee="EMP-A", company="Company A", docstatus=1, custom_site_payroll=1,
            check_permission=Mock(), earnings=[], deductions=[], custom_site_snapshot="PRIVATE",
            custom_site_fingerprint="PRIVATE", custom_site_cancellation_reason="PRIVATE",
            custom_site_workdays=[frappe._dict(review="INTERNAL-REVIEW", work_date="2026-09-15", regular_seconds=28800,
                arrival="2026-09-15 08:25:00", allowance_minutes=15, late_minutes=10, late_deduction=2, attendance_reason="PRIVATE")])
        frappe.get_doc.side_effect = lambda doctype, name, **kwargs: self.employee if doctype == "Employee" else slip
        with (
            patch("construction_core.site_payments.salary_balance", return_value={"salary_paid": 20, "advances_applied": 30, "balance": 50}),
            patch("frappe.has_permission", return_value=False),
        ):
            result = portal.get_payslip("SLIP")
        self.assertEqual(result["site_calculation"]["workdays"][0]["late_deduction"], 2)
        self.assertEqual(result["site_payment"], {"salary_paid": 20, "advances_applied": 30, "balance": 50})
        self.assertFalse(result["can_print_statement"])
        self.assertNotIn("PRIVATE", str(result))
        self.assertNotIn("INTERNAL-REVIEW", str(result))

    def test_earned_totals_keep_native_permissions_and_current_employee_filter(self):
        with patch.object(frappe, "get_list", return_value=[{"currency": "EUR", "net_earned": 119}]) as listing:
            self.assertEqual(portal.get_earned_totals()[0]["net_earned"], 119)
        self.assertEqual(listing.call_args.kwargs["filters"], {"employee": "EMP-A", "company": "Company A", "docstatus": 1})
        self.assertEqual(listing.call_args.kwargs["group_by"], "currency")
