frappe.ui.form.on("Employee", {
    setup(frm) {
        frm.set_query("gender", () => ({
            filters: { name: ["in", ["Male", "Female"]] },
        }));
    },
    employee_name: render_certificate_overview,
    custom_id_document_expiry: render_certificate_overview,
    custom_residency_permit_expiry: render_certificate_overview,
    custom_safety_document_expiry: render_certificate_overview,
    refresh(frm) {
        sort_worker_certificates(frm);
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

frappe.ui.form.on("Employee Worker Certificate", {
    expiry_date: sort_worker_certificates,
    certificate_name: render_certificate_overview,
    custom_worker_certificates_remove: render_certificate_overview,
});

function sort_worker_certificates(frm) {
    // Keep existing profiles sorted on opening without requiring a data migration or marking them dirty.
    const rows = frm.doc.custom_worker_certificates || [];
    rows.sort((a, b) => (a.expiry_date || "9999-12-31").localeCompare(b.expiry_date || "9999-12-31"));
    rows.forEach((row, index) => { row.idx = index + 1; });
    frm.refresh_field("custom_worker_certificates");
    render_certificate_overview(frm);
}

function render_certificate_overview(frm) {
    // Read live form values so edits update the overview without storing a stale days-left value.
    const wrapper = frm.fields_dict.custom_certificates_overview?.$wrapper;
    if (!wrapper) return;
    const esc = frappe.utils.escape_html;
    const documents = [
        {certificate: __("ID Document"), expiry: frm.doc.custom_id_document_expiry},
        {certificate: __("Residency Permit"), expiry: frm.doc.custom_residency_permit_expiry},
        {certificate: __("Safety Document"), expiry: frm.doc.custom_safety_document_expiry},
        ...(frm.doc.custom_worker_certificates || []).map(row => ({certificate: row.certificate_name, expiry: row.expiry_date})),
    ].filter(row => row.expiry).sort((a, b) => a.expiry.localeCompare(b.expiry));
    if (!documents.length) {
        wrapper.html(`<p class="text-muted">${__("No expiry dates recorded.")}</p>`);
        return;
    }
    // Use the site's calendar day, matching the reminder scheduler even across user time zones/DST.
    const today = frappe.datetime.system_datetime().slice(0, 10);
    const rows = documents.map(row => {
        const days = frappe.datetime.get_diff(row.expiry, today);
        // The reminder window is 30 days: blend red to blue within it; overdue stays red.
        const safe = Math.max(0, Math.min(1, days / 30));
        const color = [220 + (37 - 220) * safe, 38 + (99 - 38) * safe, 38 + (235 - 38) * safe].map(Math.round);
        const label = days < 0 ? (days === -1 ? __("1 day overdue") : __("{0} days overdue", [-days]))
            : days === 0 ? __("Expires today") : days === 1 ? __("1 day") : __("{0} days", [days]);
        return `<tr><td>${esc(frm.doc.employee_name || frm.doc.first_name || "")}</td>
            <td>${esc(row.certificate || "")}</td><td>${esc(frappe.datetime.str_to_user(row.expiry))}</td>
            <td><span class="badge" style="background-color:rgb(${color.join(",")});color:#fff">${esc(label)}</span></td></tr>`;
    }).join("");
    wrapper.html(`<div class="table-responsive" tabindex="0" role="region" aria-label="${esc(__("Certificates"))}">
        <table class="table"><thead><tr><th scope="col">${__("Name")}</th><th scope="col">${__("Certificate")}</th>
        <th scope="col">${__("End Date")}</th><th scope="col">${__("Days Left")}</th></tr></thead><tbody>${rows}</tbody></table></div>`);
}
