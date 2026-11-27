import os
import tempfile
import unittest

from codemap import render, scan

FIXTURE = os.path.join(os.path.dirname(__file__), "fixture")


class ScannerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = scan(FIXTURE)
        cls.edges = {(e["source"], e["target"]) for e in cls.data["edges"]}

    def assertEdge(self, src, dst):
        self.assertIn((src, dst), self.edges)

    def test_python_imports(self):
        self.assertEdge("pyapp/core/models.py", "pyapp/core/db.py")   # relative import
        self.assertEdge("pyapp/api.py", "pyapp/core/models.py")       # from pkg import module
        self.assertEdge("pyapp/api.py", "pyapp/core/db.py")           # from module import name

    def test_python_calls(self):
        calls = self.data["calls"]
        self.assertIn("pyapp/core/db.py::query", calls["pyapp/api.py::raw"])
        self.assertIn("pyapp/core/models.py::User.load", calls["pyapp/api.py::get_user"])
        self.assertIn("pyapp/core/models.py::User.parse", calls["pyapp/core/models.py::User.load"])
        self.assertIn("pyapp/core/db.py::connect", calls["pyapp/core/db.py::query"])

    def test_js_imports_and_calls(self):
        self.assertEdge("web/src/app.tsx", "web/src/lib/format.ts")
        self.assertEdge("web/src/app.tsx", "web/src/lib/index.ts")    # folder -> index.ts
        self.assertEdge("web/src/lib/index.ts", "web/src/lib/format.ts")
        calls = self.data["calls"]
        self.assertIn("web/src/lib/format.ts::formatName", calls["web/src/app.tsx::App"])
        self.assertIn("web/src/lib/format.ts::formatName", calls["web/src/lib/format.ts::shout"])

    def test_luau_requires(self):
        self.assertEdge("game/src/shared/Util.luau", "game/src/shared/Config.luau")   # script.Parent
        self.assertEdge("game/src/server/Main.server.luau", "game/src/shared/Util.luau")  # WaitForChild chain
        self.assertIn("game/src/shared/Util.luau::speed", self.data["calls"]["game/src/server/Main.server.luau::start"])

    def test_external_packages(self):
        node = next(n for n in self.data["nodes"] if n["id"] == "web/src/app.tsx")
        self.assertEqual(node["external"], ["react"])

    def test_no_cycles(self):
        self.assertEqual(self.data["stats"]["cycleEdges"], 0)

    def test_render(self):
        with tempfile.TemporaryDirectory() as d:
            out = render(self.data, os.path.join(d, "map.html"))
            with open(out, encoding="utf-8") as fh:
                page = fh.read()
        self.assertIn("pyapp/core/db.py", page)
        self.assertNotIn("__CODEMAP_DATA__", page)


class CycleTest(unittest.TestCase):
    def test_cycle_detected(self):
        with tempfile.TemporaryDirectory() as d:
            for a, b in (("a", "b"), ("b", "a")):
                with open(os.path.join(d, a + ".py"), "w") as fh:
                    fh.write("import " + b + "\n")
            data = scan(d)
        self.assertEqual(data["stats"]["cycleEdges"], 2)


if __name__ == "__main__":
    unittest.main()
