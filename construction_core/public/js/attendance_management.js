frappe.provide("construction_attendance");

construction_attendance.mount = function (parent, {project = null, page = null} = {}) {
    const root = $("<section class='p-3'>").appendTo(parent);
    const toolbar = $("<div class='d-flex flex-wrap mb-3' style='gap:8px'>").appendTo(root);
    const heading = $("<p class='text-muted mb-3' role='status'>").appendTo(root);
    const filters = $("<div class='row'>").appendTo(root);
    const table = $("<div class='table-responsive'>").appendTo(root);
    const paging = $("<div class='d-flex align-items-center mt-3' style='gap:12px'>").appendTo(root);
    const previous = $("<button class='btn btn-default btn-sm' type='button'>").text(__("Previous")).appendTo(paging);
    const count = $("<span class='text-muted small'>").appendTo(paging);
    const next = $("<button class='btn btn-default btn-sm' type='button'>").text(__("Next")).appendTo(paging);
    let offset = 0, generation = 0, rows = [], canManage = false;
    const controls = {};
    const selected = new Set();
    const sources = {QR: __("QR"), Transfer: __("Transfer"), "Employer Entry": __("Employer Entry")};
    const dateTime = (value) => value ? frappe.datetime.str_to_user(value) : "—";
    const api = async (method, args) => (await frappe.call({method: "construction_core.attendance_management." + method, args, type: "POST"})).message;
    const addFilter = (name, label, fieldtype, options, defaultValue) => {
        const holder = $("<div class='col-sm-6 col-lg-3'>").appendTo(filters);
        controls[name] = frappe.ui.form.make_control({parent: holder, render_input: true, df: {
            fieldname: name, label, fieldtype, options, default: defaultValue,
            onchange() { offset = 0; load(); },
        }});
        if (defaultValue !== undefined) controls[name].set_value(defaultValue);
    };
    addFilter("from_date", __("From Date"), "Date", null, frappe.datetime.get_today());
    addFilter("to_date", __("To Date"), "Date", null, frappe.datetime.get_today());
    if (!project) addFilter("project", __("Project"), "Link", "Project");
    addFilter("employee", __("Employee"), "Link", "Employee");
    controls.employee.get_query = () => ({query: "construction_core.attendance_management.search_employees", filters: {project: project || controls.project?.get_value() || null}});
    addFilter("open_only", __("Open visits only"), "Check", null, 0);
    addFilter("needs_review", __("Needs Employer Review"), "Check", null, 0);
    const refresh = $("<button class='btn btn-default btn-sm' type='button'>").text(__("Refresh")).appendTo(toolbar);
    const end = $("<button class='btn btn-default btn-sm' type='button' hidden>").text(__("End shift")).appendTo(toolbar);
    const missed = $("<button class='btn btn-default btn-sm' type='button' hidden>").text(__("Add missed attendance")).appendTo(toolbar);
    const link = (doctype, name, label) => $("<a>").attr("href", frappe.utils.get_form_link(doctype, name)).text(label || name);
    const badge = (text) => $("<span class='badge badge-secondary mr-1'>").text(text);
    function render(data) {
        rows = data.rows; canManage = data.can_manage;
        selected.clear();
        end.prop("hidden", !canManage).prop("disabled", true);
        missed.prop("hidden", !canManage);
        heading.text(__("Currently on site: {0} · Matching visits: {1}", [data.present_count, data.total]));
        table.empty();
        if (!rows.length) table.append($("<p class='text-muted'>").text(__("No attendance matches these filters.")));
        else {
            const grid = $("<table class='table table-bordered table-sm'>").appendTo(table);
            const header = $("<tr>").appendTo($("<thead>").appendTo(grid));
            const checkAll = $("<input type='checkbox'>").attr("aria-label", __("Select open visits"));
            if (canManage) $("<th scope='col'>").append(checkAll).appendTo(header);
            [__("Employee"), __("Project"), __("Check In"), __("Check Out"), __("Duration (hours)"), __("Status")].forEach((label) => $("<th scope='col'>").text(label).appendTo(header));
            const body = $("<tbody>").appendTo(grid);
            rows.forEach((row) => {
                const tr = $("<tr>").appendTo(body);
                if (canManage) {
                    const checkbox = $("<input type='checkbox'>").attr("aria-label", __("Select visit for {0}", [row.employee_name]));
                    checkbox.prop("disabled", !!row.check_out).on("change", () => {
                        checkbox.prop("checked") ? selected.add(row.name) : selected.delete(row.name);
                        end.prop("disabled", !selected.size);
                    });
                    $("<td>").append(checkbox).appendTo(tr);
                }
                $("<td>").append(link("Employee", row.employee, row.employee_name)).appendTo(tr);
                $("<td>").append(link("Project", row.project, row.project_name)).appendTo(tr);
                const arrival = $("<td>").text(dateTime(row.check_in)).appendTo(tr).append($("<small class='text-muted d-block'>").text(sources[row.check_in_source] || row.check_in_source));
                if (row.planned_start) arrival.append($("<small class='text-muted d-block'>").text(
                    __("Planned: {0}–{1} · {2} min allowance", [dateTime(row.planned_start), dateTime(row.planned_end), row.planned_grace_minutes])
                ));
                $("<td>").text(row.check_out ? dateTime(row.check_out) : __("Still checked in")).appendTo(tr).append($("<small class='text-muted d-block'>").text(sources[row.check_out_source] || ""));
                $("<td>").text(row.check_out ? format_number(row.duration_hours, null, 2) : "—").appendTo(tr);
                const status = $("<td>").appendTo(tr);
                if (row.check_out) status.append(badge(row.approved ? __("Approved") : __("Pending")));
                if (row.needs_review) status.append(badge(__("Needs Employer Review")));
                if (row.unassigned) status.append(badge(__("Not in assigned crew")));
                if (row.stale) status.append(badge(__("Open for over 12 hours")));
                if (!status.children().length) status.text(row.check_out ? __("Closed") : __("Open"));
                if (row.reason) status.append($("<small class='d-block text-muted'>").text(row.reason));
                if (canManage) $("<button type='button' class='btn btn-default btn-xs mt-1'>")
                    .text(__("Review workday")).on("click", () => construction_attendance.review(row.name, load)).appendTo(status);
            });
            checkAll.on("change", () => body.find("input[type=checkbox]:not(:disabled)").prop("checked", checkAll.prop("checked")).trigger("change"));
        }
        count.text(__("{0}–{1} of {2}", [data.total ? offset + 1 : 0, Math.min(offset + rows.length, data.total), data.total]));
        previous.prop("disabled", offset === 0); next.prop("disabled", offset + rows.length >= data.total);
    }
    async function load() {
        const mine = ++generation;
        heading.text(__("Loading attendance…"));
        const values = Object.fromEntries(Object.entries(controls).map(([key, control]) => [key, control.get_value()]));
        try {
            const data = await api("get_visits", {...values, project: project || values.project || null, start: offset, page_length: 20});
            if (mine === generation && root[0].isConnected) render(data);
        } catch (_) { if (mine === generation) heading.text(__("Attendance could not be loaded. Check your project access and retry.")); }
    }
    previous.on("click", () => { offset = Math.max(0, offset - 20); load(); });
    next.on("click", () => { offset += 20; load(); }); refresh.on("click", load);
    end.on("click", () => {
        if (!canManage || !selected.size) return;
        const ids = Array.from(selected);
        const dialog = new frappe.ui.Dialog({title: __("End shift"), fields: [
            {fieldname: "use_now", fieldtype: "Check", label: __("End now"), default: 1},
            {fieldname: "check_out", fieldtype: "Datetime", label: __("Actual finishing time"), depends_on: "eval:!doc.use_now", mandatory_depends_on: "eval:!doc.use_now"},
            {fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1},
        ], primary_action_label: __("Confirm checkout"), async primary_action(values) {
            dialog.disable_primary_action();
            try {
                await api("end_sessions", {sessions: JSON.stringify(ids), check_out: values.use_now ? null : values.check_out, reason: values.reason});
                dialog.hide(); load();
            } finally { dialog.enable_primary_action(); }
        }});
        dialog.show();
    });
    missed.on("click", () => {
        const fields = [
            {fieldname: "project", fieldtype: "Link", options: "Project", label: __("Project"), reqd: 1, default: project || controls.project?.get_value(), read_only: !!project},
            {fieldname: "employee", fieldtype: "Link", options: "Employee", label: __("Employee"), reqd: 1,
                get_query: () => ({query: "construction_core.attendance_management.search_employees", filters: {project: dialog.get_value("project"), active_only: 1}})},
            {fieldname: "check_in", fieldtype: "Datetime", label: __("Actual start"), reqd: 1},
            {fieldname: "check_out", fieldtype: "Datetime", label: __("Actual finish"), reqd: 1},
            {fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1},
        ];
        const requestId = frappe.utils.get_random(32);
        const dialog = new frappe.ui.Dialog({title: __("Add missed attendance"), fields, primary_action_label: __("Save attendance"), async primary_action(values) {
            dialog.disable_primary_action();
            try {
                await api("add_missed_attendance", {...values, request_id: requestId});
                dialog.hide(); load();
            } finally { dialog.enable_primary_action(); }
        }});
        dialog.show();
    });
    load();
    return {refresh: load};
};

construction_attendance.review = async function (session, refresh) {
    const api = async (method, args) => (await frappe.call({
        method: "construction_core.attendance_reviews." + method, args, type: "POST",
    })).message;
    let preview = await api("preview_workday", {session});
    const approved = !!preview.review;
    const requestId = frappe.utils.get_random(32);
    const hours = (seconds) => format_number(seconds / 3600, null, 2);
    const dialog = new frappe.ui.Dialog({title: __("Review workday"), size: "extra-large", fields: [
        {fieldname: "summary", fieldtype: "HTML"},
        {fieldname: "visits", fieldtype: "Table", label: __("Visits"), cannot_add_rows: true, cannot_delete_rows: true,
            in_place_edit: true, data: preview.visits, fields: [
                {fieldname: "session", fieldtype: "Data", hidden: 1},
                {fieldname: "project_name", fieldtype: "Data", label: __("Project"), read_only: 1, in_list_view: 1, columns: 2},
                {fieldname: "check_in", fieldtype: "Datetime", label: __("Check In"), read_only: 1, in_list_view: 1, columns: 2},
                {fieldname: "check_out", fieldtype: "Datetime", label: __("Check Out"), read_only: 1, in_list_view: 1, columns: 2},
                {fieldname: "unpaid_break_minutes", fieldtype: "Float", label: __("Unpaid break (minutes)"), read_only: approved, in_list_view: 1, columns: 2},
                {fieldname: "excluded_minutes", fieldtype: "Float", label: __("Excluded time (minutes)"), read_only: approved, in_list_view: 1, columns: 2},
                {fieldname: "exclusion_reason", fieldtype: "Small Text", label: __("Exclusion reason"), read_only: approved, in_list_view: 1, columns: 2},
            ]},
        {fieldname: "acknowledge_exceptions", fieldtype: "Check", label: __("Attendance exceptions acknowledged"), read_only: approved},
        {fieldname: "approve_overtime", fieldtype: "Check", label: __("Overtime approved"), read_only: approved,
            default: approved && preview.overtime_seconds > 0 ? 1 : 0},
        {fieldname: "reason", fieldtype: "Small Text", label: approved ? __("Reopening reason") : __("Review reason"),
            reqd: approved || preview.has_exceptions},
        {fieldname: "corrections", fieldtype: "HTML"},
    ], primary_action_label: approved ? __("Reopen workday") : __("Approve workday"), async primary_action(values) {
        dialog.disable_primary_action();
        try {
            if (approved) await api("reopen_workday", {review: preview.review, reason: values.reason});
            else await api("approve_workday", {session, fingerprint: preview.fingerprint, request_id: requestId,
                adjustments: JSON.stringify(values.visits), acknowledge_exceptions: values.acknowledge_exceptions,
                approve_overtime: values.approve_overtime, reason: values.reason});
            dialog.hide(); refresh();
        } finally { dialog.enable_primary_action(); }
    }});
    const render = () => {
        dialog.fields_dict.summary.$wrapper.empty().append($("<p>").text(
            __("{0} · {1} · Regular: {2} h · Overtime: {3} h", [preview.employee, preview.work_date,
                hours(preview.regular_seconds), hours(preview.overtime_seconds)])));
        if (preview.has_open_visits) {
            dialog.fields_dict.summary.$wrapper.append($("<p class='text-warning'>").text(__("Close all visits before approving this workday.")));
            dialog.disable_primary_action();
        }
        if (preview.has_exceptions) dialog.fields_dict.summary.$wrapper.append($("<p class='text-warning'>").text(
            __("Review unassigned visits, employer entries, and setup flags before acknowledging exceptions.")));
        preview.visits.forEach((visit) => {
            const flags = [];
            if (visit.unassigned) flags.push(__("Not in assigned crew"));
            if (visit.needs_review) flags.push(__("Needs Employer Review"));
            if ([visit.check_in_source, visit.check_out_source].includes("Employer Entry")) flags.push(__("Employer Entry"));
            if (visit.attendance_reason) flags.push(visit.attendance_reason);
            if (flags.length) dialog.fields_dict.summary.$wrapper.append($("<p class='text-muted small'>").text(
                (visit.project_name || visit.project) + ": " + flags.join(" · ")));
        });
    };
    if (!approved) {
        dialog.set_secondary_action_label(__("Recalculate"));
        dialog.set_secondary_action(async () => {
            const values = dialog.get_values(true);
            if (!values) return;
            preview = await api("preview_workday", {session, adjustments: JSON.stringify(values.visits)});
            dialog.fields_dict.visits.df.data = preview.visits;
            dialog.fields_dict.visits.grid.refresh(); render();
        });
    }
    preview.visits.filter((visit) => visit.check_out).forEach((visit) => {
        $("<button type='button' class='btn btn-default btn-sm mr-2 mb-2'>").text(__("Correct visit at {0}", [visit.project_name || visit.project]))
            .on("click", () => frappe.prompt([
                {fieldname: "check_in", fieldtype: "Datetime", label: __("Actual start"), default: visit.check_in, reqd: 1},
                {fieldname: "check_out", fieldtype: "Datetime", label: __("Actual finish"), default: visit.check_out, reqd: 1},
                {fieldname: "reason", fieldtype: "Small Text", label: __("Reason"), reqd: 1},
            ], async (values) => {
                await api("correct_visit", {session: visit.session, ...values}); dialog.hide(); refresh();
            }, __("Correct attendance"), __("Save attendance"))).appendTo(dialog.fields_dict.corrections.$wrapper);
    });
    dialog.show(); render();
};
