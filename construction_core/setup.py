import json

import frappe
from frappe import N_
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
from frappe.custom.doctype.property_setter.property_setter import make_property_setter

from construction_core.units import setup_unit_labels
from construction_core.purchase_invoice_setup import setup_material_purchase_form
from construction_core.printing import setup_construction_print_formats
from construction_core.attendance_setup import setup_site_attendance
from construction_core.payroll_setup import setup_site_payroll, setup_site_payments


def after_install():
    create_allowed_item_doctype()
    seed_project_types()
    create_custom_fields_on_core()
    setup_project_form()
    setup_project_employees()
    setup_employee_pay()
    setup_site_attendance()
    setup_site_payroll()
    setup_site_payments()
    declutter_erpnext_ui()
    setup_material_purchase_form()
    setup_construction_print_formats()
    setup_unit_labels()
    setup_construction_workspace()
    frappe.db.commit()


def setup_project_employees():
    frappe.reload_doc("construction_core", "doctype", "project_employee")
    create_custom_fields({
        "Project": [
            {
                "fieldname": "custom_project_team_tab",
                "label": N_("Site & Team"),
                "fieldtype": "Tab Break",
                "insert_after": "actual_end_date",
            },
            {
                "fieldname": "custom_project_employees",
                "label": N_("Assigned Employees"),
                "fieldtype": "Table",
                "options": "Project Employee",
                "insert_after": "custom_project_team_tab",
                "no_copy": 1,
            },
        ],
    }, update=True)


def setup_employee_pay():
    """Keep Employee focused on site work with optional pay, expiry dates and certificates."""
    frappe.reload_doc("construction_core", "doctype", "employee_worker_certificate")
    create_custom_fields({
        "Employee": [
            {
                "fieldname": "custom_certificates_tab",
                "label": N_("Certificates"),
                "fieldtype": "Tab Break",
                "insert_after": "old_parent",
            },
            {
                "fieldname": "custom_certificates_overview",
                "fieldtype": "HTML",
                "insert_after": "custom_certificates_tab",
            },
            {
                "fieldname": "custom_document_expiry_section",
                "label": N_("Document Expiry"),
                "fieldtype": "Section Break",
                "insert_after": "custom_certificates_overview",
                "collapsible": 1,
                "description": N_("Optional dates. Employee managers receive one reminder within 30 days before expiry."),
            },
            {
                "fieldname": "custom_id_document_expiry",
                "label": N_("ID Document Expiry"),
                "fieldtype": "Date",
                "insert_after": "custom_document_expiry_section",
                "no_copy": 1,
            },
            {
                "fieldname": "custom_residency_permit_expiry",
                "label": N_("Residency Permit Expiry"),
                "fieldtype": "Date",
                "insert_after": "custom_id_document_expiry",
                "no_copy": 1,
            },
            {
                "fieldname": "custom_safety_document_expiry",
                "label": N_("Safety Document Expiry"),
                "fieldtype": "Date",
                "insert_after": "custom_residency_permit_expiry",
                "no_copy": 1,
            },
            {
                "fieldname": "custom_worker_certificates_section",
                "label": N_("Worker Certificates"),
                "fieldtype": "Section Break",
                "insert_after": "custom_safety_document_expiry",
                "collapsible": 1,
            },
            {
                "fieldname": "custom_worker_certificates",
                "label": N_("Certificates"),
                "fieldtype": "Table",
                "options": "Employee Worker Certificate",
                "description": N_("Add each certificate with its issue and expiry dates. Earliest expiry first, including expired certificates."),
                "insert_after": "custom_worker_certificates_section",
                "no_copy": 1,
            },
            {
                "fieldname": "custom_site_pay_section",
                "label": N_("Site Pay"),
                "fieldtype": "Section Break",
                # A custom-field anchor keeps Frappe 16 from moving this section past the Salary tab.
                "insert_after": "payroll_cost_center",
            },
            {
                "fieldname": "custom_site_pay_type",
                "label": N_("Pay Type"),
                "fieldtype": "Select",
                "options": "\n".join(("", N_("Hourly"), N_("Daily"), N_("Monthly"))),
                "description": N_("Choose how the base rate is measured. Leave blank if site pay is not configured."),
                "insert_after": "custom_site_pay_section",
            },
            {
                "fieldname": "custom_site_base_rate",
                "label": N_("Base Rate"),
                "fieldtype": "Currency",
                "options": "Company:company:default_currency",
                "description": N_("Rate per hour, day, or month in the company currency."),
                "mandatory_depends_on": "eval:doc.custom_site_pay_type",
                "insert_after": "custom_site_pay_type",
            },
            {
                "fieldname": "custom_site_overtime_multiplier",
                "label": N_("Overtime Multiplier"),
                "fieldtype": "Float",
                "description": N_("1 means the normal rate; 1.5 means one and a half times the normal rate."),
                "mandatory_depends_on": "eval:doc.custom_site_pay_type",
                "insert_after": "custom_site_base_rate",
            },
        ],
    }, update=True)
    # Hide optional HR/contact details without deleting fields or weakening Company validation.
    for fieldname in (
        "employment_details", "exit", "profile_tab", "salutation", "company_details_section",
        "company_email", "prefered_contact_email", "prefered_email", "unsubscribed",
        "current_accommodation_type", "permanent_address", "permanent_accommodation_type",
        "emergency_contact_details", "create_user_automatically", "user_id", "create_user_permission",
        "health_insurance_section", "family_background", "health_details", "ctc", "payroll_cost_center",
    ):
        make_property_setter("Employee", fieldname, "hidden", 1, "Check")
    # Advances use the company default; retain stored employee overrides for compatibility.
    make_property_setter("Employee", "employee_advance_account", "hidden", 1, "Check")
    make_property_setter("Employee", "create_user_automatically", "default", "1", "Text")
    # Use the existing company default instead of asking for a separate cost center per worker.
    make_property_setter("Employee", "payroll_cost_center", "fetch_from", "company.cost_center", "Small Text")
    make_property_setter("Employee", "payroll_cost_center", "fetch_if_empty", 1, "Check")
    make_property_setter("Employee", "personal_email", "hidden", 0, "Check")
    make_property_setter("Employee", "personal_email", "label", N_("Login Email"), "Data")
    make_property_setter("Employee", "personal_email", "depends_on", "eval:doc.__islocal", "Data")
    make_property_setter("Employee", "personal_email", "mandatory_depends_on", "eval:doc.__islocal", "Data")
    make_property_setter("Employee", "personal_email", "description",
                         N_("A user account is created with this email when you save the new employee."), "Text")
    # Reuse the standard email field so ERPNext can validate it before inserting the Employee.
    certificate_fields = ["custom_certificates_tab", "custom_certificates_overview", "custom_document_expiry_section",
                          "custom_id_document_expiry", "custom_residency_permit_expiry",
                          "custom_safety_document_expiry", "custom_worker_certificates_section",
                          "custom_worker_certificates"]
    # The saved field_order overrides insert_after on upgrades; move the complete tab together.
    order = [field.fieldname for field in frappe.get_meta("Employee").fields
             if field.fieldname not in ["personal_email", *certificate_fields]]
    order.insert(order.index("user_id") + 1, "personal_email")
    position = order.index("old_parent") + 1
    order[position:position] = certificate_fields
    make_property_setter("Employee", None, "field_order", json.dumps(order), "Text", for_doctype=True)


def setup_construction_workspace():
    """Sync the app's workspace and grouped navigation."""
    frappe.reload_doc("construction_core", "report", "project_cost_detail", force=True)
    frappe.reload_doc("construction_core", "report", "site_labor_detail", force=True)
    frappe.reload_doc("construction_core", "workspace", "construction_management", force=True)
    frappe.reload_doc("construction_core", "sidebar", "construction_core", force=True)


def create_allowed_item_doctype():
    """Programmatically creates the Child Table DocType if it doesn't exist."""
    if frappe.db.exists("DocType", "Project Allowed Item"):
        return

    doc = frappe.get_doc({
        "doctype": "DocType",
        "name": "Project Allowed Item",
        "module": "Construction Core",
        "istable": 1,
        "editable_grid": 1,
        "fields": [
            {
                "fieldname": "item_code",
                "label": N_("Material / Item"),
                "fieldtype": "Link",
                "options": "Item",
                "reqd": 1,
                "in_list_view": 1,
            },
            {
                "fieldname": "item_name",
                "label": N_("Material Name"),
                "fieldtype": "Data",
                "fetch_from": "item_code.item_name",
                "read_only": 1,
                "in_list_view": 1,
            },
            {
                "fieldname": "uom",
                "label": N_("Unit"),
                "fieldtype": "Link",
                "options": "UOM",
                "fetch_from": "item_code.stock_uom",
                "read_only": 1,
                "in_list_view": 1,
            },
            {
                "fieldname": "rate",
                "label": N_("Agreed Site Rate"),
                "fieldtype": "Currency",
                "reqd": 1,
                "in_list_view": 1,
            },
            {
                "fieldname": "estimated_qty",
                "label": N_("Estimated Max Qty"),
                "fieldtype": "Float",
                "in_list_view": 1,
            },
        ],
    })
    doc.insert(ignore_permissions=True)


def seed_project_types():
    for ptype in [N_("New Build"), N_("Renewal / Renovation"), N_("Finishing"), N_("Maintenance")]:
        if not frappe.db.exists("Project Type", ptype):
            frappe.get_doc({"doctype": "Project Type", "project_type": ptype}).insert(ignore_permissions=True)
    make_property_setter("Project Type", None, "translated_doctype", 1, "Check", for_doctype=True)


def create_custom_fields_on_core():
    custom_fields = {
        "Address": [
            {
                "fieldname": "is_your_company_address",
                "label": N_("Is Your Company Address"),
                "fieldtype": "Check",
                "default": "0",
                "insert_after": "address_title"
            }
        ],
        "Project": [
            {
                "fieldname": "custom_materials_sec",
                "label": N_("Site Materials & Pricing"),
                "fieldtype": "Section Break",
                "insert_after": "estimated_costing",
            },
            {
                "fieldname": "custom_project_materials",
                "label": N_("Allowed Site Materials"),
                "fieldtype": "Table",
                "options": "Project Allowed Item",
                "insert_after": "custom_materials_sec",
            },
            {
                "fieldname": "custom_buying_price_list",
                "label": N_("Buying Price List"),
                "fieldtype": "Link",
                "options": "Price List",
                "insert_after": "custom_project_materials",
                "hidden": 1,
                "read_only": 1,
                "no_copy": 1,
            },
        ],
        "Expense Claim": [
            {
                "fieldname": "custom_seamless_pay_from",
                "label": N_("Paid From Account (Cash / Bank / Custody)"),
                "fieldtype": "Link",
                "options": "Account",
                "insert_after": "project",
                "reqd": 1,
            }
        ],
    }
    create_custom_fields(custom_fields, update=True)

def setup_project_form():
    """Keep Project creation focused and require a site budget."""
    # Company is already hidden and required, with its value supplied by user defaults.
    for field, prop, value in (
        ("project_template", "hidden", 1),
        ("section_break_18", "collapsible", 0),
        ("estimated_costing", "reqd", 1),
        ("custom_materials_sec", "hidden", 1),
        ("custom_project_materials", "hidden", 1),
    ):
        make_property_setter("Project", field, prop, value, "Check", validate_fields_for_doctype=False)

def declutter_erpnext_ui():
    """Hides unnecessary ERPNext fields while keeping Start Date, End Date, and Project Cost visible."""

    # 1. Remove expected_start_date, expected_end_date, and estimated_costing from the hidden list
    project_fields_to_hide = [
        "is_active", "percent_complete_method", "percent_complete",
        "priority", "department",
        "customer_details", "customer", "sales_order", "users_section", "users",
        "copied_from", "notes", "actual_time", "total_costing_amount",
        "total_expense_claim", "total_purchase_cost", "company",
        "total_sales_amount", "total_billable_amount", "total_billed_amount",
        "total_consumed_material_cost", "cost_center", "margin", "gross_margin",
        "per_gross_margin", "monitor_progress", "collect_progress",
        "holiday_list", "frequency", "from_time", "to_time", "first_email",
        "second_email", "daily_time_to_send", "day_to_send", "weekly_time_to_send",
        "message",
    ]
    for field in project_fields_to_hide:
        make_property_setter("Project", field, "reqd", 0, "Check", validate_fields_for_doctype=False)
        make_property_setter("Project", field, "hidden", 1, "Check", validate_fields_for_doctype=False)

    # 2. Explicitly unhide and label Start Date, Expected Finish Date, and Project Cost
    for visible_field in ["expected_start_date", "expected_end_date", "estimated_costing"]:
        make_property_setter("Project", visible_field, "hidden", 0, "Check")

    make_property_setter("Project", "expected_start_date", "label", N_("Project Start Date"), "Data")
    make_property_setter("Project", "expected_end_date", "label", N_("Expected Finish Date"), "Data")
    make_property_setter("Project", "estimated_costing", "label", N_("Estimated Project Cost (Budget)"), "Data")
    make_property_setter("Project", "connections_tab", "label", N_("Dashboard"), "Data")

    # Optional: Hide our duplicate custom_contract_value if you prefer using native estimated_costing
    make_property_setter("Project", "custom_contract_value", "hidden", 1, "Check")

    make_property_setter("Project", "project_type", "label", N_("Construction Site Type"), "Data")
    make_property_setter("Project", "project_type", "reqd", 1, "Check")

    # 3. Clean up ITEM form
    make_property_setter("Item", "is_stock_item", "default", "0", "Text")
    item_fields_to_hide = [
        "is_stock_item", "include_item_in_manufacturing", "opening_stock",
        "valuation_rate", "standard_rate", "is_fixed_asset", "auto_create_assets",
        "inventory_section", "shelf_life_in_days", "end_of_life",
        "default_material_request_type", "valuation_method", "warranty_period",
        "weight_per_unit", "weight_uom", "allow_negative_stock", "barcodes",
        "reorder_levels", "serial_nos_and_batches", "has_batch_no", "has_serial_no",
        "variants_section", "has_variants", "attributes", "purchasing_tab",
        "sales_details", "deferred_revenue", "deferred_expense_section",
        "manufacturing", "quality_tab",
    ]
    for field in item_fields_to_hide:
        make_property_setter("Item", field, "hidden", 1, "Check")

    # 4. Clean up PURCHASE ORDER & PURCHASE INVOICE
    for dt in ["Purchase Order", "Purchase Invoice"]:
        make_property_setter(dt, "project", "reqd", 1, "Check")
        make_property_setter(dt, "project", "in_standard_filter", 1, "Check")

        buying_fields_to_hide = [
            "scan_barcode", "set_warehouse", "is_subcontracted", "rejected_warehouse",
            "currency_and_price_list", "taxes_section", "taxes", "sec_tax_breakup",
            "totals", "additional_discount_percentage", "discount_amount",
            "payment_schedule_section", "payment_terms_template", "payment_schedule",
            "terms_section_break", "tc_name", "terms", "more_info_tab",
            "printing_settings", "raw_materials_supplied", "subscription_section",
        ]
        for field in buying_fields_to_hide:
            make_property_setter(dt, field, "hidden", 1, "Check")

    make_property_setter("Purchase Invoice", "update_stock", "default", "0", "Text")
    make_property_setter("Purchase Invoice", "update_stock", "hidden", 1, "Check")
