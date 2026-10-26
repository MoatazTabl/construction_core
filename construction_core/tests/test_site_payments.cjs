const assert = require("node:assert/strict");
const test = require("node:test");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const {webcrypto} = require("node:crypto");
const source = fs.readFileSync(path.join(__dirname, "../public/js/site_payments.js"), "utf8");

function load(frappe) {
    const window = {};
    vm.runInNewContext(source, {window, frappe, crypto: webcrypto, __: (value) => value});
    return window.construction_payments;
}

test("Pay Employees route keeps only supplied employee/company filters", () => {
    const frappe = {set_route: (route) => assert.equal(route, "pay-employees")};
    load(frappe).open("EMP");
    assert.equal(JSON.stringify(frappe.route_options), '{"employee":"EMP"}');
});

test("page captures route options before its shared asset finishes loading", async () => {
    const frappe = {pages: {"pay-employees": {}}, route_options: {employee: "EMP", company: "CO"}};
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../construction_core/page/pay_employees/pay_employees.js"), "utf8"), {frappe});
    let ready, received;
    const wrapper = {payments_ready: new Promise((resolve) => { ready = resolve; }), payments: {set: async (values) => { received = values; }}};
    const shown = frappe.pages["pay-employees"].on_page_show(wrapper);
    frappe.route_options = null;
    ready(); await shown;
    assert.equal(received.company, "CO");
    assert.equal(received.employee, "EMP");
});

test("a lost payment response retries the exact confirmed amounts and request", async () => {
    let dialog, confirm, calls = [];
    const frappe = {ui: {Dialog: function (config) {
        Object.assign(this, config); dialog = this;
        this.show = () => {}; this.hide = () => {}; this.set_df_property = () => {};
        this.set_primary_action = (_label, action) => { this.retry = action; };
    }}, datetime: {get_today: () => "2026-10-26"}, utils: {escape_html: (value) => value},
    confirm: (_html, action) => { confirm = action; }};
    const payments = load(frappe);
    payments.money = (value) => String(value);
    payments.call = async (method, args) => {
        if (method === "preview_payment") return {cash: 20, recovery: 30, remaining_balance: 50, allocations: [], fingerprint: "saved-preview"};
        calls.push({method, args: JSON.stringify(args)});
        throw new Error("response lost");
    };
    payments.payment({salary_slip: "SS", company: "CO", currency: "EUR", balance: 100, available_advances: 30}, () => {});
    await dialog.primary_action({posting_date: "2026-10-26", cash: 20, recovery: 30});
    await assert.rejects(confirm(), /response lost/);
    await assert.rejects(dialog.retry(), /response lost/);
    assert.equal(calls.length, 2);
    assert.equal(calls[0].args, calls[1].args);
    assert.equal(JSON.parse(calls[0].args).fingerprint, "saved-preview");
});

test("late Link title updates keep current rows, while a changed filter refreshes them", async () => {
    const controls = {}, calls = [];
    let clears = 0;
    class Element {
        constructor(html = "") { this.output = html.includes("aria-live"); }
        appendTo() { return this; }
        empty() { if (this.output) clears++; return this; }
        text() { return this; }
        prop() { return this; }
        on() { return this; }
    }
    const frappe = {defaults: {get_user_default: () => "CO"}, ui: {form: {make_control: ({df}) => {
        const control = {df, value: null, get_value() { return this.value; }, async set_value(value) { this.value = value; df.change(); }};
        controls[df.fieldname] = control;
        return control;
    }}}};
    const window = {};
    vm.runInNewContext(source, {window, frappe, $: (html) => new Element(html), __: (value) => value});
    const payments = window.construction_payments;
    payments.call = async (_method, args) => { calls.push(args); return {rows: [], has_more: false}; };
    const view = payments.mount(new Element(), {set_primary_action() {}, set_secondary_action() {}, add_inner_button() {}});
    await view.set({employee: "EMP"});
    const before = clears;
    controls.employee.df.change();
    await Promise.resolve();
    assert.equal(calls.length, 1);
    assert.equal(clears, before);
    assert.equal(calls[0].status, "Unpaid");
    await controls.employee.set_value("OTHER");
    await Promise.resolve();
    assert.equal(calls.length, 2);
    assert.equal(calls[1].employee, "OTHER");
});
