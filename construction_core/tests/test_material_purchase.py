from unittest import TestCase
from unittest.mock import Mock, patch
from types import SimpleNamespace

import frappe

from construction_core.overrides.buying import validate_material_buyer, validate_project_buying
from construction_core.overrides import purchase_invoice as purchases
from construction_core.setup import create_custom_fields_on_core


class TestMaterialPurchaseSetup(TestCase):
    def test_setup_registers_project_price_list_used_by_buying(self):
        with patch("construction_core.setup.create_custom_fields") as create_fields:
            create_custom_fields_on_core()

        field = next(field for field in create_fields.call_args.args[0]["Project"]
                     if field["fieldname"] == "custom_buying_price_list")
        self.assertEqual((field["fieldtype"], field["options"]), ("Link", "Price List"))
        self.assertTrue(field["hidden"])


class TestMaterialPurchases(TestCase):
    def setUp(self):
        self.doc = frappe._dict(
            doctype="Purchase Invoice", name="PINV-1", company="Company A", supplier="SUP-1",
            currency="EUR", party_account_currency="EUR", docstatus=1, status="Unpaid",
            posting_date="2026-01-01", grand_total=120, rounded_total=120,
            base_grand_total=120, base_rounded_total=120, outstanding_amount=120,
            paid_amount=0, base_paid_amount=0, write_off_amount=0, base_write_off_amount=0,
            credit_to="Payable A", check_permission=Mock(), precision=Mock(return_value=2),
            invoice_is_blocked=Mock(return_value=False), get_doc_before_save=Mock(return_value=None),
        )
        self.account = frappe._dict(company="Company A", account_currency="EUR", account_type="Cash",
                                    check_permission=Mock(), is_group=0, disabled=0)
        self.mode = frappe._dict(enabled=1, check_permission=Mock())
        self.payment = Mock(references=[frappe._dict(reference_doctype="Purchase Invoice",
                                                     reference_name="PINV-1", allocated_amount=120)],
                            deductions=[])
        self.payment.name = "PAY-1"
        self.db = Mock()
        self.db.get_value.return_value = None
        self.employee = frappe._dict(company="Company A", status="Active", employee_name="Buyer",
                                     check_permission=Mock())
        def get_doc(doctype, name, **kwargs):
            return {"Purchase Invoice": self.doc, "Account": self.account, "Mode of Payment": self.mode,
                    "Employee": self.employee, "Payment Entry": self.payment}[doctype]
        def throw(message):
            raise frappe.ValidationError(message)
        patches = [
            patch.object(frappe, "db", self.db),
            patch.object(frappe, "get_doc", side_effect=get_doc),
            patch.object(frappe, "has_permission", return_value=True),
            patch.object(frappe, "throw", side_effect=throw),
            patch.object(frappe, "get_system_settings", return_value="Banker's Rounding (legacy)"),
            patch.object(purchases, "_", side_effect=lambda text: text),
            patch("construction_core.overrides.buying._", side_effect=lambda text: text),
            patch.object(purchases, "get_payment_entry", return_value=self.payment),
            patch.object(purchases, "nowdate", return_value="2026-10-21"),
            patch.object(frappe, "get_all", return_value=[]),
            patch.object(frappe, "get_list", return_value=[]),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)
        self.values = dict(invoice="PINV-1", amount=30, posting_date="2026-10-01",
                           paid_from_account="Cash A", mode_of_payment="Cash",
                           request_id="4eb428e3-272f-45bd-8b71-b7ca59819e79")

    def test_buyer_required_active_and_same_company(self):
        self.doc.docstatus = 0
        with self.assertRaisesRegex(frappe.ValidationError, "Bought By"):
            validate_material_buyer(self.doc)
        self.doc.custom_bought_by = "EMP-1"
        for key, value in (("company", "Company B"), ("status", "Inactive")):
            with self.subTest(key=key):
                previous = self.employee[key]
                self.employee[key] = value
                with self.assertRaises(frappe.ValidationError):
                    validate_material_buyer(self.doc)
                self.employee[key] = previous
        validate_material_buyer(self.doc)
        self.assertEqual(self.doc.custom_bought_by_name, "Buyer")
        self.employee.check_permission.assert_called_with("read")

    def test_historical_invoice_does_not_need_buyer(self):
        self.doc.get_doc_before_save.return_value = frappe._dict(docstatus=1)
        validate_material_buyer(self.doc)
        self.doc.docstatus = 2
        validate_material_buyer(self.doc)

    def test_purchase_accepts_any_item_and_keeps_project_accounting(self):
        self.db.get_value.return_value = frappe._dict(cost_center="Site Cost Center")
        doc = SimpleNamespace(doctype="Purchase Order", project="SITE-1", items=[frappe._dict(item_code="ANY")])
        validate_project_buying(doc)
        self.assertEqual(doc.items[0].project, "SITE-1")
        self.assertEqual(doc.items[0].cost_center, "Site Cost Center")
        frappe.get_all.assert_not_called()

    def test_purchase_still_requires_a_project(self):
        doc = frappe._dict(doctype="Purchase Order", project=None, items=[])
        with self.assertRaisesRegex(frappe.ValidationError, "Construction Site"):
            validate_project_buying(doc)

    def test_partial_payment_uses_standard_builder_and_full_invoice_reference(self):
        self.assertEqual(purchases.record_material_payment(**self.values), "PAY-1")
        self.assertEqual(self.payment.paid_amount, 30)
        self.assertEqual(self.payment.received_amount, 30)
        self.assertEqual(self.payment.references[0].allocated_amount, 30)
        self.payment.insert.assert_called_once()
        self.payment.submit.assert_called_once()
        self.assertEqual(len(self.payment.custom_site_payment_request), 64)
        frappe.get_doc.assert_any_call("Purchase Invoice", "PINV-1", for_update=True)

    def test_invalid_amounts_and_stale_outstanding_are_rejected(self):
        for amount in (0, -1, "nan", "inf", "bad", 121, .0001):
            with self.subTest(amount=amount), self.assertRaises(frappe.ValidationError):
                purchases.record_material_payment(**{**self.values, "amount": amount})
        self.doc.outstanding_amount = 10
        with self.assertRaises(frappe.ValidationError):
            purchases.record_material_payment(**self.values)
        self.payment.insert.assert_not_called()

    def test_wrong_account_and_currency_bank_reference_hold_and_permissions(self):
        for key, value in (("company", "Company B"), ("account_currency", "USD"),
                           ("is_group", 1), ("disabled", 1), ("account_type", "Expense"),
                           ("account_type", "Bank")):
            with self.subTest(key=key, value=value):
                previous = self.account[key]
                self.account[key] = value
                with self.assertRaises(frappe.ValidationError):
                    purchases.record_material_payment(**self.values)
                self.account[key] = previous
        self.doc.invoice_is_blocked.return_value = True
        with self.assertRaises(frappe.ValidationError):
            purchases.record_material_payment(**self.values)
        self.doc.invoice_is_blocked.return_value = False
        frappe.has_permission.side_effect = frappe.PermissionError
        with self.assertRaises(frappe.PermissionError):
            purchases.record_material_payment(**self.values)
        self.payment.insert.assert_not_called()

    def test_same_request_returns_existing_payment_without_submitting_again(self):
        self.db.get_value.return_value = "PAY-1"
        self.payment.docstatus = 1
        self.payment.company = "Company A"
        self.payment.paid_from = "Cash A"
        self.payment.paid_amount = 30
        self.payment.posting_date = self.payment.reference_date = "2026-10-01"
        self.payment.reference_no = ""
        self.payment.mode_of_payment = "Cash"
        self.payment.references[0].allocated_amount = 30
        self.doc.outstanding_amount = 0
        self.assertEqual(purchases.record_material_payment(**self.values), "PAY-1")
        self.payment.submit.assert_not_called()
        with self.assertRaises(frappe.ValidationError):
            purchases.record_material_payment(**{**self.values, "amount": 40})

    def test_bank_payment_accepts_reference_and_rejects_disabled_method(self):
        self.account.account_type = "Bank"
        self.assertEqual(purchases.record_material_payment(
            **{**self.values, "reference_no": "TRANSFER-1"}), "PAY-1")
        self.assertEqual(self.payment.reference_no, "TRANSFER-1")
        self.mode.enabled = 0
        with self.assertRaises(frappe.ValidationError):
            purchases.record_material_payment(**{**self.values, "reference_no": "TRANSFER-2"})

    def test_payment_dates_and_complex_invoices_use_standard_validation(self):
        for date in ("2025-12-31", "2026-10-22", ""):
            with self.subTest(date=date), self.assertRaises(frappe.ValidationError):
                purchases.record_material_payment(**{**self.values, "posting_date": date})
        for key, value in (("docstatus", 0), ("is_return", 1), ("apply_tds", 1),
                           ("payment_terms_template", "Terms"), ("currency", "USD")):
            with self.subTest(key=key):
                old = self.doc.get(key)
                self.doc[key] = value
                self.assertTrue(purchases.quick_payment_reason(self.doc))
                self.doc[key] = old

    def test_history_partial_full_and_cancelled_payments(self):
        frappe.get_all.return_value = [frappe._dict(
            posting_date=f"2026-10-0{i}", voucher_type="Payment Entry", voucher_no=f"PAY-{i}",
            amount_in_account_currency=-amount,
        ) for i, amount in ((1, 30), (2, 90))]
        frappe.get_list.return_value = [frappe._dict(name="PAY-C", posting_date="2026-10-01", allocated_amount=10)]
        self.doc.outstanding_amount = 0
        self.doc.status = "Paid"
        result = purchases.get_material_payment_history("PINV-1")
        self.assertEqual(result["paid"], 120)
        self.assertEqual(result["adjustments"], 0)
        self.assertFalse(result["quick_payment"])
        active = [row for row in result["events"] if not row.get("cancelled")]
        self.assertEqual([row["balance"] for row in active], [120, 90, 0])
        self.assertEqual([row["status"] for row in active], ["Unpaid", "Partly Paid", "Paid"])
        self.assertEqual(sum(bool(row.get("cancelled")) for row in result["events"]), 1)

    def test_write_off_and_restricted_payments_are_not_reported_as_cash(self):
        self.doc.write_off_amount = 20
        self.doc.outstanding_amount = 70
        frappe.get_all.return_value = [frappe._dict(posting_date="2026-10-01", voucher_type="Payment Entry",
                                                   voucher_no="PRIVATE", amount_in_account_currency=-30)]
        frappe.has_permission.side_effect = lambda *args, **kwargs: not kwargs.get("doc")
        result = purchases.get_material_payment_history("PINV-1")
        self.assertTrue(result["restricted"])
        self.assertIsNone(result["paid"])
        self.assertIsNone(result["adjustments"])
        self.assertTrue(all(row.get("voucher_no") != "PRIVATE" for row in result["events"]))
        self.assertEqual(result["events"][-1]["balance"], 70)

    def test_rounding_disabled_uses_grand_total(self):
        self.doc.grand_total = 120.24
        self.doc.disable_rounded_total = 1
        self.assertEqual(purchases.invoice_total(self.doc), 120.24)
