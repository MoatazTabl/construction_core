const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const app = path.resolve(__dirname, "..");
const escape = value => String(value).replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[char]);
const context = {
    console,
    frappe: {
        utils: { escape_html: escape },
        datetime: { str_to_user: value => value, get_today: () => "2026-10-21" },
    },
    __: value => value,
    flt: value => Number(value || 0),
    format_currency: (value, currency) => `${currency} ${Number(value).toFixed(2)}`,
    format_number: value => String(value),
};
vm.createContext(context);
vm.runInContext(fs.readFileSync(path.resolve(app, "../../frappe/frappe/public/js/frappe/microtemplate.js"), "utf8"), context);
const template = fs.readFileSync(path.join(app, "construction_core/report/project_cost_detail/project_cost_detail.html"), "utf8")
    .replace('{% include "templates/print_formats/construction.css" %}',
        fs.readFileSync(path.join(app, "templates/print_formats/construction.css"), "utf8"));
const render = context.frappe.template.compile(template, "construction-report");
assert.equal(typeof render, "function", "Template must compile with Frappe's actual report compiler");
const row = (cost_type, amount) => ({
    cost_type, amount, currency: "EUR", posting_date: "2026-10-21", voucher_no: "INV-1",
    description: '<script>alert("x")</script>', party: "Supplier & Co", qty: 0, uom: "Nos",
});
function print(data) {
    return render({
        data,
        filters: { project: "PROJ-1" },
        report: { construction_print_branding: { company: "Malek & Co", currency: "EUR", logo: "/files/logo.png", project_name: "Site A" } },
    });
}
const html = print([row("Materials", 100), row("Materials", 22), row("Expenses", 15), { is_total_row: true, amount: 137 }]);
for (const total of ["EUR 122.00", "EUR 15.00", "EUR 137.00"]) assert(html.includes(total));
assert(html.includes("Malek &amp; Co"));
assert(html.includes("&lt;script&gt;"));
assert(!html.includes('<script>alert("x")</script>'));
assert(html.includes('class="brand-logo"'));
assert(html.includes('id="footer-html"'));
const selection = print([row("Materials", 100)]);
assert(selection.includes("EUR 100.00") && !selection.includes("EUR 137.00"));
assert(print([]).includes("EUR 0.00"));
const labor = print([row("Materials", 100), row("Labor", 14.01), row("Expenses", 15)]);
assert(labor.includes("Labor Cost"));
assert(labor.includes("EUR 129.01"));
assert(labor.includes("EUR 14.01"));
console.log("Branded report template: compilation, escaping, totals, selected rows, and empty data passed");
