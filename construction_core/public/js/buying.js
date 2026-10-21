const bind_buying_form = (doctype) => {
    frappe.ui.form.on(doctype, {
        setup: function (frm) {
            frm.set_query("item_code", "items", function () {
                if (!frm.doc.project) {
                    frappe.msgprint(__("Please select a Construction Site (Project) first."));
                    return { filters: { name: "NONE" } };
                }
                return {
                    query: "construction_core.overrides.buying.get_project_allowed_items",
                    filters: { project: frm.doc.project },
                };
            });
        },
        project: function (frm) {
            if (!frm.doc.project) return;
            frappe.db.get_value("Project", frm.doc.project, ["custom_buying_price_list", "cost_center"]).then((r) => {
                if (r.message) {
                    if (r.message.custom_buying_price_list) {
                        frm.set_value("buying_price_list", r.message.custom_buying_price_list);
                    }
                    if (r.message.cost_center) {
                        frm.set_value("cost_center", r.message.cost_center);
                    }
                }
            });
        },
    });
};

bind_buying_form("Purchase Order");
bind_buying_form("Purchase Invoice");

frappe.ui.form.on("Purchase Invoice", {
    setup(frm) {
        frm.set_query("custom_bought_by", () => ({
            filters: { company: frm.doc.company, status: "Active" },
        }));
        // Filter at creation so actions added by asynchronous ERPNext callbacks stay hidden too.
        frm.add_custom_button = () => {};
    },
    refresh(frm) {
        refresh_material_purchase_fields(frm);
        load_material_payment_history(frm);
    },
    onload_post_render: refresh_material_purchase_fields,
    currency: refresh_material_purchase_fields,
    supplier: refresh_material_purchase_fields,
    is_paid: refresh_material_purchase_fields,
    paid_amount: refresh_material_purchase_fields,
    validate(frm) {
        // Surface any required custom/regional field whose automatic value is missing.
        for (const field of frm.meta.fields) {
            if (field.reqd && field.hidden && (frm.doc[field.fieldname] == null || frm.doc[field.fieldname] === "")) {
                frm.toggle_display(field.fieldname, true);
                frm.fields_dict[field.fieldname]?.$wrapper.closest(".form-section").removeClass("hide");
            }
        }
    },
});

function refresh_material_purchase_fields(frm) {
    const foreign = frm.doc.currency && frm.doc.currency !== erpnext.get_currency(frm.doc.company);
    frm.toggle_display(["currency", "conversion_rate"], Boolean(foreign));
    frm.toggle_display("naming_series", !frm.doc.naming_series);
    frm.toggle_display("credit_to", !frm.doc.credit_to);
    frm.toggle_display("due_date", !frm.doc.is_paid || flt(frm.doc.outstanding_amount) > 0);
    frm.toggle_display(["mode_of_payment", "cash_bank_account", "paid_amount"], Boolean(frm.doc.is_paid));
    frm.set_df_property("custom_bought_by", "reqd", frm.doc.docstatus === 0);
    frm.set_df_property("payments_section", "collapsible", 0);
    const grid = frm.fields_dict.items.grid;
    for (const name of ["base_rate", "base_amount"]) {
        grid.update_docfield_property(name, "hidden", 1);
    }
}

function load_material_payment_history(frm) {
    const field = frm.fields_dict.custom_payment_history;
    if (!field) return;
    if (frm.is_new()) {
        field.$wrapper.empty().append($("<p class='text-muted'>").text(__(
            "Submit this invoice to record later or partial payments."
        )));
        return;
    }
    const invoice = frm.doc.name;
    field.$wrapper.empty().append($("<p class='text-muted'>").text(__("Loading payment history…")));
    frappe.call({
        method: "construction_core.overrides.purchase_invoice.get_material_payment_history",
        args: { invoice },
        callback: ({ message: data }) => {
            if (!data || frm.doc.name !== invoice || !field.$wrapper[0].isConnected) return;
            const escape = (value) => frappe.utils.escape_html(String(value ?? ""));
            const money = (value) => value == null ? "—" : escape(format_currency(value, data.currency));
            const link = (row) => row.voucher_no
                ? `<a href="${escape(frappe.utils.get_form_link(row.voucher_type, row.voucher_no))}">${escape(row.voucher_no)}</a>` : "—";
            field.$wrapper.html(`
                <div class="row mb-3">
                    ${[[__("Status"), escape(__(data.status))], [__("Payments Made"), money(data.paid)],
                       [__("Credits / Adjustments"), money(data.adjustments)], [__("Amount Due"), money(data.outstanding)]]
                        .map(([label, value]) => `<div class="col-sm-6 col-lg-3 mb-2"><div class="text-muted small">${escape(label)}</div><strong>${value}</strong></div>`).join("")}
                </div>
                <div data-payment-actions class="mb-3"></div>
                <h6>${__("Payment History")}</h6>
                ${data.events.length ? `<div class="table-responsive"><table class="table table-bordered table-sm">
                    <thead><tr>${[__("Date"), __("Event"), __("Document"), __("Amount"), __("Remaining Balance"), __("Status")].map((label) => `<th scope="col">${escape(label)}</th>`).join("")}</tr></thead>
                    <tbody>${data.events.map((row) => `<tr class="${row.cancelled ? "text-muted" : ""}">
                        <td>${row.date ? escape(frappe.datetime.str_to_user(row.date)) : "—"}</td>
                        <td>${escape(row.label)}</td><td>${link(row)}</td><td>${money(row.amount)}</td>
                        <td>${row.balance == null ? "—" : money(row.balance)}</td><td>${escape(row.status || "")}</td>
                    </tr>`).join("")}</tbody></table></div>` : `<p class="text-muted">${__("Submit this invoice to start its payment history.")}</p>`}
                <p class="text-muted small">${__("Payment amounts reduce the balance. Cancelled payments are shown for reference and do not reduce the current balance. History uses retained records and posting dates.")}</p>
                ${data.restricted ? `<p class="text-muted small">${__("Some payment details are restricted by your permissions. The amount due is the current invoice balance.")}</p>` : ""}
            `);
            const actions = field.$wrapper.find("[data-payment-actions]");
            if (data.quick_payment) {
                $("<button type='button' class='btn btn-primary btn-sm mr-2'>")
                    .text(__("Record Payment")).appendTo(actions)
                    .on("click", () => show_material_payment_dialog(frm, data));
            }
            if (data.standard_payment) {
                $("<button type='button' class='btn btn-default btn-sm'>")
                    .text(__("Open Payment Entry")).appendTo(actions)
                    .on("click", () => frm.cscript.make_payment_entry());
            }
        },
        error: () => field.$wrapper.empty().append($("<p class='text-danger'>").text(__("Payment history could not be loaded."))),
    });
}

function show_material_payment_dialog(frm, summary) {
    let request_id = crypto.randomUUID();
    let submitted_values;
    const dialog = new frappe.ui.Dialog({
        title: __("Record Supplier Payment"),
        fields: [
            { fieldname: "amount", label: __("Amount"), fieldtype: "Currency", options: summary.currency,
              default: summary.outstanding, reqd: 1 },
            { fieldname: "posting_date", label: __("Payment Date"), fieldtype: "Date",
              default: frappe.datetime.get_today(), reqd: 1 },
            { fieldname: "paid_from_account", label: __("Paid From (Cash / Bank)"), fieldtype: "Link",
              options: "Account", reqd: 1, get_query: () => ({ filters: {
                  company: frm.doc.company, account_type: ["in", ["Cash", "Bank"]],
                  is_group: 0, disabled: 0, account_currency: summary.currency,
              } }), onchange: async () => {
                  const account = dialog.get_value("paid_from_account");
                  const type = account ? await frappe.db.get_value("Account", account, "account_type") : null;
                  dialog.set_df_property("reference_no", "reqd", type?.message?.account_type === "Bank");
              } },
            { fieldname: "mode_of_payment", label: __("Payment Method"), fieldtype: "Link",
              options: "Mode of Payment", reqd: 1, get_query: () => ({ filters: { enabled: 1 } }) },
            { fieldname: "reference_no", label: __("Transaction Reference"), fieldtype: "Data" },
            { fieldname: "reference_date", label: __("Reference Date"), fieldtype: "Date",
              default: frappe.datetime.get_today() },
        ],
        primary_action_label: __("Confirm & Submit Payment"),
        async primary_action(values) {
            if (!(values.amount > 0) || values.amount > summary.outstanding) {
                frappe.msgprint(__("Enter an amount greater than zero and no more than the amount due."));
                return;
            }
            // Keep the token on retries, but changed payment details are a new request.
            const current_values = JSON.stringify(values);
            if (submitted_values && submitted_values !== current_values) request_id = crypto.randomUUID();
            submitted_values = current_values;
            dialog.disable_primary_action();
            try {
                const response = await frappe.call({
                    method: "construction_core.overrides.purchase_invoice.record_material_payment",
                    args: { invoice: frm.doc.name, ...values, request_id }, freeze: true,
                    freeze_message: __("Recording payment…"),
                });
                dialog.hide();
                frappe.show_alert({ message: __("Payment recorded: {0}", [response.message]), indicator: "green" });
                await frm.reload_doc();
            } finally {
                dialog.enable_primary_action();
            }
        },
    });
    dialog.show();
}
