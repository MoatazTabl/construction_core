const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

test("Project type picker offers only construction work", () => {
    let events;
    const context = { frappe: { ui: { form: { on: (_, handlers) => { events = handlers; } } } } };
    runInNewContext(readFileSync(join(__dirname, "../public/js/project.js"), "utf8"), context);
    context.setup_site_map = () => {};
    let query;
    let selectOnly;
    events.setup({
        doc: {},
        set_query(field, ...args) { if (field === "project_type") query = args[0](); },
        set_df_property(field, property, value) {
            if (field === "project_type" && property === "only_select") selectOnly = value;
        },
    });
    assert.deepEqual(Array.from(query.filters.name[1]), ["New Build", "Renewal / Renovation", "Finishing", "Maintenance"]);
    assert.equal(query.filters.name[0], "in");
    assert.equal(selectOnly, true);
});
