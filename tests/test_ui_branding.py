"""Suite branding helpers: pure logic, no Streamlit required."""
import inspect
import os
import re
import tempfile
import unittest
from pathlib import Path

from hunter_shared import ui
from hunter_shared.common import SUITE_APPS


class BrandTableTests(unittest.TestCase):
    def test_brand_covers_every_suite_app(self):
        self.assertEqual(set(ui.BRAND), {app for app, _port in SUITE_APPS})

    def test_slugs_and_accents_are_well_formed(self):
        for name, brand in ui.BRAND.items():
            self.assertEqual(brand["slug"], name.lower(), name)
            self.assertRegex(brand["accent"], r"^#[0-9a-f]{6}$", name)

    def test_suite_url(self):
        self.assertEqual(ui.SUITE_URL,
                         "https://github.com/feedphantom/HunterSuite")

    def test_brand_css_uses_the_tool_accent(self):
        for name, brand in ui.BRAND.items():
            css = ui.brand_css(name)
            self.assertIn(brand["accent"], css, name)
            self.assertIn(".hunter-eyebrow", css, name)
            self.assertIn(".hunter-footer", css, name)

    def test_brand_css_unknown_tool_falls_back(self):
        self.assertIn(ui.BRAND["HunterSuite"]["accent"],
                      ui.brand_css("NoSuchHunter"))


class BaseDirResolutionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        (self.base / "VERSION").write_text("9.9.9\n", encoding="utf-8")
        assets = self.base / "assets"
        assets.mkdir()
        (assets / "detectionhunter-icon.svg").write_text(
            "<svg/>", encoding="utf-8")

    def test_app_version_reads_base_dir_version(self):
        self.assertEqual(ui.app_version(self.base), "9.9.9")
        self.assertEqual(ui.app_version(str(self.base)), "9.9.9")

    def test_brand_icon_path_finds_asset_under_base_dir(self):
        path = ui.brand_icon_path("DetectionHunter", self.base)
        self.assertEqual(path,
                         self.base / "assets" / "detectionhunter-icon.svg")

    def test_missing_asset_and_unknown_tool_return_none(self):
        self.assertIsNone(ui.brand_icon_path("InfoHunter", self.base))
        self.assertIsNone(ui.brand_icon_path("NoSuchHunter", self.base))

    def test_missing_version_file_returns_empty(self):
        with tempfile.TemporaryDirectory() as empty:
            self.assertEqual(ui.app_version(empty), "")
            self.assertIsNone(ui.brand_icon_path("DetectionHunter", empty))

    def test_default_base_dir_is_the_working_directory(self):
        previous = os.getcwd()
        os.chdir(self.base)
        try:
            self.assertEqual(ui.app_version(), "9.9.9")
            self.assertIsNotNone(ui.brand_icon_path("DetectionHunter"))
        finally:
            os.chdir(previous)


class SignatureTests(unittest.TestCase):
    """The shim-facing signatures stay backwards compatible."""

    def test_setup_page_signature(self):
        params = inspect.signature(ui.setup_page).parameters
        self.assertEqual(list(params),
                         ["name", "subtitle", "icon", "base_dir"])
        self.assertEqual(params["icon"].default, "🔎")
        self.assertIsNone(params["base_dir"].default)

    def test_helper_signatures(self):
        for func in (ui.brand_icon_path, ui.render_brand_footer):
            params = inspect.signature(func).parameters
            self.assertEqual(list(params), ["name", "base_dir"], func)
            self.assertIsNone(params["base_dir"].default, func)
        params = inspect.signature(ui.render_brand_header).parameters
        self.assertEqual(list(params), ["name", "subtitle", "base_dir"])
        self.assertIsNone(params["base_dir"].default)
        params = inspect.signature(ui.app_version).parameters
        self.assertEqual(list(params), ["base_dir"])
        self.assertIsNone(params["base_dir"].default)

    def test_branding_names_are_exported(self):
        for name in ("BRAND", "SUITE_URL", "brand_icon_path", "app_version",
                     "brand_css", "render_brand_header",
                     "render_brand_footer"):
            self.assertIn(name, ui.__all__, name)
            self.assertTrue(hasattr(ui, name), name)

    def test_version_is_semver(self):
        import hunter_shared
        self.assertTrue(re.fullmatch(r"\d+\.\d+\.\d+",
                                     hunter_shared.__version__))


if __name__ == "__main__":
    unittest.main()
