import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import purchase_invoice_setup


class TestPurchaseInvoiceLayout(TestCase):
	def test_rate_and_its_section_remain_visible(self):
		path = Path(frappe.get_app_path("erpnext")) / "accounts/doctype/purchase_invoice_item/purchase_invoice_item.json"
		fields = [frappe._dict(field) for field in json.loads(path.read_text())["fields"]]
		meta = Mock(fields=fields)
		meta.has_field.return_value = False
		with (
			patch.object(purchase_invoice_setup, "create_custom_fields"),
			patch.object(purchase_invoice_setup, "make_property_setter") as setter,
			patch.object(frappe, "get_meta", return_value=meta),
			patch.object(frappe, "clear_cache"),
			patch("frappe.core.doctype.doctype.doctype.validate_fields_for_doctype"),
		):
			purchase_invoice_setup.setup_material_purchase_form()
		for field in ("sec_break2", "rate", "amount"):
			setter.assert_any_call("Purchase Invoice Item", field, "hidden", 0, "Check", validate_fields_for_doctype=False)
