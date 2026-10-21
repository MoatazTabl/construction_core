frappe.query_reports["Project Cost Detail"] = {
    filters: [
        { fieldname: "project", label: __("Project"), fieldtype: "Link", options: "Project", reqd: 1 },
        { fieldname: "from_date", label: __("From Date"), fieldtype: "Date" },
        { fieldname: "to_date", label: __("To Date"), fieldtype: "Date" },
        { fieldname: "cost_type", label: __("Cost Type"), fieldtype: "Select", options: "\nMaterials\nExpenses" },
    ],
};
