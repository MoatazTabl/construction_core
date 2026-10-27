frappe.ui.form.on("Salary Slip", {
    refresh(frm) {
        if (!frm.doc.custom_site_payroll) return;
        frm.disable_save();
        frm.page.clear_primary_action();
        frm.page.clear_secondary_action();
        for (const table of ["earnings", "deductions", "custom_site_workdays"]) frm.set_df_property(table, "read_only", 1);
        if (frm.doc.docstatus === 1 && frm.has_perm("print")) frm.add_custom_button(__("Internal Employee Statement"), () => {
            const query = new URLSearchParams({doctype: "Salary Slip", name: frm.doc.name,
                format: "Internal Employee Statement", no_letterhead: 1, _lang: frappe.boot.lang});
            window.open("/printview?" + query, "_blank", "noopener,noreferrer");
        });
        if (!frappe.user.has_role(["HR Manager", "System Manager"])) return;
        frappe.require("/assets/construction_core/js/site_payroll.js").then(() => {
            if (frm.doc.custom_site_snapshot) frm.fields_dict.custom_site_calculation_details.$wrapper.html(
                construction_payroll.breakdown(JSON.parse(frm.doc.custom_site_snapshot)));
            const prepare = () => construction_payroll.open(frm.doc.employee, frm.doc.start_date, frm.doc.payroll_frequency);
            frm.add_custom_button(frm.doc.docstatus === 2 ? __("Prepare replacement") : __("Preview site salary"), prepare);
            if (frm.doc.docstatus === 0) {
                const request_id = crypto.randomUUID();
                frm.page.set_primary_action(__("Finalize salary"), () => {
                    frappe.prompt([
                        {fieldname: "confirm_period", fieldtype: "Check", label: __("I reviewed the complete period, missing scans, absences, and non-site pay."), reqd: 1},
                        {fieldname: "confirm_rates", fieldtype: "Check", label: __("I confirm the current agreed rates apply to the whole period."), reqd: 1},
                    ], async (values) => {
                        await construction_payroll.call("submit_salary", {salary_slip: frm.doc.name,
                            fingerprint: frm.doc.custom_site_fingerprint, request_id, ...values});
                        await frm.reload_doc();
                    }, __("Finalize salary"), __("Submit"));
                });
                frm.add_custom_button(__("Add salary adjustment"), () => construction_payroll.adjustment(frm.doc.employee, frm.doc.end_date, prepare));
            } else if (frm.doc.docstatus === 1) {
                frm.add_custom_button(__("Pay Employees"), async () => {
                    await frappe.require("/assets/construction_core/js/site_payments.js");
                    construction_payments.open(frm.doc.employee, frm.doc.company);
                });
                frm.add_custom_button(__("Cancel site salary"), () => frappe.prompt([
                    {fieldname: "reason", fieldtype: "Small Text", label: __("Cancellation Reason"), reqd: 1},
                ], async ({reason}) => {
                    await construction_payroll.call("cancel_salary", {salary_slip: frm.doc.name, reason});
                    await frm.reload_doc();
                }, __("Cancel site salary"), __("Cancel")));
            }
        });
    },
});
