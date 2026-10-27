/* Native payroll controls shared by Employee, Salary Slip, and the preparation page. */
window.construction_payroll = {
    async call(method, args) {
        return (await frappe.call({method: "construction_core.site_payroll." + method, args, type: "POST", freeze: true})).message;
    },
    open(employee, period, frequency) {
        // Frappe serializes undefined options into the literal URL value "undefined".
        frappe.route_options = Object.fromEntries(Object.entries({employee, period, frequency}).filter(([, value]) => value));
        frappe.set_route("prepare-site-salary");
    },
    setup(employee, joining, monthly) {
        frappe.prompt([
            {fieldname: "frequency", label: __("Payroll Frequency"), fieldtype: "Select", options: monthly ? "Monthly" : "Monthly\nWeekly", default: "Monthly", reqd: 1},
            {fieldname: "from_date", label: __("Assignment Starts From"), fieldtype: "Date", default: joining, reqd: 1},
            {fieldname: "holiday_list", label: __("Holiday List"), fieldtype: "Link", options: "Holiday List", reqd: 1,
                description: __("Choose an existing native holiday calendar. Existing assignments will be preserved.")},
        ], async (values) => {
            await this.call("setup_employee_payroll", {employee, ...values});
            frappe.show_alert({message: __("Site payroll assignment is ready."), indicator: "green"});
        }, __("Set up site payroll"), __("Set up"));
    },
    adjustment(employee, payroll_date, done) {
        const request_id = crypto.randomUUID();
        frappe.prompt([
            {fieldname: "payroll_date", label: __("Payroll Date"), fieldtype: "Date", default: payroll_date, reqd: 1},
            {fieldname: "amount", label: __("Amount"), fieldtype: "Currency", reqd: 1},
            {fieldname: "deduction", label: __("Deduction"), fieldtype: "Check"},
            {fieldname: "project", label: __("Labor Project"), fieldtype: "Link", options: "Project",
                description: __("Optional. Leave blank for company non-site cost.")},
            {fieldname: "reason", label: __("Adjustment Reason"), fieldtype: "Small Text", reqd: 1,
                description: __("Explain this credit or deduction. Do not charge the same absence twice.")},
            {fieldname: "original_salary_slip", label: __("Original Salary Slip"), fieldtype: "Link", options: "Salary Slip",
                get_query: () => ({filters: {employee, docstatus: 1}})},
        ], async (values) => { await this.call("add_adjustment", {employee, request_id, ...values}); await done(); },
        __("Add salary adjustment"), __("Create Additional Salary"));
    },
    breakdown(data) {
        const esc = frappe.utils.escape_html;
        const money = (value) => frappe.format(value, {fieldtype: "Currency", options: data.currency, precision: data.precision}, {inline: true});
        const rows = data.workdays.map((row) => `<tr><td>${esc(row.work_date)}</td><td>${(row.regular_seconds / 3600).toFixed(2)}</td>
            <td>${(row.overtime_seconds / 3600).toFixed(2)}</td><td>${data.settings.custom_site_pay_type === "Monthly" ? "—" : money(row.base_amount)}</td><td>${money(row.overtime_amount)}</td>
            <td>${money(row.late_deduction)}${row.planned_start ? `<details><summary>${__("How this was calculated")}</summary>
                <p>${__("Planned Start")}: ${esc(row.planned_start)}<br>${__("Recorded Arrival")}: ${esc(row.arrival)}<br>
                ${__("Total delay (minutes)")}: ${row.delay_minutes}<br>${__("Allowed delay (minutes)")}: ${row.allowance_minutes}<br>
                ${__("Beyond allowance (minutes)")}: <span dir="ltr">${row.late_minutes ? `${row.delay_minutes} − ${row.allowance_minutes} = ${row.late_minutes}` : "0"}</span><br>
                ${__("Normal Hourly Rate")}: ${money(row.hourly_rate)}<br>${__("Site Late Deduction")}: <span dir="ltr">${row.late_minutes} ÷ 60 × ${money(row.hourly_rate)} = ${money(row.late_deduction)}</span></p>
                ${!data.apply_late ? `<p>${__("Lateness is informational; no additional deduction is applied.")}</p>` : ""}</details>` : ""}</td></tr>`).join("");
        const types = {Hourly: __("Hourly"), Daily: __("Daily"), Monthly: __("Monthly")};
        return `<p>${__("Current Employee pay settings apply to this whole period. Review them before finalizing.")}</p>
            ${data.settings.custom_site_pay_type === "Monthly" ? `<p>${__("Monthly base pay covers the whole period.")}</p>` : ""}
            <p>${esc(data.start_date)} — ${esc(data.end_date)} · ${types[data.settings.custom_site_pay_type]} · ${money(data.settings.custom_site_base_rate)}</p>
            <div class="table-responsive"><table class="table table-bordered"><thead><tr>
            <th>${__("Workday")}</th><th>${__("Approved regular hours")}</th><th>${__("Approved overtime hours")}</th>
            <th>${__("Site Base Pay")}</th><th>${__("Site Overtime")}</th><th>${__("Site Late Deduction")}</th></tr></thead><tbody>${rows}</tbody></table></div>
            <dl><dt>${__("Site Base Pay")}</dt><dd>${money(data.base)}</dd><dt>${__("Site Overtime")}</dt><dd>${money(data.overtime)}</dd>
            <dt>${__("Site Adjustment Credit")}</dt><dd>${money(data.credits)}</dd><dt>${__("Site Late Deduction")}</dt><dd>${money(data.late)}</dd>
            <dt>${__("Site Adjustment Deduction")}</dt><dd>${money(data.deductions)}</dd><dt>${__("Net Pay")}</dt><dd><strong>${money(data.net)}</strong></dd></dl>
            ${this.labor_breakdown(data)}`;
    },
    labor_breakdown(data) {
        const labor = data.labor_allocations;
        if (!labor) return `<p class="text-warning">${__("Labor allocation unavailable for this older salary. Review it separately.")}</p>`;
        const esc = frappe.utils.escape_html;
        const money = value => frappe.format(value, {fieldtype: "Currency", options: data.currency, precision: data.precision}, {inline: true});
        return `<details><summary>${__("Labor allocation")}</summary>
            <p class="text-muted small">${__("Monthly base follows all approved site hours. Company non-site costs stay outside project totals.")}</p>
            <div class="table-responsive"><table class="table table-bordered table-sm"><thead><tr>
                ${[__("Project"), __("Cost Center"), __("Site Base Pay"), __("Site Overtime"), __("Site Late Deduction"), __("Site Adjustment Credit"), __("Site Adjustment Deduction"), __("Labor Cost")].map(label => `<th scope="col">${label}</th>`).join("")}
            </tr></thead><tbody>${labor.rows.map(row => `<tr><td>${row.project ? esc(row.project) : __("Company non-site cost")}</td>
                <td>${row.cost_center ? esc(row.cost_center) : __("Cost center required")}</td>
                ${["base", "overtime", "late", "credits", "deductions", "net"].map(field => `<td>${money(row[field])}</td>`).join("")}</tr>`).join("")}</tbody></table></div>
            <p>${__("Company non-site cost")}: ${money(labor.company_cost)}</p>
            <p class="${labor.unallocated_count ? "text-danger" : "text-muted"}">${__("Unallocated amount")}: ${money(labor.unallocated_amount)}</p></details>
            ${labor.unallocated_count ? `<p class="text-danger" role="alert">${__("Resolve the missing or invalid labor cost centers before finalizing salary.")}</p>` : ""}`;
    },
    mount(wrapper, page) {
        const area = $('<div class="p-4"></div>').appendTo(wrapper);
        const controls = $('<div class="row"></div>').appendTo(area);
        const output = $('<div aria-live="polite"></div>').appendTo(area);
        const fields = {};
        let preview = null;
        const changed = () => { preview = null; page.btn_primary.prop("disabled", true); output.empty(); };
        [
            {fieldname: "employee", fieldtype: "Link", options: "Employee", label: __("Employee"), reqd: 1},
            {fieldname: "period", fieldtype: "Date", label: __("Date in pay period"), default: frappe.datetime.add_days(frappe.datetime.month_start(), -1), reqd: 1},
            {fieldname: "frequency", fieldtype: "Select", label: __("Payroll Frequency"), options: "Monthly\nWeekly", default: "Monthly", reqd: 1},
            {fieldname: "apply_late", fieldtype: "Check", label: __("Apply monthly lateness deductions")},
        ].forEach((df) => {
            const cell = $('<div class="col-sm-6 col-lg-3"></div>').appendTo(controls);
            fields[df.fieldname] = frappe.ui.form.make_control({parent: cell, df: {...df, change: changed}, render_input: true});
        });
        const values = () => Object.fromEntries(Object.entries(fields).map(([key, control]) => [key, control.get_value()]));
        page.set_secondary_action(__("Preview"), async () => {
            const input = values();
            if (!input.employee || !input.period) { frappe.msgprint(__("Choose an employee and pay period.")); return; }
            const data = await this.call("preview_salary", input);
            // Do not let a response for old filters enable preparation of another period.
            if (JSON.stringify(input) !== JSON.stringify(values())) return;
            preview = {data, input, request_id: crypto.randomUUID()};
            output.html(this.breakdown(data));
            page.btn_primary.prop("disabled", false);
        });
        page.set_primary_action(__("Prepare draft Salary Slip"), async () => {
            if (!preview) return;
            const result = await this.call("prepare_salary", {...preview.input, fingerprint: preview.data.fingerprint, request_id: preview.request_id});
            frappe.set_route("Form", "Salary Slip", result.salary_slip);
        });
        page.add_inner_button(__("Add salary adjustment"), () => {
            const input = values();
            if (!input.employee) { frappe.msgprint(__("Choose an employee and pay period.")); return; }
            this.adjustment(input.employee, input.period, async () => { changed(); frappe.show_alert(__("Adjustment saved. Preview salary again.")); });
        });
        changed();
        return {set: async (options) => {
            for (const key of ["employee", "period", "frequency"]) {
                if (options[key]) await fields[key].set_value(options[key]);
                else if (!fields[key].get_value() && fields[key].df.default) await fields[key].set_value(fields[key].df.default);
            }
        }};
    },
};
