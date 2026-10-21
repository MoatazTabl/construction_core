import frappe


def update_website_context(context):
    """Brand Construction's initial loading screen before Desk JavaScript runs."""
    path = frappe.request.path if frappe.request else ""
    # Match whole route segments so other apps retain their own splash screen.
    if any(
        path == prefix or path.startswith(prefix + "/")
        for prefix in ("/desk/construction-core", "/desk/construction-management")
    ):
        context["splash_image"] = "/assets/construction_core/images/malek-icon.webp"
