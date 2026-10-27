frappe.ready(() => {
    const byId = (id) => document.getElementById(id);
    const api = async (method, args = {}) => (await frappe.call({
        method: "construction_core.employee_portal." + method, args, type: "POST",
    })).message;
    const node = (tag, text) => { const el = document.createElement(tag); if (text !== undefined) el.textContent = text; return el; };
    const hours = (seconds) => seconds == null ? "—" : (seconds / 3600).toLocaleString(document.documentElement.lang || "en", {maximumFractionDigits: 2});
    const money = (amount, currency) => new Intl.NumberFormat(document.documentElement.lang || "en", {style: "currency", currency}).format(amount || 0);
    const when = (value) => value ? frappe.datetime.str_to_user(value) : __("Still checked in");
    const list = (parent, pairs) => {
        const dl = node("dl");
        pairs.forEach(([label, value]) => dl.append(node("dt", label), node("dd", value ?? "—")));
        parent.append(dl);
    };
    const statuses = {Approved: __("Approved"), Pending: __("Pending"), Reopened: __("Reopened")};
    const components = {"Site Base Pay": __("Site Base Pay"), "Site Overtime": __("Site Overtime"),
        "Site Late Deduction": __("Site Late Deduction"), "Site Adjustment Credit": __("Site Adjustment Credit"),
        "Site Adjustment Deduction": __("Site Adjustment Deduction")};
    let workOffset = 0, slipOffset = 0, generation = 0;
    const fail = () => { byId("my-work-message").textContent = __("Your information could not be loaded. Check your connection and retry."); };
    async function loadWork() {
        const mine = ++generation;
        const dates = Object.fromEntries(new FormData(byId("my-work-dates")));
        const data = await api("get_work_history", {...dates, start: workOffset});
        if (mine !== generation) return;
        const target = byId("my-work-days"); target.replaceChildren();
        if (!data.rows.length) target.append(node("p", __("No work recorded in this period.")));
        data.rows.forEach((day) => {
            const detail = node("details"); const summary = node("summary", day.work_date);
            const status = node("span", statuses[day.status]); status.className = "work-status";
            summary.append(status); detail.append(summary);
            list(detail, [[__("Recorded hours"), hours(day.recorded_seconds)],
                [__("Unpaid break (minutes)"), day.unpaid_break_minutes],
                [__("Excluded time (minutes)"), day.excluded_minutes],
                [__("Approved regular hours"), hours(day.regular_seconds)],
                [__("Approved overtime hours"), hours(day.overtime_seconds)],
                [__("Overtime awaiting approval (hours)"), hours(day.pending_overtime_seconds)]]);
            day.visits.forEach((visit) => {
                const item = node("div"); item.className = "visit";
                item.append(node("strong", visit.project_name || visit.project),
                    node("p", when(visit.check_in) + " — " + when(visit.check_out)));
                if (visit.planned_start) item.append(node("p", __("Planned: {0}–{1}", [when(visit.planned_start), when(visit.planned_end)])));
                detail.append(item);
            });
            target.append(detail);
        });
        byId("work-previous").disabled = workOffset === 0;
        byId("work-next").disabled = workOffset + data.rows.length >= data.total;
        byId("work-count").textContent = __("{0}–{1} of {2}", [data.total ? workOffset + 1 : 0, workOffset + data.rows.length, data.total]);
    }
    async function loadSlips() {
        const data = await api("get_payslips", {start: slipOffset});
        const target = byId("my-work-slips"); target.replaceChildren();
        if (!data.rows.length) target.append(node("p", __("No submitted payslips are available.")));
        data.rows.forEach((slip) => {
            const detail = node("details"); detail.append(node("summary", slip.start_date + " — " + slip.end_date));
            list(detail, [[__("Gross Pay"), money(slip.gross_pay, slip.currency)],
                [__("Total Deduction"), money(slip.total_deduction, slip.currency)], [__("Net Pay"), money(slip.net_pay, slip.currency)]]);
            let loaded = false;
            detail.addEventListener("toggle", async () => {
                if (!detail.open || loaded) return;
                loaded = true;
                try {
                    const full = await api("get_payslip", {name: slip.name});
                    if (full.can_print_statement) {
                        const statement = node("a", __("Internal Employee Statement"));
                        statement.href = "/printview?" + new URLSearchParams({doctype: "Salary Slip", name: slip.name,
                            format: "Internal Employee Statement", no_letterhead: 1, _lang: document.documentElement.lang || "en"});
                        statement.target = "_blank"; statement.rel = "noopener noreferrer";
                        detail.append(statement);
                    }
                    if (full.site_payment) list(detail, [[__("Salary paid"), money(full.site_payment.salary_paid, slip.currency)],
                        [__("Advances applied"), money(full.site_payment.advances_applied, slip.currency)],
                        [__("Remaining salary balance"), money(full.site_payment.balance, slip.currency)]]);
                    [ [__("Earnings"), full.earnings], [__("Deductions"), full.deductions] ].forEach(([title, entries]) => {
                        detail.append(node("h4", title));
                        list(detail, entries.map((row) => [components[row.salary_component] || row.salary_component, money(row.amount, full.currency)]));
                    });
                    if (full.site_calculation) {
                        const calculation = full.site_calculation;
                        list(detail, [[__("Agreed Base Rate"), money(calculation.base_rate, full.currency)],
                            [__("Normal Hourly Rate"), money(calculation.hourly_rate, full.currency)],
                            [__("Overtime Multiplier"), calculation.overtime_multiplier]]);
                        if (calculation.pay_type === "Monthly") detail.append(node("p", __("Monthly base pay covers the whole period.")));
                        calculation.workdays.forEach((day) => {
                            const explanation = node("details");
                            explanation.append(node("summary", day.work_date + " — " + __("How this was calculated")));
                            const amounts = [[__("Approved regular hours"), hours(day.regular_seconds)],
                                [__("Approved overtime hours"), hours(day.overtime_seconds)]];
                            if (calculation.pay_type !== "Monthly") amounts.push([__("Site Base Pay"), money(day.base_amount, full.currency)]);
                            amounts.push([__("Site Overtime"), money(day.overtime_amount, full.currency)]);
                            list(explanation, amounts);
                            if (day.planned_start) {
                                list(explanation, [[__("Planned Start"), when(day.planned_start)], [__("Recorded Arrival"), when(day.arrival)],
                                    [__("Total delay (minutes)"), day.delay_minutes], [__("Allowed delay (minutes)"), day.allowance_minutes],
                                    [__("Beyond allowance (minutes)"), day.late_minutes], [__("Site Late Deduction"), money(day.late_deduction, full.currency)]]);
                                if (calculation.apply_late && day.late_minutes) {
                                    const formula = node("p", day.delay_minutes + " − " + day.allowance_minutes + " = " + day.late_minutes + "; " +
                                        day.late_minutes + " ÷ 60 × ");
                                    formula.dir = "ltr";
                                    formula.append(node("bdi", money(day.hourly_rate, full.currency)), node("span", " = "),
                                        node("bdi", money(day.late_deduction, full.currency)));
                                    explanation.append(formula);
                                }
                                if (!calculation.apply_late) explanation.append(node("p", __("Lateness is informational; no additional deduction is applied.")));
                            }
                            detail.append(explanation);
                        });
                    }
                } catch (_) { loaded = false; fail(); }
            });
            target.append(detail);
        });
        byId("slip-previous").disabled = slipOffset === 0; byId("slip-next").disabled = !data.has_more;
    }
    document.querySelectorAll("[data-section]").forEach((button) => button.addEventListener("click", () => {
        document.querySelectorAll("[data-section]").forEach((other) => {
            const active = other === button;
            other.setAttribute("aria-pressed", String(active)); byId("my-work-" + other.dataset.section).hidden = !active;
        });
    }));
    byId("my-work-dates").addEventListener("submit", (event) => { event.preventDefault(); workOffset = 0; loadWork().catch(fail); });
    byId("work-previous").onclick = () => { workOffset = Math.max(0, workOffset - 20); loadWork().catch(fail); };
    byId("work-next").onclick = () => { workOffset += 20; loadWork().catch(fail); };
    byId("slip-previous").onclick = () => { slipOffset = Math.max(0, slipOffset - 20); loadSlips().catch(fail); };
    byId("slip-next").onclick = () => { slipOffset += 20; loadSlips().catch(fail); };
    (async () => {
        try {
            const p = await api("get_profile");
            byId("my-work-name").textContent = p.employee_name;
            const genders = {Male: __("Male"), Female: __("Female")};
            list(byId("my-work-details"), [[__("Employee Name"), p.employee_name], [__("Company"), p.company],
                [__("Designation"), p.designation], [__("Login Email"), p.login_email], [__("Mobile"), p.cell_number],
                [__("Current Address"), p.current_address], [__("Gender"), genders[p.gender] || p.gender],
                [__("Date of Birth"), p.date_of_birth], [__("Date of Joining"), p.date_of_joining], [__("Default Shift"), p.default_shift]]);
            const types = {Hourly: __("Hourly"), Daily: __("Daily"), Monthly: __("Monthly")};
            if (p.custom_site_pay_type) list(byId("my-work-rate"), [[__("Pay Type"), types[p.custom_site_pay_type]],
                [__("Base Rate"), money(p.custom_site_base_rate, p.currency)], [__("Overtime Multiplier"), p.custom_site_overtime_multiplier]]);
            else byId("my-work-rate").append(node("p", __("Your employer has not configured your pay settings yet.")));
            if (p.custom_site_pay_type === "Monthly") list(byId("my-work-rate"), [[__("Normal Days per Month"), p.custom_site_normal_days || "—"]]);
            const earned = await api("get_earned_totals");
            if (earned.length) list(byId("my-work-earned"), earned.map((row) => [__("Finalized net earnings"), money(row.net_earned, row.currency)]));
            else byId("my-work-earned").append(node("p", __("No finalized earnings are available yet.")));
            const payments = await api("get_site_payment_totals");
            byId("my-work-earned").append(node("h3", __("Site salary payments")));
            payments.forEach((row) => list(byId("my-work-earned"), [[__("Salary paid"), money(row.salary_paid, row.currency)],
                [__("Advances applied"), money(row.advances_applied, row.currency)],
                [__("Remaining salary balance"), money(row.balance, row.currency)],
                [__("Available salary advances"), money(row.available_advances, row.currency)]]));
            if (!p.assigned_sites.length) byId("my-work-sites").append(node("p", __("No assigned sites.")));
            p.assigned_sites.forEach((site) => byId("my-work-sites").append(node("p", site.project_name || site.name)));
            if (!p.certificates.length) byId("my-work-certificates").append(node("p", __("No worker certificates recorded.")));
            p.certificates.forEach((cert) => list(byId("my-work-certificates"), [[__("Certificate Name"), cert.certificate_name],
                [__("Issue Date"), cert.issue_date], [__("Expiry Date"), cert.expiry_date]]));
            await Promise.all([loadWork(), loadSlips()]);
            byId("my-work-message").textContent = "";
        } catch (_) { fail(); }
    })();
});
