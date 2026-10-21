frappe.ui.form.on("Project", {
    refresh: function (frm) {
        frm.construction_cost_chart?.destroy();
        if (frm.is_new()) return;

        const project = frm.doc.name;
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
                <div class="frappe-card construction-cost-card p-3 h-100 ${index === 4 && data.remaining_budget < 0 ? "construction-over-budget" : ""}">
                    <div class="text-muted small">${escape(label)}</div>
                    <div class="h4 mb-0 ${index === 4 && data.remaining_budget < 0 ? "text-danger" : ""}">${value}</div>
                </div>
            </div>`).join("")}
        </div>
        <p class="text-muted small">${escape(__("Materials Before Tax"))}: ${money(data.materials_before_tax)}</p>
        <p class="text-muted small">${escape(__("{0} submitted invoices · {1} approved expense claims", [data.invoice_count, data.expense_count]))}</p>
        <p class="text-muted small">${escape(__("All amounts are in {0}. Purchases include tax, discounts and rounding; expenses use approved sanctioned amounts. Includes unpaid submitted invoices, net of returns. Material rows show values before tax. Totals reflect records you can read.", [data.currency]))}</p>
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
    if (data.monthly.length) {
        const months = data.monthly.slice(-12);
        frm.construction_cost_chart = new frappe.Chart(dashboard.find("[data-spending-chart]")[0], {
            type: "bar", height: 220,
            colors: document.documentElement.classList.contains("construction-theme")
                ? ["#14b8a6", "#f59e0b"] : ["#3b82f6", "#f97316"],
            animate: false, disableEntryAnimation: true,
            data: {
                labels: months.map((row) => row.month),
                datasets: [
                    { name: __("Materials Including Tax"), values: months.map((row) => row.materials_cost) },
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
