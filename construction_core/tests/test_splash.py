from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from construction_core.branding import update_website_context


class TestConstructionSplash(TestCase):
    def test_construction_splash_is_set_before_rendering(self):
        for path in (
            "/desk/construction-management",
            "/desk/construction-management/",
            "/desk/construction-core",
            "/desk/construction-core/project",
            "/desk/construction-core/print/Project/SITE-1",
        ):
            with self.subTest(path=path), patch("frappe.request", SimpleNamespace(path=path)):
                context = {"splash_image": "/erpnext.svg"}
                update_website_context(context)
                self.assertEqual(context["splash_image"], "/assets/construction_core/images/malek-icon.webp")

    def test_other_pages_and_background_rendering_keep_existing_branding(self):
        for path in ("/desk", "/desk/accounts/project", "/login", "/desk/construction-core-other", None):
            request = SimpleNamespace(path=path) if path else None
            with self.subTest(path=path), patch("frappe.request", request):
                context = {"splash_image": "/custom.svg", "favicon": "/site.svg"}
                update_website_context(context)
                self.assertEqual(context, {"splash_image": "/custom.svg", "favicon": "/site.svg"})
