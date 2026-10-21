import json
from pathlib import Path

import frappe
from frappe import N_
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.model.dynamic_links import get_dynamic_links
from frappe.model.rename_doc import get_link_fields
from frappe.utils.backups import BackupGenerator

PATCH = "construction_core.patches.simplify_construction_units"
CONSTRUCTION_UNITS = {
    "Nos", "Bag", "Roll", "Box", "Pair", "Set", "Meter", "Centimeter", "Millimeter",
    "Square Meter", "Cubic Meter", "Kg", "Tonne", "Litre", "Hour", "Day", "Week",
}


def setup_unit_labels():
    labels = {
        "uom_name": N_("Unit Name"),
        "must_be_whole_number": N_("Whole numbers only"),
        "uom_tab": N_("Units"),
        "uom_conversion_details_column": N_("Unit Conversions"),
    }
    for doctype in (
        "UOM", "Item", "Item Price", "UOM Conversion Detail", "Project Allowed Item",
        "Purchase Order Item", "Purchase Invoice Item",
    ):
        for field in frappe.get_meta(doctype).fields:
            if not field.label:
                continue
            label = labels.get(field.fieldname, field.label.replace("UOM", "Unit"))
            label = label.replace("Unit of Measure", "Unit")
            if label != field.label:
                make_property_setter(doctype, field.fieldname, "label", label, "Data")

    for fieldname in ("common_code", "category"):
        for property, value in (("hidden", 1), ("in_list_view", 0), ("in_standard_filter", 0)):
            make_property_setter("UOM", fieldname, property, value, "Check")


def get_unit_usage():
    """Inspect all installed Link/Dynamic Link fields and defaults, without docstatus filtering."""
    usage = []
    units = set(frappe.get_all("UOM", pluck="name"))
    fields = {(field.parent, field.fieldname) for field in get_link_fields("UOM")}
    dynamic_fields = {(field.parent, field.fieldname): field.options for field in get_dynamic_links()}
    fields.update(dynamic_fields)
    for doctype, fieldname in sorted(fields):
        # The conversion library references nearly every unit, independently of business usage.
        if doctype == "UOM Conversion Factor":
            continue
        meta = frappe.get_meta(doctype)
        field = meta.get_field(fieldname)
        if meta.is_virtual or field.is_virtual:
            continue
        dynamic_type = dynamic_fields.get((doctype, fieldname))
        if field.default in units and (
            not dynamic_type or meta.get_field(dynamic_type).default == "UOM"
        ):
            usage.append({"doctype": doctype, "field": fieldname + ":default", "units": [field.default]})
        if meta.issingle:
            if dynamic_type and frappe.db.get_single_value(doctype, dynamic_type) != "UOM":
                continue
            values = [frappe.db.get_single_value(doctype, fieldname)]
        else:
            filters = {dynamic_type: "UOM"} if dynamic_type else {}
            values = frappe.get_all(doctype, filters=filters, pluck=fieldname, distinct=True)
        values = sorted({value for value in values if value})
        if values:
            usage.append({"doctype": doctype, "field": fieldname, "units": values})

    unit_fields = {fieldname for _, fieldname in fields}
    for default in frappe.get_all(
        "DefaultValue", filters={"defvalue": ["in", sorted(units)]}, fields=["defkey", "defvalue"],
    ):
        if default.defkey in unit_fields or "uom" in default.defkey.lower() or "unit" in default.defkey.lower():
            usage.append({"doctype": "DefaultValue", "field": default.defkey, "units": [default.defvalue]})
    config_units = {
        value for key, value in frappe.conf.items()
        if ("uom" in key.lower() or "unit" in key.lower()) and isinstance(value, str) and value in units
    }
    if config_units:
        usage.append({"doctype": "Site Config", "field": "defaults", "units": sorted(config_units)})
    return usage


def cleanup_units():
    if frappe.db.exists("Patch Log", {"patch": PATCH, "skipped": 0}):
        return

    backup_dir = Path(frappe.get_site_path(
        "private", "backups", "construction-units-" + frappe.utils.now_datetime().strftime("%Y%m%d-%H%M%S-%f")
    )).resolve()
    backup_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    backup_dir.chmod(0o700)
    backup = BackupGenerator(
        frappe.conf.db_name, frappe.conf.db_user or frappe.conf.db_name, frappe.conf.db_password,
        db_socket=frappe.conf.db_socket, db_host=frappe.conf.db_host, db_port=frappe.conf.db_port,
        db_type=frappe.conf.db_type, backup_path=str(backup_dir), ignore_conf=True, compress_files=True,
    )
    backup.get_backup(ignore_files=False, force=True)
    backup_paths = [
        backup.backup_path_db, backup.backup_path_conf,
        backup.backup_path_files, backup.backup_path_private_files,
    ]
    if backup.partial or not all(Path(path).is_file() and Path(path).stat().st_size for path in backup_paths):
        frappe.throw("A complete site backup is required before simplifying units.")
    usage = get_unit_usage()
    protected = {unit for reference in usage for unit in reference["units"]}
    before = frappe.get_all("UOM", fields=["name", "enabled"], order_by="name")
    keep = CONSTRUCTION_UNITS | protected
    changes = [
        {"name": unit.name, "before": unit.enabled, "after": int(unit.name in keep)}
        for unit in before if unit.enabled != int(unit.name in keep)
    ]
    created = sorted({"Bag", "Roll"} - {unit.name for unit in before})
    journal = {
        "site": frappe.local.site, "patch": PATCH, "backups": backup_paths,
        "references": usage, "enabled_changes": changes, "created_units": created,
    }
    journal_path = backup_dir / "unit-changes.json"
    journal_path.write_text(json.dumps(journal, indent=2) + "\n")
    journal_path.chmod(0o600)

    for name in created:
        frappe.get_doc({"doctype": "UOM", "uom_name": name, "enabled": 1, "must_be_whole_number": 0}).insert(
            ignore_permissions=True
        )
    for change in changes:
        frappe.db.set_value("UOM", change["name"], "enabled", change["after"])
    frappe.clear_cache(doctype="UOM")
    print(f"Construction units: {len(changes)} enablement changes; backup and reversal journal: {backup_dir}")


def install_units():
    from frappe.modules.patch_handler import run_single

    run_single(PATCH)
