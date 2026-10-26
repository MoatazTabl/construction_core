"""Authenticated employee self-service, without requiring an attendance QR."""

import frappe
from frappe import _
from frappe.utils import today
from frappe.translate import get_translations_from_apps

no_cache = 1


def get_context(context):
    if frappe.session.user == "Guest":
        frappe.local.flags.redirect_location = "/login?redirect-to=%2Fmy-work"
        raise frappe.Redirect
    context.no_cache = 1
    context.show_sidebar = False
    context.no_breadcrumbs = True
    context.title = _("My Work")
    context.today = today()
    context.month_start = today()[:8] + "01"
    # Website pages do not receive Desk's translation boot payload for public JavaScript.
    context.my_work_messages = get_translations_from_apps(frappe.local.lang, apps=["construction_core"])
    frappe.local.response_headers.update({"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
