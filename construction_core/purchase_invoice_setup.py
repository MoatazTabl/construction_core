import json
from functools import partial

import frappe
from frappe import N_
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter


def setup_material_purchase_form():
	"""Keep site purchases on one page, using standard invoice fields and accounting."""
	create_custom_fields(
		{
			"Purchase Invoice": [
				{
					"fieldname": "custom_purchase_details",
					"label": N_("Purchase Details"),
					"fieldtype": "Section Break",
					"insert_after": "naming_series",
				},
				{
					"fieldname": "custom_bought_by",
					"label": N_("Bought By"),
					"fieldtype": "Link",
					"options": "Employee",
					"insert_after": "project",
					"in_standard_filter": 1,
					"mandatory_depends_on": "eval:doc.docstatus===0",
				},
				{
					"fieldname": "custom_bought_by_name",
					"label": N_("Buyer Name"),
					"fieldtype": "Data",
					"read_only": 1,
					"fetch_from": "custom_bought_by.employee_name",
					"insert_after": "custom_bought_by",
				},
				{
					"fieldname": "custom_payment_history",
					"label": N_("Payment History"),
					"fieldtype": "HTML",
					"insert_after": "outstanding_amount",
				},
			],
			"Payment Entry": [
				{
					"fieldname": "custom_site_payment_request",
					"label": N_("Site Payment Request"),
					"fieldtype": "Data",
					"hidden": 1,
					"read_only": 1,
					"unique": 1,
					"no_copy": 1,
					"insert_after": "reference_date",
				},
			],
		},
		update=True,
	)

	make_property_setter("Employee", None, "show_title_field_in_link", 1, "Check", for_doctype=True)

	set_property = partial(make_property_setter, validate_fields_for_doctype=False)
	sections = {
		"custom_purchase_details": [
			"supplier",
			"supplier_name",
			"company",
			"project",
			"custom_bought_by",
			"is_paid",
			"mode_of_payment",
			"cash_bank_account",
			"paid_amount",
			"outstanding_amount",
			"column_break_6",
			"posting_date",
			"due_date",
			"bill_no",
			"bill_date",
			"currency",
			"conversion_rate",
			"naming_series",
			"credit_to",
		],
		"sec_warehouse": ["items"],
		"taxes_section": [
			"taxes_and_charges",
			"tax_category",
			"taxes",
			"net_total",
			"total_taxes_and_charges",
			"apply_discount_on",
			"additional_discount_percentage",
			"discount_amount",
			"rounding_adjustment",
			"rounded_total",
			"grand_total",
			"disable_rounded_total",
			"remarks",
		],
		"payments_section": [
			"custom_payment_history",
		],
	}
	labels = {
		"sec_warehouse": N_("Materials"),
		"taxes_section": N_("Taxes & Total"),
		"payments_section": N_("Payments & History"),
		"posting_date": N_("Purchase Date"),
		"project": N_("Construction Site"),
		"is_paid": N_("Is Paid (Paid on the Spot)"),
		"paid_amount": N_("Amount Paid on the Spot"),
		"outstanding_amount": N_("Remaining to Pay"),
	}
	meta = frappe.get_meta("Purchase Invoice", cached=False)
	order = [
		name for section, fields in sections.items() for name in [section, *fields] if meta.has_field(name)
	]
	# Preserve additional mandatory fields installed by regional/custom applications.
	additional = [
		f.fieldname
		for f in meta.fields
		if f.reqd
		and f.fieldname not in order
		and f.fieldtype not in ("Section Break", "Column Break", "Tab Break")
	]
	order[1:1] = additional
	visible = set(order)
	order.extend(f.fieldname for f in meta.fields if f.fieldname not in visible)
	set_property("Purchase Invoice", None, "field_order", json.dumps(order), "Text", for_doctype=True)
	for field in meta.fields:
		name = field.fieldname
		set_property("Purchase Invoice", name, "hidden", int(name not in visible), "Check")
		if field.fieldtype == "Section Break":
			set_property("Purchase Invoice", name, "collapsible", 0, "Check")
			set_property("Purchase Invoice", name, "collapsible_depends_on", "", "Data")
		if name in sections:
			set_property("Purchase Invoice", name, "depends_on", "", "Data")
	for name, label in labels.items():
		set_property("Purchase Invoice", name, "label", label, "Data")
	for name in ("cash_bank_account", "paid_amount"):
		set_property("Purchase Invoice", name, "mandatory_depends_on", "eval:doc.is_paid===1", "Data")
	set_property(
		"Purchase Invoice",
		"outstanding_amount",
		"description",
		N_("Final total after tax, discounts and rounding, less payments and applied credits."),
		"Text",
	)
	set_property("Purchase Invoice", "update_stock", "default", "0", "Text")

	item_visible = {
		"item_code",
		"item_name",
		"description_section",
		"description",
		"quantity_and_rate",
		"qty",
		"uom",
		"stock_uom",
		"conversion_factor",
		"stock_qty",
		# Rate and amount live inside this section in the standard item layout.
		"sec_break2",
		"rate",
		"amount",
		"col_break1",
		"col_break2",
		"expense_account",
		"item_tax_template",
		"accounting",
	}
	for field in frappe.get_meta("Purchase Invoice Item", cached=False).fields:
		# Keep regional/custom item fields (including the site's existing tax fields).
		keep = field.fieldname in item_visible or bool(field.get("is_custom_field"))
		keep |= bool(field.reqd)
		set_property("Purchase Invoice Item", field.fieldname, "hidden", int(not keep), "Check")
		if field.fieldtype == "Section Break":
			set_property("Purchase Invoice Item", field.fieldname, "collapsible", 0, "Check")
			set_property("Purchase Invoice Item", field.fieldname, "collapsible_depends_on", "", "Data")
		set_property(
			"Purchase Invoice Item",
			field.fieldname,
			"in_list_view",
			int(field.fieldname in {"item_code", "qty", "uom", "rate", "amount"}),
			"Check",
		)
	set_property("Purchase Invoice Item", "qty", "label", N_("Quantity"), "Data")
	from frappe.core.doctype.doctype.doctype import validate_fields_for_doctype

	validate_fields_for_doctype("Purchase Invoice")
	validate_fields_for_doctype("Purchase Invoice Item")
	frappe.clear_cache(doctype="Purchase Invoice")
	frappe.clear_cache(doctype="Purchase Invoice Item")
