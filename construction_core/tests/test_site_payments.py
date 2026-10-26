from datetime import date
from decimal import Decimal
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

import frappe

from construction_core import site_payments as payments


class PaymentTestCase(TestCase):
    def setUp(self):
        for item in (
            patch.object(payments, "_", side_effect=lambda value: value),
            patch.object(payments.payroll, "_", side_effect=lambda value: value),
            patch.object(frappe, "throw", side_effect=lambda value, exc=frappe.ValidationError: (_ for _ in ()).throw(exc(value))),
            patch.object(frappe, "flags", frappe._dict()),
            patch.object(frappe, "db", Mock()),
        ):
            item.start()
            self.addCleanup(item.stop)


class TestPaymentAmounts(PaymentTestCase):
    def test_currency_precision_non_finite_and_negative_values(self):
        self.assertEqual(payments._amount("10.01", 2), Decimal("10.01"))
        self.assertEqual(payments._amount(0, 2), 0)
        for value in ("nan", "inf", -1, "0.001", True, "1e100"):
            with self.subTest(value=value), self.assertRaises(frappe.ValidationError):
                payments._amount(value, 2)

    def test_future_and_invalid_dates_are_rejected(self):
        with patch.object(payments, "today", return_value="2026-10-26"):
            self.assertEqual(payments._day("2026-10-26"), date(2026, 10, 26))
            for value in ("2026-10-27", "2026-02-30", "undefined", None):
                with self.subTest(value=value), self.assertRaises(frappe.ValidationError):
                    payments._day(value)

    def test_accounts_must_match_company_currency_type_and_enabled_leaf(self):
        account = frappe._dict(name="BANK", company="CO", account_currency="EUR", account_type="Bank",
            root_type="Asset", is_group=0, disabled=0, check_permission=Mock())
        with patch.object(frappe, "get_doc", return_value=account):
            self.assertEqual(payments._account("BANK", "CO", "EUR", ("Bank",), "Asset"), account)
            for field, value in (("company", "OTHER"), ("account_currency", "USD"), ("account_type", "Receivable"),
                                 ("root_type", "Liability"), ("is_group", 1), ("disabled", 1)):
                before = account[field]
                account[field] = value
                with self.subTest(field=field), self.assertRaises(frappe.ValidationError):
                    payments._account("BANK", "CO", "EUR", ("Bank",), "Asset")
                account[field] = before
            with self.assertRaisesRegex(frappe.ValidationError, "reference"):
                payments._bank("BANK", "CO", "EUR", "")

    def test_fifo_partial_recovery_and_unused_advance_carry_forward(self):
        rows = [{"advance": "OLD", "available": 20}, {"advance": "NEW", "available": 50}]
        allocated = payments.allocate_advances(rows, 45)
        self.assertEqual([(r["advance"], r["amount"]) for r in allocated], [("OLD", 20), ("NEW", 25)])
        self.assertEqual(rows[1]["available"], 50)
        self.assertEqual(payments.allocate_advances(rows, 0), [])
        with self.assertRaisesRegex(frappe.ValidationError, "exceeds"):
            payments.allocate_advances(rows, 71)

    def test_balance_counts_cash_and_recovery_once_and_preserves_cents(self):
        slip = frappe._dict(name="SS", employee="EMP", company="CO", currency="EUR", net_pay=100.01,
                            start_date="2026-09-01", end_date="2026-09-30", journal_entry="ACCRUAL")
        frappe.db.sql.return_value = [frappe._dict(credit_in_account_currency=0, reference_type="Journal Entry", account_type="Payable"),
            frappe._dict(credit_in_account_currency=20.01, reference_type=None, account_type="Bank"),
            frappe._dict(credit_in_account_currency=30, reference_type="Employee Advance", account_type="Receivable")]
        result = payments.salary_balance(slip)
        self.assertEqual((result["salary_paid"], result["advances_applied"], result["balance"]), (20.01, 30, 50))

    def test_settlement_requires_accrual_and_rechecks_combined_balance(self):
        slip = frappe._dict(custom_site_precision=2, employee="EMP", company="CO", currency="EUR")
        with patch.object(payments, "_accrual", return_value=None):
            with self.assertRaisesRegex(frappe.ValidationError, "Post salary earnings"):
                payments._preview(slip, date(2026, 10, 1), 10, 0, None, "", None)
        with patch.object(payments, "_accrual", return_value=frappe._dict(posting_date="2026-09-30")), \
             patch.object(payments, "salary_balance", return_value={"balance": 100}):
            for cash, recovery in ((101, 0), (80, 21), (0, 0)):
                with self.subTest(cash=cash, recovery=recovery), self.assertRaises(frappe.ValidationError):
                    payments._preview(slip, date(2026, 10, 1), cash, recovery, None, "", None)

    def test_transaction_scope_rolls_back_and_restores_its_flag(self):
        with self.assertRaisesRegex(RuntimeError, "failed"):
            with payments._write():
                self.assertTrue(frappe.flags.site_payment_write)
                raise RuntimeError("failed")
        frappe.db.rollback.assert_called_once_with(save_point="site_payment")
        self.assertIsNone(frappe.flags.site_payment_write)

    def test_request_replays_only_same_payload_and_rejects_cancelled_requests(self):
        token = str(uuid4())
        payload = ["SS", 20]
        signature = payments._digest(["Settlement", payload])
        frappe.db.get_value.return_value = frappe._dict(name="JV", docstatus=1, custom_site_request_hash=signature)
        with patch.object(frappe, "get_doc", return_value=Mock()):
            self.assertEqual(payments._request(token, "Settlement", payload)[2], {"journal_entry": "JV"})
            for changed in (["SS", 21], ["OTHER", 20]):
                with self.assertRaisesRegex(frappe.ValidationError, "already used"):
                    payments._request(token, "Settlement", changed)
            frappe.db.get_value.return_value.docstatus = 2
            with self.assertRaisesRegex(frappe.ValidationError, "already used"):
                payments._request(token, "Settlement", payload)


class TestPaymentGuards(PaymentTestCase):
    def doc(self, **values):
        doc = Mock()
        data = {"doctype": "Journal Entry", **values}
        doc.get.side_effect = data.get
        doc.doctype = data["doctype"]
        doc.name = "JV"
        doc.is_new.return_value = True
        doc.get_doc_before_save.return_value = None
        return doc

    def test_marked_journals_and_advances_cannot_be_edited_or_deleted(self):
        for doc in (self.doc(custom_site_payment_kind="Accrual"),
                    self.doc(doctype="Employee Advance", custom_site_salary_advance=1)):
            with self.assertRaises(frappe.PermissionError):
                payments.guard_accounting(doc)
            with patch.object(frappe, "flags", frappe._dict(site_payment_write=True)):
                with self.assertRaisesRegex(frappe.ValidationError, "cannot be deleted"):
                    payments.guard_accounting(doc, "on_trash")

    def test_native_payment_and_expense_claim_cannot_recover_salary_advances(self):
        for doc in (self.doc(doctype="Payment Entry", references=[frappe._dict(reference_doctype="Employee Advance", reference_name="ADV")]),
                    self.doc(doctype="Expense Claim", advances=[frappe._dict(employee_advance="ADV")]),
                    self.doc(doctype="Additional Salary", ref_doctype="Employee Advance", ref_docname="ADV")):
            with patch.object(payments, "_managed", return_value=True):
                with self.assertRaises(frappe.PermissionError):
                    payments.guard_accounting(doc)

    def test_clearing_markers_and_references_does_not_bypass_guard(self):
        original = self.doc(custom_site_payment_kind="Settlement")
        doc = self.doc()
        doc.get_doc_before_save.return_value = original
        with self.assertRaises(frappe.PermissionError):
            payments.guard_accounting(doc)

    def test_unrelated_accounting_is_untouched(self):
        with patch.object(payments, "_managed", return_value=False):
            payments.guard_accounting(self.doc(accounts=[frappe._dict(reference_type="Purchase Invoice", reference_name="PI")]))

    def test_native_amendment_and_auto_repeat_cannot_drop_the_managed_marker(self):
        for doc in (self.doc(amended_from="CANCELLED-MANAGED-JV"),
                    self.doc(doctype="Auto Repeat", reference_doctype="Journal Entry", reference_document="MANAGED-JV")):
            doc.reference_doctype = "Journal Entry"
            with patch.object(payments, "_managed", return_value=True):
                with self.assertRaises(frappe.PermissionError):
                    payments.guard_accounting(doc)

    def test_unreconciliation_cannot_remove_protected_allocations(self):
        doc = frappe._dict(voucher_type="Payment Entry", voucher_no="PE", allocations=[
            frappe._dict(reference_doctype="Journal Entry", reference_name="ACCRUAL")])
        with patch.object(payments, "_managed", return_value=True):
            with self.assertRaises(frappe.PermissionError):
                payments.guard_unreconcile(doc)

    def test_accounting_permissions_are_not_replaced_with_manager_access(self):
        with patch.object(payments.payroll, "_manager"), \
             patch.object(frappe, "has_permission", side_effect=frappe.PermissionError):
            with self.assertRaises(frappe.PermissionError):
                payments._permissions("submit", advance=True)
