import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


class SharedPageShellTests(unittest.TestCase):
    def test_hr_resources_uses_shared_container(self):
        template = (ROOT / "templates" / "hr_resources.html").read_text(encoding="utf-8")
        self.assertIn("<main class=\"container\">", template,
                      "HR_RESOURCES_SHARED_CONTAINER_MISSING")

    def test_hr_resources_loads_shared_css_after_page_css(self):
        template = (ROOT / "templates" / "hr_resources.html").read_text(encoding="utf-8")
        self.assertGreater(
            template.index("css/app.css"),
            template.index("</style>"),
            "HR_RESOURCES_SHARED_STYLESHEET_ORDER_MISSING",
        )

    def test_resume_library_uses_shared_container(self):
        template = (ROOT / "templates" / "resumes.html").read_text(encoding="utf-8")
        self.assertIn("<main class=\"container\">", template,
                      "RESUME_LIBRARY_SHARED_CONTAINER_MISSING")

    def test_resume_library_loads_shared_css_after_page_css(self):
        template = (ROOT / "templates" / "resumes.html").read_text(encoding="utf-8")
        self.assertGreater(
            template.index("css/app.css"),
            template.index("</style>"),
            "RESUME_LIBRARY_SHARED_STYLESHEET_ORDER_MISSING",
        )

    def test_job_detail_uses_shared_page_container(self):
        template = (ROOT / "templates" / "detail.html").read_text(encoding="utf-8")
        self.assertIn("<main class=\"container\">", template,
                      "JOB_DETAIL_SHARED_CONTAINER_MISSING")

    def test_job_detail_closes_shared_page_container(self):
        template = (ROOT / "templates" / "detail.html").read_text(encoding="utf-8")
        self.assertIn("</main>", template,
                      "JOB_DETAIL_SHARED_CONTAINER_CLOSE_MISSING")

    def test_resource_and_resume_cards_use_shared_card_tokens(self):
        css = (ROOT / "static" / "css" / "app.css").read_text(encoding="utf-8")
        self.assertIn(".resource-card, .resume-card {", css,
                      "SHARED_LIBRARY_CARD_TOKENS_MISSING")

    def test_resource_and_resume_cards_use_mobile_card_tokens(self):
        css = (ROOT / "static" / "css" / "app.css").read_text(encoding="utf-8")
        self.assertIn("  .resource-card, .resume-card {", css,
                      "SHARED_LIBRARY_CARD_MOBILE_TOKENS_MISSING")


if __name__ == "__main__":
    unittest.main()
