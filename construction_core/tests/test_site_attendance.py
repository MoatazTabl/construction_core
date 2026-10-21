from datetime import datetime, timedelta
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import attendance
from construction_core.construction_core.doctype.attendance_device.attendance_device import AttendanceDevice
from construction_core.construction_core.doctype.site_work_session.site_work_session import SiteWorkSession


class TestSiteAttendance(TestCase):
    def setUp(self):
        def throw(message, exc=frappe.ValidationError, **kwargs):
            raise exc(message)

        self.database = Mock()
        for target in (
            patch.object(frappe, "throw", side_effect=throw),
            patch.object(frappe, "flags", frappe._dict()),
            patch.object(frappe, "db", self.database, create=True),
            patch.object(frappe, "session", frappe._dict(user="worker@example.com")),
            patch.object(attendance, "_", side_effect=lambda message: message),
        ):
            target.start()
            self.addCleanup(target.stop)
        self.project = frappe._dict(name="SITE-A", project_name="Site A", company="Company A",
            custom_attendance_radius=100, status="Open", is_active="Yes", custom_project_employees=[])
        self.employee = frappe._dict(name="EMP-1", employee_name="Worker", company="Company A", custom_site_needs_setup=1)

    def test_trusted_flag_restores_its_previous_value_after_failure(self):
        frappe.flags.site_attendance_write = "prior"
        with self.assertRaises(ValueError):
            with attendance.attendance_write():
                self.assertTrue(frappe.flags.site_attendance_write)
                raise ValueError
        self.assertEqual(frappe.flags.site_attendance_write, "prior")

    def test_generic_api_flags_cannot_bypass_controller_guard(self):
        forged = frappe._dict(flags=frappe._dict(ignore_validate=1, site_attendance_write=1))
        for controller in (SiteWorkSession, AttendanceDevice):
            for method in ("before_validate", "on_trash"):
                with self.subTest(controller=controller, method=method), self.assertRaises(frappe.PermissionError):
                    getattr(controller, method)(forged)
        with attendance.attendance_write():
            SiteWorkSession.before_validate(forged)
            AttendanceDevice.before_validate(forged)

    @patch.object(attendance.time, "time", return_value=1000)
    @patch.object(attendance, "get_site_coordinates", return_value=(0, 0))
    def test_gps_accepts_site_and_radius_boundary(self, coordinates, clock):
        for longitude in (0, 0.0008):
            fix = attendance.gps_position(self.project, 0, longitude, 50, 1000000)
            self.assertEqual(fix["accuracy"], 50)
        with self.assertRaisesRegex(frappe.ValidationError, "outside"):
            attendance.gps_position(self.project, 0, .001, 5, 1000000)

    @patch.object(attendance.time, "time", return_value=1000)
    @patch.object(attendance, "get_site_coordinates", return_value=(0, 0))
    def test_bad_gps_values_and_expired_fixes_are_rejected(self, coordinates, clock):
        for values in ((91, 0, 5, 1000000), (0, 181, 5, 1000000), (0, 0, 51, 1000000),
                       (0, 0, -1, 1000000), ("nan", 0, 5, 1000000), (0, 0, "inf", 1000000),
                       (0, 0, 5, "nan"), (True, 0, 5, 1000000), (0, 0, 5, 900000),
                       (0, 0, 5, 1020000), (None, 0, 5, 1000000)):
            with self.subTest(values=values), self.assertRaises(frappe.ValidationError):
                attendance.gps_position(self.project, *values)

    def session(self, **changes):
        return frappe._dict(name="VISIT-1", employee="EMP-1", check_in="2026-01-01 08:00:00",
            check_out="2026-01-01 16:00:00", original_check_in=None, original_check_out=None, **changes)

    @patch.object(attendance, "now_datetime", return_value=datetime(2026, 1, 2))
    def test_actual_times_are_preserved_and_duration_calculated(self, clock):
        self.database.sql.return_value = []
        doc = self.session()
        with attendance.attendance_write():
            attendance.validate_session(doc)
            self.assertEqual(doc.duration_hours, 8)
            original = doc.original_check_out
            doc.check_out = "2026-01-01 17:00:00"
            attendance.validate_session(doc)
        self.assertEqual(doc.duration_hours, 9)
        self.assertEqual(doc.original_check_out, original)
        self.database.get_value.assert_called_with("Employee", "EMP-1", "name", for_update=True)

    @patch.object(attendance, "now_datetime", return_value=datetime(2026, 1, 2))
    def test_overlap_future_and_reversed_visits_are_rejected(self, clock):
        for changes in ({"check_out": "2026-01-01 07:00:00"}, {"check_in": "2026-01-03 08:00:00"},
                        {"check_out": "2026-01-03 08:00:00"}):
            doc = self.session()
            doc.update(changes)
            with attendance.attendance_write(), self.assertRaises(frappe.ValidationError):
                attendance.validate_session(doc)
        self.database.sql.return_value = [("OTHER-VISIT",)]
        with attendance.attendance_write(), self.assertRaisesRegex(frappe.ValidationError, "overlaps"):
            attendance.validate_session(self.session())

    def test_revoked_browser_and_cross_employee_binding_are_denied(self):
        for device, expected in ((frappe._dict(name="DEVICE", employee="OTHER", status="Active"), "another employee"),
                                 (frappe._dict(name="DEVICE", employee="EMP-1", status="Revoked"), "revoked")):
            self.database.get_value.return_value = device
            with self.subTest(device=device), self.assertRaisesRegex(frappe.PermissionError, expected):
                attendance._check_device(self.employee, "browser-token", bind=True)
        self.database.get_value.side_effect = [None, "ACTIVE-DEVICE"]
        with self.assertRaisesRegex(frappe.PermissionError, "Another browser"):
            attendance._check_device(self.employee, "new-token", bind=True)

    @patch.object(frappe, "get_doc")
    def test_first_browser_is_bound_only_when_requested_and_hash_is_stored(self, get_doc):
        self.database.get_value.return_value = None
        attendance._check_device(self.employee, "secret-browser-token")
        get_doc.assert_not_called()
        attendance._check_device(self.employee, "secret-browser-token", bind=True)
        values = get_doc.call_args.args[0]
        self.assertEqual(values["employee"], "EMP-1")
        self.assertNotIn("secret-browser-token", values.values())
        self.assertEqual(len(values["token_hash"]), 64)
        get_doc.return_value.insert.assert_called_once_with(ignore_permissions=True)

    def test_request_reuse_cannot_change_employee_site_or_action(self):
        for values in ({"employee": "OTHER", "project": "SITE-A", "check_in_source": "QR"},
                       {"employee": "EMP-1", "project": "OTHER", "check_in_source": "QR"},
                       {"employee": "EMP-1", "project": "SITE-A", "check_in_source": "Transfer"}):
            self.database.get_value.return_value = frappe._dict(values)
            with self.subTest(values=values), self.assertRaisesRegex(frappe.ValidationError, "already used"):
                attendance._replayed_request(self.employee, self.project, "a" * 32, "IN")

    def workflow(self, *, opened=None, replay=False):
        patches = {
            "resolve_site_token": self.project, "_employee_for_project": self.employee,
            "_locked_project": self.project,
            "_device_token": "browser-token", "_replayed_request": replay,
            "gps_position": {"latitude": 0, "longitude": 0, "accuracy": 5},
            "_check_device": None, "_status": {"saved": True},
            "now_datetime": datetime(2026, 1, 1, 12),
        }
        mocks = {}
        for name, result in patches.items():
            item = patch.object(attendance, name, return_value=result)
            mocks[name] = item.start()
            self.addCleanup(item.stop)
        self.database.get_value.return_value = opened
        return mocks

    @patch.object(frappe, "get_doc")
    def test_project_current_company_is_locked_and_rechecked(self, get_doc):
        get_doc.return_value = self.project
        self.assertIs(attendance._locked_project(self.project, self.employee), self.project)
        get_doc.assert_called_once_with("Project", "SITE-A", for_update=True)
        get_doc.return_value = frappe._dict(company="Company B")
        with self.assertRaisesRegex(frappe.ValidationError, "company changed"):
            attendance._locked_project(self.project, self.employee)

    @patch.object(frappe, "get_doc")
    def test_new_sessions_use_current_locked_project_details(self, get_doc):
        current = frappe._dict(name="SITE-A", project_name="Updated site", company="Company A",
            custom_project_employees=[frappe._dict(employee="EMP-1")])
        get_doc.side_effect = [current, "new-session"]
        self.assertEqual(attendance._new_session(self.project, self.employee, datetime(2026, 1, 1), {}, "a" * 32, "QR"),
                         "new-session")
        values = get_doc.call_args.args[0]
        self.assertEqual(values["project_name"], "Updated site")
        self.assertEqual(values["unassigned"], 0)

    def test_retry_replays_without_fresh_gps_or_another_write(self):
        mocks = self.workflow(replay=datetime(2026, 1, 1, 8))
        result = attendance.record_attendance("site-token", "IN", "a" * 32, 0, 0, 5, 0)
        self.assertEqual(result, {"saved": True, "saved_at": "2026-01-01 08:00:00"})
        mocks["gps_position"].assert_not_called()
        mocks["_check_device"].assert_called_once_with(self.employee, "browser-token", require_bound=True)

    @patch.object(attendance, "_record_attendance")
    def test_deadlock_retries_the_whole_operation_with_the_same_request_id(self, record):
        record.side_effect = [frappe.QueryDeadlockError(), {"saved_at": "2026-01-01 08:00:00"}]
        args = ("site-token", "IN", "a" * 32, 0, 0, 5, 1000000)
        self.assertEqual(attendance.record_attendance(*args), {"saved_at": "2026-01-01 08:00:00"})
        self.assertEqual(record.call_count, 2)
        self.assertEqual(record.call_args_list[0], record.call_args_list[1])
        self.database.rollback.assert_called_once_with()

    @patch.object(attendance, "_record_attendance", side_effect=frappe.QueryDeadlockError)
    def test_repeated_deadlocks_stop_with_a_clear_retry_message(self, record):
        with self.assertRaisesRegex(frappe.ValidationError, "Attendance is busy"):
            attendance.record_attendance("site-token", "IN", "a" * 32, 0, 0, 5, 1000000)
        self.assertEqual(record.call_count, 3)
        self.assertEqual(self.database.rollback.call_count, 3)

    @patch.object(attendance, "_new_session")
    @patch.object(frappe, "get_doc")
    def test_transfer_closes_then_opens_with_identical_server_time(self, get_doc, new_session):
        self.workflow(opened="VISIT-OLD")
        operations = []
        old = frappe._dict(project="SITE-OLD", save=Mock(side_effect=lambda **kw: operations.append("close")))
        new_session.return_value.insert.side_effect = lambda **kw: operations.append("open")
        get_doc.return_value = old
        attendance.record_attendance("site-token", "TRANSFER", "a" * 32, 0, 0, 5, 1000000)
        self.assertEqual(operations, ["close", "open"])
        self.assertEqual(old.check_out, new_session.call_args.args[2])
        self.assertEqual(old.check_out_source, "Transfer")
        self.assertIsNone(old.check_out_latitude)
        self.assertEqual(new_session.call_args.args[-1], "Transfer")

    @patch.object(attendance, "_new_session")
    def test_new_checkin_returns_its_server_timestamp(self, new_session):
        self.workflow()
        result = attendance.record_attendance("site-token", "IN", "a" * 32, 0, 0, 5, 1000000)
        self.assertEqual(result["saved_at"], "2026-01-01 12:00:00")

    @patch.object(frappe, "get_doc")
    def test_checkout_returns_its_server_timestamp(self, get_doc):
        self.workflow(opened="VISIT-OLD")
        get_doc.return_value = frappe._dict(project="SITE-A", save=Mock())
        result = attendance.record_attendance("site-token", "OUT", "a" * 32, 0, 0, 5, 1000000)
        self.assertEqual(result["saved_at"], "2026-01-01 12:00:00")

    def test_replay_reads_the_original_stored_timestamp(self):
        self.database.get_value.return_value = frappe._dict(employee="EMP-1", project="SITE-A",
            check_in_source="QR", check_in=datetime(2026, 1, 1, 8))
        self.assertEqual(attendance._replayed_request(self.employee, self.project, "a" * 32, "IN"),
                         datetime(2026, 1, 1, 8))

    @patch.object(frappe, "get_doc")
    def test_wrong_site_checkout_and_double_checkin_are_rejected(self, get_doc):
        self.workflow(opened="VISIT-OLD")
        get_doc.return_value = frappe._dict(project="OTHER")
        for action in ("OUT", "IN"):
            with self.subTest(action=action), self.assertRaises(frappe.ValidationError):
                attendance.record_attendance("site-token", action, "a" * 32, 0, 0, 5, 1000000)

    def test_session_read_requires_native_project_read(self):
        with patch.object(frappe, "has_permission", return_value=False) as permission:
            self.assertFalse(attendance.session_has_permission(frappe._dict(project="SITE-A"), "worker@example.com"))
            permission.assert_called_once_with("Project", "read", doc="SITE-A", user="worker@example.com")
        with patch.object(attendance, "permitted_projects", return_value=[]):
            self.assertEqual(attendance.session_query_conditions("worker@example.com"), "1=0")

    @patch.object(frappe, "get_doc")
    @patch.object(attendance, "now_datetime", return_value=datetime(2026, 1, 1))
    def test_device_reset_preserves_a_revoked_tombstone(self, clock, get_doc):
        frappe.session.user = "Administrator"
        self.database.sql.return_value = ["DEVICE-OLD"]
        profile = frappe._dict(check_permission=Mock())
        device = frappe._dict(save=Mock())
        get_doc.side_effect = [profile, device]
        attendance.reset_device("EMP-1", "New phone")
        self.assertEqual(device.status, "Revoked")
        self.assertEqual(device.reset_reason, "New phone")
        self.assertEqual(device.revoked_by, "Administrator")
        profile.check_permission.assert_called_once_with("write")
        device.save.assert_called_once_with(ignore_permissions=True)
