import datetime as dt
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_links  # noqa: E402
import check_sources  # noqa: E402
import validate_deals  # noqa: E402


def deal(**overrides):
    base = {
        "id": "sample-deal",
        "brand": "Sample",
        "title": "Free for students",
        "category": "coding",
        "price_type": "free",
        "countries": ["CA", "US"],
        "ca_school_email": "accepted",
        "verification": "school-email",
        "email_rules": "Any school email",
        "how_to_claim": ["Open the page", "Verify your school email", "Accept the plan"],
        "official_url": "https://brand.test/students",
        "source_note": "sourced: https://brand.test/students",
        "last_verified": dt.date(2026, 10, 22),
        "status": "active",
        "banner_color": "#112233",
        "logo": None,
        "ca_school_email_source": "https://brand.test/students",
    }
    base.update(overrides)
    return base


class ValidateDealsTest(unittest.TestCase):
    def test_published_file(self):
        deals = validate_deals.load_yaml(ROOT / "data" / "deals.yaml")
        self.assertEqual(validate_deals.validate_deals(deals, today=dt.date(2026, 12, 19)), [])

    def test_github_pack_true_passes(self):
        # The flag is optional, and a real boolean true is valid.
        self.assertEqual(
            validate_deals.validate_deals([deal(github_pack=True)], today=dt.date(2026, 10, 22)),
            [],
        )

    def test_github_pack_not_boolean_fails(self):
        # A string is not a Python bool, so the validator names the field.
        errors = validate_deals.validate_deals(
            [deal(github_pack="yes")],
            today=dt.date(2026, 10, 22),
        )
        self.assertTrue(any("github_pack" in error for error in errors))

    def test_active_unknown_email_rule_fails(self):
        errors = validate_deals.validate_deals(
            [deal(ca_school_email="unknown")],
            today=dt.date(2026, 10, 22),
        )
        self.assertTrue(any("ca_school_email" in error for error in errors))

    def test_canada_cannot_be_listed_and_excluded(self):
        errors = validate_deals.validate_deals(
            [deal(not_available_in=[{"country": "CA", "source": "https://brand.example/no-ca"}])],
            today=dt.date(2026, 10, 22),
        )
        self.assertTrue(any("both include" in error for error in errors))

    def test_rejected_canada_needs_that_status(self):
        errors = validate_deals.validate_deals(
            [
                deal(
                    countries=["US"],
                    ca_school_email="accepted",
                    not_available_in=[{"country": "CA", "source": "https://brand.example/no-ca"}],
                )
            ],
            today=dt.date(2026, 10, 22),
        )
        self.assertTrue(any("must be rejected" in error for error in errors))

    def test_global_country_passes(self):
        self.assertEqual(
            validate_deals.validate_deals([deal(countries=["GLOBAL"])], today=dt.date(2026, 10, 22)),
            [],
        )

    def test_global_mixed_with_a_code_fails(self):
        errors = validate_deals.validate_deals(
            [deal(countries=["GLOBAL", "CA"])],
            today=dt.date(2026, 10, 22),
        )
        self.assertTrue(any("GLOBAL" in error for error in errors))

    def test_countries_scope_global_passes(self):
        self.assertEqual(
            validate_deals.validate_deals(
                [deal(countries_scope="global")],
                today=dt.date(2026, 10, 22),
            ),
            [],
        )

    def test_countries_scope_global_with_exclusion_passes(self):
        self.assertEqual(
            validate_deals.validate_deals(
                [
                    deal(
                        countries_scope="global",
                        not_available_in=[{"country": "DE", "source": "https://brand.test/no-de"}],
                    )
                ],
                today=dt.date(2026, 10, 22),
            ),
            [],
        )

    def test_country_name_fails(self):
        errors = validate_deals.validate_deals(
            [deal(countries=["Canada"])],
            today=dt.date(2026, 10, 22),
        )
        self.assertTrue(any("countries" in error for error in errors))

    def test_bad_banner_color_fails(self):
        errors = validate_deals.validate_deals(
            [deal(banner_color="red")],
            today=dt.date(2026, 10, 22),
        )
        self.assertTrue(any("banner_color" in error for error in errors))

    def test_missing_logo_file_fails(self):
        errors = validate_deals.validate_deals(
            [deal(logo="not-a-real-logo.svg")],
            today=dt.date(2026, 10, 22),
        )
        self.assertTrue(any("does not exist" in error for error in errors))

    def test_null_logo_passes(self):
        self.assertEqual(
            validate_deals.validate_deals([deal(logo=None)], today=dt.date(2026, 10, 22)),
            [],
        )

    def test_banking_category_fails(self):
        errors = validate_deals.validate_deals(
            [deal(category="banking")],
            today=dt.date(2026, 10, 22),
        )
        self.assertTrue(any("category" in error for error in errors))

    def test_featured_rank_without_featured_fails(self):
        errors = validate_deals.validate_deals(
            [deal(featured_rank=1)],
            today=dt.date(2026, 10, 22),
        )
        self.assertTrue(any("featured_rank" in error for error in errors))

    def test_six_featured_deals_fail(self):
        rows = [
            deal(id=f"sample-deal-{index}", featured=True, featured_rank=index)
            for index in range(1, 7)
        ]
        errors = validate_deals.validate_deals(rows, today=dt.date(2026, 10, 22))
        self.assertTrue(any("featured" in error for error in errors))

    def test_accepted_without_source_fails(self):
        errors = validate_deals.validate_deals(
            [deal(ca_school_email_source=None)],
            today=dt.date(2026, 10, 22),
        )
        self.assertTrue(any("ca_school_email_source" in error for error in errors))

    def test_duplicate_id(self):
        errors = validate_deals.validate_deals(
            [deal(), deal()],
            today=dt.date(2026, 10, 22),
        )
        self.assertTrue(any("duplicate" in error for error in errors))

    def test_empty_candidates_are_valid(self):
        self.assertEqual(validate_deals.validate_candidates([]), [])

    def test_candidate_cannot_be_published(self):
        errors = validate_deals.validate_candidates(
            [
                {
                    "brand": "Sample",
                    "title": "A perk",
                    "official_url": "https://brand.example/students",
                    "found_on": "https://freestudents.org/post",
                    "note": "Check the official page.",
                    "status": "active",
                }
            ]
        )
        self.assertTrue(any("needs-review" in error for error in errors))


class CheckLinksTest(unittest.TestCase):
    def test_cloudflare_challenge_is_manual(self):
        today = dt.date(2026, 11, 1)
        kind, _message = check_links.classify(
            {"id": "sample-deal", "last_verified": today - dt.timedelta(days=10)},
            403,
            "<title>Just a moment...</title>",
            {"server": "cloudflare", "cf-mitigated": "challenge"},
            today=today,
        )
        self.assertEqual(kind, "manual")

    def test_old_manual_is_overdue(self):
        today = dt.date(2026, 11, 1)
        kind, message = check_links.classify(
            {"id": "sample-deal", "last_verified": today - dt.timedelta(days=40)},
            403,
            "<title>Just a moment...</title>",
            {"server": "cloudflare", "cf-mitigated": "challenge"},
            today=today,
        )
        self.assertEqual(kind, "manual_overdue")
        self.assertIn("due for a hand check", message)

    def test_plain_403_without_bot_signs_is_broken(self):
        kind, message = check_links.classify(
            {"id": "sample-deal"},
            403,
            "",
            {"server": "nginx"},
        )
        self.assertEqual(kind, "broken")
        self.assertIn("HTTP 403", message)

    def test_404_is_broken(self):
        kind, message = check_links.classify({"id": "sample-deal"}, 404, "", {})
        self.assertEqual(kind, "broken")
        self.assertIn("HTTP 404", message)

    def test_missing_watch_text_is_changed(self):
        kind, message = check_links.classify(
            {"id": "sample-deal", "watch_text": "Student pack"},
            200,
            "<html><body>" + ("Visible page copy. " * 40) + "nothing here</body></html>",
            {},
        )
        self.assertEqual(kind, "changed")
        self.assertIn("watch_text not found: Student pack", message)

    def test_watch_text_matches_across_html_tags(self):
        result = check_links.classify(
            {"id": "sample-deal", "watch_text": "students 50%"},
            200,
            "<p>We're offering students 50%<sup>*</sup> off your first year</p>",
            {},
        )
        self.assertIsNone(result)

    def test_http_429_is_manual(self):
        kind, message = check_links.classify({"id": "sample-deal"}, 429, "", {})
        self.assertEqual(kind, "manual")
        self.assertIn("HTTP 429", message)

    def test_match_is_clean(self):
        result = check_links.classify(
            {"id": "sample-deal", "watch_text": "Student pack"},
            200,
            "The Student Pack is here",
            {},
        )
        self.assertIsNone(result)

    def test_timeout_then_ok_passes(self):
        calls = {"n": 0}

        def fetch(_url):
            calls["n"] += 1
            if calls["n"] == 1:
                raise requests.Timeout("timed out")
            return 200, "Student pack is here", {}

        deal = {
            "id": "sample-deal",
            "official_url": "https://brand.test/students",
            "status": "active",
            "watch_text": "Student pack",
        }
        with patch.object(check_links, "RETRY_PAUSE_SECONDS", 0):
            grouped = check_links.check_deals([deal], fetch, pause_seconds=0)
        self.assertEqual(calls["n"], 2)
        self.assertEqual(grouped["broken"], [])
        self.assertEqual(grouped["changed"], [])
        self.assertEqual(grouped["manual"], [])
        self.assertEqual(grouped["manual_overdue"], [])

    def test_report_sections_and_fingerprint(self):
        grouped = {
            "broken": ["b-deal: HTTP 404"],
            "changed": ["c-deal: watch_text not found: Hello"],
            "manual": [
                "m-deal: blocks automated checks (HTTP 403, cloudflare); last checked by hand 2026-10-19"
            ],
            "manual_overdue": [
                "o-deal: blocks automated checks (HTTP 403, cloudflare); last checked by hand 2026-09-01, due for a hand check"
            ],
        }
        reordered = {
            "manual_overdue": list(reversed(grouped["manual_overdue"])),
            "manual": list(reversed(grouped["manual"])),
            "changed": list(reversed(grouped["changed"])),
            "broken": list(reversed(grouped["broken"])),
        }
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "link-report.md"
            check_links.write_report(path, grouped, 4)
            text = path.read_text(encoding="utf-8")
            check_links.write_report(path, reordered, 4)
            again = path.read_text(encoding="utf-8")
        self.assertLess(text.index("## Broken links"), text.index("## Page text changed"))
        self.assertLess(text.index("## Page text changed"), text.index("## Check these by hand"))
        self.assertIn("Weekly check looked at 4 deal page(s). 3 need a look.", text)
        self.assertIn("These sites block automated checks.", text)
        self.assertLess(text.index("o-deal:"), text.index("m-deal:"))
        self.assertIn("<!-- fingerprint:", text)
        self.assertEqual(
            text[text.index("<!-- fingerprint:") :],
            again[again.index("<!-- fingerprint:") :],
        )


class BrowseCategoriesTest(unittest.TestCase):
    def test_yaml_categories_appear_in_browse_js(self):
        deals = validate_deals.load_yaml(ROOT / "data" / "deals.yaml")
        used = {deal["category"] for deal in deals if deal.get("category") != "github-pack"}
        text = (ROOT / "docs" / "browse.js").read_text(encoding="utf-8")
        keys = set(re.findall(r'key:\s*"([a-z-]+)"', text))
        missing = sorted(used - keys)
        self.assertEqual(missing, [], f"browse.js is missing categories: {missing}")


class CheckSourcesTest(unittest.TestCase):
    def test_extract_and_first_watch(self):
        html = '<a href="/new">New</a><a href="https://facebook.com/share">Skip</a><a href="https://brand.example/a.png">Skip</a>'
        links = check_sources.extract_links(html, "https://freestudents.org/list")
        self.assertEqual(links, ["https://freestudents.org/new"])
        added = check_sources.compare_source(None, links)
        self.assertEqual(added, [])

    def test_second_watch_reports_only_new_links(self):
        added = check_sources.compare_source(
            {"links": ["https://brand.example/old"]},
            ["https://brand.example/old", "https://brand.example/new"],
        )
        self.assertEqual(added, ["https://brand.example/new"])

    def test_official_watch_skips_store_nav_noise(self):
        added = check_sources.compare_source(
            {"links": ["https://www.samsung.com/ca/offer/student-epp/"]},
            [
                "https://www.samsung.com/ca/offer/student-epp/",
                "https://www.samsung.com/ca/smartphones/galaxy-s26/",
                "https://www.samsung.com/ca/offer/student-new-deal/",
            ],
            "official",
        )
        self.assertEqual(added, ["https://www.samsung.com/ca/offer/student-new-deal/"])

    def test_run_writes_a_first_watch_report(self):
        updated, report, noteworthy = check_sources.run(
            [{"id": "free", "name": "FreeStudents", "url": "https://freestudents.org/"}],
            {"sources": {}},
            lambda url: '<a href="https://brand.example/deal">Deal</a>',
        )
        self.assertTrue(noteworthy)
        self.assertIn("Started watching", report)
        self.assertIn("https://brand.example/deal", updated["sources"]["free"]["links"])
        self.assertNotIn("brand.example/deal", report)


if __name__ == "__main__":
    unittest.main()
