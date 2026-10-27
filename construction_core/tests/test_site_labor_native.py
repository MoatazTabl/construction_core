"""Native payroll/ledger verification; fixtures and configuration changes are rolled back."""

from datetime import datetime
import json
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

import frappe

from construction_core import site_labor as labor, site_payroll as payroll, site_payments as payments, attendance_reviews as reviews
from construction_core.attendance import attendance_write, _new_session
from construction_core.overrides.project import get_site_live_summary
from construction_core.construction_core.report.project_cost_detail.project_cost_detail import execute as cost_report
from construction_core.tests.test_site_payments_native import make_payment_fixture


@skipUnless(getattr(frappe.local, "site", None), "Native labor verification requires an initialized site")
class TestNativeSiteLabor(TestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.addCleanup(self.rollback_fixtures)
        self.fixture = make_payment_fixture()

    def rollback_fixtures(self):
        frappe.set_user("Administrator")
        frappe.db.rollback()
        frappe.clear_cache()

    def finalize(self, apply_late=0):
        f = self.fixture
        preview = payroll.preview_salary(f.employee, "2026-09-15", apply_late=apply_late)
        prepared = payroll.prepare_salary(f.employee, "2026-09-15", "Monthly", preview["fingerprint"], uuid4().hex, apply_late)
        with patch("hrms.payroll.doctype.salary_slip.salary_slip.SalarySlip.email_salary_slip"):
            payroll.submit_salary(prepared["salary_slip"], preview["fingerprint"], uuid4().hex, 1, 1)
        return frappe.get_doc("Salary Slip", prepared["salary_slip"])

    def test_finalized_dashboard_report_ledger_and_reversals_share_one_allocation(self):
        f = self.fixture
        original = frappe.get_doc("Salary Slip", f.salary_slip)
        snapshot = original.custom_site_snapshot
        center = frappe.db.get_value("Project", f.project, "cost_center")
        main = frappe.db.get_value("Company", f.company, "cost_center")
        self.assertNotEqual(center, main)
        rows, _ = labor.get_rows(f.company, employee=f.employee)
        self.assertEqual(sum(r.net for r in rows), 114.01)
        self.assertEqual(get_site_live_summary(f.project)["labor_cost"], 114)
        self.assertEqual(cost_report({"project": f.project})[-1][-1]["value"], 114)
        self.assertTrue(all(r.accounting_status == "Not posted" for r in rows))
        accrual = payments.post_earnings(f.salary_slip, "2026-09-30", uuid4().hex)["journal_entry"]
        posted = frappe.db.sql("""select project,cost_center,sum(debit-credit) as amount from `tabGL Entry`
            where voucher_type='Journal Entry' and voucher_no=%s and account=%s and is_cancelled=0
            group by project,cost_center""", (accrual, f.expense), as_dict=True)
        self.assertEqual({(r.project or "", r.cost_center): float(r.amount) for r in posted},
                         {(f.project, center): 114, ("", main): .01})
        advance = payments.record_advance(f.employee, 20, "2026-10-01", f.bank, "Task6 fixture", uuid4().hex,
                                          "TASK6-ADV", "2026-10-01")
        args = dict(salary_slip=f.salary_slip, posting_date="2026-10-02", cash=10, recovery=5,
                    paid_from_account=f.bank, reference_no="TASK6-PAY", reference_date="2026-10-02")
        preview = payments.preview_payment(**args)
        payment = payments.record_payment(**args, fingerprint=preview["fingerprint"], request_id=uuid4().hex)
        self.assertEqual(get_site_live_summary(f.project)["labor_cost"], 114)
        total = frappe.db.sql("""select sum(debit-credit) from `tabGL Entry` where account=%s
            and voucher_no in %s and is_cancelled=0""", (f.expense, (accrual, advance["journal_entry"], payment["journal_entry"])))[0][0]
        self.assertEqual(float(total), 114.01)
        payments.cancel_posting(payment["journal_entry"], "Task6 reverse settlement")
        payments.cancel_posting(accrual, "Task6 reverse accrual")
        self.assertEqual(get_site_live_summary(f.project)["labor_cost"], 114)
        self.assertEqual(labor.get_rows(f.company, employee=f.employee)[0][0].accounting_status, "Not posted")
        original.reload()
        self.assertEqual(original.custom_site_snapshot, snapshot)
        payroll.cancel_salary(f.salary_slip, "Task6 replace salary")
        self.assertEqual(get_site_live_summary(f.project)["labor_cost"], 0)
        replacement = self.finalize()
        self.assertEqual(replacement.amended_from, original.name)
        self.assertEqual(get_site_live_summary(f.project)["labor_cost"], 114)

    def test_monthly_multi_site_adjustment_only_project_and_stale_cost_center_preview(self):
        f = self.fixture
        payroll.cancel_salary(f.salary_slip, "Task6 monthly replacement")
        employee = frappe.get_doc("Employee", f.employee)
        employee.custom_site_pay_type, employee.custom_site_base_rate, employee.custom_site_normal_days = "Monthly", 3000, 25
        employee.save(ignore_permissions=True)
        projects = []
        for suffix in ("B", "Adjustment"):
            projects.append(frappe.get_doc({"doctype": "Project", "project_name": f.marker + suffix, "company": f.company,
                "project_type": "New Build", "estimated_costing": 10000, "status": "Open", "is_active": "Yes"}).insert(ignore_permissions=True))
        with attendance_write():
            visit = _new_session(projects[0], employee, datetime(2026, 9, 15, 17), {}, uuid4().hex, "Employer Entry")
            visit.check_out, visit.check_out_source, visit.reason = datetime(2026, 9, 15, 20), "Employer Entry", "Task6 approved site B"
            visit.insert(ignore_permissions=True)
        preview = reviews.preview_workday(f.visit)
        reviews.approve_workday(f.visit, preview["fingerprint"], uuid4().hex, approve_overtime=1,
                               acknowledge_exceptions=1, reason="Task6 site split")
        args = (f.employee, "2026-09-30", 50, "Task6 adjustment-only site", uuid4().hex)
        adjustment = payroll.add_adjustment(*args, project=projects[1].name)
        self.assertEqual(payroll.add_adjustment(*args, project=projects[1].name), adjustment)
        with self.assertRaises(frappe.ValidationError):
            payroll.add_adjustment(*args, project=projects[0].name)
        preview = payroll.preview_salary(f.employee, "2026-09-15")
        old_center = projects[0].cost_center
        frappe.db.set_value("Project", projects[0].name, "cost_center", None)
        with self.assertRaisesRegex(frappe.ValidationError, "changed"):
            payroll.prepare_salary(f.employee, "2026-09-15", "Monthly", preview["fingerprint"], uuid4().hex)
        unresolved = payroll.preview_salary(f.employee, "2026-09-15")
        draft = payroll.prepare_salary(f.employee, "2026-09-15", "Monthly", unresolved["fingerprint"], uuid4().hex)
        with self.assertRaisesRegex(frappe.ValidationError, "cost centers"):
            payroll.submit_salary(draft["salary_slip"], unresolved["fingerprint"], uuid4().hex, 1, 1)
        frappe.db.set_value("Project", projects[0].name, "cost_center", old_center)
        slip = self.finalize()
        rows = {r.project: r for r in labor.get_rows(f.company, employee=f.employee)[0]}
        self.assertEqual((rows[f.project].base, rows[projects[0].name].base), (2250, 750))
        self.assertEqual((rows[f.project].overtime, rows[projects[0].name].overtime), (22.5, 67.5))
        self.assertEqual(rows[projects[1].name].credits, 50)
        self.assertEqual(sum(r.net for r in rows.values()), slip.net_pay)
        frozen = slip.custom_site_snapshot
        employee.custom_site_base_rate = 9999
        employee.save(ignore_permissions=True)
        frappe.db.set_value("Project", projects[0].name, "cost_center", frappe.db.get_value("Company", f.company, "cost_center"))
        slip.reload()
        self.assertEqual(slip.custom_site_snapshot, frozen)
        self.assertEqual(labor.get_rows(f.company, project=projects[0].name, employee=f.employee)[0][0].cost_center, old_center)
        with payroll.payroll_write("submit"):
            changed = json.loads(slip.custom_site_snapshot)
            changed["labor_allocations"]["rows"][0]["base"] += 1
            slip.custom_site_snapshot = json.dumps(changed)
            with self.assertRaises(frappe.ValidationError):
                slip.save()
        accrual = payments.post_earnings(slip.name, "2026-09-30", uuid4().hex)["journal_entry"]
        posted = frappe.db.sql("""select project,cost_center,sum(debit-credit) as amount from `tabGL Entry`
            where voucher_no=%s and account=%s and is_cancelled=0 group by project,cost_center""",
            (accrual, f.expense), as_dict=True)
        self.assertEqual({(r.project or "", r.cost_center): float(r.amount) for r in posted},
                         {(r.project, r.cost_center): r.net for r in rows.values()})

    def test_real_manager_permissions_cover_adjustment_only_sites_and_readers_are_denied(self):
        f = self.fixture
        payroll.cancel_salary(f.salary_slip, "Task6 permission fixture")
        project = frappe.get_doc({"doctype": "Project", "project_name": f.marker + " Private adjustment", "company": f.company,
            "project_type": "New Build", "estimated_costing": 10000}).insert(ignore_permissions=True)
        adjustment = payroll.add_adjustment(f.employee, "2026-09-30", 5, "Task6 private adjustment", uuid4().hex, project=project.name)
        slip = self.finalize()
        manager = frappe.get_doc({"doctype": "User", "email": "task6-manager-" + uuid4().hex[:10] + "@example.invalid",
            "first_name": "Task6 manager", "send_welcome_email": 0,
            "roles": [{"role": role} for role in ("HR Manager", "Projects Manager", "Accounts Manager")]}).insert(ignore_permissions=True)
        frappe.set_user(manager.name)
        self.assertEqual(len(labor.get_rows(f.company, employee=f.employee)[0]), 3)
        frappe.set_user("Administrator")
        frappe.get_doc({"doctype": "User Permission", "user": manager.name, "allow": "Project",
                        "for_value": f.project, "apply_to_all_doctypes": 1}).insert(ignore_permissions=True)
        frappe.clear_cache(user=manager.name)
        frappe.set_user(manager.name)
        self.assertEqual(labor.get_rows(f.company, employee=f.employee)[0], [])
        self.assertFalse(frappe.has_permission("Salary Slip", "read", doc=slip.name))
        self.assertNotIn(adjustment["adjustment"], frappe.get_list("Additional Salary", filters={"employee": f.employee}, pluck="name"))
        frappe.set_user(f.user)
        self.assertEqual(labor.project_entries(f.project, f.company), ([], ""))
        with self.assertRaises(frappe.PermissionError):
            labor.get_rows(f.company)
