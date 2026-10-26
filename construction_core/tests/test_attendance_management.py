from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import attendance_management as management


class TestAttendanceManagement(TestCase):
    def setUp(self):
        self.now = datetime(2026, 10, 21, 18)
        self.project = frappe._dict(name="SITE-A", company="Company A", project_name="Site A",
                                    check_permission=Mock(), custom_project_employees=[])
        self.employee = frappe._dict(name="EMP-A", employee_name="Worker", company="Company A",
                                     status="Active", custom_site_needs_setup=0)
        self.session = frappe._dict(user="manager@example.com")
        self.db = Mock()
        self.db.sql.return_value = []
        self.db.get_value.return_value = None
        self.db.exists.return_value = True
        self.flags = frappe._dict(site_attendance_write="previous")
        self.documents = {}
        self.new_session = self.visit("NEW", "EMP-A")

        def get_doc(doctype, name, **kwargs):
            if doctype == "Project":
                return self.project
            if doctype == "Employee":
                return self.employee
            return self.documents[name]

        def throw(message, exc=frappe.ValidationError, **kwargs):
            raise exc(message)

        for item in [
            patch.object(frappe, "db", self.db),
            patch.object(frappe, "session", self.session),
            patch.object(frappe, "flags", self.flags),
            patch.object(frappe, "get_doc", side_effect=get_doc),
            patch.object(frappe, "throw", side_effect=throw),
            patch.object(frappe, "has_permission", return_value=True),
            patch.object(frappe, "get_roles", return_value=["Projects Manager"]),
            patch.object(management, "_", side_effect=lambda text: text),
            patch.object(management, "now_datetime", return_value=self.now),
            patch.object(management, "today", return_value="2026-10-21"),
            patch.object(management, "lock_employee"),
            patch.object(management, "permitted_projects", return_value=["SITE-A", "SITE-B"]),
            patch.object(management, "validate_session"),
            patch.object(management, "_new_session", return_value=self.new_session),
        ]:
            item.start()
            self.addCleanup(item.stop)

    def visit(self, name, employee, **values):
        return frappe._dict({
            "name": name, "employee": employee, "employee_name": "Worker", "project": "SITE-A",
            "check_in": self.now - timedelta(hours=8), "check_out": None,
            "modified_by": self.session.user if hasattr(self, "session") else "manager@example.com",
            "check_in_source": "QR", "check_out_source": "", "reason": "",
            "save": Mock(), "insert": Mock(), **values,
        })

    def prepare_visits(self, *visits):
        self.documents = {doc.name: doc for doc in visits}
        self.db.get_values.return_value = [frappe._dict(name=doc.name, employee=doc.employee) for doc in visits]

    def test_worker_or_guest_cannot_read_employer_attendance(self):
        self.session.user = "Guest"
        with self.assertRaises(frappe.PermissionError):
            management.get_visits()
        self.session.user = "worker@example.com"
        frappe.has_permission.return_value = False
        with self.assertRaises(frappe.PermissionError):
            management.get_visits()
        self.db.sql.assert_not_called()

    def test_history_is_project_scoped_paginated_and_uses_overlap_dates(self):
        row = self.visit("VISIT-A", "EMP-A", check_out=self.now)
        self.db.sql.side_effect = [[frappe._dict(total=45)], [frappe._dict(present_count=3)], [row], ["VISIT-A"]]
        result = management.get_visits(from_date="2026-10-20", to_date="2026-10-21",
                                       employee="EMP-A", open_only=1, needs_review=1, start=20, page_length=500)
        self.assertEqual(result["total"], 45)
        self.assertEqual(result["present_count"], 3)
        self.assertTrue(result["can_manage"])
        self.assertEqual(result["rows"][0]["name"], "VISIT-A")
        self.assertTrue(result["rows"][0]["approved"])
        query, values = self.db.sql.call_args_list[2].args
        self.assertIn("project in %(projects)s", query)
        self.assertIn("check_out >= %(beginning)s or check_out is null", query)
        self.assertIn("employee = %(employee)s", query)
        self.assertIn("needs_review = 1", query)
        self.assertNotIn("custom_project_employees", query)
        self.assertEqual(values["ending"], datetime(2026, 10, 22))
        self.assertEqual(values["beginning"], datetime(2026, 10, 20))
        self.assertEqual(values["projects"], ("SITE-A", "SITE-B"))
        self.assertEqual(values["page_length"], 100)
        self.assertEqual(values["start"], 20)
        present_query = self.db.sql.call_args_list[1].args[0]
        self.assertIn("check_out is null", present_query)
        self.assertNotIn("beginning", present_query)
        self.assertNotIn("needs_review", present_query)

    def test_foreign_project_and_bad_dates_never_query_visits(self):
        for values in [{"project": "SITE-SECRET"}, {"from_date": "2026-10-22", "to_date": "2026-10-21"},
                       {"from_date": "bad"}]:
            with self.subTest(values=values), self.assertRaises((frappe.ValidationError, frappe.PermissionError)):
                management.get_visits(**values)
        self.db.sql.assert_not_called()
        management.permitted_projects.return_value = []
        self.assertEqual(management.get_visits(), {"rows": [], "total": 0, "present_count": 0, "can_manage": False})

    def test_project_reader_can_view_but_cannot_correct(self):
        frappe.get_roles.return_value = ["Projects User"]
        self.db.sql.side_effect = [[frappe._dict(total=0)], [frappe._dict(present_count=0)], []]
        self.assertFalse(management.get_visits()["can_manage"])
        with self.assertRaises(frappe.PermissionError):
            management.end_sessions(["A"], "Forgot checkout")
        self.db.get_values.assert_not_called()

    def test_bulk_closure_locks_employees_sorted_before_current_session_reads(self):
        one, two = self.visit("B", "EMP-B"), self.visit("A", "EMP-A")
        self.prepare_visits(one, two)
        events = []
        management.lock_employee.side_effect = lambda name: events.append(("lock", name))
        original = frappe.get_doc.side_effect
        frappe.get_doc.side_effect = lambda doctype, name, **kwargs: (
            events.append(("read", name)) or original(doctype, name, **kwargs)
        )
        result = management.end_sessions('["B", "A", "A"]', " Forgot checkout ")
        self.assertEqual(events[:2], [("lock", "EMP-A"), ("lock", "EMP-B")])
        self.assertEqual(events[2:4], [("read", "A"), ("read", "B")])
        self.assertEqual(result["updated"], 2)
        for doc in [one, two]:
            self.assertEqual(doc.check_out, self.now)
            self.assertEqual(doc.check_out_source, "Employer Entry")
            self.assertEqual(doc.reason, "Forgot checkout")
            doc.save.assert_called_once_with(ignore_permissions=True)
        self.assertEqual(self.flags.site_attendance_write, "previous")

    def test_all_bulk_visits_are_validated_before_any_are_saved(self):
        one, two = self.visit("A", "EMP-A"), self.visit("B", "EMP-B")
        self.prepare_visits(one, two)
        management.validate_session.side_effect = [None, frappe.ValidationError("overlap")]
        with self.assertRaisesRegex(frappe.ValidationError, "overlap"):
            management.end_sessions(["A", "B"], "Correction", "2026-10-21 17:00:00")
        one.save.assert_not_called()
        two.save.assert_not_called()
        self.assertEqual(self.flags.site_attendance_write, "previous")

    def test_bulk_retries_preserve_recorded_time_and_reject_conflicting_closures(self):
        recorded = self.now - timedelta(minutes=10)
        doc = self.visit("A", "EMP-A", check_out=recorded, reason="Forgot checkout", check_out_source="Employer Entry")
        self.prepare_visits(doc)
        result = management.end_sessions(["A"], "Forgot checkout")
        self.assertEqual(result["updated"], 0)
        self.assertEqual(result["already_closed"], 1)
        self.assertIsNone(result["check_out"])
        self.assertEqual(doc.check_out, recorded)
        doc.save.assert_not_called()
        with self.assertRaisesRegex(frappe.ValidationError, "already checked out"):
            management.end_sessions(["A"], "Different reason")
        with self.assertRaisesRegex(frappe.ValidationError, "already checked out"):
            management.end_sessions(["A"], "Forgot checkout", str(self.now))

    def test_bulk_input_future_time_missing_rows_and_project_write_are_guarded(self):
        for names in [[], {}, "invalid-json", [None], ["A"] * 101]:
            with self.subTest(names=names), self.assertRaises(frappe.ValidationError):
                management.end_sessions(names, "Correction")
        with self.assertRaises(frappe.ValidationError):
            management.end_sessions(["A"], "")
        with self.assertRaisesRegex(frappe.ValidationError, "future"):
            management.end_sessions(["A"], "Correction", "2026-10-22 12:00:00")
        self.db.get_values.return_value = []
        with self.assertRaisesRegex(frappe.ValidationError, "no longer exist"):
            management.end_sessions(["A"], "Correction")
        doc = self.visit("A", "EMP-A")
        self.prepare_visits(doc)
        self.project.check_permission.side_effect = frappe.PermissionError
        with self.assertRaises(frappe.PermissionError):
            management.end_sessions(["A"], "Correction")
        doc.save.assert_not_called()

    def add_missed(self, **changes):
        return management.add_missed_attendance(**{
            "employee": "EMP-A", "project": "SITE-A", "check_in": "2026-10-20 08:00:00",
            "check_out": "2026-10-20 17:00:00", "reason": "Phone unavailable",
            "request_id": "manual-request-0001", **changes,
        })

    def test_manual_entry_uses_shared_visit_builder_and_employer_source_without_gps(self):
        result = self.add_missed()
        self.assertEqual(result["name"], "NEW")
        management.lock_employee.assert_called_once_with("EMP-A")
        frappe.get_doc.assert_any_call("Employee", "EMP-A", for_update=True)
        management._new_session.assert_called_once_with(self.project, self.employee,
            datetime(2026, 10, 20, 8), {}, "manual-request-0001", "Employer Entry")
        self.assertEqual(self.new_session.check_out, datetime(2026, 10, 20, 17))
        self.assertEqual(self.new_session.reason, "Phone unavailable")
        self.new_session.insert.assert_called_once_with(ignore_permissions=True)
        self.project.check_permission.assert_any_call("read")
        self.project.check_permission.assert_any_call("write")

    def test_manual_entry_rejects_inactive_foreign_workers_invalid_times_and_ids(self):
        for field, value in [("status", "Inactive"), ("company", "Company B")]:
            before = self.employee[field]
            self.employee[field] = value
            with self.assertRaisesRegex(frappe.ValidationError, "active employee"):
                self.add_missed()
            self.employee[field] = before
        for values in [{"check_in": "2026-10-20 18:00:00"}, {"check_out": "2026-10-22 08:00:00"},
                       {"check_in": "bad"}, {"check_out": "2026-10-20T17:00:00+02:00"},
                       {"request_id": "short"}]:
            with self.subTest(values=values), self.assertRaises(frappe.ValidationError):
                self.add_missed(**values)
        self.new_session.insert.assert_not_called()

    def test_manual_replay_checks_identity_times_reason_and_source(self):
        existing = self.visit("EXISTING", "EMP-A", check_in=datetime(2026, 10, 20, 8),
                              check_out=datetime(2026, 10, 20, 17), reason="Phone unavailable",
                              check_in_source="Employer Entry")
        self.documents[existing.name] = existing
        self.db.get_value.return_value = existing.name
        self.assertEqual(self.add_missed()["name"], existing.name)
        self.new_session.insert.assert_not_called()
        for field, value in [("employee", "EMP-B"), ("project", "SITE-B"), ("check_in_source", "QR"),
                             ("reason", "Other"), ("check_out", datetime(2026, 10, 20, 18))]:
            before = existing[field]
            existing[field] = value
            with self.assertRaisesRegex(frappe.ValidationError, "already used"):
                self.add_missed()
            existing[field] = before

    def test_employee_search_only_exposes_identity_in_permitted_project_companies(self):
        self.db.sql.side_effect = [["Company A"], [["EMP-A", "Worker"]]]
        result = management.search_employees("Employee", "Worker", "name", 0, 10,
                                              {"project": "SITE-A", "active_only": 1})
        self.assertEqual(result, [["EMP-A", "Worker"]])
        query, values = self.db.sql.call_args.args
        self.assertIn("select name, employee_name", query)
        self.assertIn("company in %(companies)s", query)
        self.assertIn("status = 'Active'", query)
        self.assertNotIn("salary", query)
        self.assertEqual(values["companies"], ("Company A",))
        with self.assertRaises(frappe.PermissionError):
            management.search_employees("Employee", "", "name", 0, 10, {"project": "SITE-SECRET"})
