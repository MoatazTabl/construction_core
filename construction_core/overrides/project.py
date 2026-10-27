from collections import Counter, defaultdict

import frappe
from frappe import _
from frappe.utils import escape_html, flt, getdate


def setup_project_accounting_and_pricing(doc, method=None):
    """Check crew assignments before creating project accounting and pricing records."""
    validate_project_employees(doc)
    if not doc.cost_center and doc.company:
        create_project_cost_center(doc)

    sync_project_price_list(doc)


def validate_project_employees(doc):
    """Validate new/reassigned crew while retaining unchanged historical assignments."""
    rows = doc.get("custom_project_employees") or []
    previous = doc.get_doc_before_save()
    # Changing the project's company makes every retained assignment a new company association.
    old_rows = {
        row.name: row.employee for row in (previous.get("custom_project_employees") or [])
    } if previous and previous.company == doc.company else {}
    counts = Counter(row.employee for row in rows)
    for row in rows:
        if row.name in old_rows and old_rows[row.name] == row.employee:
            continue
        if counts[row.employee] > 1:
            frappe.throw(_("Employee {0} is already assigned to this project.").format(escape_html(row.employee)))
        if doc.status != "Open" or doc.is_active != "Yes":
            frappe.throw(_("New crew assignments require an active, open project."))
        employee = frappe.get_doc("Employee", row.employee)
        # Project users may select employees without access to their private profile or salary.
        employee.check_permission("select")
        if employee.company != doc.company or employee.status != "Active":
            frappe.throw(_("Assigned employees must be active and belong to the project company."))
        row.employee_name = employee.employee_name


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
    from construction_core.site_labor import can_view
    show_labor = can_view()
    materials = {}
    monthly = defaultdict(lambda: {"materials_cost": 0, "site_expenses": 0, **({"labor_cost": 0} if show_labor else {})})
    materials_cost = materials_before_tax = site_expenses = labor_cost = 0

    for entry in entries:
        month = getdate(entry.posting_date).strftime("%Y-%m")
        if entry.cost_type == "Materials":
            materials_cost += entry.amount
            monthly[month]["materials_cost"] += entry.amount
            if entry.is_invoice_adjustment:
                continue
            materials_before_tax += entry.amount
            key = (entry.item_code, entry.uom)
            material = materials.setdefault(key, {
                "item_code": entry.item_code, "item_name": entry.description,
                "uom": entry.uom, "qty": 0, "amount": 0,
            })
            material["qty"] += entry.qty
            material["amount"] += entry.amount
        elif entry.cost_type == "Labor":
            labor_cost += entry.amount
            monthly[month]["labor_cost"] += entry.amount
        else:
            site_expenses += entry.amount
            monthly[month]["site_expenses"] += entry.amount

    budget = flt(doc.estimated_costing) or flt(doc.get("custom_contract_value"))
    total_spent = materials_cost + site_expenses + labor_cost
    # shortcut: recent tables show 20 lines; use Project Cost Detail for the full history.
    return {
        "currency": currency,
        "contract_value": budget,
        "materials_cost": materials_cost,
        "materials_before_tax": materials_before_tax,
        "site_expenses": site_expenses,
        "can_view_labor": show_labor,
        **({"labor_cost": labor_cost, "labor_warning": doc.get("_site_labor_warning") or ""} if show_labor else {}),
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
            "base_net_total", "base_grand_total", "base_rounded_total", "disable_rounded_total",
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
        if doctype == "Purchase Invoice":
            entries.extend(get_project_invoice_adjustments(rows, project, currency))
    from construction_core.site_labor import project_entries
    labor, warning = project_entries(project, doc.company, from_date, to_date)
    entries.extend(labor)
    doc._site_labor_warning = warning
    entries.sort(key=lambda row: (getdate(row.posting_date), row.voucher_no), reverse=True)
    return doc, currency, entries


def get_project_invoice_adjustments(rows, project, currency):
    """Add invoice-level charges once, without changing the material price breakdown."""
    invoices = {}
    for row in rows:
        if not row.line_name or (row.line_project or row.project) != project:
            continue
        total = (row.base_grand_total if row.disable_rounded_total else
                 row.base_rounded_total or row.base_grand_total)
        if flt(total) != flt(row.base_net_total):
            invoices[row.name] = row
    if not invoices:
        return []

    # Parent invoice access was checked by get_list; fetch complete rows to split shared invoices fairly.
    items = frappe.get_all("Purchase Invoice Item", filters={
        "parent": ["in", list(invoices)], "parenttype": "Purchase Invoice",
    }, fields=["parent", "project", "base_net_amount"], order_by="parent, idx")
    weights = defaultdict(lambda: defaultdict(float))
    counts = defaultdict(lambda: defaultdict(int))
    for item in items:
        site = item.project or invoices[item.parent].project or ""
        weights[item.parent][site] += abs(flt(item.base_net_amount))
        counts[item.parent][site] += 1

    precision = frappe.get_precision("Purchase Invoice", "base_grand_total", currency=currency)
    adjustments = []
    for name, invoice in invoices.items():
        shares = weights[name] if sum(weights[name].values()) else counts[name]
        total_weight = sum(shares.values())
        if not total_weight:
            continue
        total = (invoice.base_grand_total if invoice.disable_rounded_total else
                 invoice.base_rounded_total or invoice.base_grand_total)
        difference = flt(flt(total) - flt(invoice.base_net_total), precision)
        sites = sorted(shares)
        allocated = 0
        for index, site in enumerate(sites):
            amount = (flt(difference - allocated, precision) if index == len(sites) - 1 else
                      flt(difference * shares[site] / total_weight, precision))
            allocated += amount
            if site == project and amount:
                adjustments.append(frappe._dict(
                    posting_date=invoice.posting_date, cost_type="Materials",
                    voucher_type="Purchase Invoice", voucher_no=name, party=invoice.party,
                    item_code="", description=_("Invoice Taxes & Adjustments"), category="",
                    qty=None, uom="", amount=amount, currency=currency, is_invoice_adjustment=True,
                ))
    return adjustments
