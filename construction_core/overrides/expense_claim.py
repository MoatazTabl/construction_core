import frappe
from frappe import _
from frappe.utils import flt, today


def process_seamless_expense_claim(doc, method=None):
    """Hooked to Expense Claim before_submit to auto-approve and pay in a single step."""
    if doc.project:
        cost_center = frappe.db.get_value("Project", doc.project, "cost_center")
        doc.cost_center = cost_center
        for row in doc.expenses:
            row.project = doc.project
            row.cost_center = cost_center
            row.sanctioned_amount = flt(row.amount)

    doc.approval_status = "Approved"

    if doc.custom_seamless_pay_from:
        doc.is_paid = 1
        doc.mode_of_payment = doc.mode_of_payment or "Cash"
        doc.cash_bank_account = doc.custom_seamless_pay_from


@frappe.whitelist()
def log_quick_site_expense(project, expense_type, amount, paid_from_account, description=None, employee=None):
    """Called from the 1-Click Modal on the Project screen. Auto-resolves missing Company defaults."""
    company = frappe.db.get_value("Project", project, "company")
    cost_center = frappe.db.get_value("Project", project, "cost_center")

    # 1. Try to get Default Expense Claim Payable Account, or fallback to Payroll Payable / Creditors
    payable_account = frappe.db.get_value("Company", company, "default_expense_claim_payable_account")
    if not payable_account:
        payable_account = (
            frappe.db.get_value("Account", {"company": company, "account_name": ["like", "%Payroll Payable%"], "is_group": 0}, "name")
            or frappe.db.get_value("Company", company, "default_payable_account")
            or frappe.db.get_value("Account", {"company": company, "account_type": "Payable", "is_group": 0}, "name")
        )
        # Save it on Company so we never have to look it up again
        if payable_account and frappe.get_meta("Company").has_field("default_expense_claim_payable_account"):
            frappe.db.set_value("Company", company, "default_expense_claim_payable_account", payable_account)

    if not employee:
        employee = get_or_create_default_site_employee(company)

    # 2. Auto-create the Expense Claim Type if the user typed a new one or if it lacks a default account
    ensure_expense_type_account(expense_type, company)

    ec = frappe.get_doc({
        "doctype": "Expense Claim",
        "employee": employee,
        "company": company,
        "project": project,
        "cost_center": cost_center,
        "posting_date": today(),
        "payable_account": payable_account,
        "custom_seamless_pay_from": paid_from_account,
        "approval_status": "Approved",
        "is_paid": 1,
        "cash_bank_account": paid_from_account,
        "expenses": [
            {
                "expense_date": today(),
                "expense_type": expense_type,
                "description": description or expense_type,
                "amount": flt(amount),
                "sanctioned_amount": flt(amount),
                "project": project,
                "cost_center": cost_center,
            }
        ],
    })
    ec.insert(ignore_permissions=True)
    ec.submit()
    return ec.name


def get_or_create_default_site_employee(company):
    emp = frappe.db.get_value("Employee", {"status": "Active", "company": company}, "name")
    if emp:
        return emp

    new_emp = frappe.get_doc({
        "doctype": "Employee",
        "first_name": "Site Petty Cash",
        "gender": "Other",
        "date_of_birth": "1990-01-01",
        "date_of_joining": "2020-01-01",
        "company": company,
        "status": "Active",
    }).insert(ignore_permissions=True)
    return new_emp.name


def ensure_expense_type_account(expense_type, company):
    has_acc = frappe.db.exists("Expense Claim Account", {"parent": expense_type, "company": company})
    if not has_acc:
        # Fallback chain: Company Default Expense -> Miscellaneous Expenses -> Any Expense Account
        default_exp = (
            frappe.db.get_value("Company", company, "default_expense_account")
            or frappe.db.get_value("Account", {"company": company, "account_name": ["like", "%Miscellaneous%"], "is_group": 0}, "name")
            or frappe.db.get_value("Account", {"company": company, "root_type": "Expense", "is_group": 0}, "name")
        )
        doc = frappe.get_doc("Expense Claim Type", expense_type)
        doc.append("accounts", {"company": company, "default_account": default_exp})
        doc.save(ignore_permissions=True)