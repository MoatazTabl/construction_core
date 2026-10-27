const assert = require("node:assert/strict");
const test = require("node:test");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

test("employee route options survive loading the payroll controls", async () => {
    const frappe = {pages: {"prepare-site-salary": {}}, route_options: {employee: "EMP-1", period: "2026-09-15"}};
    const script = fs.readFileSync(path.join(__dirname, "../construction_core/page/prepare_site_salary/prepare_site_salary.js"), "utf8");
    vm.runInNewContext(script, {frappe});
    let ready;
    let received;
    const wrapper = {payroll_ready: new Promise((resolve) => { ready = resolve; }), payroll: {set: async (options) => { received = options; }}};
    const shown = frappe.pages["prepare-site-salary"].on_page_show(wrapper);
    frappe.route_options = null;
    ready();
    await shown;
    assert.equal(received.employee, "EMP-1");
    assert.equal(received.period, "2026-09-15");
});

test("opening payroll omits missing date/frequency rather than routing literal undefined values", () => {
    const window = {};
    const frappe = {set_route: () => {}};
    const script = fs.readFileSync(path.join(__dirname, "../public/js/site_payroll.js"), "utf8");
    vm.runInNewContext(script, {window, frappe});
    window.construction_payroll.open("EMP-1");
    assert.equal(JSON.stringify(frappe.route_options), JSON.stringify({employee: "EMP-1"}));
});

test("statement action requires finalized salary and print permission and encodes the native print URL", () => {
    let refresh, action, opened;
    const frappe = {boot: {lang: "ar"}, user: {has_role: () => false},
        ui: {form: {on: (_doctype, handlers) => { refresh = handlers.refresh; }}}};
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../public/js/site_salary_slip.js"), "utf8"), {
        frappe, URLSearchParams, __: value => value,
        window: {open: (...args) => { opened = args; }},
    });
    const frm = {doc: {name: "SS /?&", custom_site_payroll: 1, docstatus: 1}, disable_save() {},
        page: {clear_primary_action() {}, clear_secondary_action() {}}, set_df_property() {},
        has_perm: () => true, add_custom_button: (_label, handler) => { action = handler; }};
    refresh(frm);
    action();
    const url = new URL(opened[0], "http://localhost");
    assert.equal(url.pathname, "/printview");
    assert.equal(url.searchParams.get("name"), frm.doc.name);
    assert.equal(url.searchParams.get("format"), "Internal Employee Statement");
    assert.equal(url.searchParams.get("_lang"), "ar");
    assert.equal(opened[2], "noopener,noreferrer");
    for (const status of [0, 2]) {
        action = undefined; frm.doc.docstatus = status; refresh(frm); assert.equal(action, undefined);
    }
    action = undefined; frm.doc.docstatus = 1; frm.has_perm = () => false;
    refresh(frm); assert.equal(action, undefined);
});
