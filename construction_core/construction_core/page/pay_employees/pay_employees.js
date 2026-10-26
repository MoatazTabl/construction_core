frappe.pages["pay-employees"].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({parent: wrapper, title: __("Pay Employees"), single_column: true});
    wrapper.payments_ready = frappe.require("/assets/construction_core/js/site_payments.js").then(() => {
        wrapper.payments = construction_payments.mount($(page.body), page);
    });
};
frappe.pages["pay-employees"].on_page_show = async function (wrapper) {
    const options = frappe.route_options || {};
    frappe.route_options = null;
    await wrapper.payments_ready;
    await wrapper.payments.set(options);
};
