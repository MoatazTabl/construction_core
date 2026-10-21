const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const source = readFileSync(join(__dirname, "../public/js/construction_core.js"), "utf8");
const sidebar_source = readFileSync(join(__dirname, "../../../frappe/frappe/public/js/frappe/ui/sidebar/sidebar.js"), "utf8")
    .replace(/^import .*;$/gm, "");

function desk(original_icons = [{ rel: "icon", type: "image/svg+xml", href: "/original.svg" }]) {
    const classes = new Set();
    const events = {};
    const frames = [];
    const head = {
        elements: [],
        append(node) { this.elements.push(node); },
    };
    const document = {
        head,
        documentElement: {
            classList: { toggle(name, active) { active ? classes.add(name) : classes.delete(name); } },
        },
        createElement() {
            const node = {
                dataset: {},
                remove() { head.elements = head.elements.filter((element) => element !== node); },
            };
            return node;
        },
        querySelectorAll(selector) { return selector.startsWith(".body-sidebar") ? state.labels : head.elements; },
        querySelector() { return head.elements.find((element) => element.dataset.constructionIcon); },
    };
    for (const attributes of original_icons) {
        head.append(Object.assign(document.createElement("link"), attributes));
    }
    const state = { app: null, route: ["desktop"], labels: [], translations: {} };
    const frappe = {
        ui: {},
        provide() {},
        app: { sidebar: { get_sidebar_app: () => state.app && { app_name: state.app } } },
        get_route: () => state.route,
        router: { on: (name, callback) => { events[name] = callback; } },
    };
    const context = {
        document, frappe, __: (text) => state.translations[text] || text,
        $: () => ({ on: (names, callback) => names.split(" ").forEach((name) => { events[name] = callback; }) }),
        requestAnimationFrame: (callback) => frames.push(callback),
    };
    runInNewContext(sidebar_source + "\n" + source, context);
    const flush = () => { while (frames.length) frames.shift()(); };
    flush();
    return { state, classes, head, events, flush, frappe };
}

test("Construction follows the resolved sidebar and keeps one icon across its routes", () => {
    const { state, classes, head, events, flush } = desk();
    events.sidebar_setup();
    state.app = "construction_core";
    state.route = ["Workspaces", "Construction Management"];
    flush();
    assert(classes.has("construction-theme"));
    assert(classes.has("construction-home"));
    assert.equal(head.elements.length, 1);
    assert.equal(head.elements[0].href, "/assets/construction_core/images/malek-icon.webp");
    assert.equal(head.elements[0].type, "image/webp");
    const icon = head.elements[0];
    for (const route of [["List", "Project"], ["Form", "Project", "SITE-A"], ["query-report", "Project Cost Detail"]]) {
        state.route = route;
        events.change();
        events.sidebar_setup();
        flush();
        assert(classes.has("construction-theme"));
        assert(!classes.has("construction-home"));
        assert.deepEqual(head.elements, [icon]);
    }
});

test("Print resolves the document in Construction, including a scoped preview reload", () => {
    const { frappe, state, events, flush, classes } = desk();
    frappe.boot = {
        page_info: { print: { module: "Printing" } },
        module_sidebars: {
            "Construction Core": { app: "construction_core", items: [
                { link_type: "DocType", link_to: "Project" },
                { link_type: "DocType", link_to: "Purchase Invoice" },
            ] },
            Projects: { app: "erpnext", items: [{ link_type: "DocType", link_to: "Project" }] },
            Printing: { app: "frappe", items: [{ link_type: "Page", link_to: "print" }] },
        },
        app_data: [{ app_name: "construction_core" }, { app_name: "erpnext" }, { app_name: "frappe" }],
        canonical_shell: { DocType: { Project: "Projects", "Purchase Invoice": "Accounts" }, Page: { print: "Printing" } },
        entity_module: { Project: "Projects", print: "Printing" },
    };
    const sidebar = Object.create(frappe.ui.Sidebar.prototype);
    frappe.app.sidebar = sidebar;
    sidebar.current_module = "Construction Core";
    for (const doctype of ["Project", "Purchase Invoice"]) {
        const route = ["print", doctype, "DOC-1"];
        assert.equal(sidebar.shell_for_route(route), "Construction Core");
        assert.equal(route[0], "print", "Sidebar resolution must not change the actual print route");
        frappe.router.current_shell = "Construction Core";
        sidebar.current_module = null;
        assert.equal(sidebar.shell_for_route(route), "Construction Core");
        sidebar.current_module = "Construction Core";
        state.route = route;
        events.change();
        flush();
        assert(classes.has("construction-theme"));
        assert(!classes.has("construction-home"));
    }
    sidebar.current_module = "Projects";
    frappe.router.current_shell = "Projects";
    assert.equal(sidebar.shell_for_route(["print", "Project", "DOC-1"]), "Printing");
    // Existing bookmarks name the shared Printing shell, even for construction documents.
    for (const module of ["Printing", null]) {
        sidebar.current_module = module;
        frappe.router.current_shell = module;
        for (const doctype of ["Project", "Purchase Invoice"]) {
            assert.equal(sidebar.shell_for_route(["print", doctype, "DOC-1"]), "Construction Core");
        }
    }
    sidebar.current_module = "Printing";
    frappe.router.current_shell = "Printing";
    assert.equal(sidebar.shell_for_route(["print", "Sales Invoice", "DOC-1"]), "Printing");
    const construction = frappe.boot.module_sidebars["Construction Core"];
    delete frappe.boot.module_sidebars["Construction Core"];
    assert.equal(sidebar.shell_for_route(["print", "Project", "DOC-1"]), "Printing");
    frappe.boot.module_sidebars["Construction Core"] = construction;
    sidebar.current_module = "Construction Core";
    frappe.router.current_shell = "Construction Core";
    assert.equal(sidebar.shell_for_route(["print"]), "Printing");
});

test("Branding tolerates the initial route being unavailable", () => {
    const { state, events, flush, classes } = desk();
    state.route = null;
    events.app_ready();
    flush();
    assert(!classes.has("construction-theme"));
});

test("Leaving Construction restores the exact original favicon nodes", () => {
    const { state, classes, head, events, flush } = desk([
        { rel: "icon", type: "image/svg+xml", href: "/site.svg", sizes: "any" },
        { rel: "shortcut icon", type: "image/png", href: "/site.png" },
    ]);
    const originals = [...head.elements];
    for (const destination of ["erpnext", "hrms", "desktop"]) {
        state.app = "construction_core";
        state.route = ["Workspaces", "Construction Management"];
        events.change();
        flush();
        state.app = destination === "desktop" ? "construction_core" : destination;
        state.route = destination === "desktop" ? ["desktop"] : ["Workspaces", "Other"];
        events.change();
        flush();
        assert(!classes.has("construction-theme"));
        assert(!classes.has("construction-home"));
        assert.deepEqual(head.elements, originals);
        assert.equal(head.elements[0], originals[0]);
        assert.equal(head.elements[1], originals[1]);
    }
});

test("Startup without a sidebar is safe and an absent site favicon stays absent", () => {
    const { state, head, events, flush, frappe } = desk([]);
    const sidebar = frappe.app.sidebar;
    delete frappe.app.sidebar;
    events.app_ready();
    flush();
    assert.equal(head.elements.length, 0);
    frappe.app.sidebar = sidebar;
    state.app = "construction_core";
    state.route = ["List", "Project"];
    events.change();
    flush();
    assert.equal(head.elements.length, 1);
    state.app = null;
    events.change();
    flush();
    assert.equal(head.elements.length, 0);
});

test("Sidebar text and accessible labels translate without changing navigation identifiers", () => {
    const { state, events, flush } = desk();
    const source = "Sites (Projects)";
    const anchor = {
        label: source,
        hasAttribute: (name) => name === "aria-label",
        setAttribute(name, value) { this.label = value; },
    };
    const item = { getAttribute: () => source };
    const label = {
        textContent: source,
        closest: (selector) => selector === "[item-name]" ? item : anchor,
    };
    state.labels = [label];
    state.app = "construction_core";
    state.route = ["List", "Project"];
    for (const translated of ["Cantieri (progetti)", "المواقع (المشاريع)"]) {
        state.translations[source] = translated;
        events.change();
        flush();
        assert.equal(label.textContent, translated);
        assert.equal(anchor.label, translated);
        assert.equal(item.getAttribute("item-name"), source);
    }
    state.app = "erpnext";
    state.translations[source] = "Should not apply outside Construction";
    events.change();
    flush();
    assert.equal(label.textContent, "المواقع (المشاريع)");
});
