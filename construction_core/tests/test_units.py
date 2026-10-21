import json
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import units


class TestUnitUsage(TestCase):
    def test_custom_single_dynamic_and_default_references_are_protected(self):
        links = [
            frappe._dict(parent=doctype, fieldname=fieldname)
            for doctype, fieldname in (
                ("Item", "stock_uom"), ("Custom Child", "custom_unit"),
                ("Settings", "unit"), ("UOM Conversion Factor", "from_uom"),
            )
        ]
        dynamic = [
            frappe._dict(parent="Custom Reference", fieldname="document", options="document_type"),
            frappe._dict(parent="Dynamic Settings", fieldname="document", options="document_type"),
        ]
        db = Mock()
        db.get_single_value.side_effect = lambda dt, field: {
            ("Settings", "unit"): "Yard", ("Dynamic Settings", "document_type"): "UOM",
            ("Dynamic Settings", "document"): "Inch",
        }[dt, field]

        def get_meta(doctype):
            meta = Mock(issingle=doctype in ("Settings", "Dynamic Settings"), is_virtual=False)
            meta.get_field.return_value = frappe._dict(
                default="Gram" if doctype == "Custom Child" else None, is_virtual=False,
            )
            return meta

        def get_all(doctype, **kwargs):
            return {
                "UOM": ["Nos", "Foot", "Acre", "Yard", "Gram", "Minute", "Hour", "Inch", "Link"],
                "Item": ["Nos"], "Custom Child": ["Foot"], "Custom Reference": ["Acre"],
                "DefaultValue": [
                    frappe._dict(defkey="default_uom", defvalue="Hour"),
                    frappe._dict(defkey="unrelated", defvalue="Link"),
                ],
            }[doctype]

        with (
            patch.object(units, "get_link_fields", return_value=links),
            patch.object(units, "get_dynamic_links", return_value=dynamic),
            patch.object(frappe, "get_meta", side_effect=get_meta),
            patch.object(frappe, "get_all", side_effect=get_all) as query,
            patch.object(frappe, "db", db),
            patch.object(frappe, "conf", {"default_unit": "Minute"}),
        ):
            usage = units.get_unit_usage()
        protected = {unit for reference in usage for unit in reference["units"]}
        self.assertEqual(protected, {"Nos", "Foot", "Acre", "Yard", "Gram", "Minute", "Hour", "Inch"})
        # No parent/docstatus filter: submitted and cancelled child rows are included too.
        query.assert_any_call("Custom Child", filters={}, pluck="custom_unit", distinct=True)
        query.assert_any_call(
            "Custom Reference", filters={"document_type": "UOM"}, pluck="document", distinct=True,
        )
        self.assertFalse(any(call.args[0] == "UOM Conversion Factor" for call in query.call_args_list))


class TestUnitCleanup(TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name)
        self.db = Mock()
        self.db.exists.return_value = False
        self.backup = Mock(partial=False)
        for attribute in ("backup_path_db", "backup_path_conf", "backup_path_files", "backup_path_private_files"):
            path = self.path / attribute
            setattr(self.backup, attribute, str(path))

        def backup(**kwargs):
            for path in self.path.iterdir():
                path.unlink()
            for attribute in ("backup_path_db", "backup_path_conf", "backup_path_files", "backup_path_private_files"):
                Path(getattr(self.backup, attribute)).write_text("backup")

        self.backup.get_backup.side_effect = backup
        patches = [
            patch.object(frappe, "db", self.db),
            patch.object(frappe, "conf", frappe._dict()),
            patch.object(frappe, "local", frappe._dict(site="test.localhost")),
            patch.object(frappe, "get_site_path", return_value=str(self.path)),
            patch.object(frappe.utils, "now_datetime", return_value=datetime(2026, 10, 21)),
            patch.object(frappe, "clear_cache"),
            patch.object(units, "BackupGenerator", return_value=self.backup),
            patch.object(units, "get_unit_usage", return_value=[{"units": ["Foot"]}]),
            patch.object(frappe, "get_all", return_value=[
                frappe._dict(name=name, enabled=enabled)
                for name, enabled in (("Nos", 1), ("Meter", 0), ("Foot", 0), ("Kelvin", 1), ("Gram", 0))
            ]),
            patch.object(frappe, "get_doc"),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def test_keeps_used_units_and_writes_reversal_journal_before_changes(self):
        def check_journal(*args):
            self.assertTrue((self.path / "unit-changes.json").is_file())

        self.db.set_value.side_effect = check_journal
        units.cleanup_units()
        changes = json.loads((self.path / "unit-changes.json").read_text())
        self.assertEqual(changes["created_units"], ["Bag", "Roll"])
        self.assertEqual(changes["enabled_changes"], [
            {"name": "Meter", "before": 0, "after": 1},
            {"name": "Foot", "before": 0, "after": 1},
            {"name": "Kelvin", "before": 1, "after": 0},
        ])
        self.assertEqual((self.path / "unit-changes.json").stat().st_mode & 0o777, 0o600)
        for call in frappe.get_doc.call_args_list:
            self.assertEqual(call.args[0]["must_be_whole_number"], 0)
        self.assertEqual(self.db.set_value.call_count, 3)

    def test_backup_failure_leaves_units_untouched(self):
        self.backup.get_backup.side_effect = RuntimeError("Backup failed")
        with self.assertRaisesRegex(RuntimeError, "Backup failed"):
            units.cleanup_units()
        self.db.set_value.assert_not_called()
        frappe.get_doc.assert_not_called()

    def test_incomplete_backup_leaves_units_untouched(self):
        self.backup.get_backup.side_effect = None
        with patch.object(frappe, "throw", side_effect=frappe.ValidationError):
            with self.assertRaises(frappe.ValidationError):
                units.cleanup_units()
        self.db.set_value.assert_not_called()
        frappe.get_doc.assert_not_called()

    def test_completed_cleanup_preserves_administrator_choices(self):
        self.db.exists.return_value = "completed-patch"
        units.cleanup_units()
        self.backup.get_backup.assert_not_called()
        self.db.set_value.assert_not_called()
        frappe.get_doc.assert_not_called()
