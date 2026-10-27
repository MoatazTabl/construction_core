const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

test("Employee certificates sort on opening and changing expiry, preserving identities and stable ties", () => {
    const events = {};
    runInNewContext(readFileSync(join(__dirname, "../public/js/employee.js"), "utf8"), {
        frappe: { ui: { form: { on: (doctype, handlers) => { events[doctype] = handlers; } } } },
    });
    const rows = [
        { name: "later", expiry_date: "2027-02-01" },
        { name: "early", expiry_date: "2026-11-01" },
        { name: "expired", expiry_date: "2025-01-01" },
        { name: "tie", expiry_date: "2026-11-01" },
        { name: "blank", expiry_date: "" },
    ];
    let refreshed = 0;
    const frm = {
        doc: { custom_worker_certificates: rows }, fields_dict: {}, is_new: () => true, set_df_property() {},
        refresh_field(field) { assert.equal(field, "custom_worker_certificates"); refreshed++; },
    };
    events.Employee.refresh(frm);
    assert.deepEqual(rows.map(row => row.name), ["expired", "early", "tie", "later", "blank"]);
    assert.deepEqual(rows.map(row => row.idx), [1, 2, 3, 4, 5]);
    rows[3].expiry_date = "2026-10-31";
    events["Employee Worker Certificate"].expiry_date(frm);
    assert.deepEqual(rows.map(row => row.name), ["expired", "later", "early", "tie", "blank"]);
    assert.equal(refreshed, 2);
    assert.equal(frm.doc.__unsaved, undefined);
});

test("Certificate overview merges dates, escapes names and colors site-calendar days from blue to red", () => {
    let html;
    const events = {};
    const context = {
        __: (text, args = []) => text.replace(/\{(\d+)\}/g, (_, index) => args[index]),
        frappe: {
            ui: { form: { on: (doctype, handlers) => { events[doctype] = handlers; } } },
            utils: { escape_html: text => String(text).replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll('"', "&quot;") },
            datetime: {
                system_datetime: () => "2026-10-27 23:30:00",
                get_diff: (end, start) => (Date.parse(end) - Date.parse(start)) / 86400000,
                str_to_user: date => date,
            },
        },
    };
    runInNewContext(readFileSync(join(__dirname, "../public/js/employee.js"), "utf8"), context);
    const frm = {
        fields_dict: { custom_certificates_overview: { $wrapper: { html: value => { html = value; } } } },
        doc: {
            employee_name: '<Worker "A">', custom_id_document_expiry: "2026-11-26",
            custom_residency_permit_expiry: "2026-11-11", custom_safety_document_expiry: "2026-10-26",
            custom_worker_certificates: [
                { certificate_name: "Far away", expiry_date: "2026-11-27" },
                { certificate_name: "<script>alert(1)</script>", expiry_date: "2026-10-27" },
                { certificate_name: "Not configured", expiry_date: "" },
            ],
        },
    };
    context.render_certificate_overview(frm);
    assert.ok(html.includes('scope="col">Name</th>'));
    for (const label of ["Certificate", "End Date", "Days Left"]) assert.ok(html.includes(label));
    assert.ok(html.includes("&lt;Worker &quot;A&quot;>"));
    assert.ok(!html.includes("<script>"));
    assert.ok(!html.includes("Not configured"));
    assert.ok(html.indexOf("Safety Document") < html.indexOf("&lt;script>"));
    assert.ok(html.indexOf("&lt;script>") < html.indexOf("Residency Permit"));
    assert.ok(html.includes('background-color:rgb(220,38,38);color:#fff">1 day overdue'));
    assert.ok(html.includes('background-color:rgb(220,38,38);color:#fff">Expires today'));
    assert.ok(html.includes('background-color:rgb(129,69,137);color:#fff">15 days'));
    assert.ok(html.includes('background-color:rgb(37,99,235);color:#fff">30 days'));
    assert.ok(html.includes('background-color:rgb(37,99,235);color:#fff">31 days'));
    assert.ok(html.includes('tabindex="0" role="region"'));
    frm.doc.custom_id_document_expiry = "2026-10-28";
    events.Employee.custom_id_document_expiry(frm);
    assert.ok(html.includes('background-color:rgb(214,40,45);color:#fff">1 day'));
    frm.doc = {};
    context.render_certificate_overview(frm);
    assert.ok(html.includes("No expiry dates recorded."));
    assert.ok(!html.includes("<table"));
});
