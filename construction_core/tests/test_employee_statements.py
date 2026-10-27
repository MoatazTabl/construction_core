"""Statement totals and access; native checks roll back all salary/accounting fixtures."""

from decimal import Decimal
from html import unescape
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch
from uuid import uuid4

import frappe
from lxml import html

from construction_core import printing, site_payments as payments, site_payroll as payroll


class TestEmployeeStatements(TestCase):
    def setUp(self):
        self.slip = frappe._dict(doctype="Salary Slip", name="SS", company="CO", employee="EMP",
            employee_name="Saved employee", currency="EUR", docstatus=1, custom_site_payroll=1,
            custom_site_precision=2, custom_site_snapshot="PRIVATE", check_permission=Mock(),
            earnings=[frappe._dict(salary_component=c, amount=a) for c, a in
                (("Site Base Pay", 100.01), ("Site Overtime", 12.1), ("Site Adjustment Credit", 0.02),
                 ("Site Adjustment Credit", 0.03))],
            deductions=[frappe._dict(salary_component=c, amount=a) for c, a in
                (("Site Late Deduction", 2.01), ("Site Adjustment Deduction", 3.04))])
        for item in (patch("frappe.get_doc", return_value=self.slip),
                     patch.object(printing, "_", side_effect=lambda s: s),
                     patch("frappe.throw", side_effect=frappe.ValidationError),
                     patch.object(printing, "company_print_branding", return_value=frappe._dict(company="Saved company")),
                     patch.object(payments, "salary_balance", return_value={
                         "net_earned": 107.11, "advances_applied": 30, "salary_paid": 20.01, "balance": 57.1})):
            item.start()
            self.addCleanup(item.stop)

    def test_print_uses_persisted_components_not_client_json_and_keeps_cents(self):
        result = printing.construction_print_context(frappe._dict(doctype="Salary Slip", name="SS",
            company="WRONG", employee_name="WRONG", net_pay=999999))
        frappe.get_doc.assert_called_once_with("Salary Slip", "SS")
        self.assertEqual(result.employee_name, "Saved employee")
        self.assertEqual((result.base, result.overtime, result.credits, result.late, result.deductions),
                         (Decimal("100.01"), Decimal("12.1"), Decimal("0.05"), Decimal("2.01"), Decimal("3.04")))
        self.assertEqual(float(result.base + result.overtime + result.credits - result.late - result.deductions), result.net_earned)
        self.assertEqual(Decimal(str(result.net_earned)) - Decimal(str(result.salary_paid)) - Decimal(str(result.advances_applied)),
                         Decimal(str(result.balance)))
        self.assertNotIn("PRIVATE", str(result))

    def test_read_and_print_permissions_both_required_before_financial_reads(self):
        for denied in ("read", "print"):
            self.slip.check_permission.side_effect = lambda ptype: (_ for _ in ()).throw(frappe.PermissionError()) if ptype == denied else None
            with self.subTest(denied=denied), self.assertRaises(frappe.PermissionError):
                printing.employee_statement_context("SS")
        payments.salary_balance.assert_not_called()
        printing.company_print_branding.assert_not_called()

    def test_drafts_cancelled_and_ordinary_hrms_slips_cannot_be_internal_statements(self):
        for status, site in ((0, 1), (2, 1), (1, 0)):
            self.slip.docstatus, self.slip.custom_site_payroll = status, site
            with self.subTest(status=status, site=site), self.assertRaises(frappe.ValidationError):
                printing.employee_statement_context("SS")
        payments.salary_balance.assert_not_called()


@skipUnless(getattr(frappe.local, "site", None), "Native statements require an initialized site")
class TestNativeEmployeeStatements(TestCase):
    def setUp(self):
        from construction_core.tests.test_site_payments_native import make_payment_fixture

        frappe.set_user("Administrator")
        self.addCleanup(self.rollback)
        self.fixture = make_payment_fixture()

    def rollback(self):
        frappe.set_user("Administrator")
        frappe.db.rollback()
        frappe.clear_cache()

    def test_printed_totals_three_languages_own_access_and_payment_reversal(self):
        from frappe.translate import print_language
        from frappe.utils import fmt_money

        f = self.fixture
        payments.post_earnings(f.salary_slip, "2026-09-30", uuid4().hex)
        payments.record_advance(f.employee, 150, "2026-10-01", f.bank, "Statement fixture", uuid4().hex, reference_no="PRIVATE-BANK-REF")
        args = dict(salary_slip=f.salary_slip, posting_date="2026-10-02", cash=20.01, recovery=30,
                    paid_from_account=f.bank, reference_no="PRIVATE-BANK-REF")
        preview = payments.preview_payment(**args)
        settlement = payments.record_payment(**args, fingerprint=preview["fingerprint"], request_id=uuid4().hex)
        expected = {"base": 96, "overtime": 18, "credits": 0.01, "late": 0, "deductions": 0,
                    "net_earned": 114.01, "salary_paid": 20.01, "advances_applied": 30, "balance": 64}
        frappe.set_user(f.user)
        for language, title in (("en", "Internal Employee Statement"), ("it", "Prospetto interno del dipendente"),
                                ("ar", "كشف حساب داخلي للموظف")):
            with self.subTest(language=language), print_language(language):
                markup = frappe.get_print("Salary Slip", f.salary_slip, print_format="Internal Employee Statement", no_letterhead=1)
                tree = html.fromstring(markup)
                self.assertIn(title, tree.text_content())
                self.assertIn('dir="rtl"' if language == "ar" else 'dir="ltr"', markup)
                for key, amount in expected.items():
                    value = tree.xpath(f'//tr[@data-total="{key}"]/td[2]')[0].text_content().strip()
                    self.assertEqual(value, unescape(fmt_money(amount, precision=2, currency=f.currency)))
                self.assertNotIn("PRIVATE-BANK-REF", markup)
                self.assertNotIn("Task5 private attendance fixture", markup)
                self.assertNotIn("custom_site_snapshot", markup)
                self.assertIn('class="brand-logo"', markup)
        frappe.set_user("Administrator")
        payments.cancel_posting(settlement["journal_entry"], "Statement reversal check")
        result = printing.employee_statement_context(f.salary_slip)
        self.assertEqual((result.salary_paid, result.advances_applied, result.balance), (0, 0, 114.01))

    def test_native_other_employee_guest_restricted_manager_and_finalized_gate(self):
        f = self.fixture
        manager = frappe.get_doc({"doctype": "User", "email": "task7-" + uuid4().hex[:10] + "@example.invalid",
            "first_name": "Statement manager", "send_welcome_email": 0,
            "roles": [{"role": r} for r in ("HR Manager", "Projects Manager")]}).insert(ignore_permissions=True)
        frappe.set_user(manager.name)
        self.assertEqual(printing.employee_statement_context(f.salary_slip).balance, 114.01)
        frappe.set_user("Administrator")
        other = frappe.get_doc({"doctype": "Project", "project_name": "Statement private " + uuid4().hex,
            "company": f.company, "project_type": "New Build", "estimated_costing": 100}).insert(ignore_permissions=True)
        frappe.get_doc({"doctype": "User Permission", "user": manager.name, "allow": "Project",
            "for_value": other.name, "apply_to_all_doctypes": 1}).insert(ignore_permissions=True)
        frappe.clear_cache(user=manager.name)
        for user in (manager.name, "Guest"):
            frappe.set_user(user)
            with self.subTest(user=user), self.assertRaises(frappe.PermissionError):
                printing.employee_statement_context(f.salary_slip)
        frappe.set_user("Administrator")
        # A different Employee-role login gets no access to the salary even with its exact URL.
        manager.set("roles", [{"role": "Employee"}])
        manager.save(ignore_permissions=True)
        frappe.set_user(manager.name)
        with self.assertRaises(frappe.PermissionError):
            printing.employee_statement_context(f.salary_slip)
        frappe.set_user("Administrator")
        payroll.cancel_salary(f.salary_slip, "Statement cancelled salary check")
        with self.assertRaises(frappe.ValidationError):
            printing.employee_statement_context(f.salary_slip)
