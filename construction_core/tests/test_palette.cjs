const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");

const cssPath = join(__dirname, "../public/css/construction_core.css");
const hooksPath = join(__dirname, "../hooks.py");
const attendanceCssPath = join(__dirname, "../public/css/site_attendance.css");

const css = readFileSync(cssPath, "utf8");
const hooks = readFileSync(hooksPath, "utf8");
const attendanceCss = readFileSync(attendanceCssPath, "utf8");

test("Global palette defines all 8 required design tokens with exact HEX codes", () => {
    const requiredTokens = {
        "--brand-primary": "#12223C",
        "--brand-secondary": "#FC811B",
        "--brand-accent": "#FFB21B",
        "--brand-background": "#FFFFFF",
        "--brand-surface": "#F6F6F6",
        "--brand-text-primary": "#12223C",
        "--brand-text-on-dark": "#FFFFFF",
        "--brand-border": "#E5E5E5",
    };

    for (const [token, hex] of Object.entries(requiredTokens)) {
        assert(
            css.includes(`${token}: ${hex};`),
            `Expected ${token} with value ${hex} in construction_core.css`
        );
    }
});

test("CSS maps framework variables to brand tokens at :root for global Desk coverage", () => {
    const rootMatches = [
        "--primary: var(--brand-primary);",
        "--btn-primary: var(--brand-primary);",
        "--bg-color: var(--brand-background);",
        "--card-bg: var(--brand-background);",
        "--control-bg: var(--brand-surface);",
        "--text-color: var(--brand-text-primary);",
        "--heading-color: var(--brand-text-primary);",
        "--border-color: var(--brand-border);",
        "--table-border-color: var(--brand-border);",
    ];

    for (const match of rootMatches) {
        assert(css.includes(match), `Expected ${match} to be defined in CSS`);
    }
});

test("Tables, child grids, and report datatables are thoroughly styled with brand tokens", () => {
    assert(css.includes("table.table,"), "Standard table element must be styled");
    assert(css.includes(".table th,"), "Table headers must be styled");
    assert(css.includes(".grid-heading-row"), "Child table heading row must be styled");
    assert(css.includes(".grid-heading-row .grid-static-col,"), "Grid header static columns must have styled backgrounds");
    assert(css.includes(".grid-body .grid-row"), "Child table body rows must be styled");
    assert(css.includes(".datatable"), "Report datatable must be styled");
    assert(css.includes(".datatable .dt-header"), "Datatable header must be styled");
});

test("Dark theme definitions provide accessible inversion for [data-theme='dark']", () => {
    assert(css.includes('[data-theme="dark"]'), "Dark theme block must be defined");
    assert(css.includes("--brand-background: #0C1524;"), "Dark background must be defined");
    assert(css.includes("--brand-surface: #132035;"), "Dark surface must be defined");
    assert(css.includes("--brand-text-primary: #E6EDF8;"), "Dark text must be defined");
});

test("Site attendance CSS references the brand color tokens", () => {
    assert(attendanceCss.includes("var(--primary, #12223C)"), "Primary button must use brand primary");
    assert(attendanceCss.includes("var(--brand-secondary, #FC811B)"), "Focus outline must use brand secondary");
    assert(attendanceCss.includes("var(--border-color, #E5E5E5)"), "Border color must use brand border");
});

test("Hooks bust browser cache with updated asset version queries", () => {
    assert(hooks.includes('app_include_css = "/assets/construction_core/css/construction_core.css?v=20261024.2"'));
});
