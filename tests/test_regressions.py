"""One test per bug found in the first audit, so they can't come back."""

import os
import shutil
import tempfile
import time
import unittest

from codemap import scan
from codemap.cli import main
from codemap.export.obsidian import export

from .test_features import Fixture, edges, node


class AuditRegressionTest(unittest.TestCase):
    def setUp(self):
        self.data = Fixture.get()
        self.edges = edges(self.data)
        self.files = {n["id"] for n in self.data["nodes"]}

    def test_b1_source_in_bin_folders_is_scanned(self):
        self.assertIn("rustapp/src/bin/tool.rs", self.files)
        self.assertIn(("web/bin/cli.js", "web/src/lib/format.ts"), self.edges)

    def test_b2_rust_test_module_super_is_not_a_parent_import(self):
        self.assertNotIn(("rustapp/src/net/client.rs", "rustapp/src/net/mod.rs"), self.edges)
        self.assertEqual(self.data["stats"]["cycleEdges"], 0)
        self.assertIn("rustapp/src/net/client.rs::fetch", self.data["calls"]["rustapp/src/net/client.rs::fetches"])

    def test_b3_go_grouped_const_block(self):
        self.assertIn(("goapp/main.go", "goapp/store/consts.go"), self.edges)

    def test_b4_python_prefers_the_nearest_duplicate_module(self):
        self.assertIn(("dupes/pkg_b/run.py", "dupes/pkg_b/utils.py"), self.edges)
        self.assertNotIn(("dupes/pkg_b/run.py", "dupes/pkg_a/utils.py"), self.edges)

    def test_b5_obsidian_links_survive_brackets(self):
        vault = tempfile.mkdtemp()
        try:
            base = export(self.data, vault)
            self.assertTrue(os.path.exists(os.path.join(base, "web", "src", "app", "(id)", "page.tsx.md")))
            with open(os.path.join(base, "web", "src", "lib", "format.ts.md"), encoding="utf-8") as fh:
                note = fh.read()
            self.assertIn("[[codemap/fixture/web/src/app/(id)/page.tsx.md|page.tsx]]", note)
            self.assertNotIn("[id]", note.split("---", 2)[2].replace("`web/src/app/[id]", ""))
        finally:
            shutil.rmtree(vault)


ADVERSARIAL = {
    "a.ts": "export " + "as " * 60 + "(\n" + "import " + "{ a, " * 3000 + "\n",
    "b.js": "const x = require(" + "(" * 5000 + "\n" + "export { " + "a as b, " * 3000 + "};\n",
    "c.luau": "local x = " + "a." * 5000 + "b:FireServer(\n" + "require(" + "(" * 3000 + "\n" + "a:" * 5000 + "Fire(\n",
    "d.go": "package d\nimport (\n" + '\t"x"\n' * 3000 + "func " + "(" * 3000 + "\n",
    "e.rs": "use " + "a::{" * 2000 + ";\nmod " + "x { " * 2000 + "\n",
    "F.java": "package f;\n" + "public static final synchronized " * 500 + "\n" + "  int v = foo(a) + bar(b)\n" * 3000,
    "G.cs": "namespace G;\n" + "[Attr] " * 2000 + "public " * 2000 + "\n" + "int M(int a) => A(a)\n  + B(a)\n" * 3000,
    "h.py": "import " + "a." * 3000 + "b\n" + "requests.get(f'" + "{x}" * 3000 + "')\n",
}


class PerformanceTest(unittest.TestCase):
    def test_b6_adversarial_files_scan_quickly(self):
        d = tempfile.mkdtemp()
        try:
            for name, text in ADVERSARIAL.items():
                with open(os.path.join(d, name), "w") as fh:
                    fh.write(text)
            t = time.time()
            data = scan(d, history=False)
            self.assertEqual(data["stats"]["files"], len(ADVERSARIAL))
            self.assertLess(time.time() - t, 5, "a pattern is backtracking badly")
        finally:
            shutil.rmtree(d)


class CliTest(unittest.TestCase):
    def test_p4_default_output_goes_to_temp_not_cwd(self):
        fixture = os.path.abspath(os.path.join(os.path.dirname(__file__), "fixture"))
        cwd = tempfile.mkdtemp()
        old = os.getcwd()
        try:
            os.chdir(cwd)
            self.assertEqual(main([fixture, "--no-open", "--no-history"]), 0)
            self.assertEqual(os.listdir(cwd), [])
            self.assertTrue(os.path.exists(os.path.join(tempfile.gettempdir(), "codemap", "fixture.html")))
        finally:
            os.chdir(old)
            shutil.rmtree(cwd)

    def test_explicit_output(self):
        out = os.path.join(tempfile.mkdtemp(), "map.html")
        fixture = os.path.join(os.path.dirname(__file__), "fixture")
        self.assertEqual(main([fixture, "-o", out, "--no-history"]), 0)
        with open(out, encoding="utf-8") as fh:
            self.assertIn("<title>fixture · codemap</title>", fh.read())
        shutil.rmtree(os.path.dirname(out))


if __name__ == "__main__":
    unittest.main()
