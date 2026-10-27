from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import printing


class TestConstructionPrinting(TestCase):
    def setUp(self):
        self.company = frappe._dict(name="Company A", company_name="Company A", default_currency="EUR")
        patches = [
            patch("frappe.get_cached_doc", return_value=self.company),
            patch("frappe.get_cached_value", return_value="EUR"),
            patch("frappe.has_permission", return_value=False),
            patch.object(printing, "_", side_effect=lambda value: value),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def test_existing_company_logo_is_used_and_fallback_is_embedded_for_pdf(self):
        brand = printing.company_print_branding("Company A")
        self.assertEqual(brand.company, "Company A")
        self.assertTrue(brand.logo.startswith("data:image/png;base64,"))
        self.company.company_logo = "/files/company-logo.png"
        self.assertEqual(printing.company_print_branding("Company A").logo, "/files/company-logo.png")

    @patch("construction_core.overrides.purchase_invoice.get_material_payment_history")
    def test_invoice_print_reuses_permission_checked_payment_history(self, history):
        history.return_value = {"paid": None, "restricted": True}
        doc = frappe._dict(doctype="Purchase Invoice", name="INV-1", company="Company A",
                           currency="EUR", project="PRIVATE-SITE")
        context = printing.construction_print_context(doc)
        self.assertEqual(context.history, history.return_value)
        self.assertEqual(context.project_name, "PRIVATE-SITE")
        frappe.get_cached_value.assert_not_called()
        history.assert_called_once_with("INV-1")

    @patch("construction_core.overrides.purchase_invoice.get_project_material_purchases", return_value=[])
    @patch("construction_core.overrides.project.get_site_live_summary", return_value={"materials_cost": 1220})
    def test_project_print_uses_the_shared_cost_calculation(self, summary, purchases):
        doc = frappe._dict(doctype="Project", name="SITE-A", company="Company A")
        context = printing.construction_print_context(doc)
        self.assertEqual(context.summary["materials_cost"], 1220)
        summary.assert_called_once_with("SITE-A")
        purchases.assert_called_once_with("SITE-A")

    @patch("frappe.get_doc")
    def test_report_branding_requires_project_read_and_print_permissions(self, get_doc):
        doc = frappe._dict(company="Company A", project_name="Site A", check_permission=Mock())
        get_doc.return_value = doc
        self.assertEqual(printing.get_project_print_branding("SITE-A").project_name, "Site A")
        self.assertEqual([call.args for call in doc.check_permission.call_args_list], [("read",), ("print",)])
        frappe.get_cached_doc.reset_mock()
        doc.check_permission.side_effect = frappe.PermissionError
        with self.assertRaises(frappe.PermissionError):
            printing.get_project_print_branding("SITE-A")
        frappe.get_cached_doc.assert_not_called()

    @patch.object(printing, "make_property_setter")
    @patch("frappe.get_doc")
    @patch("frappe.db", Mock())
    def test_installation_keeps_salary_statement_optional_and_existing_five_defaults(self, get_doc, setter):
        printing.setup_construction_print_formats()
        self.assertEqual(get_doc.return_value.save.call_count, 6)
        self.assertEqual(setter.call_count, 5)
        for doctype, name in printing.PRINT_FORMATS.items():
            if doctype == "Salary Slip":
                continue
            setter.assert_any_call(doctype, None, "default_print_format", name, "Data", for_doctype=True,
                                   validate_fields_for_doctype=False)
