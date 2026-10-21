from datetime import datetime, time, timedelta, timezone
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import attendance, attendance_shifts as shifts


class TestAttendanceShifts(TestCase):
    def setUp(self):
        self.previous = None
        self.project = frappe._dict(name="SITE-A", custom_site_shift=None, check_permission=Mock(), save=Mock(),
                                    get_doc_before_save=lambda: self.previous)
        self.employee = frappe._dict(name="EMP-A", default_shift="Employee Shift")
        self.shift = frappe._dict(name="A Shift", start_time=timedelta(hours=8), end_time=timedelta(hours=17),
                                  late_entry_grace_period=15)
        self.new_shift = Mock()
        self.db = Mock()
        self.db.sql.return_value = []
        self.matching = None
        self.created = []
        self.flags = frappe._dict(site_shift_write="previous", site_attendance_write=True)

        def get_value(doctype, filters, fields, **kwargs):
            if doctype == "Shift Type":
                return self.matching if isinstance(filters, dict) else self.shift
            return "EMP-A"

        self.db.get_value.side_effect = get_value

        def get_doc(doctype, name=None, **kwargs):
            if isinstance(doctype, dict):
                self.created.append(doctype)
                return self.new_shift
            return self.project

        def throw(message, exc=frappe.ValidationError, **kwargs):
            raise exc(message)

        for item in [
            patch.object(frappe, "db", self.db), patch.object(frappe, "flags", self.flags),
            patch.object(frappe, "session", frappe._dict(user="manager@example.com")),
            patch.object(frappe, "get_doc", side_effect=get_doc),
            patch.object(frappe, "get_roles", return_value=["Projects Manager"]),
            patch.object(frappe, "has_permission", return_value=True),
            patch.object(frappe, "throw", side_effect=throw),
            patch.object(shifts, "_", side_effect=lambda text: text),
        ]:
            item.start()
            self.addCleanup(item.stop)

    def test_project_plan_is_optional_and_read_permission_is_required(self):
        self.assertEqual(shifts.get_project_shift("SITE-A"), {
            "shift": None, "start_time": None, "end_time": None, "grace_minutes": 15, "can_manage": True,
        })
        self.project.check_permission.assert_called_with("read")
        self.project.check_permission.side_effect = frappe.PermissionError
        with self.assertRaises(frappe.PermissionError):
            shifts.get_project_shift("SITE-A")

    def test_matching_hrms_shift_is_reused_without_editing_it(self):
        self.matching = "Existing Shift"
        result = shifts.set_project_shift("SITE-A", "08:00", "17:00:00", "15")
        self.assertEqual(result["shift"], "Existing Shift")
        self.assertEqual(result["start_time"], "08:00:00")
        self.assertEqual(result["end_time"], "17:00:00")
        self.project.save.assert_called_once_with()
        self.assertFalse(self.created)
        frappe.get_doc.assert_any_call("Project", "SITE-A", for_update=True)
        self.assertEqual(self.flags.site_shift_write, "previous")

    def test_new_definition_is_deterministic_and_never_enables_auto_attendance(self):
        first = shifts.set_project_shift("SITE-A", "08:00", "17:00", 0)
        values = self.created[0]
        self.assertTrue(values["name"].startswith("Site Shift "))
        self.assertEqual(values["late_entry_grace_period"], 0)
        self.assertEqual(values["enable_auto_attendance"], 0)
        self.assertEqual(values["begin_check_in_before_shift_start_time"], 0)
        self.assertEqual(values["allow_check_out_after_shift_end_time"], 0)
        self.new_shift.insert.assert_called_once_with(ignore_permissions=True)
        self.project.custom_site_shift = None
        second = shifts.set_project_shift("SITE-A", "8:00:00", "17:00:00", "0")
        self.assertEqual(first["shift"], second["shift"])

    def test_duplicate_creation_uses_current_existing_definition_and_rejects_modified_names(self):
        self.new_shift.insert.side_effect = frappe.DuplicateEntryError("Shift Type", "duplicate")
        self.assertTrue(shifts.set_project_shift("SITE-A", "08:00", "17:00")["shift"])
        self.db.rollback.assert_called_once_with(save_point="site_shift_creation")
        self.project.custom_site_shift = None
        self.shift.end_time = "18:00:00"
        with self.assertRaisesRegex(frappe.ValidationError, "saved shift has changed"):
            shifts.set_project_shift("SITE-A", "08:00", "17:00")

    def test_only_authorized_project_managers_can_change_plans(self):
        frappe.get_roles.return_value = ["Projects User"]
        with self.assertRaises(frappe.PermissionError):
            shifts.set_project_shift("SITE-A", "08:00", "17:00")
        frappe.get_roles.return_value = ["Projects Manager"]
        frappe.has_permission.return_value = False
        with self.assertRaises(frappe.PermissionError):
            shifts.set_project_shift("SITE-A", "08:00", "17:00")
        self.new_shift.insert.assert_not_called()
        self.project.save.assert_not_called()

    def test_clear_removes_project_override_and_restores_flags_on_failed_save(self):
        self.project.custom_site_shift = "Project Shift"
        self.assertIsNone(shifts.set_project_shift("SITE-A", "", "")["shift"])
        self.assertEqual(self.employee.default_shift, "Employee Shift")
        self.project.save.side_effect = RuntimeError("save failed")
        self.matching = "Existing Shift"
        with self.assertRaisesRegex(RuntimeError, "save failed"):
            shifts.set_project_shift("SITE-A", "08:00", "17:00")
        self.assertEqual(self.flags.site_shift_write, "previous")

    def test_invalid_times_equal_times_and_noninteger_allowances_are_rejected(self):
        invalid = [
            ("", "17:00", 15), ("08:00", None, 15), ("08:00", "08:00", 15),
            ("24:00", "17:00", 15), ("08:75", "17:00", 15), ("08:00:60", "17:00", 15),
            ("08:00", "17:00", -1), ("08:00", "17:00", 1.5),
            ("08:00", "17:00", "nan"), ("08:00", "17:00", "inf"),
            ("08:00", "17:00", True), ("08:00", "17:00", 2 ** 40),
        ]
        for start, end, grace in invalid:
            with self.subTest(start=start, end=end, grace=grace), self.assertRaises(frappe.ValidationError):
                shifts.set_project_shift("SITE-A", start, end, grace)
        self.new_shift.insert.assert_not_called()

    def test_generic_project_saves_cannot_set_or_clear_the_hidden_link(self):
        self.flags.site_shift_write = False
        self.project.custom_site_shift = "Project Shift"
        with self.assertRaises(frappe.PermissionError):
            shifts.protect_project_shift(self.project)
        self.previous = frappe._dict(custom_site_shift="Project Shift")
        shifts.protect_project_shift(self.project)
        self.project.custom_site_shift = None
        with self.assertRaises(frappe.PermissionError):
            shifts.protect_project_shift(self.project)
        with shifts._shift_write():
            shifts.protect_project_shift(self.project)

    def test_project_shift_has_priority_and_employee_default_is_used_without_override(self):
        stamp = datetime(2026, 10, 21, 8, 25)
        self.project.custom_site_shift = "Project Shift"
        result = shifts.snapshot_shift(self.project, self.employee, stamp)
        self.assertEqual(result["planned_shift"], "Project Shift")
        self.assertEqual(result["planned_start"], datetime(2026, 10, 21, 8))
        self.assertEqual(result["planned_end"], datetime(2026, 10, 21, 17))
        self.assertEqual(result["planned_grace_minutes"], 15)
        self.db.get_value.assert_called_with("Shift Type", "Project Shift",
            ["name", "start_time", "end_time", "late_entry_grace_period"], as_dict=True, for_update=True)
        self.project.custom_site_shift = None
        self.assertEqual(shifts.snapshot_shift(self.project, self.employee, stamp)["planned_shift"], "Employee Shift")
        self.employee.default_shift = None
        self.assertIsNone(shifts.snapshot_shift(self.project, self.employee, stamp)["planned_start"])

    def test_overnight_early_morning_and_exact_end_belong_to_previous_start_date(self):
        self.shift.start_time = "22:00:00"
        self.shift.end_time = "06:00:00"
        for stamp in [datetime(2026, 10, 21, 23), datetime(2026, 10, 22, 4), datetime(2026, 10, 22, 6)]:
            with self.subTest(stamp=stamp):
                result = shifts.snapshot_shift(self.project, self.employee, stamp)
                self.assertEqual(result["planned_start"], datetime(2026, 10, 21, 22))
                self.assertEqual(result["planned_end"], datetime(2026, 10, 22, 6))
        result = shifts.snapshot_shift(self.project, self.employee, datetime(2026, 10, 22, 6, 0, 1))
        self.assertEqual(result["planned_start"], datetime(2026, 10, 22, 22))

    def test_day_early_checkin_and_native_time_value_formats(self):
        self.shift.start_time = time(8)
        self.shift.end_time = "17:00:00"
        self.shift.late_entry_grace_period = 0
        result = shifts.snapshot_shift(self.project, self.employee, datetime(2026, 10, 21, 6))
        self.assertEqual(result["planned_start"], datetime(2026, 10, 21, 8))
        self.assertEqual(result["planned_grace_minutes"], 0)
        for invalid in [None, 0, -1, timedelta(days=1), timedelta(seconds=-1), time(8, tzinfo=timezone.utc)]:
            with self.subTest(invalid=invalid), self.assertRaises(frappe.ValidationError):
                shifts._time(invalid)

    def test_checkouts_preserve_snapshot_after_the_shared_shift_definition_changes(self):
        stamp = datetime(2026, 10, 20, 8)
        original = shifts.snapshot_shift(self.project, self.employee, stamp)
        visit = frappe._dict(name="VISIT", employee="EMP-A", check_in=stamp,
            check_out=datetime(2026, 10, 20, 17), original_check_in=stamp, original_check_out=None, **original)
        self.shift.start_time = "09:00:00"
        self.shift.end_time = "18:00:00"
        self.shift.late_entry_grace_period = 30
        with patch.object(attendance, "now_datetime", return_value=datetime(2026, 10, 21)):
            attendance.validate_session(visit)
        for field, value in original.items():
            self.assertEqual(visit[field], value)
        refreshed = shifts.snapshot_shift(self.project, self.employee, stamp)
        self.assertNotEqual(refreshed["planned_start"], visit.planned_start)
