from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import attendance_reviews as reviews


def visit(name="A", start=None, end=None, **values):
    start = start or datetime(2026, 10, 20, 8)
    return frappe._dict({**{field: None for field in reviews.SOURCE_FIELDS}, "name": name, "employee": "EMP",
        "company": "Company", "project": "SITE-A", "project_name": "Site A", "check_in": start, "check_out": end or start + timedelta(hours=8),
        "check_in_source": "QR", "check_out_source": "QR", "modified": start, **values})


class TestWorkdayCalculations(TestCase):
    def setUp(self):
        self.throw = patch.object(frappe, "throw", side_effect=lambda message, exc=frappe.ValidationError: (_ for _ in ()).throw(exc(message)))
        self.throw.start()
        self.addCleanup(self.throw.stop)
        translate = patch.object(reviews, "_", side_effect=lambda value: value)
        translate.start()
        self.addCleanup(translate.stop)
        management_translate = patch("construction_core.attendance_management._", side_effect=lambda value: value)
        management_translate.start()
        self.addCleanup(management_translate.stop)

    def test_regular_limit_is_shared_across_sites_and_breaks_are_not_rounded(self):
        a = visit(end=datetime(2026, 10, 20, 13))
        b = visit("B", start=a.check_out, end=datetime(2026, 10, 20, 18), project="SITE-B")
        result = reviews.calculate([a, b], [{"session": "A", "unpaid_break_minutes": 30.5}])
        self.assertEqual(result[0]["regular_seconds"], 5 * 3600 - 1830)
        self.assertEqual(sum(row["regular_seconds"] for row in result), 8 * 3600)
        self.assertEqual(result[1]["overtime_seconds"], 2 * 3600 - 1830)

    def test_exact_eight_hours_has_no_overtime_and_paid_travel_is_not_removed(self):
        a = visit(check_out_source="Transfer", checkout_request_id="transfer")
        result = reviews.calculate([a])[0]
        self.assertEqual(result["regular_seconds"], 8 * 3600)
        self.assertEqual(result["overtime_seconds"], 0)

    def test_invalid_deductions_and_unknown_or_duplicate_rows_are_rejected(self):
        for changes in (float("nan"), float("inf"), -1, True, "bad", 481):
            with self.subTest(changes=changes), self.assertRaises(frappe.ValidationError):
                reviews.calculate([visit()], [{"session": "A", "unpaid_break_minutes": changes}])
        for entries in ([{"session": "foreign"}], [{"session": "A"}, {"session": "A"}], {}, "invalid"):
            with self.subTest(entries=entries), self.assertRaises(frappe.ValidationError):
                reviews.calculate([visit()], entries)

    def test_excluded_time_requires_a_reason_and_is_preserved(self):
        with self.assertRaises(frappe.ValidationError):
            reviews.calculate([visit()], [{"session": "A", "excluded_minutes": 15}])
        result = reviews.calculate([visit()], [{"session": "A", "excluded_minutes": 15,
                                                "exclusion_reason": " Not working "}])[0]
        self.assertEqual(result["exclusion_reason"], "Not working")
        self.assertEqual(result["regular_seconds"], 7.75 * 3600)

    def test_overnight_transfers_use_first_plan_even_when_destination_has_another_plan(self):
        a = visit(start=datetime(2026, 10, 20, 22), end=datetime(2026, 10, 21, 1),
                  planned_start=datetime(2026, 10, 20, 22), checkout_request_id="transfer")
        b = visit("B", start=a.check_out, end=datetime(2026, 10, 21, 6), check_in_source="Transfer",
                  request_id="transfer", planned_start=datetime(2026, 10, 21, 8))
        self.assertEqual(list(reviews.group_workdays([a, b])), ["2026-10-20"])
        self.assertEqual(sum(row["regular_seconds"] for row in reviews.calculate([a, b])), 8 * 3600)

    def test_legacy_without_plan_and_equal_time_transfers_keep_start_day(self):
        a = visit("Z", start=datetime(2026, 10, 20, 23), end=datetime(2026, 10, 21, 0), checkout_request_id="t")
        b = visit("B", start=a.check_out, end=a.check_out, check_in_source="Transfer", request_id="t", checkout_request_id="u")
        c = visit("A", start=b.check_out, end=datetime(2026, 10, 21, 6), check_in_source="Transfer", request_id="u")
        self.assertEqual(list(reviews.group_workdays([a, c, b])), ["2026-10-20"])

    def test_grace_boundaries_and_first_arrival_only(self):
        for delay, expected in [(0, 0), (10, 0), (15, 0), (25, 10)]:
            first = visit(start=datetime(2026, 10, 20, 8) + timedelta(minutes=delay),
                          planned_start=datetime(2026, 10, 20, 8), planned_grace_minutes=15)
            later = visit("B", planned_start=datetime(2026, 10, 20, 6))
            self.assertEqual(reviews.lateness([first, later])["late_minutes"], expected)
        self.assertIsNone(reviews.lateness([visit()]))

    def test_equal_timestamp_transfer_keeps_original_arrival_for_lateness(self):
        stamp = datetime(2026, 10, 21, 0)
        arrival = visit("Z", start=stamp, end=stamp, checkout_request_id="same",
                        planned_start=datetime(2026, 10, 20, 22), planned_grace_minutes=15)
        transfer = visit("A", start=stamp, end=stamp + timedelta(hours=2), check_in_source="Transfer",
                         request_id="same", planned_start=stamp)
        rows = reviews.group_workdays([transfer, arrival])["2026-10-20"]
        self.assertEqual(rows[0].name, "Z")
        self.assertEqual(reviews.lateness(rows)["late_minutes"], 105)


class TestAttendanceReviewGuards(TestCase):
    def setUp(self):
        self.rows = [visit()]
        self.employee = frappe._dict(company="Company", custom_site_needs_setup=0, custom_site_pay_type="Hourly",
                                    custom_site_base_rate=12, custom_site_overtime_multiplier=1.5)
        self.doc = SimpleNamespace(employee="EMP", work_date="2026-10-20", source_fingerprint="current",
            acknowledge_exceptions=0, approve_overtime=0, reason="", visits=[], name="REVIEW", flags=frappe._dict())
        self.doc.set = lambda field, value: setattr(self.doc, field, value)
        self.db = Mock()
        self.db.get_value.return_value = None
        self.db.sql.return_value = []
        for item in [patch.object(frappe, "db", self.db), patch.object(frappe, "flags", frappe._dict(site_review_write=True)),
                     patch.object(frappe, "session", frappe._dict(user="manager@example.com")),
                     patch.object(frappe, "get_doc", return_value=self.employee),
                     patch.object(frappe, "has_permission", return_value=True),
                     patch.object(frappe, "throw", side_effect=lambda message, exc=frappe.ValidationError: (_ for _ in ()).throw(exc(message))),
                     patch.object(reviews, "_", side_effect=lambda value: value), patch.object(reviews, "lock_employee"),
                     patch.object(reviews, "now_datetime", return_value=datetime(2026, 10, 21)),
                     patch.object(reviews, "workdays", side_effect=lambda employee: {"2026-10-20": self.rows}),
                     patch.object(reviews, "_fingerprint", return_value="current")]:
            item.start()
            self.addCleanup(item.stop)

    def test_submission_recomputes_snapshots_and_requires_employee_lock(self):
        reviews.validate_approval(self.doc)
        self.assertEqual(self.doc.regular_seconds, 8 * 3600)
        self.assertEqual(self.doc.reviewed_by, "manager@example.com")
        self.assertEqual(self.doc.company, self.rows[0].company)
        self.assertEqual(self.doc.visits[0]["check_in_source"], "QR")
        reviews.lock_employee.assert_called_once_with("EMP")

    def test_stale_open_incomplete_or_duplicate_workdays_cannot_be_approved(self):
        self.doc.source_fingerprint = "stale"
        with self.assertRaisesRegex(frappe.ValidationError, "changed"):
            reviews.validate_approval(self.doc)
        self.doc.source_fingerprint = "current"
        self.rows[0].check_out = None
        with self.assertRaisesRegex(frappe.ValidationError, "Close all"):
            reviews.validate_approval(self.doc)
        self.rows[0].check_out = datetime(2026, 10, 20, 16)
        self.employee.custom_site_needs_setup = 1
        with self.assertRaisesRegex(frappe.ValidationError, "pay setup"):
            reviews.validate_approval(self.doc)
        self.employee.custom_site_needs_setup = 0
        self.db.get_value.return_value = "existing"
        with self.assertRaisesRegex(frappe.ValidationError, "already approved"):
            reviews.validate_approval(self.doc)

    def test_exceptions_need_acknowledgement_and_overtime_is_never_silently_discarded(self):
        self.rows[0].unassigned = 1
        with self.assertRaisesRegex(frappe.ValidationError, "Acknowledge"):
            reviews.validate_approval(self.doc)
        self.doc.acknowledge_exceptions, self.doc.reason = 1, "Reviewed assignment"
        self.rows[0].check_out += timedelta(hours=1)
        with self.assertRaisesRegex(frappe.ValidationError, "Approve overtime"):
            reviews.validate_approval(self.doc)
        self.doc.approve_overtime = 1
        reviews.validate_approval(self.doc)
        self.assertEqual(self.doc.overtime_seconds, 3600)

    def test_other_site_access_and_generic_writes_are_denied(self):
        frappe.has_permission.return_value = False
        with self.assertRaises(frappe.PermissionError):
            reviews.validate_approval(self.doc)
        frappe.flags.site_review_write = False
        with self.assertRaises(frappe.PermissionError):
            reviews.require_review_write()

    def test_request_replay_matches_exact_submission_and_never_inserts_again(self):
        details = reviews.calculate(self.rows)
        signature = reviews._digest(["EMP", "2026-10-20", "current", details, False, False, ""])
        self.db.get_value.return_value = frappe._dict(name="APPROVED", submission_hash=signature, docstatus=1)
        with patch.object(reviews, "_selected", return_value=("EMP", "2026-10-20", self.rows)):
            self.assertEqual(reviews.approve_workday("A", "current", "request-1234567890"), {"review": "APPROVED"})
            with self.assertRaisesRegex(frappe.ValidationError, "already used"):
                reviews.approve_workday("A", "current", "request-1234567890", reason="Changed")
        frappe.get_doc.assert_not_called()

    def test_new_visit_invalidates_whole_day_and_cancel_preserves_native_link_checks(self):
        source = SimpleNamespace(employee="EMP", name="A", get_doc_before_save=lambda: None)
        self.db.sql.return_value = ["REVIEW"]
        approved = SimpleNamespace(work_date="2026-10-20", visits=[], flags=frappe._dict(), cancel=Mock())
        frappe.get_doc.return_value = approved
        with patch("construction_core.site_payroll.protect_attendance") as protected:
            reviews.invalidate_session(source)
        protected.assert_called_once_with(source, deleting=False)
        approved.cancel.assert_called_once_with()
        self.assertFalse(approved.flags.get("ignore_links"))
        approved.cancel.side_effect = frappe.LinkExistsError("Final earnings")
        with self.assertRaises(frappe.LinkExistsError):
            reviews._cancel(approved, "Correction")
