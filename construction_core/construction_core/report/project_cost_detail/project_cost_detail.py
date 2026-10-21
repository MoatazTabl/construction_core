import frappe
from frappe import _

from construction_core.overrides.project import get_project_cost_entries


def execute(filters=None):
    filters = frappe._dict(filters or {})
    doc, currency, entries = get_project_cost_entries(
        filters.project, filters.from_date, filters.to_date
    )
    if filters.cost_type:
        entries = [row for row in entries if row.cost_type == filters.cost_type]
    columns = [
        {"fieldname": "posting_date", "label": _("Date"), "fieldtype": "Date", "width": 105},
        {"fieldname": "cost_type", "label": _("Cost Type"), "fieldtype": "Select", "options": "Materials\nExpenses", "width": 100},
        {"fieldname": "voucher_type", "label": _("Document Type"), "fieldtype": "Data", "hidden": 1},
        {"fieldname": "voucher_no", "label": _("Document"), "fieldtype": "Dynamic Link", "options": "voucher_type", "width": 195},
        {"fieldname": "party", "label": _("Supplier / Employee"), "fieldtype": "Data", "width": 160},
        {"fieldname": "item_code", "label": _("Material"), "fieldtype": "Link", "options": "Item", "width": 140},
        {"fieldname": "category", "label": _("Expense Category"), "fieldtype": "Data", "width": 145},
        {"fieldname": "description", "label": _("Description"), "fieldtype": "Data", "width": 230},
        {"fieldname": "qty", "label": _("Net Quantity"), "fieldtype": "Float", "width": 110},
        {"fieldname": "uom", "label": _("Unit"), "fieldtype": "Link", "options": "UOM", "width": 90},
        {"fieldname": "amount", "label": _("Recorded Cost"), "fieldtype": "Currency", "options": "currency", "width": 135},
        {"fieldname": "currency", "label": _("Currency"), "fieldtype": "Link", "options": "Currency", "hidden": 1},
    ]
    materials = sum(row.amount for row in entries if row.cost_type == "Materials")
    expenses = sum(row.amount for row in entries if row.cost_type == "Expenses")
    summary = [
        {"label": _("Materials Including Tax"), "value": materials, "datatype": "Currency", "currency": currency, "indicator": "Blue"},
        {"label": _("Materials Before Tax"), "value": sum(row.amount for row in entries if row.cost_type == "Materials" and not row.is_invoice_adjustment), "datatype": "Currency", "currency": currency, "indicator": "Blue"},
        {"label": _("Site Expenses"), "value": expenses, "datatype": "Currency", "currency": currency, "indicator": "Orange"},
        {"label": _("Total Recorded Cost"), "value": materials + expenses, "datatype": "Currency", "currency": currency, "indicator": "Green"},
    ]
    message = _("Submitted purchases include tax, discounts and rounding, plus approved sanctioned expenses, net of returns. Includes unpaid invoices. Invoice-level adjustments on shared invoices are allocated by material value. Only records you can read are shown.")
    return columns, entries, message, None, summary
