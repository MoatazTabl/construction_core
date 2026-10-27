import base64
from decimal import Decimal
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
	"Salary Slip": N_("Internal Employee Statement"),
}


def setup_construction_print_formats():
	for doctype, name in PRINT_FORMATS.items():
		template = "employee_statement" if doctype == "Salary Slip" else "construction_document"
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
				"html": f'{{% include "templates/print_formats/{template}.html" %}}',
				"font_size": 10,
				"margin_top": 15,
				"margin_bottom": 25,
				"margin_left": 14,
				"margin_right": 14,
			}
		)
		format_doc.save(ignore_permissions=True)
		# Internal site statements are opt-in; ordinary HRMS payslips keep their native default.
		if doctype == "Salary Slip":
			continue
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
	if doc.doctype == "Salary Slip":
		return employee_statement_context(doc.name)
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


def employee_statement_context(name):
	"""Print persisted finalized salary and safe live settlement totals after native access checks."""
	from construction_core.site_payments import salary_balance

	# Print APIs may accept client document JSON; never print its financial values or identity.
	slip = frappe.get_doc("Salary Slip", name)
	slip.check_permission("read")
	slip.check_permission("print")
	if not slip.get("custom_site_payroll") or slip.docstatus != 1:
		frappe.throw(_("Internal statements require a submitted site Salary Slip."))
	context = company_print_branding(slip.company)
	context.update({field: slip.get(field) for field in
		("name", "employee", "employee_name", "start_date", "end_date", "currency")})
	context.title = _("Internal Employee Statement")
	for key, table, component in (
		("base", "earnings", "Site Base Pay"), ("overtime", "earnings", "Site Overtime"),
		("credits", "earnings", "Site Adjustment Credit"),
		("late", "deductions", "Site Late Deduction"),
		("deductions", "deductions", "Site Adjustment Deduction"),
	):
		context[key] = sum((Decimal(str(row.amount)) for row in slip.get(table)
			if row.salary_component == component), Decimal(0))
	context.update(salary_balance(slip))
	context.precision = slip.custom_site_precision
	return context


@frappe.whitelist()
def get_project_print_branding(project):
	doc = frappe.get_doc("Project", project)
	doc.check_permission("read")
	doc.check_permission("print")
	brand = company_print_branding(doc.company)
	brand.project_name = doc.project_name
	return brand
