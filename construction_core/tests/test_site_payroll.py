from datetime import date, datetime
import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import site_payroll as payroll
from construction_core.tests.test_attendance_reviews import visit


class PayrollTestCase(TestCase):
    def setUp(self):
        for item in (
            patch.object(payroll, "_", side_effect=lambda message: message),
            patch.object(frappe, "throw", side_effect=lambda message, exc=frappe.ValidationError: (_ for _ in ()).throw(exc(message))),
        ):
            item.start()
            self.addCleanup(item.stop)


class TestSitePayCalculations(PayrollTestCase):
    def employee(self, kind="Hourly", rate=12, **values):
        return frappe._dict(custom_site_pay_type=kind, custom_site_base_rate=rate,
            custom_site_overtime_multiplier=1.5, custom_site_normal_days=26,
            date_of_joining=date(2020, 1, 1), relieving_date=None, **values)

    def day(self, **values):
        return {"review": "REVIEW", "work_date": "2026-09-15", "regular_seconds": 28800,
                "overtime_seconds": 0, "late_minutes": 0, **values}

    def calculate(self, employee=None, days=None, apply=False):
        return payroll.calculate_pay(employee or self.employee(), date(2026, 9, 1), date(2026, 9, 30),
                                     days or [self.day()], 2, apply)

    def test_hourly_daily_partial_day_and_approved_overtime(self):
        for employee in (self.employee(), self.employee("Daily", 96)):
            result = self.calculate(employee, [self.day(regular_seconds=14400, overtime_seconds=3600)])
            self.assertEqual((result["base"], result["overtime"], result["hourly_rate"]), (48, 18, 12))

    def test_monthly_is_fixed_including_days_without_attendance(self):
        result = payroll.calculate_pay(self.employee("Monthly", 2496), date(2026, 9, 1), date(2026, 9, 30), [], 2)
        self.assertEqual(result["base"], 2496)
        self.assertEqual(result["hourly_rate"], 12)
        self.assertEqual(result["workdays"], [])

    def test_calendar_proration_including_leap_month_and_joining_leaving_day(self):
        employee = self.employee("Monthly", 2900)
        employee.date_of_joining = date(2024, 2, 15)
        self.assertEqual(payroll.calculate_pay(employee, date(2024, 2, 1), date(2024, 2, 29), [], 2)["base"], 1500)
        employee.date_of_joining, employee.relieving_date = date(2020, 1, 1), date(2024, 2, 14)
        self.assertEqual(payroll.calculate_pay(employee, date(2024, 2, 1), date(2024, 2, 29), [], 2)["base"], 1400)

    def test_lateness_25_minus_15_at_twelve_euros_is_two_euros(self):
        day = self.day(delay_minutes=25, allowance_minutes=15, late_minutes=10)
        self.assertEqual(self.calculate(self.employee("Monthly", 2496), [day])["late"], 0)
        result = self.calculate(self.employee("Monthly", 2496), [day], True)
        self.assertEqual(result["late"], 2)
        self.assertEqual(result["workdays"][0]["allowance_minutes"], 15)
        for kind, rate in (("Hourly", 12), ("Daily", 96)):
            with self.assertRaisesRegex(frappe.ValidationError, "already exclude"):
                self.calculate(self.employee(kind, rate), [day], True)

    def test_no_plan_no_delay_or_within_allowance_deducts_nothing(self):
        for day in (self.day(), self.day(delay_minutes=15, allowance_minutes=15)):
            self.assertEqual(self.calculate(self.employee("Monthly", 2496), [day], True)["late"], 0)

    def test_round_each_component_half_up_without_rounding_hours(self):
        result = self.calculate(self.employee(rate=18), [self.day(regular_seconds=1), self.day(regular_seconds=1)])
        self.assertEqual(result["base"], 0.02)
        self.assertEqual(result["workdays"][0]["base_amount"], 0.01)
        self.assertEqual(result["workdays"][0]["regular_seconds"], 1)

    def test_reject_invalid_rates_divisors_and_payable_seconds(self):
        for field, invalid in (("custom_site_base_rate", float("nan")), ("custom_site_base_rate", -1),
                               ("custom_site_overtime_multiplier", float("inf")), ("custom_site_normal_days", 0),
                               ("custom_site_normal_days", 32)):
            employee = self.employee("Monthly", 2496)
            employee[field] = invalid
            with self.assertRaises(frappe.ValidationError):
                self.calculate(employee)
        with self.assertRaises(frappe.ValidationError):
            self.calculate(days=[self.day(regular_seconds=28801)])
        with self.assertRaises(frappe.ValidationError):
            self.calculate(days=[self.day(overtime_seconds=-1)])

    def test_periods_use_monday_and_calendar_month(self):
        self.assertEqual(payroll.period_dates("2026-10-25", "Weekly"), (date(2026, 10, 19), date(2026, 10, 25)))
        self.assertEqual(payroll.period_dates("2024-02-18", "Monthly"), (date(2024, 2, 1), date(2024, 2, 29)))
        for value, frequency in (("garbage", "Monthly"), ("2026-10-25", "Daily")):
            with self.assertRaises(frappe.ValidationError):
                payroll.period_dates(value, frequency)

    def test_payroll_dates_are_explicit_and_never_default_invalid_input_to_today(self):
        self.assertEqual(payroll._date("2026-09-15"), date(2026, 9, 15))
        for value in (None, "", "undefined", "2026-02-30", "15/09/2026"):
            with self.assertRaises(frappe.ValidationError):
                payroll._date(value)


class TestSitePayrollGuards(PayrollTestCase):
    def setUp(self):
        super().setUp()
        self.db = Mock()
        for item in (patch.object(frappe, "db", self.db), patch.object(payroll, "lock_employee"),
                     patch.object(frappe, "flags", frappe._dict()),
                     patch.object(frappe, "local", frappe._dict(response_headers={})),
                     patch.object(frappe, "session", frappe._dict(user="worker@example.com"))):
            item.start()
            self.addCleanup(item.stop)

    def test_native_site_save_and_cancel_cannot_bypass_manager_apis(self):
        doc = frappe._dict(employee="EMP", custom_site_payroll=1)
        with patch.object(payroll, "_is_site_slip", return_value=True):
            for guard in (payroll.guard_slip, payroll.before_submit, payroll.before_cancel):
                with self.assertRaises(frappe.PermissionError):
                    guard(doc)
        with patch.object(payroll, "_is_site_slip", return_value=False):
            payroll.guard_slip(doc)
            payroll.validate_slip(doc)
            payroll.before_submit(doc)
            payroll.before_cancel(doc)

    def test_only_hr_or_system_managers_can_prepare_pay(self):
        with patch.object(frappe, "get_roles", return_value=["Employee", "Projects Manager"]):
            with self.assertRaises(frappe.PermissionError):
                payroll._manager()
        with patch.object(frappe, "get_roles", return_value=["HR Manager"]):
            payroll._manager()
        self.assertEqual(frappe.local.response_headers["Cache-Control"], "no-store")

    def test_overlap_including_ordinary_slips_and_week_month_collisions(self):
        self.db.sql.return_value = [frappe._dict(name="ORDINARY", docstatus=1, custom_site_payroll=0)]
        with self.assertRaisesRegex(frappe.ValidationError, "overlaps"):
            payroll._overlap("EMP", date(2026, 9, 1), date(2026, 9, 30))
        self.db.sql.return_value = [frappe._dict(name="DRAFT", docstatus=0, custom_site_payroll=1,
                                               start_date=date(2026, 9, 1), end_date=date(2026, 9, 30))]
        self.assertEqual(payroll._overlap("EMP", date(2026, 9, 1), date(2026, 9, 30)), "DRAFT")

    def test_ordinary_native_slip_cannot_overlap_site_salary_after_assignment_change(self):
        doc = frappe._dict(name="ORDINARY", employee="EMP", start_date="2026-09-14", end_date="2026-09-20")
        self.db.sql.return_value = [("SITE-SLIP",)]
        with patch.object(payroll, "_is_site_slip", return_value=False):
            with self.assertRaisesRegex(frappe.ValidationError, "overlaps"):
                payroll.validate_slip(doc)
        self.assertIn("custom_site_payroll=1", self.db.sql.call_args.args[0])

    def test_submission_retries_return_same_submitted_slip(self):
        args = ["SLIP", "source", "request-1234567890", True, True]
        doc = frappe._dict(name="SLIP", docstatus=1, custom_site_submission_hash=payroll.reviews._digest(args), check_permission=Mock())
        with patch.object(payroll, "_employee"), patch.object(frappe, "get_doc", return_value=doc):
            self.assertEqual(payroll.submit_salary(*args), {"salary_slip": "SLIP"})

    def test_stale_missing_ack_and_current_period_cannot_submit(self):
        doc = frappe._dict(name="SLIP", employee="EMP", custom_site_payroll=1, custom_site_confirmed=1,
                          custom_site_fingerprint="old", start_date="2026-10-01", end_date="2026-10-31", payroll_frequency="Monthly")
        with payroll.payroll_write("submit"), patch.object(payroll, "_employee"), patch.object(payroll, "_is_site_slip", return_value=True), \
                patch.object(payroll, "_build", return_value={"fingerprint": "new"}):
            with self.assertRaisesRegex(frappe.ValidationError, "changed"):
                payroll.before_submit(doc)
        with payroll.payroll_write("submit"), patch.object(payroll, "_employee"), patch.object(payroll, "_is_site_slip", return_value=True), \
                patch.object(payroll, "_build", return_value={"fingerprint": "old", "labor_allocations": {"unallocated_count": 0}}), patch.object(payroll, "today", return_value="2026-10-26"):
            with self.assertRaisesRegex(frappe.ValidationError, "completed"):
                payroll.before_submit(doc)

    def test_accounting_reference_and_native_backlinks_protect_cancellation(self):
        doc = frappe._dict(employee="EMP", custom_site_payroll=1, custom_site_cancellation_reason="Correction", journal_entry="JV")
        with payroll.payroll_write("cancel"), patch.object(payroll, "_employee"), patch.object(payroll, "_is_site_slip", return_value=True):
            with self.assertRaisesRegex(frappe.ValidationError, "accounting"):
                payroll.before_cancel(doc)

    def test_new_visit_in_finalized_period_is_blocked_but_other_period_is_allowed(self):
        source = visit(start=datetime(2026, 9, 15, 8))
        source.get_doc_before_save = lambda: None
        self.db.sql.return_value = [frappe._dict(start_date=date(2026, 9, 1), end_date=date(2026, 9, 30))]
        with patch.object(payroll.reviews, "workdays", return_value={"2026-09-15": [source]}):
            with self.assertRaisesRegex(frappe.ValidationError, "protects"):
                payroll.protect_attendance(source)
        self.db.sql.return_value = [frappe._dict(start_date=date(2026, 8, 1), end_date=date(2026, 8, 31))]
        with patch.object(payroll.reviews, "workdays", return_value={"2026-09-15": [source]}):
            payroll.protect_attendance(source)

    def test_unconsumed_adjustment_cancellation_keeps_native_link_checks(self):
        doc = frappe._dict(name="ADJ", docstatus=1, custom_site_adjustment=1, flags=frappe._dict(),
                          check_permission=Mock(), add_comment=Mock(), cancel=Mock(side_effect=frappe.LinkExistsError("Used")))
        with patch.object(payroll, "_employee"), patch.object(payroll, "_adjustment_sites"), patch.object(frappe, "get_doc", return_value=doc):
            with self.assertRaises(frappe.LinkExistsError):
                payroll.cancel_adjustment("ADJ", "Correction")
        doc.cancel.assert_called_once_with()
        self.assertTrue(doc.flags.ignore_permissions)
        self.assertFalse(doc.flags.get("ignore_links"))

    def test_subsecond_visits_compare_native_snapshot_precision_and_keep_saved_seconds(self):
        source = visit(start=datetime(2026, 9, 15, 8, 25, 0, 123456), end=datetime(2026, 9, 15, 18, 25, 0, 654321))
        values = payroll.reviews.calculate([source])[0]
        for key, value in list(values.items()):
            if key.endswith("_seconds"):
                values[key] = float(payroll._money(payroll._number(value), 9))
        saved = Mock(session=source.name)
        saved.get.side_effect = values.get
        saved.as_dict.return_value = values
        review = SimpleNamespace(name="REVIEW", modified=datetime(2026, 9, 16), visits=[saved],
            regular_seconds=values["regular_seconds"], overtime_seconds=values["overtime_seconds"], approve_overtime=1)
        self.db.get_value.return_value = "REVIEW"
        with patch.object(payroll.reviews, "workdays", return_value={"2026-09-15": [source]}), \
                patch.object(payroll.reviews, "_access"), patch.object(frappe, "get_doc", return_value=review):
            result, _ = payroll._reviewed_days(frappe._dict(name="EMP", company="Company"), date(2026, 9, 1), date(2026, 9, 30))
        self.assertEqual(result[0]["overtime_seconds"], values["overtime_seconds"])

    def test_overnight_transfer_at_month_boundary_is_paid_once_in_starting_month(self):
        first = visit(start=datetime(2026, 9, 30, 22), end=datetime(2026, 10, 1, 2),
                      planned_start=datetime(2026, 9, 30, 22), checkout_request_id="transfer")
        second = visit("B", start=first.check_out, end=datetime(2026, 10, 1, 6), project="SITE-B",
                       check_in_source="Transfer", request_id="transfer", planned_start=datetime(2026, 10, 1, 8))
        grouped = payroll.reviews.group_workdays([first, second])
        rows = []
        for values in payroll.reviews.calculate([first, second]):
            saved = Mock(session=values["session"])
            saved.get.side_effect = values.get
            saved.as_dict.return_value = values
            rows.append(saved)
        review = SimpleNamespace(name="REVIEW", modified=datetime(2026, 10, 1, 8), visits=rows,
                                 regular_seconds=28800, overtime_seconds=0, approve_overtime=0)
        self.db.get_value.return_value = "REVIEW"
        with patch.object(payroll.reviews, "workdays", return_value=grouped), patch.object(payroll.reviews, "_access"), \
                patch.object(frappe, "get_doc", return_value=review):
            employee = frappe._dict(name="EMP", company="Company")
            september, _ = payroll._reviewed_days(employee, date(2026, 9, 1), date(2026, 9, 30))
            october, _ = payroll._reviewed_days(employee, date(2026, 10, 1), date(2026, 10, 31))
        self.assertEqual(september[0]["regular_seconds"], 28800)
        self.assertEqual(september[0]["work_date"], "2026-09-30")
        self.assertEqual(october, [])

    def test_adjustments_require_access_to_every_site_in_the_assigned_period(self):
        self.db.sql.return_value = [("Monthly",)]
        with patch.object(payroll.reviews, "workdays", return_value={"2026-09-15": [visit()]}), \
                patch.object(payroll.reviews, "_access", side_effect=frappe.PermissionError):
            with self.assertRaises(frappe.PermissionError):
                payroll._adjustment_sites("EMP", date(2026, 9, 30))

    def test_native_recalculation_cannot_inject_pay_components_or_double_proration(self):
        def row(component, amount, **values):
            return frappe._dict(salary_component=component, amount=amount, **values)
        base = row("Site Base Pay", 96)
        extra = row("Site Overtime", 18)
        credit = row("Site Adjustment Credit", 5, additional_salary="ADJ")
        snapshot = {"precision": 2, "base": 96, "overtime": 18, "late": 0, "credits": 5, "deductions": 0, "net": 119,
                    "adjustments": [{"name": "ADJ", "salary_component": "Site Adjustment Credit", "amount": 5}]}
        doc = frappe._dict(custom_site_snapshot=json.dumps(snapshot), earnings=[base, extra, credit], deductions=[],
                           employer_contributions=[], gross_pay=119, total_deduction=0, net_pay=119, base_net_pay=119,
                           set_net_total_in_words=Mock())
        with patch.object(payroll, "_is_site_slip", return_value=True), patch.object(payroll, "guard_slip"):
            payroll.validate_slip(doc)
            for field, changed in (("amount", 97), ("depends_on_payment_days", 1), ("salary_component", "Unexpected tax")):
                previous = base.get(field)
                base[field] = changed
                with self.assertRaises(frappe.ValidationError):
                    payroll.validate_slip(doc)
                base[field] = previous
            credit.additional_salary = "OTHER"
            with self.assertRaises(frappe.ValidationError):
                payroll.validate_slip(doc)

    def test_native_float_totals_keep_cents_without_whole_unit_rounding(self):
        snapshot = {"precision": 2, "base": 0.1, "overtime": 0.2, "late": 0, "credits": 0.3,
                    "deductions": 0.2, "net": 0.4, "adjustments": [
                        {"name": "CREDIT", "salary_component": "Site Adjustment Credit", "amount": 0.3},
                        {"name": "DEBIT", "salary_component": "Site Adjustment Deduction", "amount": 0.2}]}
        doc = frappe._dict(custom_site_snapshot=json.dumps(snapshot), earnings=[
            frappe._dict(salary_component="Site Base Pay", amount=0.1),
            frappe._dict(salary_component="Site Overtime", amount=0.2),
            frappe._dict(salary_component="Site Adjustment Credit", amount=0.3, additional_salary="CREDIT")],
            deductions=[frappe._dict(salary_component="Site Adjustment Deduction", amount=0.2, additional_salary="DEBIT")],
            employer_contributions=[], gross_pay=0.1+0.2+0.3, total_deduction=0.2,
            net_pay=0.1+0.2+0.3-0.2, rounded_total=0, base_net_pay=0.4, set_net_total_in_words=Mock())
        with patch.object(payroll, "_is_site_slip", return_value=True), patch.object(payroll, "guard_slip"):
            payroll.validate_slip(doc)
        self.assertEqual((doc.gross_pay, doc.net_pay, doc.rounded_total, doc.base_rounded_total), (0.6, 0.4, 0.4, 0.4))
        doc.set_net_total_in_words.assert_called_once_with()

    def test_site_adjustment_reads_do_not_grant_hr_users_extra_payroll_access(self):
        doc = frappe._dict(custom_site_adjustment=1, employee="EMP", company="Company")
        with patch.object(frappe, "get_roles", return_value=["HR User"]):
            self.assertFalse(payroll.adjustment_has_permission(doc))
            self.assertIn("custom_site_adjustment", payroll.adjustment_query_conditions())
        self.assertIsNone(payroll.adjustment_has_permission(frappe._dict(custom_site_adjustment=0)))

    def test_cancelled_salary_and_adjustment_snapshots_cannot_be_deleted(self):
        for doctype in ("Salary Slip", "Additional Salary"):
            doc = frappe._dict(doctype=doctype, docstatus=2, custom_site_payroll=1, custom_site_adjustment=1, employee="EMP")
            with patch.object(payroll, "_is_site_slip", return_value=True), patch.object(payroll, "_employee"):
                with self.assertRaisesRegex(frappe.ValidationError, "history cannot be deleted"):
                    payroll.protect_payroll_trash(doc)

    def test_submitted_workday_values_are_frozen_without_blocking_native_child_metadata_updates(self):
        original = frappe._dict(name="ROW", review="REVIEW", regular_seconds=28800, modified="old")
        current = frappe._dict(original)
        current.modified = "new"
        previous = frappe._dict(custom_site_payroll=1, custom_site_workdays=[original])
        doc = SimpleNamespace(get_doc_before_save=lambda: previous, meta=SimpleNamespace(fields=[]), custom_site_workdays=[current])
        payroll.protect_submitted_slip(doc)
        current.regular_seconds = 28799
        with self.assertRaises(frappe.ValidationError):
            payroll.protect_submitted_slip(doc)

