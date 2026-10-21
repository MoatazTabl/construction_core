"""Project-owned location and private, replaceable attendance QR posters."""

import base64
import hashlib
import io
import json
import math
import re
import secrets

import frappe
from frappe import _
from frappe.utils import get_url
from frappe.utils.pdf import get_pdf
from werkzeug.wrappers import Response

from construction_core.printing import company_print_branding


def get_site_coordinates(doc):
    """Read the single site point; GeoJSON stores longitude before latitude."""
    value = doc.get("custom_site_location")
    if value in (None, ""):
        return None
    try:
        data = json.loads(value) if isinstance(value, str) else value
        features = data["features"]
        if data["type"] != "FeatureCollection" or not isinstance(features, list):
            raise ValueError
        if not features:
            return None
        if len(features) != 1:
            raise ValueError
        feature = features[0]
        geometry = feature["geometry"]
        coordinates = geometry["coordinates"]
        if feature["type"] != "Feature" or geometry["type"] != "Point" or len(coordinates) != 2:
            raise ValueError
        longitude, latitude = coordinates
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v)
               for v in coordinates):
            raise ValueError
        if not -180 <= longitude <= 180 or not -90 <= latitude <= 90:
            raise ValueError
        return latitude, longitude
    except (ValueError, TypeError, KeyError, IndexError, OverflowError):
        frappe.throw(_("Choose one site location on the map."))


def validate_site_location(doc, method=None):
    """Keep location optional for existing projects, but validate any configured point."""
    point = get_site_coordinates(doc)
    if point is None:
        doc.custom_site_location = ""
    else:
        latitude, longitude = point
        # Store only the pin: arbitrary GeoJSON properties can change Leaflet's rendering.
        doc.custom_site_location = json.dumps({"type": "FeatureCollection", "features": [{
            "type": "Feature", "properties": {},
            "geometry": {"type": "Point", "coordinates": [longitude, latitude]},
        }]})
    radius = doc.get("custom_attendance_radius")
    if radius in (None, ""):
        doc.custom_attendance_radius = 100
        return
    try:
        number = float(radius)
        if isinstance(radius, bool) or not math.isfinite(number) or number <= 0 or not number.is_integer():
            raise ValueError
    except (ValueError, TypeError, OverflowError):
        frappe.throw(_("Attendance radius must be a positive whole number of meters."))


def protect_attendance_company(doc, method=None):
    """Project read access also governs visits; keep historical workers in their original company."""
    previous = doc.get_doc_before_save()
    if previous and previous.company != doc.company and frappe.db.get_value(
        "Site Work Session", {"project": doc.name}, "name", for_update=True,
    ):
        frappe.throw(_("A project with recorded attendance cannot change company. Create a new project instead."))


def _project_for_qr(project, *, lock=False, replace=False):
    doc = frappe.get_doc("Project", project, for_update=lock)
    doc.check_permission("read")
    doc.check_permission("print")
    if replace:
        doc.check_permission("write")
        if not _can_replace(doc):
            frappe.throw(_("Only an authorized manager can replace the site QR code."), frappe.PermissionError)
    validate_site_location(doc)
    if get_site_coordinates(doc) is None:
        frappe.throw(_("Save a site location before opening its QR code."))
    return doc


def _can_replace(doc):
    manager = frappe.session.user == "Administrator" or bool(
        {"System Manager", "Projects Manager", "HR Manager"}.intersection(frappe.get_roles())
    )
    return manager and bool(frappe.has_permission("Project", "write", doc=doc))


def resolve_site_token(token):
    """Resolve a QR for attendance without granting access to the full Project API."""
    if isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        project = frappe.db.get_value("Site Attendance QR", {
            "token_hash": hashlib.sha256(token.encode()).hexdigest(),
        }, "project")
        if project:
            return frappe.get_doc("Project", project)
    frappe.throw(_("This site QR code is invalid or has been replaced."))


def _credential(doc, *, create=False, replace=False):
    """The caller holds the Project row lock for every credential mutation."""
    name = frappe.db.get_value("Site Attendance QR", {"project": doc.name}, "name")
    if name and not replace:
        return frappe.get_doc("Site Attendance QR", name).get_password("token")
    if not create:
        frappe.throw(_("Open Site QR once before printing or downloading it."))
    credential = frappe.get_doc("Site Attendance QR", name) if name else frappe.new_doc("Site Attendance QR")
    token = secrets.token_urlsafe(32)
    credential.project = doc.name
    credential.token = token
    credential.token_hash = hashlib.sha256(token.encode()).hexdigest()
    previous = frappe.flags.get("site_qr_write")
    try:
        frappe.flags.site_qr_write = True
        credential.save(ignore_permissions=True)
    finally:
        frappe.flags.site_qr_write = previous
    return token


def _qr_svg(url):
    import pyqrcode

    stream = io.BytesIO()
    pyqrcode.create(url).svg(stream, scale=8, quiet_zone=4)
    return stream.getvalue()


def _qr_data(doc, token):
    url = get_url("/site-attendance?site=" + token)
    svg = _qr_svg(url)
    return {
        "url": url,
        "qr_image": "data:image/svg+xml;base64," + base64.b64encode(svg).decode(),
        "can_replace": _can_replace(doc),
    }


@frappe.whitelist(methods=["POST"])
def get_site_qr(project):
    """Create once under a Project lock; existing posters keep the same URL."""
    doc = _project_for_qr(project, lock=True)
    return _qr_data(doc, _credential(doc, create=True))


@frappe.whitelist(methods=["POST"])
def replace_site_qr(project):
    """Invalidate the old printed token without changing any attendance history."""
    doc = _project_for_qr(project, lock=True, replace=True)
    return _qr_data(doc, _credential(doc, create=True, replace=True))


def _poster(doc, token, *, pdf=False):
    return frappe.render_template("templates/print_formats/site_qr.html", {
        "project": doc,
        "brand": company_print_branding(doc.company),
        "qr_image": _qr_data(doc, token)["qr_image"],
        "pdf": pdf,
    })


@frappe.whitelist(methods=["GET"])
def print_site_qr(project):
    """Render a print-ready poster without generating or replacing credentials."""
    doc = _project_for_qr(project)
    return Response(_poster(doc, _credential(doc)), mimetype="text/html",
                    headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})


@frappe.whitelist(methods=["GET"])
def download_site_qr(project, format="pdf"):
    """Download the existing QR as a full A4 PDF poster or a scalable SVG."""
    if format not in ("pdf", "svg"):
        frappe.throw(_("Choose PDF or SVG for the QR download."))
    doc = _project_for_qr(project)
    token = _credential(doc)
    if format == "svg":
        content = _qr_svg(get_url("/site-attendance?site=" + token))
        mimetype = "image/svg+xml"
    else:
        content = get_pdf(_poster(doc, token, pdf=True), options={
            "page-size": "A4", "orientation": "Portrait", "margin-top": "12mm",
            "margin-right": "12mm", "margin-bottom": "12mm", "margin-left": "12mm",
        })
        mimetype = "application/pdf"
    response = Response(content, mimetype=mimetype, headers={"Cache-Control": "no-store"})
    response.headers.set("Content-Disposition", "attachment", filename="site-qr." + format)
    return response
