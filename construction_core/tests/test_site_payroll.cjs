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
