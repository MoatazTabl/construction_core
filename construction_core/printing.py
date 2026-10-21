import base64
from pathlib import Path

import frappe
from frappe import _, N_
from frappe.custom.doctype.property_setter.property_setter import make_property_setter


PRINT_FORMATS = {
	"Project": N_("Construction Project Summary"),
	"Purchase Invoice": N_("Construction Material Invoice"),
	"Purchase Order": N_("Construction Purchase Order"),
	"Payment Entry": N_("Construction Payment Voucher"),
	"Expense Claim": N_("Construction Expense Voucher"),
}


def setup_construction_print_formats():
	for doctype, name in PRINT_FORMATS.items():
		format_doc = (
			frappe.get_doc("Print Format", name)
			if frappe.db.exists("Print Format", name)
			else frappe.new_doc("Print Format")
		)
		format_doc.update(
			{
				"name": name,
				"doc_type": doctype,
				"module": "Construction Core",
				"standard": "No",
				"custom_format": 1,
				"print_format_type": "Jinja",
				"disabled": 0,
				"html": '{% include "templates/print_formats/construction_document.html" %}',
				"font_size": 10,
				"margin_top": 15,
				"margin_bottom": 25,
				"margin_left": 14,
				"margin_right": 14,
			}
		)
		format_doc.save(ignore_permissions=True)
		make_property_setter(
			doctype,
			None,
			"default_print_format",
			name,
			"Data",
			for_doctype=True,
			validate_fields_for_doctype=False,
		)


def company_print_branding(company):
	company_doc = frappe.get_cached_doc("Company", company)
	logo = company_doc.company_logo
	if not logo:
		path = Path(frappe.get_app_path("construction_core", "public", "images", "malek-print-logo.png"))
		logo = "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()
	return frappe._dict(
		company=company_doc.company_name or company_doc.name,
		logo=logo,
		tax_id=company_doc.tax_id,
		phone=company_doc.phone_no,
		email=company_doc.email,
		website=company_doc.website,
		currency=company_doc.default_currency,
	)


def construction_print_context(doc):
	context = company_print_branding(doc.company)
	context.title = _(PRINT_FORMATS[doc.doctype])
	context.project = doc.name if doc.doctype == "Project" else doc.get("project")
	context.project_name = context.project
	if context.project and frappe.has_permission("Project", "read", doc=context.project):
		context.project_name = frappe.get_cached_value("Project", context.project, "project_name")
	context.company_currency = context.currency
	context.currency = doc.get("currency") or context.company_currency
	if doc.doctype == "Project":
		from construction_core.overrides.project import get_site_live_summary
		from construction_core.overrides.purchase_invoice import get_project_material_purchases

		context.summary = get_site_live_summary(doc.name)
		context.purchases = get_project_material_purchases(doc.name)
	elif doc.doctype == "Purchase Invoice":
		from construction_core.overrides.purchase_invoice import get_material_payment_history

		context.history = get_material_payment_history(doc.name)
	return context


@frappe.whitelist()
def get_project_print_branding(project):
	doc = frappe.get_doc("Project", project)
	doc.check_permission("read")
	doc.check_permission("print")
	brand = company_print_branding(doc.company)
	brand.project_name = doc.project_name
	return brand
