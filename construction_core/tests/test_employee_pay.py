from unittest import TestCase
from unittest.mock import Mock, patch

import frappe
from frappe.model.document import Document

from construction_core.overrides import employee, project


class TestEmployeePay(TestCase):
    def setUp(self):
        def throw(message, exc=frappe.ValidationError, **kwargs):
            raise exc(message)

        for item in (
            patch.object(frappe, "throw", side_effect=throw),
            patch.object(employee, "_", side_effect=lambda text: text),
            patch.object(project, "_", side_effect=lambda text: text),
        ):
            item.start()
            self.addCleanup(item.stop)

    def test_unconfigured_employees_are_not_changed(self):
        for values in ({}, {"custom_site_pay_type": "", "custom_site_base_rate": 0,
                            "custom_site_overtime_multiplier": 0}):
            doc = frappe._dict(values)
            employee.validate_site_pay(doc)
            self.assertEqual(doc, values)

    def test_new_employees_cannot_disable_standard_user_creation(self):
        from erpnext.setup.doctype.employee.employee import Employee

        doc = frappe._dict(name="NEW-EMP", create_user_automatically=0, personal_email="worker@example.com",
                           create_user_permission=1)
        doc.validate_auto_user_creation = lambda: Employee.validate_auto_user_creation(doc)
        with patch("erpnext.setup.doctype.employee.employee.create_user") as create_user:
            employee.enable_employee_user_creation(doc)
            Employee.after_insert(doc)
        self.assertEqual(doc.create_user_automatically, 1)
        create_user.assert_called_once_with(employee="NEW-EMP", email="worker@example.com", create_user_permission=1)

    def test_disabled_flag_cannot_bypass_standard_email_requirement(self):
        from erpnext.setup.doctype.employee.employee import Employee

        doc = frappe._dict(create_user_automatically=0)
        doc.validate_auto_user_creation = lambda: Employee.validate_auto_user_creation(doc)
        with patch("erpnext.setup.doctype.employee.employee._", side_effect=lambda text: text), \
                patch.object(frappe, "throw", side_effect=frappe.MandatoryError):
            with self.assertRaises(frappe.MandatoryError):
                employee.enable_employee_user_creation(doc)

    def test_existing_user_link_does_not_create_another_user(self):
        from erpnext.setup.doctype.employee.employee import Employee

        doc = frappe._dict(create_user_automatically=0, user_id="worker@example.com",
                           personal_email="worker@example.com")
        doc.validate_auto_user_creation = lambda: Employee.validate_auto_user_creation(doc)
        with patch("erpnext.setup.doctype.employee.employee.create_user") as create_user:
            employee.enable_employee_user_creation(doc)
            Employee.after_insert(doc)
        self.assertEqual(doc.user_id, "worker@example.com")
        create_user.assert_not_called()

    @patch("frappe.model.document._", side_effect=lambda text: text)
    def test_certificate_dates_allow_history_and_reject_expiry_before_issue(self, translate):
        cases = (
            ("2024-01-01", "2025-01-01", False),
            ("2026-10-21", "2026-10-21", False),
            ("2026-10-21", "2027-10-21", False),
            ("2026-10-21", "2026-10-20", True),
        )
        for issue, expiry, invalid in cases:
            with self.subTest(issue=issue, expiry=expiry):
                row = frappe._dict(issue_date=issue, expiry_date=expiry, idx=1,
                                   parentfield="custom_worker_certificates", meta=frappe._dict(
                                       istable=1, get_label=lambda field: field.replace("_", " ").title()))
                row.validate_from_to_dates = lambda start, end: Document.validate_from_to_dates(row, start, end)
                doc = frappe._dict(custom_worker_certificates=[row])
                if invalid:
                    with self.assertRaisesRegex(frappe.ValidationError, "Expiry Date"):
                        employee.validate_worker_certificates(doc)
                else:
                    employee.validate_worker_certificates(doc)

    def test_certificates_are_optional_for_existing_employees(self):
        for values in ({}, {"custom_worker_certificates": []}):
            doc = frappe._dict(values)
            employee.validate_worker_certificates(doc)
            self.assertEqual(doc, values)

    def test_certificates_sort_earliest_first_preserving_row_identity_and_equal_date_order(self):
        from datetime import date

        rows = [frappe._dict(name=name, expiry_date=expiry, idx=i, validate_from_to_dates=Mock())
                for i, (name, expiry) in enumerate((
                    ("LATER", "2027-02-01"), ("EARLY", date(2026, 11, 1)),
                    ("EXPIRED", "2025-01-01"), ("TIED", "2026-11-01"), ("BLANK", None)), 1)]
        doc = frappe._dict(custom_worker_certificates=rows)
        employee.validate_worker_certificates(doc)
        self.assertEqual([row.name for row in rows], ["EXPIRED", "EARLY", "TIED", "LATER", "BLANK"])
        self.assertEqual([row.idx for row in rows], [1, 2, 3, 4, 5])
        for row in rows:
            row.validate_from_to_dates.assert_called_once_with("issue_date", "expiry_date")

    def test_all_pay_types_accept_positive_rates_and_multiplier_of_one_or_more(self):
        for pay_type in ("Hourly", "Daily", "Monthly"):
            for multiplier in (1, 1.5, 2):
                doc = frappe._dict(custom_site_pay_type=pay_type, custom_site_base_rate=12.50,
                                   custom_site_overtime_multiplier=multiplier)
                employee.validate_site_pay(doc)

    def test_partial_invalid_and_nonfinite_pay_settings_are_rejected(self):
        valid = dict(custom_site_pay_type="Daily", custom_site_base_rate=100,
                     custom_site_overtime_multiplier=1.5)
        cases = {
            "custom_site_pay_type": (None, "", "Weekly"),
            "custom_site_base_rate": (None, 0, -1, "bad", "nan", "inf", "-inf"),
            "custom_site_overtime_multiplier": (None, 0, .99, -1, "bad", "nan", "inf"),
        }
        for field, values in cases.items():
            for value in values:
                with self.subTest(field=field, value=value), self.assertRaises(frappe.ValidationError):
                    employee.validate_site_pay(frappe._dict({**valid, field: value}))

    def crew_project(self, rows, previous=None, **values):
        return frappe._dict({
            "company": "Company A", "status": "Open", "is_active": "Yes",
            "custom_project_employees": [frappe._dict(name=name, employee=emp) for name, emp in rows],
            "get_doc_before_save": Mock(return_value=previous), **values,
        })

    def worker(self, **values):
        return frappe._dict({
            "company": "Company A", "status": "Active", "employee_name": "Worker",
            "check_permission": Mock(), **values,
        })

    @patch.object(frappe, "get_doc")
    def test_active_worker_can_be_assigned_to_multiple_sites(self, get_doc):
        worker = self.worker()
        get_doc.return_value = worker
        for name in ("SITE-A", "SITE-B"):
            doc = self.crew_project([("NEW-1", "EMP-1")], name=name)
            project.validate_project_employees(doc)
            self.assertEqual(doc.custom_project_employees[0].employee_name, "Worker")
        self.assertEqual(worker.check_permission.call_count, 2)
        worker.check_permission.assert_called_with("select")

    @patch.object(frappe, "get_doc")
    def test_invalid_worker_or_selection_permission_is_rejected(self, get_doc):
        doc = self.crew_project([("NEW-1", "EMP-1")])
        for values in ({"status": "Inactive"}, {"company": "Company B"}):
            get_doc.return_value = self.worker(**values)
            with self.subTest(values=values), self.assertRaises(frappe.ValidationError):
                project.validate_project_employees(doc)
        get_doc.return_value = self.worker(check_permission=Mock(side_effect=frappe.PermissionError))
        with self.assertRaises(frappe.PermissionError):
            project.validate_project_employees(doc)

    @patch.object(frappe, "get_doc")
    def test_new_and_additional_duplicate_assignments_are_rejected(self, get_doc):
        previous = self.crew_project([("OLD-1", "EMP-1")])
        for old in (None, previous):
            doc = self.crew_project([("OLD-1", "EMP-1"), ("NEW-1", "EMP-1")], previous=old)
            with self.assertRaisesRegex(frappe.ValidationError, "already assigned"):
                project.validate_project_employees(doc)
        get_doc.assert_not_called()

    @patch.object(frappe, "get_doc")
    def test_unchanged_historical_rows_and_removal_do_not_revalidate_workers(self, get_doc):
        # Includes historical duplicates and inactive workers on a completed site.
        previous = self.crew_project([("OLD-1", "EMP-1"), ("OLD-2", "EMP-1")])
        for rows in ([("OLD-2", "EMP-1"), ("OLD-1", "EMP-1")], [("OLD-1", "EMP-1")], []):
            doc = self.crew_project(rows, previous=previous, status="Completed", is_active="No")
            project.validate_project_employees(doc)
        get_doc.assert_not_called()

    @patch.object(frappe, "get_doc")
    def test_replacing_employee_or_changing_company_revalidates_assignment(self, get_doc):
        previous = self.crew_project([("OLD-1", "EMP-1")])
        get_doc.return_value = self.worker(status="Inactive")
        changed = self.crew_project([("OLD-1", "EMP-2")], previous=previous)
        with self.assertRaises(frappe.ValidationError):
            project.validate_project_employees(changed)
        get_doc.assert_called_once_with("Employee", "EMP-2")
        get_doc.return_value = self.worker()
        changed = self.crew_project([("OLD-1", "EMP-1")], previous=previous, company="Company B")
        with self.assertRaises(frappe.ValidationError):
            project.validate_project_employees(changed)

    @patch.object(frappe, "get_doc")
    def test_new_assignments_require_an_active_open_project(self, get_doc):
        for values in ({"status": "Completed"}, {"status": "Cancelled"}, {"is_active": "No"}):
            doc = self.crew_project([("NEW-1", "EMP-1")], **values)
            with self.subTest(values=values), self.assertRaises(frappe.ValidationError):
                project.validate_project_employees(doc)
        get_doc.assert_not_called()

    @patch.object(project, "sync_project_price_list")
    @patch.object(project, "create_project_cost_center")
    def test_invalid_crew_fails_before_project_accounting_side_effects(self, cost_center, prices):
        doc = self.crew_project([("NEW-1", "EMP-1"), ("NEW-2", "EMP-1")])
        with self.assertRaises(frappe.ValidationError):
            project.setup_project_accounting_and_pricing(doc)
        cost_center.assert_not_called()
        prices.assert_not_called()
