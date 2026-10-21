import hashlib
import math
from uuid import UUID

import frappe
from frappe import _
from frappe.utils import flt, getdate, nowdate

from erpnext.accounts.doctype.payment_entry.payment_entry import get_payment_entry


def invoice_total(doc):
    if doc.party_account_currency == doc.currency:
        return flt((doc.rounded_total or doc.grand_total) if not doc.disable_rounded_total else doc.grand_total)
    return flt((doc.base_rounded_total or doc.base_grand_total) if not doc.disable_rounded_total else doc.base_grand_total)


def quick_payment_reason(doc):
    if doc.docstatus != 1 or doc.is_return or doc.is_internal_supplier:
        return _("Quick payments require a submitted supplier invoice.")
    if doc.invoice_is_blocked():
        return _("This invoice is on hold.")
    if flt(doc.outstanding_amount) <= 0:
        return _("This invoice has no amount due.")
    if doc.currency != doc.party_account_currency or doc.payment_terms_template or doc.apply_tds:
        return _("Use the standard Payment Entry for currency conversion, payment terms, or withholding.")
    if (doc.get("__onload") or {}).get("make_payment_via_journal_entry"):
        return _("This invoice requires the standard payment form.")
    return ""


@frappe.whitelist(methods=["POST"])
def record_material_payment(invoice, amount, posting_date, paid_from_account, mode_of_payment,
                            request_id, reference_no=None, reference_date=None):
    """Serialize against the invoice and let ERPNext validate/post the actual payment."""
    doc = frappe.get_doc("Purchase Invoice", invoice, for_update=True)
    doc.check_permission("read")
    frappe.has_permission("Payment Entry", "create", throw=True)
    frappe.has_permission("Payment Entry", "submit", throw=True)
    try:
        token = str(UUID(request_id))
        value = float(amount)
    except (ValueError, TypeError, AttributeError):
        frappe.throw(_("A valid payment amount and request ID are required."))
    if not math.isfinite(value) or value <= 0:
        frappe.throw(_("Payment amount must be greater than zero."))
    value = flt(value, doc.precision("outstanding_amount"))
    if value <= 0:
        frappe.throw(_("Payment amount is below the currency precision."))
    if not posting_date:
        frappe.throw(_("Payment date is required."))
    payment_date = getdate(posting_date)
    ref_date = getdate(reference_date or posting_date)
    if payment_date < getdate(doc.posting_date) or payment_date > getdate(nowdate()):
        frappe.throw(_("Payment date must be between the purchase date and today."))
    reference_no = (reference_no or "").strip()
    request_key = hashlib.sha256(f"{invoice}:{token}".encode()).hexdigest()
    existing = frappe.db.get_value("Payment Entry", {"custom_site_payment_request": request_key}, "name",
                                   for_update=True)
    if existing:
        payment = frappe.get_doc("Payment Entry", existing, for_update=True)
        payment.check_permission("read")
        if (payment.docstatus != 1 or payment.paid_from != paid_from_account
                or payment.company != doc.company
                or not any(row.reference_doctype == "Purchase Invoice" and row.reference_name == invoice
                           and flt(row.allocated_amount) == value for row in payment.references)
                or flt(payment.paid_amount) != value or getdate(payment.posting_date) != payment_date
                or payment.mode_of_payment != mode_of_payment
                or (payment.reference_no or "") != reference_no or getdate(payment.reference_date) != ref_date):
            frappe.throw(_("This payment request was already used. Reload the invoice before making another payment."))
        return payment.name
    reason = quick_payment_reason(doc)
    if reason:
        frappe.throw(reason)
    if value > flt(doc.outstanding_amount):
        frappe.throw(_("Payment exceeds the latest amount due. Reload the invoice and try again."))
    account = frappe.get_doc("Account", paid_from_account)
    account.check_permission("read")
    if (account.company != doc.company or account.is_group or account.disabled
            or account.account_type not in ("Cash", "Bank")):
        frappe.throw(_("Select an enabled cash or bank account belonging to the invoice company."))
    if account.account_currency != doc.party_account_currency:
        frappe.throw(_("Use the standard Payment Entry to pay from an account with a different currency."))
    mode = frappe.get_doc("Mode of Payment", mode_of_payment)
    mode.check_permission("read")
    if not mode.enabled:
        frappe.throw(_("Select an enabled payment method."))
    if account.account_type == "Bank" and not reference_no:
        frappe.throw(_("A transaction reference is required for a bank payment."))

    payment = get_payment_entry("Purchase Invoice", invoice, bank_account=paid_from_account,
                                reference_date=ref_date)
    payment.posting_date = payment_date
    payment.mode_of_payment = mode_of_payment
    payment.reference_no = reference_no
    payment.reference_date = ref_date
    payment.paid_amount = payment.received_amount = value
    if len(payment.references) != 1 or payment.deductions:
        frappe.throw(_("Use the standard Payment Entry for this payment's allocations or deductions."))
    payment.references[0].allocated_amount = value
    payment.custom_site_payment_request = request_key
    payment.set_amounts()
    payment.insert()
    payment.submit()
    return payment.name


@frappe.whitelist()
def get_material_payment_history(invoice):
    doc = frappe.get_doc("Purchase Invoice", invoice)
    doc.check_permission("read")
    currency = doc.party_account_currency or doc.currency
    total = invoice_total(doc)
    outstanding = flt(doc.outstanding_amount)
    events = []
    paid = 0
    restricted = False
    if doc.docstatus != 0:
        events.append(dict(date=doc.posting_date, label=_("Invoice submitted"),
                           voucher_type=doc.doctype, voucher_no=doc.name, amount=total,
                           balance=total, status=_("Unpaid")))
        direct = flt(doc.paid_amount if currency == doc.currency else doc.base_paid_amount)
        write_off = flt(doc.write_off_amount if currency == doc.currency else doc.base_write_off_amount)
        for label, amount in ((_("Payment with invoice"), direct), (_("Write-off"), write_off)):
            if amount:
                events.append(dict(date=doc.posting_date, label=label, amount=-amount,
                                   voucher_type=doc.doctype, voucher_no=doc.name))
        paid += direct
        ledger = frappe.get_all("Payment Ledger Entry", filters={
            "against_voucher_type": "Purchase Invoice", "against_voucher_no": doc.name,
            "company": doc.company, "account": doc.credit_to, "party_type": "Supplier",
            "party": doc.supplier, "delinked": 0,
        }, fields=["posting_date", "voucher_type", "voucher_no", "amount_in_account_currency"],
            order_by="posting_date, creation")
        grouped = {}
        for row in ledger:
            if (row.voucher_type, row.voucher_no) == (doc.doctype, doc.name):
                continue
            key = (row.voucher_type, row.voucher_no)
            if key not in grouped:
                grouped[key] = dict(date=row.posting_date, voucher_type=row.voucher_type,
                                    voucher_no=row.voucher_no, amount=0)
            grouped[key]["amount"] += flt(row.amount_in_account_currency)
        for (doctype, name), event in grouped.items():
            if not frappe.has_permission(doctype, "read", doc=name):
                restricted = True
                continue
            event["label"] = _("Payment") if doctype == "Payment Entry" else _("Credit / adjustment")
            if doctype == "Payment Entry":
                paid -= event["amount"]
            events.append(event)
        if frappe.has_permission("Payment Entry", "read"):
            cancelled = frappe.get_list("Payment Entry", filters={
                "docstatus": 2, "company": doc.company, "party_type": "Supplier", "party": doc.supplier,
                "references.reference_doctype": "Purchase Invoice", "references.reference_name": doc.name,
            }, fields=["name", "posting_date", "references.allocated_amount as allocated_amount"],
                order_by="posting_date, creation", limit_page_length=0)
            cancelled_by_payment = {}
            for row in cancelled:
                if row.name not in cancelled_by_payment:
                    cancelled_by_payment[row.name] = dict(date=row.posting_date, amount=0)
                cancelled_by_payment[row.name]["amount"] += flt(row.allocated_amount)
            for name, row in cancelled_by_payment.items():
                events.append(dict(date=row["date"], label=_("Payment cancelled"),
                                   voucher_type="Payment Entry", voucher_no=name,
                                   amount=-row["amount"], cancelled=True))
        # Posting dates are business dates; cancelled allocations are informational, never counted twice.
        events[1:] = sorted(events[1:], key=lambda row: (getdate(row["date"]), row.get("voucher_no", "")))
        balance = total
        for index, event in enumerate(events):
            if index and not event.get("cancelled"):
                balance = flt(balance + event["amount"], doc.precision("outstanding_amount"))
            event["balance"] = None if restricted or event.get("cancelled") else balance
            event["status"] = (_("Cancelled") if event.get("cancelled") else
                               _("Paid") if balance <= 0 else
                               _("Partly Paid") if balance < total else _("Unpaid"))
        if flt(balance - outstanding, doc.precision("outstanding_amount")):
            events.append(dict(date=None, label=_("Other adjustments / unavailable payment details"),
                               amount=outstanding - balance, balance=outstanding, status=doc.status))
    can_pay = (frappe.has_permission("Payment Entry", "create")
               and frappe.has_permission("Payment Entry", "submit"))
    return dict(currency=currency, total=total, paid=None if restricted else paid, outstanding=outstanding,
                adjustments=None if restricted else total - outstanding - paid, status=doc.status, events=events,
                restricted=restricted, quick_payment=bool(can_pay and not quick_payment_reason(doc)),
                standard_payment=bool(can_pay and doc.docstatus == 1 and outstanding > 0
                                      and not doc.is_return and not doc.invoice_is_blocked()))


@frappe.whitelist()
def get_project_material_purchases(project):
    doc = frappe.get_doc("Project", project)
    doc.check_permission("read")
    rows = frappe.get_list("Purchase Invoice", filters={"company": doc.company, "docstatus": ["!=", 2]},
        or_filters=[["Purchase Invoice", "project", "=", project],
                    ["Purchase Invoice Item", "project", "=", project]],
        fields=["name", "posting_date", "supplier_name", "custom_bought_by", "custom_bought_by_name",
                "currency", "party_account_currency", "grand_total", "rounded_total", "base_grand_total",
                "base_rounded_total", "disable_rounded_total", "outstanding_amount", "status"],
        order_by="posting_date desc, creation desc", distinct=True, limit_page_length=0)
    for row in rows:
        row.total = invoice_total(row)
        row.currency = row.party_account_currency or row.currency
    return rows
