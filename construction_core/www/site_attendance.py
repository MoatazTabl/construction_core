"""Public QR landing page; private data is loaded through authenticated attendance APIs."""

from urllib.parse import quote

import frappe
from frappe import _
from frappe.utils import today

from construction_core.site_qr import resolve_site_token

no_cache = 1


def get_context(context):
    context.no_cache = 1
    context.no_breadcrumbs = True
    context.show_sidebar = False
    context.title = _("Site attendance")
    context.site_token = frappe.form_dict.get("site", "")
    context.logged_in = frappe.session.user != "Guest"
    context.today = today()
    context.site_name = _("Site attendance")
    context.site_error = None
    try:
        project = resolve_site_token(context.site_token)
        if project.status != "Open" or project.is_active != "Yes":
            frappe.throw(_("This site is not accepting attendance. Contact your employer."))
        context.site_name = project.project_name
    except frappe.ValidationError as exc:
        context.site_error = str(exc)
    context.login_url = "/login?redirect-to=" + quote("/site-attendance?site=" + context.site_token, safe="")
    frappe.local.response_headers.update({"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
