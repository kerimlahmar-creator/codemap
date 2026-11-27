import os
import shutil
import subprocess
import tempfile
import unittest

from codemap import scan
from codemap.export.obsidian import export

FIXTURE = os.path.join(os.path.dirname(__file__), "fixture")


class Fixture:
    data = None

    @classmethod
    def get(cls):
        if cls.data is None:
            cls.data = scan(FIXTURE, history=False)
        return cls.data


def edges(data):
    return {(e["source"], e["target"]) for e in data["edges"]}


def node(data, f):
    return next(n for n in data["nodes"] if n["id"] == f)


class LanguageTest(unittest.TestCase):
    def setUp(self):
        self.data = Fixture.get()
        self.edges = edges(self.data)
        self.calls = self.data["calls"]

    def test_go(self):
        self.assertIn(("goapp/main.go", "goapp/store/store.go"), self.edges)       # pkg.Func usage
        self.assertIn(("goapp/store/store.go", "goapp/store/util.go"), self.edges)  # same package
        self.assertIn("goapp/store/store.go::Get", self.calls["goapp/main.go::main"])
        self.assertIn("goapp/store/util.go::normalize", self.calls["goapp/store/store.go::Get"])
        self.assertIn("fmt", node(self.data, "goapp/main.go")["external"])

    def test_rust(self):
        self.assertIn(("rustapp/src/main.rs", "rustapp/src/net/mod.rs"), self.edges)      # mod net;
        self.assertIn(("rustapp/src/main.rs", "rustapp/src/net/client.rs"), self.edges)   # use crate::net::client::fetch
        self.assertIn(("rustapp/src/net/mod.rs", "rustapp/src/net/client.rs"), self.edges)
        self.assertIn(("rustapp/src/net/client.rs", "rustapp/src/util.rs"), self.edges)   # inline crate:: path
        main = self.calls["rustapp/src/main.rs::main"]
        self.assertIn("rustapp/src/net/client.rs::fetch", main)
        self.assertIn("rustapp/src/net/mod.rs::ping", main)
        self.assertIn("rustapp/src/util.rs::helper", self.calls["rustapp/src/net/client.rs::fetch"])

    def test_java(self):
        app = "javaapp/com/acme/App.java"
        self.assertIn((app, "javaapp/com/acme/service/UserService.java"), self.edges)  # import
        self.assertIn((app, "javaapp/com/acme/Helper.java"), self.edges)               # same package
        self.assertIn("javaapp/com/acme/Helper.java::run", self.calls[app + "::main"])
        self.assertIn("java.util", node(self.data, app)["external"])

    def test_csharp(self):
        player = "csapp/Game/Player.cs"
        self.assertIn((player, "csapp/Game/Core/Health.cs"), self.edges)
        self.assertIn("csapp/Game/Core/Health.cs::Damage", self.calls[player + "::Hit"])
        self.assertIn("System", node(self.data, player)["external"])

    def test_languages_listed(self):
        for lang in ("python", "typescript", "luau", "go", "rust", "java", "csharp"):
            self.assertIn(lang, self.data["stats"]["languages"])


class FlowTest(unittest.TestCase):
    def setUp(self):
        self.flows = {(f["kind"], f["name"], f["source"], f["target"]) for f in Fixture.get()["flows"]}

    def test_roblox_remote(self):
        self.assertIn(("remote", "BuyItem", "flows/client/Shop.client.luau", "flows/server/ShopServer.server.luau"),
                      self.flows)

    def test_knit_service(self):
        self.assertIn(("knit", "ShopService", "flows/client/Shop.client.luau", "flows/server/ShopServer.server.luau"),
                      self.flows)

    def test_http_route(self):
        self.assertIn(("http", "GET /api/users/:id", "flows/web/api.ts", "flows/server/routes.js"), self.flows)

    def test_event(self):
        self.assertIn(("event", "user:loaded", "flows/web/api.ts", "flows/web/badge.ts"), self.flows)

    def test_unresolved_and_external(self):
        data = Fixture.get()
        self.assertEqual(node(data, "flows/web/badge.ts")["unresolved"], ["./does-not-exist"])
        self.assertIn("Knit", node(data, "flows/client/Shop.client.luau")["external"])
        self.assertEqual(node(data, "flows/client/Shop.client.luau")["unresolved"], [])


def git(cwd, *args):
    subprocess.run(["git", "-c", "user.name=test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]
                   + list(args), cwd=cwd, check=True, capture_output=True)


class GitTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        with open(os.path.join(self.dir, "a.py"), "w") as fh:
            fh.write("def f():\n    return 1\n\n\ndef unchanged():\n    return 2\n")
        with open(os.path.join(self.dir, "b.py"), "w") as fh:
            fh.write("import a\n\n\ndef g():\n    return a.f()\n")
        with open(os.path.join(self.dir, "c.py"), "w") as fh:
            fh.write("import b\n\n\ndef h():\n    return b.g()\n")
        git(self.dir, "init", "-q", "-b", "main")
        git(self.dir, "add", "-A")
        git(self.dir, "commit", "-q", "-m", "init")
        git(self.dir, "checkout", "-q", "-b", "feature")
        with open(os.path.join(self.dir, "a.py"), "w") as fh:
            fh.write("def f():\n    return 42\n\n\ndef unchanged():\n    return 2\n")
        git(self.dir, "commit", "-q", "-am", "change f")

    def tearDown(self):
        shutil.rmtree(self.dir)

    def test_diff_blast_radius(self):
        d = scan(self.dir, diff_ref="main")["diff"]
        self.assertEqual(d["files"], ["a.py"])
        self.assertEqual(d["symbols"], ["a.py::f"])
        self.assertEqual(d["affected"], ["b.py", "c.py"])
        self.assertEqual(d["affectedSymbols"], ["b.py::g", "c.py::h"])

    def test_uncommitted_and_untracked(self):
        with open(os.path.join(self.dir, "c.py"), "a") as fh:
            fh.write("\n\ndef extra():\n    return 3\n")
        with open(os.path.join(self.dir, "new.py"), "w") as fh:
            fh.write("import c\n")
        d = scan(self.dir, diff_ref="feature")["diff"]
        self.assertEqual(d["files"], ["c.py", "new.py"])
        self.assertIn("c.py::extra", d["symbols"])

    def test_bad_ref(self):
        with self.assertRaises(ValueError):
            scan(self.dir, diff_ref="nope")

    def test_history(self):
        data = scan(self.dir)
        a = node(data, "a.py")
        self.assertEqual(a["churn"], 2)
        self.assertEqual(a["authors"], 1)
        self.assertEqual(data["stats"]["hotspots"][0], "a.py")


class ObsidianTest(unittest.TestCase):
    def test_export(self):
        vault = tempfile.mkdtemp()
        try:
            os.mkdir(os.path.join(vault, ".obsidian"))
            sub = os.path.join(vault, "Projects")
            os.mkdir(sub)
            base = export(Fixture.get(), sub)
            self.assertEqual(base, os.path.join(sub, "codemap", "fixture"))
            with open(os.path.join(base, "pyapp", "api.py.md"), encoding="utf-8") as fh:
                note = fh.read()
            # links are vault-relative, so they resolve from anywhere in the vault
            self.assertIn("[[Projects/codemap/fixture/pyapp/core/db.py.md|db.py]]", note)
            self.assertIn("tags:\n  - codemap\n", note)
            self.assertTrue(os.path.exists(os.path.join(base, "_fixture.md")))
            with open(os.path.join(base, "flows", "client", "Shop.client.luau.md"), encoding="utf-8") as fh:
                self.assertIn("sends **remote** `BuyItem`", fh.read())
            export(Fixture.get(), sub)  # re-export replaces its own folder
            os.remove(os.path.join(base, ".codemap"))
            with self.assertRaises(RuntimeError):  # never overwrites a folder it didn't create
                export(Fixture.get(), sub)
        finally:
            shutil.rmtree(vault)


if __name__ == "__main__":
    unittest.main()
