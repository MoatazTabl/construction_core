// Keep upstream employee indicators and filters while adding the employer's setup queue.
{
    const settings = frappe.listview_settings.Employee || (frappe.listview_settings.Employee = {});
    const onload = settings.onload;
    settings.onload = function (listview) {
        onload?.call(this, listview);
        listview.page.add_inner_button(__("Needs setup"), () => {
            listview.filter_area.add([["Employee", "custom_site_needs_setup", "=", 1]]);
        });
    };
}
