frappe.pages["general-attendance"].on_page_load = function (wrapper) {
    const page = frappe.ui.make_app_page({parent: wrapper, title: __("General Attendance"), single_column: true});
    frappe.require("/assets/construction_core/js/attendance_management.js").then(() => {
        construction_attendance.mount($(page.body), {page});
    });
};
