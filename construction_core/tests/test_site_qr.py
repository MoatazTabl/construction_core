import hashlib
import json
from unittest import TestCase
from unittest.mock import Mock, patch

import frappe

from construction_core import site_qr


def point(longitude=12.5, latitude=41.9):
    return {"type": "FeatureCollection", "features": [{
        "type": "Feature", "properties": {},
        "geometry": {"type": "Point", "coordinates": [longitude, latitude]},
    }]}


class TestSiteQR(TestCase):
    def setUp(self):
        self.project = frappe._dict(name="PROJ-1", project_name="Site One", company="Company A",
                                    custom_site_location=json.dumps(point()), custom_attendance_radius=100,
                                    check_permission=Mock())
        self.token = "a" * 43
        self.credential = Mock()
        self.credential.get_password.return_value = self.token
        self.db = Mock()
        self.db.get_value.return_value = None
        self.flags = frappe._dict(site_qr_write="previous")

        def get_doc(doctype, name, **kwargs):
            return self.project if doctype == "Project" else self.credential

        def throw(message, exc=frappe.ValidationError):
            raise exc(message)

        patches = [
            patch.object(frappe, "db", self.db),
            patch.object(frappe, "flags", self.flags),
            patch.object(frappe, "session", frappe._dict(user="manager@example.com")),
            patch.object(frappe, "get_doc", side_effect=get_doc),
            patch.object(frappe, "new_doc", return_value=self.credential),
            patch.object(frappe, "get_roles", return_value=["Projects Manager"]),
            patch.object(frappe, "has_permission", return_value=True),
            patch.object(frappe, "throw", side_effect=throw),
            patch.object(site_qr, "_", side_effect=lambda message: message),
            patch.object(site_qr, "get_url", side_effect=lambda path: "https://example.com" + path),
        ]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def test_location_optional_and_valid_coordinates_include_zero(self):
        self.project.custom_site_location = None
        self.project.custom_attendance_radius = None
        site_qr.validate_site_location(self.project)
        self.assertEqual(self.project.custom_attendance_radius, 100)
        self.assertIsNone(site_qr.get_site_coordinates(self.project))
        for longitude, latitude in [(0, 0), (180, 90), (-180, -90)]:
            self.project.custom_site_location = json.dumps(point(longitude, latitude))
            site_qr.validate_site_location(self.project)
            self.assertEqual(site_qr.get_site_coordinates(self.project), (latitude, longitude))

    def test_location_rejects_bad_json_multiple_points_shapes_and_nonfinite_values(self):
        multiple = point()
        multiple["features"].append(point()["features"][0])
        polygon = point()
        polygon["features"][0]["geometry"]["type"] = "Polygon"
        invalid = ["broken", "null", "[]", {}, multiple, polygon,
                   point(181, 0), point(0, -91), point(float("nan"), 0),
                   point(float("inf"), 0), point(True, 0), point("12", 0)]
        for value in invalid:
            with self.subTest(value=value):
                self.project.custom_site_location = json.dumps(value) if not isinstance(value, str) else value
                with self.assertRaises(frappe.ValidationError):
                    site_qr.validate_site_location(self.project)

    def test_radius_rejects_nonpositive_fractional_and_nonfinite_values(self):
        for value in [0, -1, 0.5, "nan", "inf", "bad", True]:
            with self.subTest(value=value):
                self.project.custom_attendance_radius = value
                with self.assertRaises(frappe.ValidationError):
                    site_qr.validate_site_location(self.project)

    def test_deleting_map_pin_saves_an_empty_optional_location(self):
        self.project.custom_site_location = json.dumps({"type": "FeatureCollection", "features": []})
        self.assertIsNone(site_qr.get_site_coordinates(self.project))
        site_qr.validate_site_location(self.project)
        self.assertEqual(self.project.custom_site_location, "")

    def test_saved_point_properties_are_canonical_for_leaflet(self):
        for properties in [None, {"point_type": "circle", "radius": 500}, "invalid"]:
            with self.subTest(properties=properties):
                data = point()
                data["features"][0]["properties"] = properties
                data["features"][0]["unexpected"] = "discard"
                self.project.custom_site_location = json.dumps(data)
                site_qr.validate_site_location(self.project)
                self.assertEqual(json.loads(self.project.custom_site_location), point())

    def test_empty_malformed_values_are_not_treated_as_a_cleared_map(self):
        for value in [{}, [], False, 0, {"type": "Point", "features": []},
                      {"type": "FeatureCollection", "features": None}]:
            with self.subTest(value=value):
                self.project.custom_site_location = value
                with self.assertRaises(frappe.ValidationError):
                    site_qr.validate_site_location(self.project)

    def test_create_locks_project_and_stores_hash_separately_from_password(self):
        with patch.object(site_qr.secrets, "token_urlsafe", return_value=self.token):
            result = site_qr.get_site_qr("PROJ-1")
        frappe.get_doc.assert_any_call("Project", "PROJ-1", for_update=True)
        self.project.check_permission.assert_any_call("read")
        self.project.check_permission.assert_any_call("print")
        self.assertEqual(self.credential.project, "PROJ-1")
        self.assertEqual(self.credential.token, self.token)
        self.assertEqual(self.credential.token_hash, hashlib.sha256(self.token.encode()).hexdigest())
        self.credential.save.assert_called_once_with(ignore_permissions=True)
        self.assertEqual(self.flags.site_qr_write, "previous")
        self.assertEqual(result["url"], "https://example.com/site-attendance?site=" + self.token)
        self.assertTrue(result["qr_image"].startswith("data:image/svg+xml;base64,"))

    def test_existing_qr_is_stable_and_download_missing_qr_never_creates(self):
        self.db.get_value.return_value = "PROJ-1"
        site_qr.get_site_qr("PROJ-1")
        self.credential.save.assert_not_called()
        self.db.get_value.return_value = None
        for action in [site_qr.print_site_qr, site_qr.download_site_qr]:
            with self.assertRaisesRegex(frappe.ValidationError, "Open Site QR"):
                action("PROJ-1")
        frappe.new_doc.assert_not_called()

    def test_permission_failure_prevents_credential_access_or_creation(self):
        self.project.check_permission.side_effect = frappe.PermissionError
        with self.assertRaises(frappe.PermissionError):
            site_qr.get_site_qr("PROJ-1")
        self.db.get_value.assert_not_called()
        frappe.new_doc.assert_not_called()

    def test_replace_requires_manager_and_write_and_restores_internal_flag_on_failure(self):
        frappe.get_roles.return_value = ["Projects User"]
        with self.assertRaises(frappe.PermissionError):
            site_qr.replace_site_qr("PROJ-1")
        self.credential.save.assert_not_called()
        frappe.get_roles.return_value = ["Projects Manager"]
        self.credential.save.side_effect = RuntimeError("save failed")
        with self.assertRaisesRegex(RuntimeError, "save failed"):
            site_qr.replace_site_qr("PROJ-1")
        self.project.check_permission.assert_any_call("write")
        self.assertEqual(self.flags.site_qr_write, "previous")

    def test_token_resolution_uses_hash_and_rejects_unknown_or_malformed_tokens(self):
        self.db.get_value.return_value = "PROJ-1"
        self.assertIs(site_qr.resolve_site_token(self.token), self.project)
        self.db.get_value.assert_called_with("Site Attendance QR", {
            "token_hash": hashlib.sha256(self.token.encode()).hexdigest(),
        }, "project")
        self.db.get_value.return_value = None
        for token in [None, "", "../project", "a" * 500, self.token]:
            with self.assertRaisesRegex(frappe.ValidationError, "invalid or has been replaced"):
                site_qr.resolve_site_token(token)

    def test_print_and_download_check_permissions_and_use_a4_without_mutation(self):
        self.db.get_value.return_value = "PROJ-1"
        with patch.object(site_qr, "_poster", return_value="<html>Poster</html>"), \
                patch.object(site_qr, "get_pdf", return_value=b"%PDF-test") as pdf:
            printed = site_qr.print_site_qr("PROJ-1")
            self.assertEqual(printed.mimetype, "text/html")
            self.assertEqual(printed.headers["Cache-Control"], "no-store")
            downloaded = site_qr.download_site_qr("PROJ-1")
            self.assertEqual(downloaded.data, b"%PDF-test")
            self.assertEqual(pdf.call_args.kwargs["options"]["page-size"], "A4")
            self.assertEqual(downloaded.mimetype, "application/pdf")
            svg = site_qr.download_site_qr("PROJ-1", "svg")
            self.assertEqual(svg.mimetype, "image/svg+xml")
            self.assertIn(b"<svg", svg.data)
        self.credential.save.assert_not_called()
        frappe.new_doc.assert_not_called()
        with self.assertRaises(frappe.ValidationError):
            site_qr.download_site_qr("PROJ-1", "html")

    def test_missing_location_blocks_qr_creation(self):
        self.project.custom_site_location = None
        with self.assertRaisesRegex(frappe.ValidationError, "Save a site location"):
            site_qr.get_site_qr("PROJ-1")
        self.credential.save.assert_not_called()
