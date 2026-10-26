frappe.ui.form.on("Additional Salary", {
    refresh(frm) {
        if (!frm.doc.custom_site_adjustment) return;
        frm.disable_save();
        frm.page.clear_primary_action();
        frm.page.clear_secondary_action();
        if (frm.doc.docstatus === 1 && frappe.user.has_role(["HR Manager", "System Manager"])) {
            frm.add_custom_button(__("Cancel salary adjustment"), () => frappe.prompt([
                {fieldname: "reason", fieldtype: "Small Text", label: __("Cancellation Reason"), reqd: 1},
            ], async ({reason}) => {
                await frappe.call({method: "construction_core.site_payroll.cancel_adjustment", args: {adjustment: frm.doc.name, reason}, type: "POST", freeze: true});
                await frm.reload_doc();
            }, __("Cancel salary adjustment"), __("Cancel")));
        }
    },
});
