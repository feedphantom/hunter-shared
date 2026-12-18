"""Importing the package/UI module must not require Streamlit."""
import unittest

from hunter_shared import ui


class UiImportTests(unittest.TestCase):
    def test_helpers_exist_without_streamlit(self):
        for name in ("t", "setup_page", "render_prior_mentions",
                     "render_case_handoff"):
            self.assertTrue(callable(getattr(ui, name)), name)


if __name__ == "__main__":
    unittest.main()
