from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import site_qr
from construction_core.overrides import employee


class TestEmployeeAttendanceSetup(TestCase):
    def setUp(self):
        def throw(message, exc=frappe.ValidationError, **kwargs):
            raise exc(message)

        self.database = Mock()
        self.flags = frappe._dict()
        self.session = frappe._dict(user="manager@example.com")
        self.doc = frappe._dict(name="EMP-1", custom_qr_registered=1, custom_site_needs_setup=1,
            custom_site_pay_type="Daily", custom_site_base_rate=100, custom_site_overtime_multiplier=1.5,
            is_new=Mock(return_value=False), check_permission=Mock(), save=Mock())
        for target in (
            patch.object(frappe, "throw", side_effect=throw),
            patch.object(frappe, "flags", self.flags),
            patch.object(frappe, "db", self.database),
            patch.object(frappe, "session", self.session),
            patch.object(frappe, "get_doc", return_value=self.doc),
            patch.object(employee, "_", side_effect=lambda message: message),
        ):
            target.start()
            self.addCleanup(target.stop)

    def test_generic_updates_cannot_clear_either_trust_marker(self):
        self.database.get_value.return_value = frappe._dict(custom_qr_registered=1, custom_site_needs_setup=1)
        for field in ("custom_qr_registered", "custom_site_needs_setup"):
            original = self.doc[field]
            self.doc[field] = 0
            with self.subTest(field=field), self.assertRaises(frappe.PermissionError):
                employee.protect_attendance_setup_flags(self.doc)
            self.doc[field] = original

    def test_ordinary_edits_preserve_saved_markers_and_new_profiles_cannot_set_them(self):
        self.database.get_value.return_value = frappe._dict(custom_qr_registered=1, custom_site_needs_setup=1)
        employee.protect_attendance_setup_flags(self.doc)
        self.doc.is_new.return_value = True
        with self.assertRaises(frappe.PermissionError):
            employee.protect_attendance_setup_flags(self.doc)
        self.doc.custom_qr_registered = self.doc.custom_site_needs_setup = 0
        employee.protect_attendance_setup_flags(self.doc)

    def test_only_trusted_registration_or_attendance_scope_can_change_markers(self):
        self.database.get_value.return_value = frappe._dict(custom_qr_registered=1, custom_site_needs_setup=1)
        self.doc.custom_site_needs_setup = 0
        for flag in ("site_registration_write", "site_attendance_write"):
            self.flags[flag] = True
            employee.protect_attendance_setup_flags(self.doc)
            self.flags[flag] = False

    @patch.object(frappe, "get_roles", return_value=["HR User", "Projects Manager"])
    def test_confirm_requires_an_employee_manager_role_and_write_permission(self, roles):
        with self.assertRaises(frappe.PermissionError):
            employee.confirm_employee_setup("EMP-1")
        self.doc.save.assert_not_called()
        roles.return_value = ["HR Manager"]
        self.doc.check_permission.side_effect = frappe.PermissionError
        with self.assertRaises(frappe.PermissionError):
            employee.confirm_employee_setup("EMP-1")
        self.doc.save.assert_not_called()

    @patch.object(frappe, "get_roles", return_value=["HR Manager"])
    def test_confirm_requires_complete_valid_pay_configuration(self, roles):
        for changes in ({"custom_site_pay_type": ""}, {"custom_site_base_rate": 0},
                        {"custom_site_base_rate": "nan"}, {"custom_site_pay_type": "Weekly"},
                        {"custom_site_overtime_multiplier": 0}):
            original = {field: self.doc[field] for field in changes}
            self.doc.update(changes)
            with self.subTest(changes=changes), self.assertRaises(frappe.ValidationError):
                employee.confirm_employee_setup("EMP-1")
            self.doc.update(original)
        self.doc.save.assert_not_called()
        self.assertEqual(self.doc.custom_site_needs_setup, 1)

    @patch.object(frappe, "get_roles")
    def test_hr_and_system_managers_confirm_through_the_trusted_scope(self, roles):
        for user, user_roles in (("hr@example.com", ["HR Manager"]),
                                 ("system@example.com", ["System Manager"]),
                                 ("Administrator", ["Administrator", "System Manager"])):
            roles.return_value = user_roles
            self.session.user = user
            self.doc.custom_site_needs_setup = 1
            self.doc.save.side_effect = lambda: self.assertTrue(self.flags.site_attendance_write)
            self.assertEqual(employee.confirm_employee_setup("EMP-1"), {"employee": "EMP-1"})
            self.assertEqual(self.doc.custom_site_needs_setup, 0)
            self.assertIsNone(self.flags.site_attendance_write)
        frappe.get_doc.assert_called_with("Employee", "EMP-1", for_update=True)

    def test_qr_employees_cannot_calculate_salary_before_review_and_pay_setup(self):
        for changes in ({"custom_site_needs_setup": 1},
                        {"custom_site_needs_setup": 0, "custom_site_pay_type": ""},
                        {"custom_site_needs_setup": 0, "custom_site_base_rate": 0},
                        {"custom_site_needs_setup": 0, "custom_site_overtime_multiplier": .5}):
            original = {field: self.doc[field] for field in changes}
            self.doc.update(changes)
            with self.subTest(changes=changes), self.assertRaises(frappe.ValidationError):
                employee.assert_salary_ready("EMP-1")
            self.doc.update(original)
        self.doc.custom_site_needs_setup = 0
        employee.assert_salary_ready("EMP-1")

    def test_existing_non_qr_payroll_is_unchanged_and_empty_salary_employee_is_ignored(self):
        self.doc.custom_qr_registered = 0
        self.doc.custom_site_pay_type = ""
        self.doc.custom_site_base_rate = 0
        employee.assert_salary_ready("EMP-1")
        with patch.object(employee, "assert_salary_ready") as salary_ready:
            employee.guard_salary_setup(frappe._dict())
            salary_ready.assert_not_called()
            employee.guard_salary_setup(frappe._dict(employee="EMP-1"))
            salary_ready.assert_called_once_with("EMP-1")

    def test_new_or_unchanged_project_company_keeps_attendance_history(self):
        for previous in (None, frappe._dict(company="Company A")):
            project = frappe._dict(name="SITE-A", company="Company A",
                get_doc_before_save=Mock(return_value=previous))
            site_qr.protect_attendance_company(project)
        self.database.get_value.assert_not_called()

    def test_project_company_can_change_before_any_attendance_exists(self):
        self.database.get_value.return_value = None
        project = frappe._dict(name="SITE-A", company="Company B",
            get_doc_before_save=Mock(return_value=frappe._dict(company="Company A")))
        site_qr.protect_attendance_company(project)
        self.database.get_value.assert_called_once_with("Site Work Session", {"project": "SITE-A"},
                                                       "name", for_update=True)

    @patch.object(site_qr, "_", side_effect=lambda message: message)
    def test_historical_attendance_blocks_project_company_change(self, translate):
        self.database.get_value.return_value = "VISIT-1"
        project = frappe._dict(name="SITE-A", company="Company B",
            get_doc_before_save=Mock(return_value=frappe._dict(company="Company A")))
        with self.assertRaisesRegex(frappe.ValidationError, "cannot change company"):
            site_qr.protect_attendance_company(project)
