"""Site salary accrual, payments and advance recovery through native accounting only."""

from contextlib import contextmanager
from decimal import Decimal, InvalidOperation
from uuid import UUID

import frappe
from frappe import _
from frappe.utils import cint, getdate, today

from construction_core.attendance import retry_attendance_transaction
from construction_core import site_payroll as payroll
from construction_core.attendance_reviews import _digest


@contextmanager
def _write():
    """Keep each posting atomic even when an internal caller catches its exception."""
    previous = frappe.flags.get("site_payment_write")
    frappe.db.savepoint("site_payment")
    try:
        frappe.flags.site_payment_write = True
        yield
    except Exception:
        frappe.db.rollback(save_point="site_payment")
        raise
    finally:
        frappe.flags.site_payment_write = previous


def _permissions(action="read", advance=False):
    payroll._manager()
    frappe.has_permission("Journal Entry", action, throw=True)
    if advance:
        frappe.has_permission("Employee Advance", action, throw=True)


def _day(value):
    day = payroll._date(value)
    if day > getdate(today()):
        frappe.throw(_("Accounting dates cannot be in the future."))
    return day


def _amount(value, precision):
    number = payroll._number(value)
    try:
        rounded = payroll._money(number, precision)
    except InvalidOperation:
        frappe.throw(_("Enter a non-negative amount at the currency precision."))
    if number < 0 or rounded != number:
        frappe.throw(_("Enter a non-negative amount at the currency precision."))
    return rounded


def _account(name, company, currency, kinds=None, root=None):
    doc = frappe.get_doc("Account", name, for_update=True)
    doc.check_permission("read")
    if (doc.company != company or doc.is_group or doc.disabled or doc.account_currency != currency
            or (kinds and doc.account_type not in kinds) or (root and doc.root_type != root)):
        frappe.throw(_("Select an enabled company-currency account of the required type."))
    return doc


def _cost_center(company):
    name = frappe.db.get_value("Company", company, "cost_center")
    if not name:
        frappe.throw(_("Set the Company's main cost center before posting salary."))
    doc = frappe.get_doc("Cost Center", name)
    doc.check_permission("read")
    if doc.company != company or doc.is_group or doc.get("disabled"):
        frappe.throw(_("Set the Company's main cost center before posting salary."))
    return name


def _slip(name):
    """Authorize and lock the employee before reading the submitted financial source."""
    employee = payroll._employee(frappe.db.get_value("Salary Slip", name, "employee"))
    doc = frappe.get_doc("Salary Slip", name, for_update=True)
    doc.check_permission("read")
    if (doc.docstatus != 1 or not doc.get("custom_site_payroll") or doc.company != employee.company
            or doc.currency != frappe.db.get_value("Company", doc.company, "default_currency")):
        frappe.throw(_("Choose a submitted site Salary Slip in the employee's company currency."))
    if doc.get("payroll_entry"):
        frappe.throw(_("This salary already belongs to another accounting workflow."))
    return doc


def _accrual(slip):
    name = slip.get("journal_entry")
    if not name:
        return None
    doc = frappe.get_doc("Journal Entry", name, for_update=True)
    if (doc.docstatus != 1 or doc.get("custom_site_payment_kind") != "Accrual"
            or doc.get("custom_site_salary_slip") != slip.name or doc.company != slip.company):
        frappe.throw(_("This salary already belongs to another accounting workflow."))
    return doc


def salary_balance(slip, rows=None, lock=False):
    """Caller authorizes the slip; return only safe totals derived from native journal rows."""
    if rows is None:
        rows = frappe.db.sql("""select a.credit_in_account_currency, a.reference_type, ac.account_type
            from `tabJournal Entry` j inner join `tabJournal Entry Account` a on a.parent=j.name
            inner join `tabAccount` ac on ac.name=a.account
            where j.docstatus=1 and j.custom_site_salary_slip=%s and j.custom_site_payment_kind='Settlement'"""
            + (" for update" if lock else ""),
            slip.name, as_dict=True)
    paid = sum((payroll._number(r.credit_in_account_currency) for r in rows
                if r.account_type in ("Cash", "Bank")), Decimal(0))
    recovered = sum((payroll._number(r.credit_in_account_currency) for r in rows
                    if r.reference_type == "Employee Advance"), Decimal(0))
    earned = payroll._number(slip.net_pay)
    balance = earned - paid - recovered
    if balance < 0:
        frappe.throw(_("Accounting references require review before another salary transaction."))
    return {"salary_slip": slip.name, "employee": slip.employee, "company": slip.company,
            "start_date": str(slip.start_date), "end_date": str(slip.end_date), "currency": slip.currency,
            "net_earned": float(earned), "salary_paid": float(paid), "advances_applied": float(recovered),
            "balance": float(balance), "accrued": bool(slip.get("journal_entry"))}


def _advances(employee, company, currency, day, lock=False):
    """Return only funded, unrecovered salary advances eligible by the settlement date."""
    rows = frappe.db.sql("""select name, posting_date, advance_account, paid_amount, claimed_amount, return_amount
        from `tabEmployee Advance` where employee=%s and company=%s and currency=%s
        and docstatus=1 and custom_site_salary_advance=1 and posting_date<=%s
        order by posting_date, name""" + (" for update" if lock else ""),
        (employee, company, currency, day), as_dict=True)
    result = []
    for row in rows:
        available = payroll._number(row.paid_amount) - payroll._number(row.claimed_amount) - payroll._number(row.return_amount)
        if available < 0:
            frappe.throw(_("Accounting references require review before another salary transaction."))
        if available:
            result.append({"advance": row.name, "posting_date": str(row.posting_date),
                           "account": row.advance_account, "available": float(available)})
    return result


def allocate_advances(advances, amount):
    """Recover oldest funded advances first, leaving their unused amounts untouched."""
    remaining, allocated = payroll._number(amount), []
    for row in advances:
        value = min(remaining, payroll._number(row["available"]))
        if value:
            allocated.append({**row, "amount": float(value)})
            remaining -= value
        if not remaining:
            break
    if remaining:
        frappe.throw(_("Recovery exceeds the available salary advances."))
    return allocated


def _request(request_id, kind, payload):
    """Match the original submitted action; cancellation never makes its identity reusable."""
    try:
        request_id = str(UUID(request_id))
    except (ValueError, TypeError, AttributeError):
        frappe.throw(_("A valid salary payment request ID is required."))
    signature = _digest([kind, payload])
    existing = frappe.db.get_value("Journal Entry", {"custom_site_request_id": request_id},
                                   ["name", "docstatus", "custom_site_request_hash"], as_dict=True, for_update=True)
    if existing:
        # MariaDB snapshot reads may predate the employee lock and miss the winner's new journal.
        frappe.get_doc("Journal Entry", existing.name, for_update=True).check_permission("read")
        if existing.docstatus != 1 or existing.custom_site_request_hash != signature:
            frappe.throw(_("This payment request was already used. Refresh and use a new request."))
        return request_id, signature, {"journal_entry": existing.name}
    return request_id, signature, None


def _row(account, amount, debit=False, employee=None, reference_type=None, reference_name=None):
    return {"account": account, "debit_in_account_currency" if debit else "credit_in_account_currency": float(amount),
            "party_type": "Employee" if employee else None, "party": employee,
            "reference_type": reference_type, "reference_name": reference_name,
            "is_advance": "Yes" if reference_type == "Employee Advance" else "No"}


def _journal(kind, employee, company, day, rows, request_id, signature, slip=None, reference_no=None, reference_date=None):
    """Submit a native journal without bypassing document permissions or ledger validation."""
    doc = frappe.get_doc({"doctype": "Journal Entry", "voucher_type": "Journal Entry", "company": company,
        "posting_date": day, "custom_site_payment_kind": kind, "custom_site_employee": employee,
        "custom_site_salary_slip": slip, "custom_site_request_id": request_id, "custom_site_request_hash": signature,
        "cheque_no": reference_no, "cheque_date": reference_date if reference_no else None,
        "user_remark": _("Site salary accounting"), "accounts": rows})
    cost_center = _cost_center(company)
    for row in doc.accounts:
        if not row.cost_center:
            row.cost_center = cost_center
    doc.insert()
    doc.submit()
    return doc


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def post_earnings(salary_slip, posting_date, request_id):
    """Post the saved native salary components once, independently of cash settlement."""
    _permissions("create")
    _permissions("submit")
    slip = _slip(salary_slip)
    day = _day(posting_date)
    token, signature, replay = _request(request_id, "Accrual", [salary_slip, str(day)])
    if replay:
        return replay
    if _accrual(slip):
        frappe.throw(_("This salary already has an active earnings entry."))
    if day < getdate(slip.end_date):
        frappe.throw(_("Post salary earnings on or after the salary period ends."))
    assignment = frappe.get_doc("Salary Structure Assignment", slip.custom_site_assignment)
    assignment.check_permission("read")
    payable = _account(assignment.payroll_payable_account, slip.company, slip.currency, ("Payable",), "Liability")
    rows, allocated_components = [], set()
    from construction_core.site_labor import allocations, COMPONENT_FIELDS, cost_center, check_project
    labor = allocations(slip.custom_site_snapshot)
    if labor is not None:
        for allocation in labor["rows"]:
            if allocation["project"]:
                check_project(allocation["project"], slip.company)
            if not cost_center(allocation["cost_center"], slip.company):
                frappe.throw(_("Resolve the missing or invalid labor cost centers before posting salary."))
    for table in ("earnings", "deductions"):
        for component in slip.get(table):
            amount = payroll._number(component.amount)
            if not amount:
                continue
            account = frappe.db.get_value("Salary Component Account",
                {"parent": component.salary_component, "company": slip.company}, "account")
            if not account:
                frappe.throw(_("Set the company account for Salary Component {0}.").format(component.salary_component))
            # These five components represent pay and reductions of pay, not statutory liabilities.
            _account(account, slip.company, slip.currency, root="Expense")
            if labor is None:
                # Legacy submitted salary keeps its original company-cost accounting behavior.
                rows.append(_row(account, amount, debit=table == "earnings"))
            else:
                # Additional Salary can produce several native rows for one component; allocate its total once.
                if component.salary_component in allocated_components:
                    continue
                allocated_components.add(component.salary_component)
                field = COMPONENT_FIELDS[component.salary_component]
                for allocation in labor["rows"]:
                    share = payroll._number(allocation[field])
                    if share:
                        rows.append({**_row(account, share, debit=table == "earnings"),
                            "project": allocation["project"] or None, "cost_center": allocation["cost_center"]})
    if slip.net_pay:
        rows.append(_row(payable.name, slip.net_pay, employee=slip.employee))
    if not rows:
        frappe.throw(_("This zero-value salary has no accounting entry to post."))
    with _write():
        doc = _journal("Accrual", slip.employee, slip.company, day, rows, token, signature, slip.name)
        slip.db_set("journal_entry", doc.name)
    return {"journal_entry": doc.name}


def _bank(name, company, currency, reference_no):
    doc = _account(name, company, currency, ("Cash", "Bank"), "Asset")
    if doc.account_type == "Bank" and not (reference_no or "").strip():
        frappe.throw(_("A transaction reference is required for a bank payment."))
    return doc


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def record_advance(employee, amount, posting_date, paid_from_account, reason, request_id, reference_no=None, reference_date=None):
    """Create and fund a salary-only advance together; an unfunded request never becomes available."""
    _permissions("create", advance=True)
    _permissions("submit", advance=True)
    emp = payroll._employee(employee)
    currency = frappe.db.get_value("Company", emp.company, "default_currency")
    from frappe.model.meta import get_field_precision
    precision = get_field_precision(frappe.get_meta("Employee Advance").get_field("advance_amount"), currency=currency)
    value, day, reason = _amount(amount, precision), _day(posting_date), payroll._reason(reason)
    if value <= 0:
        frappe.throw(_("The salary transaction amount must be greater than zero."))
    ref_day = _day(reference_date or posting_date)
    reference_no = (reference_no or "").strip()
    token, signature, replay = _request(request_id, "Advance",
        [employee, str(value), str(day), paid_from_account, reason, reference_no, str(ref_day)])
    if replay:
        return replay
    if emp.status != "Active":
        frappe.throw(_("Choose an active employee before recording a salary advance."))
    bank = _bank(paid_from_account, emp.company, currency, reference_no)
    advance_account = emp.get("employee_advance_account") or frappe.db.get_value("Company", emp.company, "default_employee_advance_account")
    if not advance_account:
        frappe.throw(_("Set an employee advance receivable account before recording advances."))
    _account(advance_account, emp.company, currency, ("Receivable",), "Asset")
    with _write():
        advance = frappe.get_doc({"doctype": "Employee Advance", "employee": employee, "company": emp.company,
            "posting_date": day, "currency": currency, "exchange_rate": 1, "advance_account": advance_account,
            "purpose": reason, "advance_amount": float(value), "custom_site_salary_advance": 1,
            "custom_site_request_id": token, "repay_unclaimed_amount_from_salary": 0})
        advance.insert()
        advance.submit()
        rows = [_row(advance_account, value, debit=True, employee=employee,
                     reference_type="Employee Advance", reference_name=advance.name), _row(bank.name, value)]
        doc = _journal("Advance", employee, emp.company, day, rows, token, signature,
                       reference_no=reference_no, reference_date=ref_day)
    return {"journal_entry": doc.name}


def _preview(slip, day, cash, recovery, paid_from_account, reference_no, reference_date):
    """Rebuild the settlement from current locked balances and fingerprint the confirmed allocation."""
    accrual = _accrual(slip)
    if not accrual:
        frappe.throw(_("Post salary earnings before recording a payment."))
    if day < getdate(accrual.posting_date):
        frappe.throw(_("Settlement cannot precede its earnings entry."))
    precision = cint(slip.custom_site_precision)
    cash, recovery = _amount(cash, precision), _amount(recovery, precision)
    balance = salary_balance(slip, lock=True)
    if cash + recovery <= 0:
        frappe.throw(_("The salary transaction amount must be greater than zero."))
    if cash + recovery > payroll._number(balance["balance"]):
        frappe.throw(_("Payment and recovery exceed the latest salary balance."))
    advances = _advances(slip.employee, slip.company, slip.currency, day, lock=True)
    allocations = allocate_advances(advances, recovery)
    if cash:
        _bank(paid_from_account, slip.company, slip.currency, reference_no)
    payable_rows = [r for r in accrual.accounts if r.party_type == "Employee" and r.party == slip.employee
                    and r.credit_in_account_currency]
    if len(payable_rows) != 1:
        frappe.throw(_("Accounting references require review before another salary transaction."))
    payable = _account(payable_rows[0].account, slip.company, slip.currency, ("Payable",), "Liability")
    for allocation in allocations:
        _account(allocation["account"], slip.company, slip.currency, ("Receivable",), "Asset")
    data = {**balance, "posting_date": str(day), "cash": float(cash), "recovery": float(recovery),
            "remaining_balance": float(payroll._number(balance["balance"]) - cash - recovery),
            "allocations": allocations, "payable_account": payable.name, "accrual": accrual.name}
    data["fingerprint"] = _digest([data, paid_from_account if cash else None, reference_no if cash else None,
                                   reference_date if cash else None])
    return data


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def preview_payment(salary_slip, posting_date, cash, recovery=0, paid_from_account=None, reference_no=None, reference_date=None):
    _permissions()
    slip = _slip(salary_slip)
    return _preview(slip, _day(posting_date), cash, recovery, paid_from_account,
                    (reference_no or "").strip(), str(_day(reference_date or posting_date)))


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def record_payment(salary_slip, posting_date, cash, recovery, fingerprint, request_id,
                   paid_from_account=None, reference_no=None, reference_date=None):
    """Recheck the confirmed preview under the employee lock and post cash/recovery together."""
    _permissions("create")
    _permissions("submit")
    slip = _slip(salary_slip)
    day, ref_day = _day(posting_date), _day(reference_date or posting_date)
    reference_no = (reference_no or "").strip()
    cash, recovery = _amount(cash, cint(slip.custom_site_precision)), _amount(recovery, cint(slip.custom_site_precision))
    token, signature, replay = _request(request_id, "Settlement", [salary_slip, str(day), str(cash), str(recovery),
        paid_from_account, reference_no, str(ref_day), fingerprint])
    if replay:
        return replay
    preview = _preview(slip, day, cash, recovery, paid_from_account, reference_no, str(ref_day))
    if preview["fingerprint"] != fingerprint:
        frappe.throw(_("Salary balances changed. Preview the payment again."))
    rows = [_row(preview["payable_account"], cash + recovery, debit=True, employee=slip.employee,
                 reference_type="Journal Entry", reference_name=preview["accrual"])]
    if cash:
        rows.append(_row(paid_from_account, cash))
    for allocation in preview["allocations"]:
        rows.append(_row(allocation["account"], allocation["amount"], employee=slip.employee,
                         reference_type="Employee Advance", reference_name=allocation["advance"]))
    with _write():
        doc = _journal("Settlement", slip.employee, slip.company, day, rows, token, signature, slip.name,
                       reference_no=reference_no, reference_date=ref_day)
    return {"journal_entry": doc.name}


@frappe.whitelist(methods=["POST"])
@retry_attendance_transaction
def cancel_posting(journal_entry, reason):
    """Reverse native ledgers in dependency order, retaining the original request and audit trail."""
    _permissions("cancel")
    reason = payroll._reason(reason)
    identity = frappe.db.get_value("Journal Entry", journal_entry, "custom_site_employee")
    emp = payroll._employee(identity)
    doc = frappe.get_doc("Journal Entry", journal_entry, for_update=True)
    doc.check_permission("read")
    doc.check_permission("cancel")
    kind = doc.get("custom_site_payment_kind")
    if not kind or doc.company != emp.company:
        frappe.throw(_("Choose a site salary accounting entry."))
    if doc.get("custom_site_salary_slip"):
        _slip(doc.custom_site_salary_slip)
    if doc.docstatus == 2:
        return {"journal_entry": doc.name}
    if kind == "Accrual" and frappe.db.sql("""select name from `tabJournal Entry`
        where custom_site_salary_slip=%s and custom_site_payment_kind='Settlement' and docstatus=1 for update""",
        doc.custom_site_salary_slip):
        frappe.throw(_("Cancel salary settlements before cancelling the earnings entry."))
    advance = None
    if kind == "Advance":
        _permissions("cancel", advance=True)
        names = {r.reference_name for r in doc.accounts if r.reference_type == "Employee Advance"}
        if len(names) != 1:
            frappe.throw(_("Accounting references require review before another salary transaction."))
        advance = frappe.get_doc("Employee Advance", names.pop(), for_update=True)
        advance.check_permission("cancel")
        if advance.return_amount or advance.claimed_amount:
            frappe.throw(_("Cancel advance recoveries before cancelling its payment."))
    with _write():
        doc.custom_site_cancellation_reason = reason
        doc.add_comment("Comment", reason)
        doc.cancel()
        if advance:
            advance.reload()
            advance.cancel()
    return {"journal_entry": doc.name}


@frappe.whitelist(methods=["POST"])
def get_balances(company, employee=None, from_date=None, to_date=None, status="Unpaid", start=0, page_length=20):
    _permissions()
    frappe.has_permission("Company", "read", doc=company, throw=True)
    if status not in ("Unpaid", "Settled", "All") or (from_date and to_date and payroll._date(from_date) > payroll._date(to_date)):
        frappe.throw(_("Invalid payroll request. Refresh and try again."))
    filters = {"company": company, "docstatus": 1, "custom_site_payroll": 1}
    if employee:
        filters["employee"] = employee
    if from_date:
        filters["end_date"] = [">=", str(payroll._date(from_date))]
    if to_date:
        filters["start_date"] = ["<=", str(payroll._date(to_date))]
    # Permission filtering precedes balance filtering and pagination; no inaccessible counts leak.
    slips = frappe.get_list("Salary Slip", filters=filters, fields=["name", "employee", "employee_name", "company",
        "currency", "start_date", "end_date", "net_pay", "journal_entry"], order_by="end_date, employee, name", limit_page_length=0)
    by_slip, available = {}, {}
    # Batch native rows before filtering by balance; pagination must not scan every slip as a document.
    if slips:
        entries = frappe.db.sql("""select j.custom_site_salary_slip, a.credit_in_account_currency,
            a.reference_type, ac.account_type from `tabJournal Entry` j
            inner join `tabJournal Entry Account` a on a.parent=j.name inner join `tabAccount` ac on ac.name=a.account
            where j.docstatus=1 and j.custom_site_payment_kind='Settlement' and j.custom_site_salary_slip in %s""",
            (tuple(s.name for s in slips),), as_dict=True)
        for entry in entries:
            by_slip.setdefault(entry.custom_site_salary_slip, []).append(entry)
        for entry in frappe.db.sql("""select employee, currency, sum(paid_amount-claimed_amount-return_amount) as available
            from `tabEmployee Advance` where company=%s and docstatus=1 and custom_site_salary_advance=1
            and posting_date<=%s group by employee,currency""", (company, today()), as_dict=True):
            available[(entry.employee, entry.currency)] = float(entry.available or 0)
    rows = []
    for slip in slips:
        row = salary_balance(slip, by_slip.get(slip.name, []))
        row["employee_name"] = slip.employee_name
        row["available_advances"] = available.get((slip.employee, slip.currency), 0)
        if status == "Unpaid" and row["balance"] <= 0:
            continue
        if status == "Settled" and row["balance"] != 0:
            continue
        rows.append(row)
    offset, length = max(0, cint(start)), min(100, max(1, cint(page_length)))
    return {"rows": rows[offset:offset + length], "has_more": len(rows) > offset + length}


@frappe.whitelist(methods=["POST"])
def get_history(employee):
    """Return permitted journal references for one employee, without exposing other site salaries."""
    _permissions()
    emp = payroll._employee(employee)
    # shortcut: history shows the latest 100 entries, paginate when older history is needed here.
    names = frappe.get_list("Journal Entry", filters={"custom_site_employee": emp.name, "company": emp.company,
        "custom_site_payment_kind": ["is", "set"]}, pluck="name", order_by="posting_date desc, creation desc", limit_page_length=100)
    result = []
    for name in names:
        doc = frappe.get_doc("Journal Entry", name)
        doc.check_permission("read")
        if doc.get("custom_site_salary_slip"):
            frappe.get_doc("Salary Slip", doc.custom_site_salary_slip).check_permission("read")
        result.append({"journal_entry": doc.name, "kind": doc.custom_site_payment_kind,
                       "posting_date": str(doc.posting_date), "docstatus": doc.docstatus,
                       "salary_slip": doc.get("custom_site_salary_slip"), "amount": doc.total_debit})
    return result


def _managed(doctype, name):
    field = "custom_site_salary_advance" if doctype == "Employee Advance" else "custom_site_payment_kind"
    return bool(name and frappe.db.get_value(doctype, name, field))


def guard_accounting(doc, method=None):
    """Reject native editing/reconciliation and alternate payment paths for managed references."""
    previous = doc.get_doc_before_save()
    versions = [doc, previous] if previous else [doc]
    protected = False
    for version in versions:
        if version.get("custom_site_payment_kind") or version.get("custom_site_salary_advance"):
            protected = True
        if version.doctype == "Journal Entry" and not version.is_new() and _managed("Journal Entry", version.name):
            protected = True
        if version.doctype == "Employee Advance" and not version.is_new() and _managed("Employee Advance", version.name):
            protected = True
        if version.doctype in ("Journal Entry", "Employee Advance") and _managed(version.doctype, version.get("amended_from")):
            protected = True
        if version.doctype == "Auto Repeat" and version.get("reference_doctype") in ("Journal Entry", "Employee Advance"):
            protected = protected or _managed(version.reference_doctype, version.get("reference_document"))
        for row in list(version.get("accounts") or []) + list(version.get("references") or []) + list(version.get("advances") or []):
            dt = row.get("reference_type") or row.get("reference_doctype")
            name = row.get("reference_name")
            if row.get("employee_advance"):
                dt, name = "Employee Advance", row.employee_advance
            if dt in ("Journal Entry", "Employee Advance") and _managed(dt, name):
                protected = True
            if row.get("advance_voucher_type") in ("Journal Entry", "Employee Advance") and _managed(row.advance_voucher_type, row.get("advance_voucher_no")):
                protected = True
            # An unreferenced employee payable movement must not settle tracked salary off-screen.
            if not dt and row.get("party_type") == "Employee" and row.get("party") and row.get("account"):
                if frappe.db.sql("""select a.name from `tabJournal Entry Account` a
                    inner join `tabJournal Entry` j on j.name=a.parent
                    where j.docstatus=1 and j.custom_site_payment_kind='Accrual'
                    and a.party_type='Employee' and a.party=%s and a.account=%s limit 1""",
                    (row.party, row.account)):
                    protected = True
        if version.get("ref_doctype") == "Employee Advance" and _managed("Employee Advance", version.get("ref_docname")):
            protected = True
        if version.doctype == "Payment Entry" and version.get("party_type") == "Employee" and not version.get("references"):
            if frappe.db.sql("""select a.name from `tabJournal Entry Account` a
                inner join `tabJournal Entry` j on j.name=a.parent
                where j.docstatus=1 and j.custom_site_payment_kind='Accrual'
                and a.party_type='Employee' and a.party=%s and a.account in (%s,%s) limit 1""",
                (version.get("party"), version.get("paid_from"), version.get("paid_to"))):
                protected = True
    if protected and not frappe.flags.get("site_payment_write"):
        frappe.throw(_("Use Pay Employees to change salary accounting or recover salary advances."), frappe.PermissionError)
    if protected and method == "on_trash":
        frappe.throw(_("Salary accounting history cannot be deleted."))


def protect_salary_link(doc, method=None):
    previous = doc.get_doc_before_save()
    if (previous and previous.get("custom_site_payroll") and not frappe.flags.get("site_payment_write")
            and any(doc.get(f) != previous.get(f) for f in ("journal_entry", "payroll_entry"))):
        frappe.throw(_("Use Pay Employees to change salary accounting or recover salary advances."), frappe.PermissionError)


def guard_unreconcile(doc, method=None):
    if doc.voucher_type == "Journal Entry" and _managed("Journal Entry", doc.voucher_no):
        frappe.throw(_("Use Pay Employees to change salary accounting or recover salary advances."), frappe.PermissionError)
    for row in doc.allocations:
        if row.reference_doctype in ("Journal Entry", "Employee Advance") and _managed(row.reference_doctype, row.reference_name):
            frappe.throw(_("Use Pay Employees to change salary accounting or recover salary advances."), frappe.PermissionError)
