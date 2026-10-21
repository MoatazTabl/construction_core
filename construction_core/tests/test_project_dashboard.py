from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core.overrides.project import get_project_cost_entries, get_site_live_summary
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
        ]
        self.get_doc, self.get_currency, self.get_list, *_ = [p.start() for p in self.patches]
        for p in self.patches:
            self.addCleanup(p.stop)

    def purchase(self, **values):
        return frappe._dict({
            "name": "PINV-1", "posting_date": "2026-10-21", "party": "Supplier",
            "project": "SITE-A", "line_name": "LINE-1", "line_project": "SITE-A",
            "item_code": "CEMENT", "description": "Cement", "qty": 20,
            "uom": "Nos", "amount": 280, **values,
        })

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
