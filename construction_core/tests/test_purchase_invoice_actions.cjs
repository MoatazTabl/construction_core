const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const source = readFileSync(join(__dirname, "../public/js/buying.js"), "utf8");

function form(doctype, translate = (text) => text) {
    const handlers = {};
    const context = {
        __: translate,
        frappe: { ui: { form: { on(name, events) {
            handlers[name] ||= [];
            handlers[name].push(events);
        } } } },
    };
    runInNewContext(source, context);
    const buttons = [];
    const queries = [];
    const frm = {
        set_query(field) { queries.push(field); },
        add_custom_button(label, action, group) {
            const button = { label, action, group };
            buttons.push(button);
            return button;
        },
    };
    for (const events of handlers[doctype]) events.setup?.(frm);
    return { frm, buttons, context, queries };
}

test("purchases use the standard item picker", () => {
    for (const doctype of ["Purchase Invoice", "Purchase Order"]) {
        const { queries } = form(doctype);
        assert(!queries.includes("item_code"));
    }
});

test("Purchase Invoice hides all generated toolbar actions including Payment", async () => {
    for (const translate of [(text) => text, (text) => `translated:${text}`]) {
        const { frm, buttons } = form("Purchase Invoice", translate);
        for (const [label, group] of [
            ["Payment", "Create"],
            ["Return / Debit Note", "Create"], ["Payment Request", "Create"],
            ["Block Invoice", "Create"], ["General Ledger", "View"],
            ["Purchase Order", "Get Items From"], ["Purchase Receipt", "Get Items From"],
        ]) frm.add_custom_button(translate(label), () => {}, translate(group));
        await Promise.resolve().then(() => frm.add_custom_button(translate("UnReconcile"), () => {}, translate("Actions")));
        assert.deepEqual(buttons, []);
    }
});

test("Purchase Invoice keeps Record Payment in the payment history", () => {
    const { frm, buttons, context } = form("Purchase Invoice");
    const actions = [];
    const wrapper = {
        0: { isConnected: true },
        empty() { return this; },
        append() { return this; },
        html() {},
        find() { return actions; },
    };
    context.$ = () => ({
        text(label) { this.label = label; return this; },
        appendTo(target) { target.push(this); return this; },
        on(event, callback) { this.click = callback; return this; },
    });
    context.frappe.utils = { escape_html: (text) => text };
    context.format_currency = (value) => String(value);
    const summary = { status: "Unpaid", events: [], quick_payment: true };
    context.frappe.call = ({ callback }) => callback({ message: summary });
    let opened;
    context.show_material_payment_dialog = (invoice, data) => { opened = { invoice, data }; };
    frm.doc = { name: "PINV-001" };
    frm.is_new = () => false;
    frm.fields_dict = { custom_payment_history: { $wrapper: wrapper } };

    context.load_material_payment_history(frm);

    assert.deepEqual(buttons, []);
    assert.deepEqual(actions.map((button) => button.label), ["Record Payment"]);
    actions[0].click();
    assert.deepEqual(opened, { invoice: frm, data: summary });
});

test("Purchase Order actions are unaffected", () => {
    const { frm, buttons } = form("Purchase Order");
    frm.add_custom_button("Purchase Receipt", () => {}, "Create");
    assert.deepEqual(buttons.map((entry) => entry.label), ["Purchase Receipt"]);
});
