frappe.query_reports["Project Cost Detail"] = {
    onload(report) {
        if (frappe.user.has_role(["HR Manager", "System Manager"])) {
            report.get_filter("cost_type").df.options = "\nMaterials\nExpenses\nLabor";
            report.get_filter("cost_type").refresh();
        }
    },
    async get_pdf_format(report, custom_format) {
        const { message } = await frappe.call({
            method: "construction_core.printing.get_project_print_branding",
            args: { project: report.get_filter_value("project") },
        });
        report.construction_print_branding = message;
        return custom_format;
    },
    filters: [
        { fieldname: "project", label: __("Project"), fieldtype: "Link", options: "Project", reqd: 1 },
        { fieldname: "from_date", label: __("From Date"), fieldtype: "Date" },
        { fieldname: "to_date", label: __("To Date"), fieldtype: "Date" },
        { fieldname: "cost_type", label: __("Cost Type"), fieldtype: "Select", options: "\nMaterials\nExpenses" },
    ],
};
