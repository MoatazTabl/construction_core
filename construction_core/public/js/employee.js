frappe.ui.form.on("Employee", {
    setup(frm) {
        frm.set_query("gender", () => ({
            filters: { name: ["in", ["Male", "Female"]] },
        }));
    },
    refresh(frm) {
        frm.set_df_property("gender", "only_select", true);
        if (frm.doc.custom_site_needs_setup) {
            frm.dashboard.set_headline_alert(__("New worker: complete pay details, then confirm employee setup."), "orange");
            if (frappe.user.has_role(["HR Manager", "System Manager"])) {
                frm.add_custom_button(__("Confirm employee setup"), async () => {
                    if (frm.is_dirty()) { frappe.msgprint(__("Save the employee's pay details first.")); return; }
                    await frappe.call({method: "construction_core.overrides.employee.confirm_employee_setup", args: {employee: frm.doc.name}, type: "POST", freeze: true});
                    frm.reload_doc();
                });
            }
        }
        if (!frm.is_new() && frappe.user.has_role(["HR Manager", "System Manager"])) {
            const payroll = async (action) => {
                if (frm.is_dirty()) { frappe.msgprint(__("Save the employee's pay details first.")); return; }
                await frappe.require("/assets/construction_core/js/site_payroll.js");
                action();
            };
            frm.add_custom_button(__("Set up site payroll"), () => payroll(() =>
                construction_payroll.setup(frm.doc.name, frm.doc.date_of_joining, frm.doc.custom_site_pay_type === "Monthly")));
            frm.add_custom_button(__("Prepare Site Salary"), () => payroll(() => construction_payroll.open(frm.doc.name)));
            frm.add_custom_button(__("Pay Employees"), async () => {
                await frappe.require("/assets/construction_core/js/site_payments.js");
                construction_payments.open(frm.doc.name, frm.doc.company);
            });
            frm.add_custom_button(__("Reset attendance device"), () => {
                frappe.prompt([{
                    fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1,
                    description: __("The old browser will be revoked. Use the replacement phone or clear this site's browser data before checking in again."),
                }], async ({reason}) => {
                    await frappe.call({method: "construction_core.attendance.reset_device", args: {employee: frm.doc.name, reason}, type: "POST", freeze: true});
                    frappe.msgprint(__("Device reset. The employee can check in using a replacement browser. An open visit must be closed by the employer first."));
                }, __("Reset attendance device"), __("Reset"));
            });
        }
    },
});
