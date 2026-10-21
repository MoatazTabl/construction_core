import frappe
from frappe import _
from frappe.query_builder import DocType


def validate_project_buying(doc, method=None):
    if not doc.project:
        frappe.throw(_("Please select a Construction Site (Project) first."))

    proj_data = frappe.db.get_value(
        "Project", doc.project, ["cost_center", "custom_buying_price_list"], as_dict=True
    )

    allowed_items = frappe.get_all(
        "Project Allowed Item",
        filters={"parent": doc.project},
        pluck="item_code",
    )

    for row in doc.items:
        if allowed_items and row.item_code not in allowed_items:
            frappe.throw(
                _("Material <b>{0}</b> is not in the Allowed Materials list for Site <b>{1}</b>.").format(
                    row.item_code, doc.project
                )
            )
        row.project = doc.project
        if proj_data and proj_data.cost_center:
            row.cost_center = proj_data.cost_center


@frappe.whitelist()
@frappe.validate_and_sanitize_search_inputs
def get_project_allowed_items(doctype, txt, searchfield, start, page_len, filters):
    project = filters.get("project")
    if not project:
        return []

    PAI = DocType("Project Allowed Item")
    return (
        frappe.qb.from_(PAI)
        .select(PAI.item_code, PAI.item_name, PAI.rate, PAI.uom)
        .where(PAI.parent == project)
        .where((PAI.item_code.like(f"%{txt}%")) | (PAI.item_name.like(f"%{txt}%")))
        .limit(page_len)
        .offset(start)
    ).run()