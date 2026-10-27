from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core.overrides.project import (
    get_project_cost_entries, get_project_invoice_adjustments, get_site_live_summary,
)
from construction_core.construction_core.report.project_cost_detail.project_cost_detail import execute


class TestProjectDashboard(TestCase):
    def setUp(self):
        self.project = frappe._dict(
            name="SITE-A", company="Company A", estimated_costing=12000,
            expected_start_date=None, expected_end_date=None,
        )
        self.project.check_permission = Mock()
        self.patches = [
            patch("frappe.get_doc", return_value=self.project),
            patch("frappe.get_cached_value", return_value="EUR"),
            patch("frappe.get_list"),
            patch("construction_core.overrides.project._", side_effect=lambda text: text),
            patch("construction_core.construction_core.report.project_cost_detail.project_cost_detail._", side_effect=lambda text: text),
            patch("construction_core.site_labor.can_view", return_value=False),
        ]
        self.get_doc, self.get_currency, self.get_list, *_ = [p.start() for p in self.patches]
        for p in self.patches:
            self.addCleanup(p.stop)
        for item in (
            patch("frappe.get_all", return_value=[]),
            patch("frappe.get_precision", return_value=2),
            patch("frappe.get_system_settings", return_value="Banker's Rounding (legacy)"),
        ):
            item.start()
            self.addCleanup(item.stop)

    def purchase(self, **values):
        row = frappe._dict({
            "name": "PINV-1", "posting_date": "2026-10-21", "party": "Supplier",
            "project": "SITE-A", "line_name": "LINE-1", "line_project": "SITE-A",
            "item_code": "CEMENT", "description": "Cement", "qty": 20,
            "uom": "Nos", "amount": 280, **values,
        })
        row.setdefault("base_net_total", row.amount)
        row.setdefault("base_grand_total", row.base_net_total)
        row.setdefault("base_rounded_total", 0)
        row.setdefault("disable_rounded_total", 1)
        return row

    def expense(self, **values):
        return frappe._dict({
            "name": "EXP-1", "posting_date": "2026-10-21", "party": "Employee",
            "project": "SITE-A", "line_name": "EXP-LINE-1", "line_project": "SITE-A",
            "category": "Transport", "description": "Fuel", "amount": 75, **values,
        })

    def test_totals_returns_units_and_company_currency(self):
        self.get_list.side_effect = [[
            self.purchase(),
            self.purchase(name="RETURN-1", qty=-2, amount=-28),
            self.purchase(name="PINV-2", uom="Bag", qty=1, amount=14, posting_date="2026-11-01"),
        ], [self.expense()]]
        result = get_site_live_summary("SITE-A")
        self.assertEqual(result["currency"], "EUR")
        self.assertEqual(result["materials_cost"], 266)
        self.assertEqual(result["site_expenses"], 75)
        self.assertEqual(result["total_spent"], 341)
        self.assertEqual(result["remaining_budget"], 11659)
        self.assertEqual(result["invoice_count"], 3)
        self.assertEqual(result["expense_count"], 1)
        by_unit = {row["uom"]: row for row in result["materials"]}
        self.assertEqual(by_unit["Nos"]["qty"], 18)
        self.assertEqual(by_unit["Nos"]["amount"], 252)
        self.assertEqual(by_unit["Bag"]["qty"], 1)
        self.assertEqual(result["monthly"], [
            {"month": "2026-10", "materials_cost": 252, "site_expenses": 75},
            {"month": "2026-11", "materials_cost": 14, "site_expenses": 0},
        ])

    def test_mixed_projects_header_fallback_and_date_filters(self):
        self.get_list.side_effect = [[
            self.purchase(line_project="SITE-B"),
            self.purchase(project="SITE-B"),
            self.purchase(line_project=None),
            self.purchase(line_name=None),
        ], [self.expense(line_project="SITE-B"), self.expense(line_project=None)]]
        _, _, entries = get_project_cost_entries("SITE-A", "2026-10-01", "2026-10-31")
        self.assertEqual(len(entries), 3)
        self.assertEqual(sum(row.amount for row in entries), 635)
        for call in self.get_list.call_args_list:
            doctype = call.args[0]
            filters = call.kwargs["filters"]
            self.assertIn([doctype, "docstatus", "=", 1], filters)
            self.assertIn([doctype, "company", "=", "Company A"], filters)
            self.assertEqual(call.kwargs["limit_page_length"], 0)
            if doctype == "Purchase Invoice":
                self.assertIn("items.base_net_amount as amount", call.kwargs["fields"])
            else:
                self.assertIn([doctype, "approval_status", "=", "Approved"], filters)
            self.assertTrue(any(row[1:3] == ["posting_date", ">="] for row in filters))
            self.assertTrue(any(row[1:3] == ["posting_date", "<="] for row in filters))

    def test_project_access_is_checked_before_transaction_queries(self):
        self.project.check_permission.side_effect = frappe.PermissionError
        with self.assertRaises(frappe.PermissionError):
            get_site_live_summary("SITE-A")
        self.get_list.assert_not_called()
        self.project.check_permission.assert_called_once_with("read")

    def test_transaction_permission_failure_is_not_reported_as_zero_cost(self):
        self.get_list.side_effect = frappe.PermissionError
        with self.assertRaises(frappe.PermissionError):
            get_site_live_summary("SITE-A")
        frappe.get_all.assert_not_called()

    def test_empty_project_and_recent_limit_do_not_limit_totals(self):
        self.get_list.side_effect = [[], []]
        self.assertEqual(get_site_live_summary("SITE-A")["total_spent"], 0)
        self.get_list.side_effect = [[self.purchase() for _ in range(25)], []]
        result = get_site_live_summary("SITE-A")
        self.assertEqual(result["total_spent"], 7000)
        self.assertEqual(len(result["transactions"]), 20)
        self.assertEqual(result["materials"][0]["qty"], 500)

    @patch("frappe.throw", side_effect=frappe.ValidationError)
    def test_invalid_date_range(self, throw):
        with self.assertRaises(frappe.ValidationError):
            get_project_cost_entries("SITE-A", "2026-11-01", "2026-10-01")
        self.get_list.assert_not_called()

    def test_report_matches_dashboard_and_cost_type_filter(self):
        purchases, expenses = [self.purchase()], [self.expense()]
        self.get_list.side_effect = [purchases, expenses, purchases, expenses, purchases, expenses]
        dashboard = get_site_live_summary("SITE-A")
        columns, entries, _, _, summary = execute({"project": "SITE-A"})
        self.assertEqual(sum(row.amount for row in entries), dashboard["total_spent"])
        self.assertEqual(summary[-1]["value"], dashboard["total_spent"])
        self.assertTrue(any(column.get("options") == "currency" for column in columns))
        _, entries, _, _, summary = execute({"project": "SITE-A", "cost_type": "Expenses"})
        self.assertEqual(len(entries), 1)
        self.assertEqual(summary[-1]["value"], 75)

    def test_full_invoice_total_is_counted_once_and_materials_keep_net_prices(self):
        header = dict(base_net_total=1000, base_grand_total=1220)
        rows = [self.purchase(amount=600, **header),
                self.purchase(amount=400, line_name="LINE-2", **header)]
        frappe.get_all.return_value = [frappe._dict(
            parent="PINV-1", project="SITE-A", base_net_amount=row.amount,
        ) for row in rows]
        self.get_list.side_effect = [rows, [self.expense()], rows, [self.expense()]]
        dashboard = get_site_live_summary("SITE-A")
        self.assertEqual(dashboard["materials_cost"], 1220)
        self.assertEqual(dashboard["materials_before_tax"], 1000)
        self.assertEqual(dashboard["total_spent"], 1295)
        self.assertEqual(dashboard["remaining_budget"], 10705)
        self.assertEqual(dashboard["invoice_count"], 1)
        self.assertEqual(dashboard["materials"][0]["amount"], 1000)
        self.assertEqual(dashboard["monthly"][0]["materials_cost"], 1220)
        _, entries, _, _, summary = execute({"project": "SITE-A"})
        adjustments = [row for row in entries if row.is_invoice_adjustment]
        self.assertEqual(len(adjustments), 1)
        self.assertEqual(adjustments[0].amount, 220)
        self.assertIsNone(adjustments[0].qty)
        self.assertEqual(sum(row.amount for row in entries), dashboard["total_spent"])
        self.assertEqual(summary[-1]["value"], dashboard["total_spent"])
        frappe.get_all.assert_called_with("Purchase Invoice Item", filters={
            "parent": ["in", ["PINV-1"]], "parenttype": "Purchase Invoice",
        }, fields=["parent", "project", "base_net_amount"], order_by="parent, idx")

    def test_returns_discounted_totals_rounding_and_deducted_charges(self):
        cases = [
            (-1000, -1220, 0, 1, -1220),
            (900, 1098, 0, 1, 1098),
            (1000, 1220.49, 1220, 0, 1220),
            (1000, 1220.49, 1220, 1, 1220.49),
            (1000, 900, 0, 1, 900),
        ]
        for net, grand, rounded, disabled, expected in cases:
            with self.subTest(net=net, grand=grand, disabled=disabled):
                row = self.purchase(amount=net, base_net_total=net, base_grand_total=grand,
                                    base_rounded_total=rounded, disable_rounded_total=disabled)
                self.get_list.side_effect = [[row], []]
                frappe.get_all.return_value = [frappe._dict(
                    parent=row.name, project="SITE-A", base_net_amount=net,
                )]
                result = get_site_live_summary("SITE-A")
                self.assertEqual(result["materials_cost"], expected)
                self.assertEqual(result["materials_before_tax"], net)

    def test_shared_invoice_charges_follow_row_projects_and_header_fallback(self):
        header = dict(project="SITE-B", base_net_total=1000, base_grand_total=1220)
        rows = [self.purchase(amount=300, **header),
                self.purchase(amount=700, line_name="LINE-2", line_project=None, **header)]
        frappe.get_all.return_value = [
            frappe._dict(parent="PINV-1", project="SITE-A", base_net_amount=300),
            frappe._dict(parent="PINV-1", project=None, base_net_amount=700),
        ]
        a = get_project_invoice_adjustments(rows, "SITE-A", "EUR")
        b = get_project_invoice_adjustments(rows, "SITE-B", "EUR")
        self.assertEqual(sum(row.amount for row in a), 66)
        self.assertEqual(sum(row.amount for row in b), 154)
        self.assertEqual(sum(row.amount for row in a + b), 220)

    def test_shared_rounding_reconciles_and_zero_value_lines_can_carry_charges(self):
        rows = [self.purchase(line_project=site, amount=1, base_net_total=3,
                              base_grand_total=3.01) for site in ("SITE-A", "SITE-B", "SITE-C")]
        frappe.get_all.return_value = [frappe._dict(
            parent="PINV-1", project=row.line_project, base_net_amount=1,
        ) for row in rows]
        adjustments = [entry for site in ("SITE-A", "SITE-B", "SITE-C")
                       for entry in get_project_invoice_adjustments(rows, site, "EUR")]
        self.assertEqual(sum(entry.amount for entry in adjustments), .01)
        row = self.purchase(amount=0, base_net_total=0, base_grand_total=20)
        frappe.get_all.return_value = [frappe._dict(
            parent="PINV-1", project="SITE-A", base_net_amount=0,
        )]
        self.get_list.side_effect = [[row], []]
        self.assertEqual(get_site_live_summary("SITE-A")["materials_cost"], 20)
