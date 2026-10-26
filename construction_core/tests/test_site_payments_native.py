"""Run with an initialized local site; all fixture changes are rolled back, including account setup."""

from datetime import datetime
from unittest import TestCase, skipUnless
from unittest.mock import patch
from uuid import UUID, uuid4

import frappe

from construction_core import attendance_reviews as reviews, employee_portal, site_payroll as payroll, site_payments as payments
from construction_core.attendance import attendance_write, _new_session


def make_payment_fixture(configure_accounts=True):
    """Create a complete native salary and isolated accounts inside the caller's transaction."""
    marker = "Task5 verification " + uuid4().hex[:10]
    company = frappe.db.get_value("Company", {}, "name")
    currency = frappe.db.get_value("Company", company, "default_currency")

    def account(suffix, root, kind=None):
        parent = frappe.db.get_value("Account", {"company": company, "root_type": root,
            "is_group": 1, "parent_account": ["is", "set"]}, "name")
        return frappe.get_doc({"doctype": "Account", "account_name": marker + suffix, "company": company,
            "parent_account": parent, "account_type": kind, "account_currency": currency}).insert(ignore_permissions=True).name

    expense = account(" Expense", "Expense")
    payable = account(" Payable", "Liability", "Payable")
    receivable = account(" Advance", "Asset", "Receivable")
    bank = account(" Bank", "Asset", "Bank")
    if configure_accounts:
        frappe.db.set_value("Company", company, "default_payroll_payable_account", payable)
        frappe.clear_document_cache("Company", company)
        for component in payroll.COMPONENTS:
            doc = frappe.get_doc("Salary Component", component)
            doc.set("accounts", [r for r in doc.accounts if r.company != company])
            doc.append("accounts", {"company": company, "account": expense})
            doc.save(ignore_permissions=True)
    email = "task5-" + uuid4().hex[:10] + "@example.invalid"
    user = frappe.get_doc({"doctype": "User", "email": email, "first_name": marker, "enabled": 1,
        "user_type": "Website User", "send_welcome_email": 0, "roles": [{"role": "Employee"}]}).insert(ignore_permissions=True)
    employee = frappe.get_doc({"doctype": "Employee", "first_name": marker, "company": company, "gender": "Male",
        "date_of_birth": "1990-01-01", "date_of_joining": "2026-01-01", "status": "Active", "personal_email": email,
        "user_id": user.name, "employee_advance_account": receivable,
        "custom_site_pay_type": "Hourly", "custom_site_base_rate": 12, "custom_site_overtime_multiplier": 1.5}).insert(ignore_permissions=True)
    holiday = frappe.get_doc({"doctype": "Holiday List", "holiday_list_name": marker,
        "from_date": "2026-01-01", "to_date": "2026-12-31"}).insert(ignore_permissions=True)
    payroll.setup_employee_payroll(employee.name, "Monthly", "2026-01-01", holiday.name)
    if not configure_accounts:
        assignment = frappe.db.get_value("Salary Structure Assignment", {"employee": employee.name, "docstatus": 1}, "name")
        frappe.db.set_value("Salary Structure Assignment", assignment, "payroll_payable_account", payable)
    project = frappe.get_doc({"doctype": "Project", "project_name": marker, "company": company,
        "project_type": frappe.db.get_value("Project Type", {}, "name"), "status": "Open", "is_active": "Yes"}).insert(ignore_permissions=True)
    with attendance_write():
        visit = _new_session(project, employee, datetime(2026, 9, 15, 8), {}, uuid4().hex, "Employer Entry")
        visit.check_out = datetime(2026, 9, 15, 17)
        visit.check_out_source, visit.reason = "Employer Entry", "Task5 private attendance fixture"
        visit.insert(ignore_permissions=True)
    preview = reviews.preview_workday(visit.name)
    reviews.approve_workday(visit.name, preview["fingerprint"], uuid4().hex, approve_overtime=1,
                           acknowledge_exceptions=1, reason="Task5 native verification")
    payroll.add_adjustment(employee.name, "2026-09-30", 0.01, "Task5 currency precision fixture", uuid4().hex)
    preview = payroll.preview_salary(employee.name, "2026-09-15")
    prepared = payroll.prepare_salary(employee.name, "2026-09-15", "Monthly", preview["fingerprint"], uuid4().hex)
    with patch("hrms.payroll.doctype.salary_slip.salary_slip.SalarySlip.email_salary_slip"):
        payroll.submit_salary(prepared["salary_slip"], preview["fingerprint"], uuid4().hex, 1, 1)
    return frappe._dict(marker=marker, employee=employee.name, company=company, currency=currency, bank=bank,
        receivable=receivable, payable=payable, expense=expense, user=user.name,
        salary_slip=prepared["salary_slip"], project=project.name, visit=visit.name, holiday=holiday.name)


@skipUnless(getattr(frappe.local, "site", None), "Native accounting requires an initialized site")
class TestNativeSitePayments(TestCase):
    def setUp(self):
        frappe.set_user("Administrator")
        self.addCleanup(self.rollback_fixtures)
        self.fixture = make_payment_fixture()

    def rollback_fixtures(self):
        # Cleanup must also run when fixture creation fails before the test body starts.
        frappe.set_user("Administrator")
        frappe.db.rollback()
        frappe.clear_cache()

    def test_native_accounting_balances_replay_protection_and_cancellation(self):
        f = self.fixture
        slip = frappe.get_doc("Salary Slip", f.salary_slip)
        self.assertEqual(slip.net_pay, 114.01)
        request = uuid4().hex
        accrual = payments.post_earnings(slip.name, "2026-09-30", request)
        self.assertEqual(payments.post_earnings(slip.name, "2026-09-30", request), accrual)
        self.assertEqual(frappe.db.get_value("Salary Slip", slip.name, "journal_entry"), accrual["journal_entry"])
        advance_args = dict(employee=f.employee, amount=150, posting_date="2026-10-01", paid_from_account=f.bank,
            reason="Task5 temporary salary advance", request_id=uuid4().hex, reference_no="TASK5-ADVANCE")
        advance_payment = payments.record_advance(**advance_args)
        self.assertEqual(payments.record_advance(**advance_args), advance_payment)
        frappe.db.set_value("Employee", f.employee, "status", "Inactive")
        self.assertEqual(payments.record_advance(**advance_args), advance_payment)
        with self.assertRaises(frappe.ValidationError):
            payments.record_advance(**{**advance_args, "request_id": uuid4().hex})
        frappe.db.set_value("Employee", f.employee, "status", "Active")
        advance = frappe.get_doc("Employee Advance", {"custom_site_request_id": str(UUID(advance_args["request_id"]))})
        self.assertEqual(advance.paid_amount, 150)
        args = dict(salary_slip=slip.name, posting_date="2026-10-02", cash=20.01, recovery=30,
                    paid_from_account=f.bank, reference_no="TASK5-PARTIAL")
        preview = payments.preview_payment(**args)
        self.assertEqual(preview["remaining_balance"], 64)
        args.update(fingerprint=preview["fingerprint"], request_id=uuid4().hex)
        settlement = payments.record_payment(**args)
        self.assertEqual(payments.record_payment(**args), settlement)
        advance.reload()
        self.assertEqual(advance.return_amount, 30)
        slip.reload()
        balance = payments.salary_balance(slip)
        self.assertEqual((balance["salary_paid"], balance["advances_applied"], balance["balance"]), (20.01, 30, 64))
        self.assertEqual(payments._advances(f.employee, f.company, f.currency, "2026-10-02")[0]["available"], 120)
        expense = frappe.db.sql("""select sum(debit-credit) from `tabGL Entry`
            where account=%s and voucher_no in (%s,%s,%s) and is_cancelled=0""",
            (f.expense, accrual["journal_entry"], settlement["journal_entry"], advance_payment["journal_entry"]))[0][0]
        self.assertEqual(float(expense), 114.01)
        for action in (
            lambda: payments.cancel_posting(accrual["journal_entry"], "Must reverse settlements first"),
            lambda: payments.cancel_posting(advance_payment["journal_entry"], "Must reverse recoveries first"),
            lambda: payroll.cancel_salary(slip.name, "Accounting protects salary"),
            lambda: frappe.get_doc("Journal Entry", settlement["journal_entry"]).cancel(),
            lambda: frappe.get_doc("Employee Advance", advance.name).cancel(),
            lambda: payments.record_payment(**{**args, "cash": 21.01}),
        ):
            with self.assertRaises((frappe.ValidationError, frappe.PermissionError)):
                action()
        frappe.set_user(f.user)
        own = employee_portal.get_payslip(slip.name)
        self.assertEqual(own["site_payment"]["balance"], 64)
        self.assertNotIn("TASK5-PARTIAL", str(own))
        self.assertEqual(employee_portal.get_site_payment_totals()[0]["available_advances"], 120)
        with self.assertRaises(frappe.PermissionError):
            payments.get_balances(f.company)
        frappe.set_user("Administrator")
        final_args = dict(salary_slip=slip.name, posting_date="2026-10-03", cash=0, recovery=64)
        final_preview = payments.preview_payment(**final_args)
        final = payments.record_payment(**final_args, fingerprint=final_preview["fingerprint"], request_id=uuid4().hex)
        self.assertEqual(payments.salary_balance(slip)["balance"], 0)
        advance.reload()
        self.assertEqual(advance.return_amount, 94)
        self.assertEqual(payments._advances(f.employee, f.company, f.currency, "2026-10-03")[0]["available"], 56)
        payments.cancel_posting(final["journal_entry"], "Task5 reverse final recovery")
        payments.cancel_posting(settlement["journal_entry"], "Task5 reverse partial payment")
        advance.reload()
        self.assertEqual(advance.return_amount, 0)
        self.assertEqual(payments.salary_balance(slip)["balance"], 114.01)
        with self.assertRaises(frappe.ValidationError):
            payments.record_payment(**args)
        payments.cancel_posting(advance_payment["journal_entry"], "Task5 reverse advance")
        advance.reload()
        self.assertEqual((advance.docstatus, advance.paid_amount), (2, 0))
        payments.cancel_posting(accrual["journal_entry"], "Task5 reverse accrual")
        slip.reload()
        self.assertFalse(slip.journal_entry)
        payroll.cancel_salary(slip.name, "Task5 verify native salary amendment path")
        self.assertEqual(frappe.db.get_value("Salary Slip", slip.name, "docstatus"), 2)

    def test_multiple_advances_carry_forward_stale_preview_and_atomic_failure(self):
        f = self.fixture
        payments.post_earnings(f.salary_slip, "2026-09-30", uuid4().hex)
        for amount, day in ((20, "2026-10-01"), (80, "2026-10-02")):
            payments.record_advance(f.employee, amount, day, f.bank, "Task5 FIFO fixture", uuid4().hex, reference_no="TASK5-FIFO")
        args = dict(salary_slip=f.salary_slip, posting_date="2026-10-03", cash=20.01, recovery=45,
                    paid_from_account=f.bank, reference_no="TASK5-FIFO-SETTLEMENT")
        preview = payments.preview_payment(**args)
        self.assertEqual([a["amount"] for a in preview["allocations"]], [20, 25])
        payments.record_payment(**args, fingerprint=preview["fingerprint"], request_id=uuid4().hex)
        with self.assertRaisesRegex(frappe.ValidationError, "changed"):
            payments.record_payment(**{**args, "cash": 0}, fingerprint=preview["fingerprint"], request_id=uuid4().hex)
        payroll.add_adjustment(f.employee, "2026-08-31", 50, "Task5 non-site pay fixture", uuid4().hex)
        next_preview = payroll.preview_salary(f.employee, "2026-08-15")
        next_slip = payroll.prepare_salary(f.employee, "2026-08-15", "Monthly", next_preview["fingerprint"], uuid4().hex)["salary_slip"]
        with patch("hrms.payroll.doctype.salary_slip.salary_slip.SalarySlip.email_salary_slip"):
            payroll.submit_salary(next_slip, next_preview["fingerprint"], uuid4().hex, 1, 1)
        payments.post_earnings(next_slip, "2026-08-31", uuid4().hex)
        args = dict(salary_slip=next_slip, posting_date="2026-10-04", cash=0, recovery=50)
        preview = payments.preview_payment(**args)
        payments.record_payment(**args, fingerprint=preview["fingerprint"], request_id=uuid4().hex)
        self.assertEqual(payments._advances(f.employee, f.company, f.currency, "2026-10-04")[0]["available"], 5)
        before = {dt: frappe.db.count(dt, {"employee" if dt == "Employee Advance" else "custom_site_employee": f.employee})
                  for dt in ("Employee Advance", "Journal Entry")}
        original = payments._journal

        def fail_after_posting(*args, **kwargs):
            original(*args, **kwargs)
            raise RuntimeError("Task5 simulated response-path failure")

        with patch.object(payments, "_journal", side_effect=fail_after_posting):
            with self.assertRaises(RuntimeError):
                payments.record_advance(f.employee, 10, "2026-10-05", f.bank, "Task5 rollback fixture", uuid4().hex, reference_no="TASK5-ROLLBACK")
        for dt, count in before.items():
            self.assertEqual(frappe.db.count(dt, {"employee" if dt == "Employee Advance" else "custom_site_employee": f.employee}), count)
        self.assertEqual(payments._advances(f.employee, f.company, f.currency, "2026-10-05")[0]["available"], 5)
        rows = payments.get_balances(f.company, employee=f.employee, status="All")["rows"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(sum(r["advances_applied"] for r in rows), 95)

    def test_zero_salary_deduction_accrual_and_native_closed_period(self):
        f = self.fixture
        preview = payroll.preview_salary(f.employee, "2026-08-15")
        zero = payroll.prepare_salary(f.employee, "2026-08-15", "Monthly", preview["fingerprint"], uuid4().hex)["salary_slip"]
        with patch("hrms.payroll.doctype.salary_slip.salary_slip.SalarySlip.email_salary_slip"):
            payroll.submit_salary(zero, preview["fingerprint"], uuid4().hex, 1, 1)
        self.assertEqual(frappe.db.get_value("Salary Slip", zero, "net_pay"), 0)
        with self.assertRaisesRegex(frappe.ValidationError, "zero-value"):
            payments.post_earnings(zero, "2026-08-31", uuid4().hex)
        self.assertFalse(frappe.db.exists("Journal Entry", {"custom_site_salary_slip": zero}))
        payroll.cancel_salary(f.salary_slip, "Task5 verify an earnings amendment before posting")
        payroll.add_adjustment(f.employee, "2026-09-30", 10, "Task5 deduction fixture", uuid4().hex, deduction=1)
        preview = payroll.preview_salary(f.employee, "2026-09-15")
        amended = payroll.prepare_salary(f.employee, "2026-09-15", "Monthly", preview["fingerprint"], uuid4().hex)["salary_slip"]
        with patch("hrms.payroll.doctype.salary_slip.salary_slip.SalarySlip.email_salary_slip"):
            payroll.submit_salary(amended, preview["fingerprint"], uuid4().hex, 1, 1)
        journal = payments.post_earnings(amended, "2026-09-30", uuid4().hex)["journal_entry"]
        self.assertEqual(frappe.db.get_value("Salary Slip", amended, "amended_from"), f.salary_slip)
        expense = frappe.db.sql("select sum(debit-credit) from `tabGL Entry` where account=%s and voucher_no=%s and is_cancelled=0", (f.expense, journal))[0][0]
        self.assertEqual(float(expense), 104.01)
        frappe.get_doc({"doctype": "Accounting Period", "period_name": f.marker,
            "company": f.company, "start_date": "2026-10-06", "end_date": "2026-10-06",
            "closed_documents": [{"document_type": "Journal Entry", "closed": 1}]}).insert(ignore_permissions=True)
        from erpnext.accounts.general_ledger import ClosedAccountingPeriod
        with self.assertRaises(ClosedAccountingPeriod):
            payments.record_advance(f.employee, 10, "2026-10-06", f.bank, "Task5 closed-period fixture", uuid4().hex, reference_no="TASK5-CLOSED")
        self.assertFalse(frappe.db.exists("Employee Advance", {"employee": f.employee}))
        self.assertEqual(frappe.db.count("Journal Entry", {"custom_site_employee": f.employee}), 1)
        # Optional unique request fields must not interfere with ordinary native expense advances/journals.
        for _ in range(2):
            advance = frappe.get_doc({"doctype": "Employee Advance", "employee": f.employee, "company": f.company,
                "posting_date": "2026-10-07", "currency": f.currency, "exchange_rate": 1,
                "advance_account": f.receivable, "purpose": "Ordinary expense advance compatibility fixture",
                "advance_amount": 1}).insert()
            advance.submit()
            journal = frappe.get_doc({"doctype": "Journal Entry", "voucher_type": "Journal Entry",
                "company": f.company, "posting_date": "2026-10-07", "accounts": [
                    payments._row(f.receivable, 1, debit=True, employee=f.employee,
                                  reference_type="Employee Advance", reference_name=advance.name),
                    payments._row(f.bank, 1)]}).insert()
            journal.submit()
            advance.reload()
            self.assertEqual(advance.paid_amount, 1)
        self.assertEqual(payments._advances(f.employee, f.company, f.currency, "2026-10-07"), [])
