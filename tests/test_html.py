"""The HTML export: offline bundle, CDN mode, embedded extras, and the viewer's assets."""

import json
import os
import re
import shutil
import tempfile
import unittest

from codemap.cli import main
from codemap.export.html import LIBRARIES, WEB, render

from .test_features import Fixture

FIXTURE = os.path.join(os.path.dirname(__file__), "fixture")


def read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def embedded_data(page):
    m = re.search(r"const DATA = (\{.*?\});\n", page, re.S)
    return json.loads(m.group(1).replace("<\\/", "</"))


class HtmlExportTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_offline_bundle_has_everything_inline(self):
        page = read(render(Fixture.get(), os.path.join(self.dir, "m.html")))
        self.assertNotIn("__CODEMAP_", page)
        self.assertNotIn("CODEMAP_", page.replace("codemap-theme", ""))
        self.assertNotIn("<script src=", page)                  # nothing loaded from the internet
        self.assertIn('<symbol id="i-search"', page)            # icons inlined
        self.assertIn("cytoscape-fcose", page)
        self.assertIn("Permission is hereby granted", page)     # licence notices travel with the code
        self.assertEqual(embedded_data(page)["root"], "fixture")

    def test_cdn_mode_is_small_and_loads_libraries(self):
        page = read(render(Fixture.get(), os.path.join(self.dir, "m.html"), offline=False))
        self.assertEqual(page.count('<script src="https://cdn.jsdelivr.net/npm/'), len(LIBRARIES))
        self.assertLess(len(page), 300_000)

    def test_data_cannot_break_out_of_the_script_tag(self):
        data = json.loads(json.dumps(Fixture.get()))
        data["root"] = "</script><script>alert(1)</script>"
        page = read(render(data, os.path.join(self.dir, "m.html")))
        self.assertNotIn("</script><script>alert(1)", page)
        self.assertIn("&lt;/script&gt;", page)                  # the title is escaped too

    def test_source_and_editor_flags(self):
        out = os.path.join(self.dir, "m.html")
        self.assertEqual(main([FIXTURE, "-o", out, "--no-history", "--source", "--editor", "vscode"]), 0)
        data = embedded_data(read(out))
        self.assertIn("def query(sql):", data["sources"]["pyapp/core/db.py"])
        self.assertTrue(data["editor"]["url"].startswith("vscode://file/"))
        self.assertTrue(data["editor"]["root"].endswith("fixture"))

    def test_private_details_only_with_flags(self):
        out = os.path.join(self.dir, "m.html")
        main([FIXTURE, "-o", out, "--no-history"])
        data = embedded_data(read(out))
        self.assertNotIn("sources", data)
        self.assertNotIn("editor", data)          # no absolute paths unless asked for
        self.assertNotIn(os.path.abspath(FIXTURE), read(out))


class ViewerAssetsTest(unittest.TestCase):
    def test_every_icon_used_exists(self):
        code = read(os.path.join(WEB, "app.js")) + read(os.path.join(WEB, "app.html"))
        used = set(re.findall(r'icon\(\s*"([a-z-]+)"', code))
        used |= set(re.findall(r'#i-([a-z-]+)', code))
        used |= set(re.findall(r'section\("[^"]+",\s*"[^"]+",\s*"([a-z-]+)"', code))
        used |= {x for pair in re.findall(r'icon\([^)]*\?\s*"([a-z-]+)"\s*:\s*"([a-z-]+)"', code) for x in pair}
        have = {f[:-4] for f in os.listdir(os.path.join(WEB, "icons"))}
        self.assertTrue(used)
        self.assertEqual(sorted(used - have), [])

    def test_vendored_libraries_and_licences_exist(self):
        for name, _, lic in LIBRARIES:
            self.assertGreater(os.path.getsize(os.path.join(WEB, "vendor", name)), 10_000, name)
            self.assertIn("Permission", read(os.path.join(WEB, "vendor", "licenses", lic)))


if __name__ == "__main__":
    unittest.main()
