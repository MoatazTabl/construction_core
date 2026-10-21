from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import flt, getdate


def setup_project_accounting_and_pricing(doc, method=None):
    if not doc.cost_center and doc.company:
        create_project_cost_center(doc)

    sync_project_price_list(doc)


def create_project_cost_center(doc):
    company = doc.company
    
    # 1. Find a valid Group Cost Center to act as the parent
    parent_cc = frappe.db.get_value(
        "Cost Center",
        {"company": company, "is_group": 1},
        "name"
    )
    
    # If no group cost center exists at all, find the company's root cost center or create a "Projects" group
    if not parent_cc:
        root_cc = frappe.db.get_value("Company", company, "cost_center")
        # Ensure root cost center is marked as a group
        if root_cc and not frappe.db.get_value("Cost Center", root_cc, "is_group"):
            frappe.db.set_value("Cost Center", root_cc, "is_group", 1)
        parent_cc = root_cc

    cc_name = f"{doc.project_name} - {doc.name}"

    existing_cc = frappe.db.exists(
        "Cost Center", {"cost_center_name": cc_name, "company": company}
    )
    if not existing_cc:
        cc = frappe.get_doc({
            "doctype": "Cost Center",
            "cost_center_name": cc_name,
            "parent_cost_center": parent_cc,
            "company": company,
            "is_group": 0,  # Projects are transactional nodes, not groups
        }).insert(ignore_permissions=True)
        doc.cost_center = cc.name
    else:
        doc.cost_center = existing_cc


def sync_project_price_list(doc):
    if not doc.get("custom_project_materials"):
        return

    pl_name = f"PL-{doc.name}-{doc.project_name}"[:140]
    if not frappe.db.exists("Price List", pl_name):
        frappe.get_doc({
            "doctype": "Price List",
            "price_list_name": pl_name,
            "buying": 1,
            "selling": 0,
            "currency": frappe.defaults.get_global_default("currency") or "EGP",
        }).insert(ignore_permissions=True)

    doc.custom_buying_price_list = pl_name

    for row in doc.custom_project_materials:
        existing_price = frappe.db.get_value(
            "Item Price",
            {"item_code": row.item_code, "price_list": pl_name, "buying": 1},
            "name",
        )
        if existing_price:
            frappe.db.set_value("Item Price", existing_price, "price_list_rate", flt(row.rate))
        else:
            frappe.get_doc({
                "doctype": "Item Price",
                "item_code": row.item_code,
                "price_list": pl_name,
                "price_list_rate": flt(row.rate),
                "buying": 1,
            }).insert(ignore_permissions=True)


@frappe.whitelist()
def get_site_live_summary(project):
    """Summarize submitted costs the current user is allowed to read."""
    doc, currency, entries = get_project_cost_entries(project)
    materials = {}
    monthly = defaultdict(lambda: {"materials_cost": 0, "site_expenses": 0})
    materials_cost = site_expenses = 0

    for entry in entries:
        month = getdate(entry.posting_date).strftime("%Y-%m")
        if entry.cost_type == "Materials":
            materials_cost += entry.amount
            monthly[month]["materials_cost"] += entry.amount
            key = (entry.item_code, entry.uom)
            material = materials.setdefault(key, {
                "item_code": entry.item_code, "item_name": entry.description,
                "uom": entry.uom, "qty": 0, "amount": 0,
            })
            material["qty"] += entry.qty
            material["amount"] += entry.amount
        else:
            site_expenses += entry.amount
            monthly[month]["site_expenses"] += entry.amount

    budget = flt(doc.estimated_costing) or flt(doc.get("custom_contract_value"))
    total_spent = materials_cost + site_expenses
    # shortcut: recent tables show 20 lines; use Project Cost Detail for the full history.
    return {
        "currency": currency,
        "contract_value": budget,
        "materials_cost": materials_cost,
        "site_expenses": site_expenses,
        "total_spent": total_spent,
        "remaining_budget": budget - total_spent,
        "start_date": doc.expected_start_date,
        "end_date": doc.expected_end_date,
        "first_transaction_date": entries[-1].posting_date if entries else None,
        "materials": sorted(materials.values(), key=lambda row: (row["item_code"], row["uom"])),
        "monthly": [{"month": month, **monthly[month]} for month in sorted(monthly)],
        "transactions": entries[:20],
        "expenses": [entry for entry in entries if entry.cost_type == "Expenses"][:20],
        "invoice_count": len({entry.voucher_no for entry in entries if entry.cost_type == "Materials"}),
        "expense_count": len({entry.voucher_no for entry in entries if entry.cost_type == "Expenses"}),
    }


def get_project_cost_entries(project, from_date=None, to_date=None):
    """Shared source for the dashboard and its exportable cost report."""
    if not project:
        frappe.throw(_("Please select a project."))
    doc = frappe.get_doc("Project", project)
    doc.check_permission("read")
    if from_date and to_date and getdate(from_date) > getdate(to_date):
        frappe.throw(_("From Date cannot be after To Date."))
    currency = frappe.get_cached_value("Company", doc.company, "default_currency")
    entries = []

    sources = (
        ("Purchase Invoice", "Purchase Invoice Item", "Materials", [
            "supplier as party", "items.name as line_name", "items.project as line_project",
            "items.item_code as item_code", "items.item_name as description",
            "items.stock_qty as qty", "items.stock_uom as uom", "items.base_net_amount as amount",
        ]),
        ("Expense Claim", "Expense Claim Detail", "Expenses", [
            "employee as party", "expenses.name as line_name", "expenses.project as line_project",
            "expenses.expense_type as category", "expenses.description as description",
            "expenses.sanctioned_amount as amount",
        ]),
    )
    for doctype, child_doctype, cost_type, fields in sources:
        filters = [[doctype, "docstatus", "=", 1], [doctype, "company", "=", doc.company]]
        if doctype == "Expense Claim":
            filters.append([doctype, "approval_status", "=", "Approved"])
        if from_date:
            filters.append([doctype, "posting_date", ">=", getdate(from_date)])
        if to_date:
            filters.append([doctype, "posting_date", "<=", getdate(to_date)])
        rows = frappe.get_list(
            doctype,
            fields=["name", "posting_date", "project", *fields],
            filters=filters,
            or_filters=[[doctype, "project", "=", project], [child_doctype, "project", "=", project]],
            order_by="posting_date desc, name desc",
            limit_page_length=0,
        )
        for row in rows:
            # A row's project wins over its parent's on invoices/claims shared by multiple sites.
            if not row.line_name or (row.line_project or row.project) != project:
                continue
            entries.append(frappe._dict(
                posting_date=row.posting_date, cost_type=cost_type,
                voucher_type=doctype, voucher_no=row.name, party=row.party,
                item_code=row.item_code or "", description=row.description or row.category or "",
                category=row.category or "", qty=flt(row.qty) if cost_type == "Materials" else None,
                uom=row.uom or "", amount=flt(row.amount), currency=currency,
            ))
    entries.sort(key=lambda row: (getdate(row.posting_date), row.voucher_no), reverse=True)
    return doc, currency, entries
