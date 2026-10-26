frappe.pages["prepare-site-salary"].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({parent: wrapper, title: __("Prepare Site Salary"), single_column: true});
    wrapper.payroll_ready = frappe.require("/assets/construction_core/js/site_payroll.js").then(() => {
        wrapper.payroll = construction_payroll.mount($(page.body), page);
    });
};
frappe.pages["prepare-site-salary"].on_page_show = async function (wrapper) {
    // The router clears route_options before an asynchronous asset load finishes.
    const options = frappe.route_options || {};
    frappe.route_options = null;
    await wrapper.payroll_ready;
    await wrapper.payroll.set(options);
};
