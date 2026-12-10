import json
import tempfile
import unittest
from pathlib import Path
from release_wiki import manifest_revision, validate
from build_wiki import public_record

REV = "a" * 40


class WikiReleaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.site = Path(self.tmp.name)
        self.wiki = self.site / "wiki"
        self.page = self.wiki / "items" / "wood" / "index.html"
        self.page.parent.mkdir(parents=True)
        self.entry = {"t": "Wood", "u": "/wiki/items/wood/", "c": "Items", "k": "Resources", "s": "Wood", "i": ""}
        self.write_index([self.entry])
        self.write_page()

    def write_index(self, data):
        (self.wiki / "search-index.json").write_text(json.dumps(data))

    def write_page(self, extra=""):
        self.page.write_text('<meta name="seyble-game-version" content="0.8.0"><meta name="seyble-game-revision" content="' + REV + '"><p>Game version v0.8.0</p><a id="main" href="#main">Wood</a>' + extra)

    def check(self):
        return validate(self.site, self.wiki, "0.8.0", REV, [self.entry["u"]])

    def test_valid(self):
        self.assertEqual(self.check(), 1)

    def test_manifest(self):
        manifest = self.site / "version.json"
        manifest.write_text(json.dumps({"full": REV, "sha": REV[:12]}))
        self.assertEqual(manifest_revision(manifest, REV), REV)
        with self.assertRaises(ValueError):
            manifest_revision(manifest, "b" * 40)
        manifest.write_text(json.dumps({"full": REV, "sha": "b" * 12}))
        with self.assertRaises(ValueError):
            manifest_revision(manifest)

    def test_missing_target(self):
        self.write_page('<a href="/wiki/items/missing/">Missing</a>')
        with self.assertRaisesRegex(ValueError, "Missing local target"):
            self.check()

    def test_missing_anchor(self):
        self.write_page('<a href="#missing">Missing</a>')
        with self.assertRaisesRegex(ValueError, "missing anchor"):
            self.check()

    def test_duplicate_search(self):
        self.write_index([self.entry, self.entry])
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.check()

    def test_wrong_revision(self):
        self.page.write_text(self.page.read_text().replace(REV, "b" * 40))
        with self.assertRaisesRegex(ValueError, "wrong release metadata"):
            self.check()

    def test_restricted_content(self):
        self.write_page("<p>Developer only</p>")
        with self.assertRaisesRegex(ValueError, "restricted content"):
            self.check()

    def test_public_flags(self):
        for record, key in [({"hidden": True}, "wood"), ({"public": False}, "wood"), ({"enabled": False}, "wood"), ({"visibility": "internal"}, "wood"), ({}, "dev_wood")]:
            self.assertFalse(public_record(record, key))
        self.assertTrue(public_record({"enabled": True}, "crystal_staff"))


if __name__ == "__main__":
    unittest.main()
