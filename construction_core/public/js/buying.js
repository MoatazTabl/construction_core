const bind_buying_form = (doctype) => {
    frappe.ui.form.on(doctype, {
        setup: function (frm) {
            frm.set_query("item_code", "items", function () {
                if (!frm.doc.project) {
                    frappe.msgprint(__("Please select a Construction Site (Project) first."));
                    return { filters: { name: "NONE" } };
                }
                return {
                    query: "construction_core.overrides.buying.get_project_allowed_items",
                    filters: { project: frm.doc.project },
                };
            });
        },
        project: function (frm) {
            if (!frm.doc.project) return;
            frappe.db.get_value("Project", frm.doc.project, ["custom_buying_price_list", "cost_center"]).then((r) => {
                if (r.message) {
                    if (r.message.custom_buying_price_list) {
                        frm.set_value("buying_price_list", r.message.custom_buying_price_list);
                    }
                    if (r.message.cost_center) {
                        frm.set_value("cost_center", r.message.cost_center);
                    }
                }
            });
        },
    });
};

bind_buying_form("Purchase Order");
bind_buying_form("Purchase Invoice");