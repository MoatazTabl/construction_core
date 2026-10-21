frappe.ui.form.on("Project", {
    refresh: function (frm) {
        frm.construction_cost_chart?.destroy();
        if (frm.is_new()) return;

        const project = frm.doc.name;
        const dashboard = frm.dashboard.add_section(
            `<p class="text-muted">${__("Loading project costs…")}</p>`,
            __("Project Dashboard")
        );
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
                        label: "Expense Category",
                        fieldname: "expense_type",
                        fieldtype: "Link",
                        options: "Expense Claim Type",
                        reqd: 1,
                    },
                    {
                        label: "Amount",
                        fieldname: "amount",
                        fieldtype: "Currency",
                        reqd: 1,
                    },
                    {
                        label: "Paid From (Cash / Bank / Custody Account)",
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
                        label: "What was this expense for?",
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
                project: frm.doc.name,
                cost_center: frm.doc.cost_center,
                buying_price_list: frm.doc.custom_buying_price_list,
            });
        });
    },
});

function render_project_cost_dashboard(frm, data, dashboard) {
    const escape = (value) => frappe.utils.escape_html(String(value ?? ""));
    const money = (value) => escape(format_currency(value, data.currency));
    const date = (value) => escape(frappe.datetime.str_to_user(value));
    const link = (doctype, name, label = name) =>
        `<a href="${escape(frappe.utils.get_form_link(doctype, name))}">${escape(label)}</a>`;
    const table = (headers, rows, empty) => rows.length
        ? `<div class="table-responsive" style="max-height:360px; overflow:auto">
            <table class="table table-bordered table-sm">
                <thead><tr>${headers.map((h) => `<th scope="col">${escape(__(h))}</th>`).join("")}</tr></thead>
                <tbody>${rows.map((row) => `<tr>${row.map((cell) => `<td>${cell}</td>`).join("")}</tr>`).join("")}</tbody>
            </table></div>`
        : `<p class="text-muted">${escape(__(empty))}</p>`;
    const report_button = (label, cost_type = "") =>
        `<button type="button" class="btn btn-default btn-sm mr-2 mb-2" data-cost-report="${cost_type}">${escape(__(label))}</button>`;
    const budget_used = data.contract_value > 0
        ? `${format_number(data.total_spent / data.contract_value * 100, null, 1)}%`
        : __("No budget set");
    const cards = [
        ["Estimated Budget", money(data.contract_value)],
        ["Materials Before Tax", money(data.materials_cost)],
        ["Site Expenses", money(data.site_expenses)],
        ["Total Recorded Cost", money(data.total_spent)],
        ["Remaining Budget", money(data.remaining_budget)],
        ["Budget Used", escape(budget_used)],
    ];
    const materials = table(
        ["Material", "Quantity (net of returns)", "Unit", "Cost Before Tax", "Average Unit Cost"],
        data.materials.map((row) => [
            `${link("Item", row.item_code)}<div class="text-muted small">${escape(row.item_name)}</div>`,
            escape(format_number(row.qty, null, 3)), escape(row.uom), money(row.amount),
            row.qty ? money(row.amount / row.qty) : "—",
        ]),
        "No submitted material purchases for this project."
    );
    const expenses = table(
        ["Date", "Expense Claim", "Category", "Description", "Sanctioned Amount"],
        data.expenses.map((row) => [
            date(row.posting_date), link(row.voucher_type, row.voucher_no),
            escape(row.category), escape(row.description), money(row.amount),
        ]),
        "No submitted, approved expense claims for this project."
    );
    const transactions = table(
        ["Date", "Type", "Document", "Supplier / Employee", "Description", "Cost"],
        data.transactions.map((row) => [
            date(row.posting_date), escape(__(row.cost_type)), link(row.voucher_type, row.voucher_no),
            escape(row.party), escape(row.description), money(row.amount),
        ]),
        "No submitted costs for this project."
    );
    const tabs = [
        ["materials", "Materials Bought", materials + report_button("Full Materials Report", "Materials")],
        ["expenses", "Site Expenses", `<p class="text-muted small">${__("Latest 20 expense lines. Open the report for the full history.")}</p>` + expenses + report_button("Full Expense Report", "Expenses")],
        ["transactions", "Recent Costs", `<p class="text-muted small">${__("Latest 20 transaction lines.")}</p>` + transactions],
        ["reports", "Reports", report_button("Project Cost Detail") + report_button("Materials Report", "Materials") + report_button("Expense Report", "Expenses") +
            `<button type="button" class="btn btn-default btn-sm mb-2" data-project-ledger>${__("General Ledger")}</button>
             <p class="text-muted small">${__("Use the cost report to filter by date, print, or export all transaction lines. Use General Ledger for posted accounting entries.")}</p>`],
    ];
    const prefix = `project-cost-${frappe.utils.get_random(8)}`;
    dashboard.html(`
        <div class="row">${cards.map(([label, value], index) => `
            <div class="col-sm-6 col-lg-4 mb-3">
                <div class="frappe-card p-3 h-100">
                    <div class="text-muted small">${escape(__(label))}</div>
                    <div class="h4 mb-0 ${index === 4 && data.remaining_budget < 0 ? "text-danger" : ""}">${value}</div>
                </div>
            </div>`).join("")}
        </div>
        <p class="text-muted small">${escape(__("{0} submitted invoices · {1} approved expense claims", [data.invoice_count, data.expense_count]))}</p>
        <p class="text-muted small">${escape(__("All amounts are in {0}. Costs include submitted purchases before taxes and sanctioned expenses, net of returns. They show recorded costs, including unpaid invoices, rather than cash paid. Totals reflect records you can read.", [data.currency]))}</p>
        <h6>${__("Monthly Spending — Latest 12 Active Months")}</h6>
        <div data-spending-chart></div>
        <div class="nav nav-tabs mb-3" role="tablist" aria-label="${__("Project cost details")}">
            ${tabs.map(([key, label], i) => `<button type="button" class="nav-link ${i === 0 ? "active" : ""}" role="tab"
                id="${prefix}-${key}-tab" aria-controls="${prefix}-${key}" aria-selected="${i === 0}" tabindex="${i === 0 ? 0 : -1}"
                data-project-tab="${key}">${escape(__(label))}</button>`).join("")}
        </div>
        ${tabs.map(([key, label, content], i) => `<div role="tabpanel" id="${prefix}-${key}" aria-labelledby="${prefix}-${key}-tab"
            data-project-panel="${key}" ${i ? "hidden" : ""}>${content}</div>`).join("")}
    `);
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
    if (data.monthly.length) {
        const months = data.monthly.slice(-12);
        frm.construction_cost_chart = new frappe.Chart(dashboard.find("[data-spending-chart]")[0], {
            type: "bar", height: 220, colors: ["#3b82f6", "#f97316"],
            animate: false, disableEntryAnimation: true,
            data: {
                labels: months.map((row) => row.month),
                datasets: [
                    { name: __("Materials"), values: months.map((row) => row.materials_cost) },
                    { name: __("Expenses"), values: months.map((row) => row.site_expenses) },
                ],
            },
            barOptions: { stacked: true },
            tooltipOptions: { formatTooltipY: (value) => format_currency(value, data.currency) },
        });
    } else {
        dashboard.find("[data-spending-chart]").append($("<p class='text-muted'>").text(__("No spending recorded yet.")));
    }
}
