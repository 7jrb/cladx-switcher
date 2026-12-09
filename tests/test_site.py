# Copyright (c) 2026 Tevad (https://github.com/7jrb). Cladx Switcher: https://github.com/7jrb/cladx-switcher
# SPDX-License-Identifier: GPL-3.0-only
"""The website in docs/ (GitHub Pages) and the files AI agents read: they must parse, link to files
that exist, and name the current version, so search engines and assistants never quote stale facts."""
from __future__ import annotations

import html
import json
import re
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from updates import STUDIO_VERSION  # noqa: E402

PAGES = [ROOT / "docs" / "index.html", ROOT / "docs" / "ar" / "index.html"]
GENERATED = {"llms.txt", "llms-full.txt"}          # written into docs/ by tools/publish.py


def _llms_txt() -> Path:
    published = ROOT / "llms.txt"                   # the public repository has it at the root
    return published if published.is_file() else ROOT / "packaging" / "github" / "llms.txt"


class _Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.jsonld: list[str] = []
        self.details = 0
        self.h1 = 0
        self._in_ld = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.h1 += tag == "h1"
        self.details += tag == "details" and "langs" not in (a.get("class") or "")   # the language menu is no question
        for key in ("href", "src"):
            if a.get(key):
                self.links.append(a[key])
        self._in_ld = tag == "script" and a.get("type") == "application/ld+json"
        if self._in_ld:
            self.jsonld.append("")

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_ld = False

    def handle_data(self, data):
        if self._in_ld:
            self.jsonld[-1] += data


def _parse(page: Path) -> tuple[_Page, list[dict]]:
    p = _Page()
    p.feed(page.read_text(encoding="utf-8"))
    nodes = [n for block in p.jsonld for n in json.loads(block)["@graph"]]
    return p, nodes


class SiteTest(unittest.TestCase):
    def test_pages_parse_and_name_the_current_version(self):
        for page in PAGES:
            with self.subTest(page=page.relative_to(ROOT).as_posix()):
                p, nodes = _parse(page)
                self.assertEqual(p.h1, 1)
                app = next(n for n in nodes if n["@type"] == "SoftwareApplication")
                self.assertEqual(app["softwareVersion"], STUDIO_VERSION)
                text = page.read_text(encoding="utf-8")
                self.assertEqual(set(re.findall(r"Setup-(\d+\.\d+\.\d+)\.exe", text)) - {STUDIO_VERSION}, set())

    def test_faq_data_matches_the_visible_questions(self):
        for page in PAGES:
            with self.subTest(page=page.relative_to(ROOT).as_posix()):
                p, nodes = _parse(page)
                faq = next(n for n in nodes if n["@type"] == "FAQPage")
                self.assertEqual(len(faq["mainEntity"]), p.details)
                body = page.read_text(encoding="utf-8").split("</script>", 1)[1]
                # Compare the visible text: inline tags such as <bdi> keep RTL order right.
                headings = {html.unescape(re.sub(r"<[^>]+>", "", h)).replace(" ", " ")
                            for h in re.findall(r"<h3>(.*?)</h3>", body, re.S)}
                for q in faq["mainEntity"]:
                    self.assertIn(q["name"], headings)

    def test_local_links_exist(self):
        for page in PAGES:
            p, _ = _parse(page)
            for link in p.links:
                if re.match(r"(https?:|mailto:|#)", link):
                    continue
                target = (page.parent / re.split(r"[?#]", link)[0]).resolve()   # site.css?v=… is site.css
                if target.name in GENERATED:
                    continue
                if link.endswith("/") or link in ("./", ""):
                    target = target / "index.html"
                with self.subTest(page=page.name, link=link):
                    self.assertTrue(target.is_file(), f"{link} -> {target}")

    def test_llms_txt_names_the_current_version(self):
        text = _llms_txt().read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Cladx Switcher\n\n> "))
        self.assertIn(f"Current version: {STUDIO_VERSION}", text)

    def test_skill_has_front_matter(self):
        text = (ROOT / "skills" / "cladx" / "SKILL.md").read_text(encoding="utf-8")
        head = re.match(r"---\nname: cladx\ndescription: (.+)\n---\n", text)
        self.assertIsNotNone(head)
        self.assertLess(len(head.group(1)), 1024)

    @unittest.skipUnless((ROOT / "tools" / "publish.py").is_file(), "publish.py stays in the source folder")
    def test_llms_full_has_only_absolute_links(self):
        sys.path.insert(0, str(ROOT / "tools"))
        import publish

        full = publish.llms_full()
        self.assertEqual(re.findall(r"\]\((?!https?:|#)[^)]+\)", full), [])
        self.assertNotIn("/../", full)
        self.assertNotIn("<img", full)
        self.assertNotIn("name: cladx\n", full)             # the skill's front matter is dropped
        self.assertIn("## Find the command", full)


if __name__ == "__main__":
    unittest.main()
