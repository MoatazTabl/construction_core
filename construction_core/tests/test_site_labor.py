from decimal import Decimal
import json
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import site_labor as labor, site_payroll as payroll
from construction_core.construction_core.report.site_labor_detail.site_labor_detail import execute


class LaborTestCase(TestCase):
    def setUp(self):
        for item in (
            patch.object(labor, "_", side_effect=lambda value: value),
            patch.object(payroll, "_", side_effect=lambda value: value),
            patch.object(frappe, "throw", side_effect=lambda value, exc=frappe.ValidationError: (_ for _ in ()).throw(exc(value))),
        ):
            item.start()
            self.addCleanup(item.stop)

    def data(self, kind="Hourly", **values):
        return {"precision": 2, "company": "CO", "settings": {"custom_site_pay_type": kind},
                "workdays": [], "adjustments": [], "base": 0, "overtime": 0, "late": 0,
                "credits": 0, "deductions": 0, "net": 0, **values}

    def day(self, **values):
        return {"review": "REVIEW", "base_amount": 96, "overtime_amount": 36, "late_deduction": 0, **values}

    def visit(self, project="A", regular=14400, overtime=0):
        return {"project": project, "regular_seconds": regular, "overtime_seconds": overtime}


class TestAllocations(LaborTestCase):
    def test_largest_remainders_conserve_money_and_never_create_negative_shares(self):
        for precision in (0, 2, 3):
            for cents in (1, 2, 5, 10001):
                amount = Decimal(cents).scaleb(-precision)
                result = labor.split(amount, dict(C=1, A=1, B=1, D=1), precision)
                self.assertEqual(sum(result.values()), amount)
                self.assertTrue(all(value >= 0 for value in result.values()))
        self.assertEqual(labor.split("0.02", {"D": 1, "C": 1, "B": 1, "A": 1}, 2),
                         {"D": 0, "C": 0, "B": Decimal(".01"), "A": Decimal(".01")})
        for amount, weights in ((1, {}), (1, {"A": -1}), (-1, {"A": 1}), (".001", {"A": 1})):
            with self.assertRaises(frappe.ValidationError):
                labor.split(amount, weights, 2)

    def test_hourly_and_daily_use_saved_day_components_and_separate_time_weights(self):
        visits = {"REVIEW": [self.visit(), self.visit("B", overtime=7200)]}
        for kind in ("Hourly", "Daily"):
            result = labor.calculate(self.data(kind, base=96, overtime=36, net=132, workdays=[self.day()]), visits, {"A": "CCA", "B": "CCB"})
            first, second = result["rows"]
            self.assertEqual((first["base"], second["base"], first["overtime"], second["overtime"]), (48, 48, 0, 36))
            self.assertEqual((first["net"], second["net"]), (48, 84))

    def test_monthly_base_follows_all_period_hours_and_overtime_remains_at_its_site(self):
        visits = {"REVIEW": [self.visit(regular=3600), self.visit("B", regular=3600, overtime=3600)]}
        result = labor.calculate(self.data("Monthly", base=100.01, overtime=18, net=118.01,
            workdays=[self.day(base_amount=0, overtime_amount=18)]), visits, {"A": "CCA", "B": "CCB"})
        self.assertEqual([row["base"] for row in result["rows"]], [33.34, 66.67])
        self.assertEqual([row["overtime"] for row in result["rows"]], [0, 18])

    def test_zero_site_hours_go_to_company_and_zero_salary_is_supported(self):
        result = labor.calculate(self.data("Monthly", base=300, net=300), {}, {"": "MAIN"})
        self.assertEqual((result["rows"][0]["project"], result["company_cost"], result["unallocated_count"]), ("", 300, 0))
        self.assertEqual(labor.calculate(self.data(), {}, {})["rows"], [])

    def test_late_first_arrival_adjustments_non_site_and_negative_site_cost(self):
        adjustments = [{"salary_component": "Site Adjustment Credit", "amount": 10},
                       {"salary_component": "Site Adjustment Deduction", "amount": 50, "custom_site_project": "B"}]
        result = labor.calculate(self.data(base=96, overtime=0, late=2, credits=10, deductions=50, net=54,
            adjustments=adjustments, workdays=[self.day(overtime_amount=0, late_deduction=2)]),
            {"REVIEW": [self.visit(), self.visit("B")]}, {"": "MAIN", "A": "CCA", "B": "CCB"})
        by_site = {row["project"]: row for row in result["rows"]}
        self.assertEqual((by_site["A"]["late"], by_site["B"]["late"]), (2, 0))
        self.assertEqual((by_site["B"]["net"], result["company_cost"]), (-2, 10))

    def test_zero_net_unresolved_rows_still_block_finalization_and_bad_components_fail(self):
        result = labor.calculate(self.data("Monthly", base=10, deductions=10, net=0,
            adjustments=[{"salary_component": "Site Adjustment Deduction", "amount": 10}]), {}, {})
        self.assertEqual((result["unallocated_amount"], result["unallocated_count"]), (0, 1))
        with self.assertRaisesRegex(frappe.ValidationError, "reconcile"):
            labor.calculate(self.data(base=1, net=1), {}, {})

    def test_saved_formats_and_legacy_are_explicit(self):
        self.assertIsNone(labor.allocations({"base": 10}))
        self.assertIsNone(labor.allocations(None))
        with self.assertRaises(frappe.ValidationError):
            labor.allocations({"labor_allocations": {"version": 2}})
        self.assertIn("excluded", labor.legacy_warning(1))

    def test_cost_centers_and_project_company_are_validated_without_silent_fallback(self):
        doc = frappe._dict(company="CO", is_group=0, disabled=0, check_permission=Mock())
        with patch.object(frappe, "db", Mock()), patch.object(frappe, "get_doc", return_value=doc):
            self.assertEqual(labor.cost_center("CCA", "CO"), "CCA")
            for field, value in (("company", "OTHER"), ("is_group", 1), ("disabled", 1)):
                before = doc[field]
                doc[field] = value
                self.assertIsNone(labor.cost_center("CCA", "CO"))
                doc[field] = before
            self.assertIsNone(labor.cost_center(None, "CO"))
            doc.company = "OTHER"
            with self.assertRaises(frappe.ValidationError):
                labor.check_project("A", "CO")


class TestLaborVisibility(LaborTestCase):
    def test_non_manager_project_path_never_reads_salary(self):
        with patch.object(labor, "can_view", return_value=False), patch.object(labor, "get_rows") as read:
            self.assertEqual(labor.project_entries("A", "CO"), ([], ""))
            read.assert_not_called()

    def test_direct_report_requires_manager_and_does_not_trust_its_ui_roles(self):
        with patch.object(payroll, "_manager", side_effect=frappe.PermissionError), patch.object(frappe, "get_list") as read:
            with self.assertRaises(frappe.PermissionError):
                execute({"company": "CO"})
            read.assert_not_called()

    def test_read_uses_finalized_period_end_native_permissions_and_saved_values(self):
        saved = labor.calculate(self.data("Monthly", base=12, net=12), {}, {"": "OLD MAIN"})
        slip = frappe._dict(name="SS", employee="EMP", employee_name="Employee", company="CO", currency="EUR",
            custom_site_snapshot=json.dumps({"labor_allocations": saved}), start_date="2026-09-01", end_date="2026-09-30")
        with patch.object(payroll, "_manager"), patch.object(frappe, "has_permission", return_value=True), \
                patch.object(frappe, "get_list", return_value=[slip]) as read, \
                patch.object(payroll, "slip_has_permission", return_value=True) as access:
            rows, legacy = labor.get_rows("CO", from_date="2026-09-01", to_date="2026-09-30")
            self.assertEqual((rows[0].cost_center, rows[0].net, rows[0].accounting_status, legacy), ("OLD MAIN", 12, "Not posted", 0))
            filters = read.call_args.kwargs["filters"]
            self.assertEqual(filters["docstatus"], 1)
            self.assertEqual(str(filters["end_date"][1][0]), "2026-09-01")
            access.return_value = False
            self.assertEqual(labor.get_rows("CO"), ([], 0))

    def test_own_slip_permission_does_not_grant_manager_access_to_restricted_project_costs(self):
        slip = frappe._dict(name="SS", employee="EMP", company="CO", custom_site_snapshot=json.dumps({
            "labor_allocations": {"version": 1, "rows": [{"project": "SECRET"}]}}))
        with patch.object(payroll, "_manager"), patch.object(frappe, "get_list", return_value=[slip]), \
                patch.object(payroll, "slip_has_permission", return_value=True), \
                patch.object(frappe, "has_permission", side_effect=lambda dt, *a, **kw: dt != "Project"):
            self.assertEqual(labor.get_rows("CO"), ([], 0))

    def test_adjustment_and_salary_permissions_include_adjustment_only_projects(self):
        doc = frappe._dict(employee="EMP", company="CO", custom_site_adjustment=1, custom_site_project="SECRET")
        with patch.object(frappe, "get_roles", return_value=["HR Manager"]), \
                patch.object(frappe, "has_permission", side_effect=lambda dt, *a, **kw: dt != "Project"):
            self.assertFalse(payroll.adjustment_has_permission(doc, "manager@example.invalid"))
            doc.custom_site_payroll = 1
            doc.custom_site_snapshot = json.dumps({"labor_allocations": {"version": 1, "rows": [{"project": "SECRET"}]}})
            with patch.object(frappe, "db", Mock()):
                self.assertFalse(payroll.slip_has_permission(doc, "manager@example.invalid"))
