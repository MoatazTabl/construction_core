frappe.ui.form.on("Project", {
    setup: function (frm) {
        setup_site_map(frm);
        // Keep stored Project Type names stable while limiting the picker to construction work.
        frm.set_query("project_type", () => ({
            filters: { name: ["in", ["New Build", "Renewal / Renovation", "Finishing", "Maintenance"]] },
        }));
        frm.set_df_property("project_type", "only_select", true);
        frm.set_query("employee", "custom_project_employees", () => ({
            filters: { company: frm.doc.company, status: "Active" },
        }));
    },
    refresh: function (frm) {
        render_site_qr_action(frm);
        render_site_shift(frm);
        // The grid creates its help element before form hooks run; reuse it on every refresh.
        frm.fields_dict.custom_project_employees.grid.wrapper.find(".grid-description").text(__(
            "Assign active employees from this company. An employee can work on more than one site."
        )).show();
        frm.construction_cost_chart?.destroy();
        if (frm.is_new()) return;

        const project = frm.doc.name;
        const attendance = frm.fields_dict.custom_site_attendance?.$wrapper;
        if (attendance) {
            attendance.empty();
            frappe.require("/assets/construction_core/js/attendance_management.js").then(() => {
                if (attendance[0].isConnected && frm.doc.name === project) {
                    construction_attendance.mount(attendance, {project});
                }
            });
        }
        const dashboard = frm.dashboard.add_section(
            `<p class="text-muted">${__("Loading project costs…")}</p>`,
            __("Project Dashboard")
        );
        dashboard.addClass("construction-project-dashboard");
        dashboard.closest(".form-dashboard-section").prependTo(frm.dashboard.parent);
        frm.dashboard.show();
        frappe.call({
            method: "construction_core.overrides.project.get_site_live_summary",
            args: { project },
            callback: function (r) {
                if (r.message && frm.doc.name === project && dashboard[0].isConnected) {
                    render_project_cost_dashboard(frm, r.message, dashboard);
                }
            },
            error: function () {
                dashboard.empty().append(
                    $("<p class='text-danger'>").text(__(
                        "Project costs could not be loaded. Read access to this project, Purchase Invoices and Expense Claims is required."
                    ))
                );
            },
        });

        // 2. Button: 1-Click Random Site Expense
        frm.add_custom_button(__("⚡ Log Site Expense"), function () {
            frappe.prompt(
                [
                    {
                        label: __("Expense Category"),
                        fieldname: "expense_type",
                        fieldtype: "Link",
                        options: "Expense Claim Type",
                        reqd: 1,
                    },
                    {
                        label: __("Amount"),
                        fieldname: "amount",
                        fieldtype: "Currency",
                        reqd: 1,
                    },
                    {
                        label: __("Paid From (Cash / Bank / Custody Account)"),
                        fieldname: "paid_from_account",
                        fieldtype: "Link",
                        options: "Account",
                        reqd: 1,
                        get_query: () => ({
                            filters: {
                                account_type: ["in", ["Cash", "Bank"]],
                                is_group: 0,
                                company: frm.doc.company,
                            },
                        }),
                    },
                    {
                        label: __("What was this expense for?"),
                        fieldname: "description",
                        fieldtype: "Small Text",
                        reqd: 1,
                    },
                ],
                function (values) {
                    frappe.call({
                        method: "construction_core.overrides.expense_claim.log_quick_site_expense",
                        args: {
                            project: frm.doc.name,
                            expense_type: values.expense_type,
                            amount: values.amount,
                            paid_from_account: values.paid_from_account,
                            description: values.description,
                        },
                        callback: function (r) {
                            if (r.message) {
                                frappe.show_alert({
                                    message: __("Expense recorded & paid ({0})", [r.message]),
                                    indicator: "green",
                                });
                                frm.reload_doc();
                            }
                        },
                    });
                },
                __("Record Site Expense (Auto-Approved & Paid)"),
                __("Save & Pay Now")
            );
        });

        // 3. Button: Buy Site Materials
        frm.add_custom_button(__("🧱 Buy Site Materials"), function () {
            frappe.new_doc("Purchase Invoice", {
                company: frm.doc.company,
                project: frm.doc.name,
                cost_center: frm.doc.cost_center,
                buying_price_list: frm.doc.custom_buying_price_list,
            });
        });
    },
});

function setup_site_map(frm) {
    const field = frm.fields_dict.custom_site_location;
    if (!field) return;
    // Limit this map instance; other Frappe maps retain their normal drawing tools.
    field.get_leaflet_controls = function () {
        return new L.Control.Draw({
            draw: {marker: {}, polyline: false, polygon: false, circle: false, rectangle: false, circlemarker: false},
            edit: {featureGroup: this.editableLayers, remove: true},
        });
    };
    field.bind_leaflet_event_listeners = function () {
        this.bound_event_listeners = true;
        this.map.on("draw:created", (event) => {
            this.clear_editable_layers();
            this.editableLayers.addLayer(event.layer);
            this.set_value(JSON.stringify(this.editableLayers.toGeoJSON()));
        });
        this.map.on("draw:edited draw:deleted", () => {
            this.set_value(JSON.stringify(this.editableLayers.toGeoJSON()));
        });
    };
}

function render_site_qr_action(frm) {
    const field = frm.fields_dict.custom_site_qr_actions;
    if (!field) return;
    field.$wrapper.empty();
    if (frm.is_new() || !frm.doc.custom_site_location) {
        field.$wrapper.append($(`
            <div class="site-qr-placeholder my-2 p-3 border rounded d-flex align-items-center text-muted small"
                 style="background: var(--fg-color, #f8f9fa); border-color: var(--border-color, #d1d8dd) !important; gap: 10px;">
                <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="flex-shrink: 0; opacity: 0.65;">
                    <circle cx="12" cy="12" r="10"></circle>
                    <line x1="12" y1="8" x2="12" y2="12"></line>
                    <line x1="12" y1="16" x2="12.01" y2="16"></line>
                </svg>
                <span>${__("Save a site location to create its attendance QR.")}</span>
            </div>
        `));
        return;
    }
    const open = () => {
        if (frm.is_dirty()) {
            frappe.msgprint(__("Save your project changes before opening the QR."));
            return;
        }
        show_site_qr(frm);
    };

    const actionCard = $(`
        <div class="site-qr-card my-2 p-3 border rounded d-flex align-items-center justify-content-between flex-wrap"
             style="background: var(--fg-color, #f8f9fa); border-color: var(--border-color, #d1d8dd) !important; gap: 12px;">
            <div class="d-flex align-items-center" style="gap: 12px;">
                <div class="site-qr-icon-badge rounded d-flex align-items-center justify-content-center"
                     style="width: 42px; height: 42px; background: var(--control-bg, #ffffff); border: 1px solid var(--border-color, #e2e8f0); color: var(--text-color, #1f272e); flex-shrink: 0;">
                    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <rect x="3" y="3" width="7" height="7"></rect>
                        <rect x="14" y="3" width="7" height="7"></rect>
                        <rect x="14" y="14" width="7" height="7"></rect>
                        <rect x="3" y="14" width="7" height="7"></rect>
                    </svg>
                </div>
                <div>
                    <div class="font-weight-bold" style="font-size: 13.5px; color: var(--text-color, #1f272e);">${__("Site Attendance QR")}</div>
                    <div class="text-muted small">${__("Print or export attendance poster for this site.")}</div>
                </div>
            </div>
            <button class="btn btn-primary btn-sm d-inline-flex align-items-center btn-site-qr-open" type="button"
                    style="gap: 6px; padding: 7px 16px; font-weight: 500; border-radius: 6px;">
                <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                    <polyline points="6 9 6 2 18 2 18 9"></polyline>
                    <path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"></path>
                    <rect x="6" y="14" width="12" height="8"></rect>
                </svg>
                <span>${__("Site QR")}</span>
            </button>
        </div>
    `);

    actionCard.find(".btn-site-qr-open").on("click", open);
    actionCard.appendTo(field.$wrapper);
    frm.add_custom_button(__("Site QR"), open);
}

async function show_site_qr(frm) {
    const {message: data} = await frappe.call({
        method: "construction_core.site_qr.get_site_qr", args: {project: frm.doc.name}, type: "POST", freeze: true,
    });
    if (!data) return;
    const dialog = new frappe.ui.Dialog({title: __("Site QR"), fields: [{fieldtype: "HTML", fieldname: "poster"}]});
    const body = dialog.fields_dict.poster.$wrapper;
    $("<h4>").text(frm.doc.project_name).appendTo(body);
    $("<img>").attr({src: data.qr_image, alt: __("Site attendance QR")}).css({display: "block", width: "100%", maxWidth: "340px", margin: "12px auto"}).appendTo(body);
    $("<p class='text-muted'>").text(__("Scan with your phone camera to sign in and record site attendance." )).appendTo(body);
    const url = (method, extra = {}) => "/api/method/construction_core.site_qr." + method + "?" + new URLSearchParams({project: frm.doc.name, ...extra});
    const actions = $("<div class='d-flex flex-wrap' style='gap:8px'>").appendTo(body);
    [
        [__("Print"), url("print_site_qr"), "btn btn-primary", `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="margin-inline-end: 6px;"><polyline points="6 9 6 2 18 2 18 9"></polyline><path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2"></path><rect x="6" y="14" width="12" height="8"></rect></svg>`],
        [__("Download PDF"), url("download_site_qr", {format: "pdf"}), "btn btn-default", `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="margin-inline-end: 6px;"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"></path><polyline points="14 2 14 8 20 8"></polyline></svg>`],
        [__("Download QR"), url("download_site_qr", {format: "svg"}), "btn btn-default", `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="margin-inline-end: 6px;"><path d="M21 15v4a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2v-4"></path><polyline points="7 10 12 15 17 10"></polyline><line x1="12" y1="15" x2="12" y2="3"></line></svg>`],
        [__("Open"), data.url, "btn btn-default", `<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" style="margin-inline-end: 6px;"><path d="M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"></path><polyline points="15 3 21 3 21 9"></polyline><line x1="10" y1="14" x2="21" y2="3"></line></svg>`],
    ].forEach(([label, href, btnClass, iconHtml]) => {
        $(`<a class='${btnClass} d-inline-flex align-items-center' target='_blank' rel='noopener'>`)
            .html(`${iconHtml}<span>${frappe.utils.escape_html(label)}</span>`)
            .attr("href", href)
            .appendTo(actions);
    });
    if (data.can_replace) {
        $("<button type='button' class='btn btn-link text-danger mt-3'>").text(__("Replace QR")).appendTo(body).on("click", () => {
            frappe.confirm(__("Replace this site's QR? Previous posters will stop working."), async () => {
                await frappe.call({method: "construction_core.site_qr.replace_site_qr", args: {project: frm.doc.name}, type: "POST", freeze: true});
                dialog.hide();
                show_site_qr(frm);
            });
        });
    }
    dialog.show();
}

async function render_site_shift(frm) {
    const wrapper = frm.fields_dict.custom_site_shift_summary?.$wrapper;
    if (!wrapper || frm.is_new()) return;
    const project = frm.doc.name;
    const {message: plan} = await frappe.call({method: "construction_core.attendance_shifts.get_project_shift", args: {project}});
    if (!plan || frm.doc.name !== project || !wrapper[0].isConnected) return;
    wrapper.empty();
    $("<p class='text-muted'>").text(plan.shift
        ? __("Planned shift: {0}–{1} · Allowed delay: {2} min.", [plan.start_time, plan.end_time, plan.grace_minutes])
        : __("No site shift set. Employee default shifts apply when available.")).appendTo(wrapper);
    if (!plan.can_manage) return;
    $("<button class='btn btn-default btn-sm mb-3' type='button'>").text(__("Set planned shift")).appendTo(wrapper).on("click", () => {
        if (frm.is_dirty()) { frappe.msgprint(__("Save the project before changing its planned shift.")); return; }
        const dialog = new frappe.ui.Dialog({title: __("Set planned shift"), fields: [
            {fieldname: "use_employee_default", fieldtype: "Check", label: __("Use employee default shift"), default: 0},
            {fieldname: "start_time", fieldtype: "Time", label: __("Shift starts"), default: plan.start_time || "08:00:00", depends_on: "eval:!doc.use_employee_default", mandatory_depends_on: "eval:!doc.use_employee_default"},
            {fieldname: "end_time", fieldtype: "Time", label: __("Shift ends"), default: plan.end_time || "17:00:00", depends_on: "eval:!doc.use_employee_default", mandatory_depends_on: "eval:!doc.use_employee_default"},
            {fieldname: "grace_minutes", fieldtype: "Int", label: __("Allowed delay (minutes)"), default: plan.grace_minutes ?? 15, depends_on: "eval:!doc.use_employee_default"},
        ], primary_action_label: __("Save shift"), async primary_action(values) {
            dialog.disable_primary_action();
            try {
                await frappe.call({method: "construction_core.attendance_shifts.set_project_shift", type: "POST", args: {
                    project, start_time: values.use_employee_default ? "" : values.start_time,
                    end_time: values.use_employee_default ? "" : values.end_time, grace_minutes: values.grace_minutes,
                }, freeze: true});
                dialog.hide(); frm.reload_doc();
            } finally { dialog.enable_primary_action(); }
        }});
        dialog.show();
    });
}

function render_project_cost_dashboard(frm, data, dashboard) {
    const escape = (value) => frappe.utils.escape_html(String(value ?? ""));
    const money = (value) => escape(format_currency(value, data.currency));
    const date = (value) => escape(frappe.datetime.str_to_user(value));
    const link = (doctype, name, label = name) =>
        `<a href="${escape(frappe.utils.get_form_link(doctype, name))}">${escape(label)}</a>`;
    const table = (headers, rows, empty) => rows.length
        ? `<div class="table-responsive" style="max-height:360px; overflow:auto">
            <table class="table table-bordered table-sm">
                <thead><tr>${headers.map((h) => `<th scope="col">${escape(h)}</th>`).join("")}</tr></thead>
                <tbody>${rows.map((row) => `<tr>${row.map((cell) => `<td>${cell}</td>`).join("")}</tr>`).join("")}</tbody>
            </table></div>`
        : `<p class="text-muted">${escape(empty)}</p>`;
    const report_button = (label, cost_type = "") =>
        `<button type="button" class="btn btn-default btn-sm mr-2 mb-2" data-cost-report="${cost_type}">${escape(label)}</button>`;
    const budget_used = data.contract_value > 0
        ? `${format_number(data.total_spent / data.contract_value * 100, null, 1)}%`
        : __("No budget set");
    const cards = [
        [__("Estimated Budget"), money(data.contract_value)],
        [__("Materials Including Tax"), money(data.materials_cost)],
        [__("Site Expenses"), money(data.site_expenses)],
        ...(data.can_view_labor ? [[__("Labor Cost"), money(data.labor_cost)]] : []),
        [__("Total Recorded Cost"), money(data.total_spent)],
        [__("Remaining Budget"), money(data.remaining_budget)],
        [__("Budget Used"), escape(budget_used)],
    ];
    const materials = table(
        [__("Material"), __("Quantity (net of returns)"), __("Unit"), __("Cost Before Tax"), __("Average Unit Cost")],
        data.materials.map((row) => [
            `${link("Item", row.item_code)}<div class="text-muted small">${escape(row.item_name)}</div>`,
            escape(format_number(row.qty, null, 3)), escape(__(row.uom)), money(row.amount),
            row.qty ? money(row.amount / row.qty) : "—",
        ]),
        __("No submitted material purchases for this project.")
    );
    const expenses = table(
        [__("Date"), __("Expense Claim"), __("Category"), __("Description"), __("Sanctioned Amount")],
        data.expenses.map((row) => [
            date(row.posting_date), link(row.voucher_type, row.voucher_no),
            escape(row.category), escape(row.description), money(row.amount),
        ]),
        __("No submitted, approved expense claims for this project.")
    );
    const transactions = table(
        [__("Date"), __("Type"), __("Document"), __("Supplier / Employee"), __("Description"), __("Cost")],
        data.transactions.map((row) => [
            date(row.posting_date), escape(__(row.cost_type)), link(row.voucher_type, row.voucher_no),
            escape(row.party), escape(row.description), money(row.amount),
        ]),
        __("No submitted costs for this project.")
    );
    const tabs = [
        ["materials", __("Materials Bought"), materials + report_button(__("Full Materials Report"), "Materials")],
        ["expenses", __("Site Expenses"), `<p class="text-muted small">${__("Latest 20 expense lines. Open the report for the full history.")}</p>` + expenses + report_button(__("Full Expense Report"), "Expenses")],
        ["transactions", __("Recent Costs"), `<p class="text-muted small">${__("Latest 20 transaction lines.")}</p>` + transactions],
        ["reports", __("Reports"), report_button(__("Project Cost Detail")) + report_button(__("Materials Report"), "Materials") + report_button(__("Expense Report"), "Expenses") +
            `<button type="button" class="btn btn-default btn-sm mb-2" data-project-ledger>${__("General Ledger")}</button>
             <p class="text-muted small">${__("Use the cost report to filter by date, print, or export all transaction lines. Use General Ledger for posted accounting entries.")}</p>`],
    ];
    const prefix = `project-cost-${frappe.utils.get_random(8)}`;
    dashboard.html(`
        <div class="row construction-cost-cards">${cards.map(([label, value], index) => `
            <div class="col-sm-6 col-lg-4 mb-3" style="--construction-card-index:${index}">
                <div class="frappe-card construction-cost-card p-3 h-100 ${label === __("Remaining Budget") && data.remaining_budget < 0 ? "construction-over-budget" : ""}">
                    <div class="text-muted small">${escape(label)}</div>
                    <div class="h4 mb-0 ${label === __("Remaining Budget") && data.remaining_budget < 0 ? "text-danger" : ""}">${value}</div>
                </div>
            </div>`).join("")}
        </div>
        <p class="text-muted small">${escape(__("Materials Before Tax"))}: ${money(data.materials_before_tax)}</p>
        <p class="text-muted small">${escape(__("{0} submitted invoices · {1} approved expense claims", [data.invoice_count, data.expense_count]))}</p>
        <p class="text-muted small">${escape(__("All amounts are in {0}. Purchases include tax, discounts and rounding; expenses use approved sanctioned amounts. Includes unpaid submitted invoices, net of returns. Material rows show values before tax. Totals reflect records you can read.", [data.currency]))}</p>
        ${data.can_view_labor ? `<p class="text-muted small">${__("Labor uses finalized salary at period end, including unpaid and unposted earnings.")}</p>
            ${data.labor_warning ? `<p class="text-warning">${escape(data.labor_warning)}</p>` : ""}
            <button type="button" class="btn btn-default btn-sm mb-3" data-labor-report>${__("Site Labor Detail")}</button>` : ""}
        <h6>${__("Monthly Spending — Latest 12 Active Months")}</h6>
        <div class="construction-spending-chart" data-spending-chart></div>
        <div class="nav nav-tabs construction-cost-tabs mb-3" role="tablist" aria-label="${__("Project cost details")}">
            ${tabs.map(([key, label], i) => `<button type="button" class="nav-link ${i === 0 ? "active" : ""}" role="tab"
                id="${prefix}-${key}-tab" aria-controls="${prefix}-${key}" aria-selected="${i === 0}" tabindex="${i === 0 ? 0 : -1}"
                data-project-tab="${key}">${escape(label)}</button>`).join("")}
        </div>
        ${tabs.map(([key, label, content], i) => `<div role="tabpanel" id="${prefix}-${key}" aria-labelledby="${prefix}-${key}-tab"
            data-project-panel="${key}" ${i ? "hidden" : ""}>${content}</div>`).join("")}
        <h6 class="mt-4">${__("Material Purchases & Payments")}</h6>
        <div data-material-purchases>${__("Loading purchases…")}</div>
    `);
    frappe.call({
        method: "construction_core.overrides.purchase_invoice.get_project_material_purchases",
        args: { project: frm.doc.name },
        callback: ({ message }) => {
            if (!dashboard[0].isConnected) return;
            dashboard.find("[data-material-purchases]").html(table(
                [__("Date"), __("Invoice / Payment History"), __("Supplier"), __("Bought By"), __("Total"), __("Amount Due"), __("Status")],
                (message || []).map((row) => [
                    date(row.posting_date), link("Purchase Invoice", row.name), escape(row.supplier_name),
                    escape(row.custom_bought_by_name || row.custom_bought_by || "—"),
                    escape(format_currency(row.total, row.currency)),
                    escape(format_currency(row.outstanding_amount, row.currency)), escape(__(row.status)),
                ]), __("No material purchases for this project.")
            ) + `<p class="text-muted small">${__("Totals include tax. Open an invoice for its payment history. Shared invoices show the full invoice balance.")}</p>`);
        },
        error: () => dashboard.find("[data-material-purchases]").text(__("Purchase payments could not be loaded.")),
    });
    const buttons = dashboard.find("[data-project-tab]");
    buttons.on("click", function () {
        const key = this.dataset.projectTab;
        buttons.removeClass("active").attr({ "aria-selected": "false", tabindex: -1 });
        $(this).addClass("active").attr({ "aria-selected": "true", tabindex: 0 });
        dashboard.find("[data-project-panel]").prop("hidden", true);
        dashboard.find(`[data-project-panel="${key}"]`).prop("hidden", false);
    }).on("keydown", function (event) {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        let index = buttons.index(this) + (event.key === "ArrowRight" ? 1 : -1);
        if (event.key === "Home") index = 0;
        if (event.key === "End") index = buttons.length - 1;
        buttons.eq((index + buttons.length) % buttons.length).trigger("click").trigger("focus");
    });
    dashboard.find("[data-cost-report]").on("click", function () {
        frappe.set_route("query-report", "Project Cost Detail", {
            project: frm.doc.name, cost_type: this.dataset.costReport,
        });
    });
    dashboard.find("[data-project-ledger]").on("click", () => {
        frappe.set_route("query-report", "General Ledger", {
            company: frm.doc.company, project: JSON.stringify([frm.doc.name]),
            from_date: data.first_transaction_date || frm.doc.expected_start_date || frappe.datetime.year_start(),
            to_date: frappe.datetime.get_today(),
        });
    });
    dashboard.find("[data-labor-report]").on("click", () => frappe.set_route("query-report", "Site Labor Detail", {
        company: frm.doc.company, project: frm.doc.name,
    }));
    if (data.monthly.length) {
        const months = data.monthly.slice(-12);
        frm.construction_cost_chart = new frappe.Chart(dashboard.find("[data-spending-chart]")[0], {
            type: "bar", height: 220,
            colors: document.documentElement.classList.contains("construction-theme")
                ? ["#14b8a6", "#f59e0b", "#a78bfa"] : ["#3b82f6", "#f97316", "#8b5cf6"],
            animate: false, disableEntryAnimation: true,
            data: {
                labels: months.map((row) => row.month),
                datasets: [
                    { name: __("Materials Including Tax"), values: months.map((row) => row.materials_cost) },
                    { name: __("Expenses"), values: months.map((row) => row.site_expenses) },
                    ...(data.can_view_labor ? [{name: __("Labor Cost"), values: months.map(row => row.labor_cost)}] : []),
                ],
            },
            barOptions: { stacked: true },
            tooltipOptions: { formatTooltipY: (value) => format_currency(value, data.currency) },
        });
    } else {
        dashboard.find("[data-spending-chart]").append($("<p class='text-muted'>").text(__("No spending recorded yet.")));
    }
}
