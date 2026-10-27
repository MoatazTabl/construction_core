/* Record native accounting documents; this screen never sends money to a bank. */
window.construction_payments = {
    async call(method, args) {
        return (await frappe.call({method: "construction_core.site_payments." + method, args, type: "POST", freeze: true})).message;
    },
    open(employee, company) {
        frappe.route_options = Object.fromEntries(Object.entries({employee, company}).filter(([, value]) => value));
        frappe.set_route("pay-employees");
    },
    money(value, currency) {
        return frappe.format(value, {fieldtype: "Currency", options: currency}, {inline: true});
    },
    // A failed response must retry the same request and preview, even if the server already saved it.
    async save(dialog, method, args, done) {
        dialog.fields.forEach((df) => { if (df.fieldname) dialog.set_df_property(df.fieldname, "read_only", 1); });
        const result = await this.call(method, args);
        dialog.hide();
        frappe.msgprint({title: __("Salary transaction recorded"), message: frappe.utils.get_form_link("Journal Entry", result.journal_entry, true)});
        await done();
    },
    accrue(row, done) {
        const request_id = crypto.randomUUID();
        let pending;
        const dialog = new frappe.ui.Dialog({title: __("Post earnings"), fields: [
            {fieldname: "posting_date", fieldtype: "Date", label: __("Posting Date"), default: row.end_date, reqd: 1},
            {fieldname: "help", fieldtype: "HTML", options: `<p>${__("This records salary expense once. It does not record a payment.")}</p>`},
        ], primary_action_label: __("Post earnings"), primary_action: async (values) => {
            pending ||= {salary_slip: row.salary_slip, posting_date: values.posting_date, request_id};
            await this.save(dialog, "post_earnings", pending, done);
        }});
        dialog.show();
    },
    bankFields(company, currency) {
        return [
            {fieldname: "paid_from_account", fieldtype: "Link", options: "Account", label: __("Paid From Account"),
                get_query: () => ({filters: {company, account_currency: currency, account_type: ["in", ["Cash", "Bank"]], is_group: 0, disabled: 0}})},
            {fieldname: "reference_no", fieldtype: "Data", label: __("Transaction reference"),
                description: __("Required for bank payments. This records money already paid; it does not send a bank transfer.")},
            {fieldname: "reference_date", fieldtype: "Date", label: __("Reference Date")},
        ];
    },
    payment(row, done) {
        const request_id = crypto.randomUUID();
        const recovery = Math.min(row.balance, row.available_advances);
        let pending;
        const dialog = new frappe.ui.Dialog({title: __("Record salary payment"), fields: [
            {fieldname: "posting_date", fieldtype: "Date", label: __("Posting Date"), default: frappe.datetime.get_today(), reqd: 1},
            {fieldname: "cash", fieldtype: "Currency", options: row.currency, label: __("Cash or bank payment"), default: row.balance - recovery},
            {fieldname: "recovery", fieldtype: "Currency", options: row.currency, label: __("Advance recovery"), default: recovery,
                description: __("You may recover less. Unused salary advances remain available for later salaries.")},
            ...this.bankFields(row.company, row.currency),
        ], primary_action_label: __("Preview payment"), primary_action: async (values) => {
            if (pending) { await this.save(dialog, "record_payment", pending, done); return; }
            const args = {...values, salary_slip: row.salary_slip};
            const preview = await this.call("preview_payment", args);
            const esc = frappe.utils.escape_html;
            const allocations = preview.allocations.map((a) => `<li>${esc(a.advance)}: ${this.money(a.amount, row.currency)}</li>`).join("");
            frappe.confirm(`<p>${__("Confirm money already paid and advances to recover.")}</p><dl>
                <dt>${__("Cash or bank payment")}</dt><dd>${this.money(preview.cash, row.currency)}</dd>
                <dt>${__("Advance recovery")}</dt><dd>${this.money(preview.recovery, row.currency)}</dd>
                <dt>${__("Remaining salary balance")}</dt><dd>${this.money(preview.remaining_balance, row.currency)}</dd></dl>
                ${allocations ? `<ul>${allocations}</ul>` : ""}`, async () => {
                pending = {...args, request_id, fingerprint: preview.fingerprint};
                dialog.set_primary_action(__("Retry same payment"), () => this.save(dialog, "record_payment", pending, done));
                await this.save(dialog, "record_payment", pending, done);
            });
        }});
        dialog.show();
    },
    advance(employee, company, currency, done) {
        const request_id = crypto.randomUUID();
        let pending;
        const dialog = new frappe.ui.Dialog({title: __("Record salary advance"), fields: [
            {fieldname: "posting_date", fieldtype: "Date", label: __("Posting Date"), default: frappe.datetime.get_today(), reqd: 1},
            {fieldname: "amount", fieldtype: "Currency", options: currency, label: __("Advance Amount"), reqd: 1},
            {fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1},
            ...this.bankFields(company, currency),
        ], primary_action_label: __("Record salary advance"), primary_action: async (values) => {
            pending ||= {...values, employee, request_id};
            await this.save(dialog, "record_advance", pending, done);
        }});
        dialog.show();
    },
    async history(employee, done) {
        const entries = await this.call("get_history", {employee});
        const kinds = {Accrual: __("Accrual"), Settlement: __("Settlement"), Advance: __("Advance")};
        const dialog = new frappe.ui.Dialog({title: __("Salary accounting history"), size: "large", fields: [
            {fieldname: "history", fieldtype: "HTML"},
        ]});
        const body = dialog.fields_dict.history.$wrapper;
        body.html(entries.length ? "" : `<p>${__("No salary accounting entries yet.")}</p>`);
        entries.forEach((entry) => {
            const item = $('<div class="mb-3"></div>').appendTo(body);
            item.append($('<p></p>').text(`${entry.posting_date} · ${kinds[entry.kind]} · ${entry.docstatus === 2 ? __("Cancelled") : __("Submitted")}`));
            item.append(frappe.utils.get_form_link("Journal Entry", entry.journal_entry, true));
            if (entry.docstatus === 1) $('<button class="btn btn-default btn-sm ml-2" type="button"></button>').text(__("Cancel posting")).appendTo(item).on("click", () => {
                frappe.prompt([{fieldname: "reason", fieldtype: "Small Text", label: __("Cancellation Reason"), reqd: 1}], async ({reason}) => {
                    await this.call("cancel_posting", {journal_entry: entry.journal_entry, reason});
                    dialog.hide(); await done();
                }, __("Cancel posting"), __("Cancel posting"));
            });
        });
        dialog.show();
    },
    mount(wrapper, page) {
        const area = $('<div class="p-4"></div>').appendTo(wrapper);
        $('<p class="text-muted"></p>').text(__("Post finalized earnings once, then record payments and salary advance recovery.")).appendTo(area);
        const controls = $('<div class="row"></div>').appendTo(area);
        const output = $('<div aria-live="polite"></div>').appendTo(area);
        const fields = {};
        let start = 0, generation = 0, initialized = false, lastFilters = null;
        const values = () => Object.fromEntries(Object.entries(fields).map(([key, control]) => [key, control.get_value() || null]));
        const load = async () => {
            const filters = values();
            lastFilters = JSON.stringify(filters);
            const mine = ++generation;
            output.empty();
            if (!filters.company) return;
            const data = await this.call("get_balances", {...filters, start});
            if (mine !== generation) return;
            if (!data.rows.length) $('<p></p>').text(__("No matching site salaries.")).appendTo(output);
            data.rows.forEach((row) => {
                const card = $('<section class="border rounded p-3 mb-3"></section>').attr("data-salary-slip", row.salary_slip).appendTo(output);
                $('<h4></h4>').text(`${row.employee_name} · ${row.start_date} — ${row.end_date}`).appendTo(card);
                const dl = $('<dl class="row"></dl>').appendTo(card);
                [[__("Net earned"), row.net_earned], [__("Salary paid"), row.salary_paid], [__("Advances applied"), row.advances_applied],
                    [__("Remaining salary balance"), row.balance], [__("Available salary advances"), row.available_advances]].forEach(([label, amount]) => {
                    $('<dt class="col-7"></dt>').text(label).appendTo(dl);
                    $('<dd class="col-5"></dd>').html(this.money(amount, row.currency)).appendTo(dl);
                });
                $('<p></p>').text(row.accrued ? __("Earnings posted") : __("Earnings not posted")).appendTo(card);
                const button = (label, action) => $('<button class="btn btn-default btn-sm mr-2 mb-2" type="button"></button>').text(label).appendTo(card).on("click", action);
                if (!row.accrued) button(__("Post earnings"), () => this.accrue(row, load));
                if (row.accrued && row.balance > 0) button(__("Record salary payment"), () => this.payment(row, load));
                button(__("Salary accounting history"), () => this.history(row.employee, load));
                $('<a class="btn btn-default btn-sm mb-2" target="_blank" rel="noopener noreferrer"></a>')
                    .text(__("Internal Employee Statement")).attr("href", "/printview?" + new URLSearchParams({
                        doctype: "Salary Slip", name: row.salary_slip, format: "Internal Employee Statement",
                        no_letterhead: 1, _lang: frappe.boot.lang})).appendTo(card);
            });
            const paging = $('<div class="d-flex justify-content-between"></div>').appendTo(output);
            $('<button class="btn btn-default" type="button"></button>').text(__("Previous")).prop("disabled", !start).appendTo(paging).on("click", () => { start = Math.max(0, start - 20); load(); });
            $('<button class="btn btn-default" type="button"></button>').text(__("Next")).prop("disabled", !data.has_more).appendTo(paging).on("click", () => { start += 20; load(); });
        };
        [
            {fieldname: "company", fieldtype: "Link", options: "Company", label: __("Company"), default: frappe.defaults.get_user_default("Company"), reqd: 1},
            {fieldname: "employee", fieldtype: "Link", options: "Employee", label: __("Employee"), get_query: () => ({filters: {company: fields.company.get_value()}})},
            {fieldname: "from_date", fieldtype: "Date", label: __("Salary period from")},
            {fieldname: "to_date", fieldtype: "Date", label: __("Salary period to")},
            {fieldname: "status", fieldtype: "Select", label: __("Status"), options: [
                {label: __("Unpaid"), value: "Unpaid"}, {label: __("Settled"), value: "Settled"}, {label: __("All"), value: "All"}], default: "Unpaid"},
        ].forEach((df) => {
            const cell = $('<div class="col-sm-6 col-lg-3"></div>').appendTo(controls);
            fields[df.fieldname] = frappe.ui.form.make_control({parent: cell, df: {...df, change: () => {
                if (JSON.stringify(values()) === lastFilters) return;
                ++generation; output.empty(); start = 0;
                // Link title resolution can fire change after route initialization has already loaded rows.
                if (initialized) load();
            }}, render_input: true});
        });
        page.set_primary_action(__("Refresh"), () => { start = 0; load(); });
        page.set_secondary_action(__("Record salary advance"), async () => {
            const filters = values();
            if (!filters.company || !filters.employee) { frappe.msgprint(__("Choose a company and employee first.")); return; }
            const currency = (await frappe.db.get_value("Company", filters.company, "default_currency")).message.default_currency;
            this.advance(filters.employee, filters.company, currency, load);
        });
        page.add_inner_button(__("Salary accounting history"), () => {
            const employee = fields.employee.get_value();
            if (!employee) { frappe.msgprint(__("Choose a company and employee first.")); return; }
            this.history(employee, load);
        });
        return {set: async (options) => {
            initialized = false;
            for (const key of Object.keys(fields)) {
                if (options[key]) await fields[key].set_value(options[key]);
                else if (!fields[key].get_value() && fields[key].df.default) await fields[key].set_value(fields[key].df.default);
            }
            initialized = true;
            start = 0; await load();
        }};
    },
};
