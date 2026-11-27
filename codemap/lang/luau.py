"""Lua and Luau, including Roblox: require() through Rojo-style ``script.Parent`` paths."""

import re
from collections import defaultdict

from ..util import strip_lua
from .base import Language, symbols_and_calls

LUA_EXTS = [".luau", ".lua"]
REQUIRE_RE = re.compile(r"(?:local\s+(\w+)\s*=\s*)?\brequire\s*\(")
DEF_RES = [
    ("function", re.compile(r"\bfunction\s+([\w.:]+)\s*\(")),
    ("function", re.compile(r"\blocal\s+function\s+(\w+)\s*\(")),
    ("function", re.compile(r"\b(?:local\s+)?([\w.]+)\s*=\s*function\s*\(")),
]
CHILD_LOOKUP = re.compile(r":\s*(?:WaitForChild|FindFirstChild)\(\s*['\"]([^'\"]+)['\"][^)]*\)")
PACKAGE_FOLDERS = {"Packages", "_Index", "DevPackages", "ServerPackages"}


def instance_path(f):
    """Rojo file path -> Roblox instance path: ``src/shared/init.luau`` -> [src, shared]."""
    parts = f.split("/")
    name = parts[-1]
    for ext in LUA_EXTS:
        if name.endswith(ext):
            name = name[: -len(ext)]
            break
    for suffix in (".server", ".client"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
    return parts[:-1] if name == "init" else parts[:-1] + [name]


def requires(code):
    """(local name or None, argument expression) for every require(...), parentheses balanced."""
    for m in REQUIRE_RE.finditer(code):
        depth, i = 1, m.end()
        while i < len(code) and depth:
            if code[i] == "(":
                depth += 1
            elif code[i] == ")":
                depth -= 1
            elif code[i] == "\n" and depth == 1 and "(" not in code[m.end():i]:
                break
            i += 1
        if depth == 0:
            yield m.group(1), code[m.end():i - 1].strip()


class Luau(Language):
    extensions = {".lua": "luau", ".luau": "luau"}

    def index(self, graph, files):
        self.graph = graph
        self.by_name = defaultdict(list)  # instance name -> [file]
        self.by_path = {}                 # instance path -> file
        for f in files:
            inst = instance_path(f)
            self.by_path[tuple(inst)] = f
            if inst:
                self.by_name[inst[-1]].append(f)

    def resolve(self, f, expr):
        expr = expr.strip()
        if expr.startswith(("'", '"')):  # plain Lua: require("a.b.c") / require("a/b")
            name = expr.strip("'\"").replace(".", "/")
            for ext in LUA_EXTS:
                if name + ext in self.graph.file_set:
                    return name + ext
            parts = name.split("/")
        else:
            expr = CHILD_LOOKUP.sub(r".\1", expr)
            expr = re.sub(r"\[\s*['\"]([^'\"]+)['\"]\s*\]", r".\1", expr)
            parts = [p.strip() for p in expr.split(".") if p.strip()]
            if parts and parts[0] == "script":
                cur = list(instance_path(f))
                for p in parts[1:]:
                    if p == "Parent":
                        if cur:
                            cur.pop()
                    else:
                        cur.append(p)
                hit = self.by_path.get(tuple(cur))
                if hit:
                    return hit
        if not parts:
            return None
        cands = self.by_name.get(re.sub(r"\W", "", parts[-1]), [])
        if len(cands) == 1:
            return cands[0]
        if cands:  # several modules share the name: prefer the one whose path shares the most segments
            wanted = set(parts)
            return max(cands, key=lambda c: (len(wanted & set(c.split("/"))), -c.count("/")))
        return None

    def missing(self, f, expr):
        expr = re.sub(r"\s*::.*$", "", expr.strip())
        if re.fullmatch(r"\d+", expr):
            self.graph.external[f].add("asset:" + expr)
        elif expr.startswith(("\"@", "'@")):
            self.graph.external[f].add(expr.strip("'\"").split("/")[0])  # Luau alias, e.g. "@lune/fs"
        elif re.fullmatch(r"[A-Za-z_]\w*", expr):
            return  # require(someVariable): decided at runtime
        else:
            parts = [p for p in re.split(r"[./]", CHILD_LOOKUP.sub(r".\1", expr).strip("'\"")) if p]
            if PACKAGE_FOLDERS & set(parts):
                self.graph.external[f].add(parts[-1])
            else:
                self.graph.unresolved[f].add(expr if len(expr) < 90 else expr[:87] + "...")

    def parse(self, graph, f, src):
        code = strip_lua(src)
        alias_mod = {}
        for local, expr in requires(code):
            target = self.resolve(f, expr)
            if target is None:
                self.missing(f, expr)
            elif graph.add_edge(f, target) and local:
                alias_mod[local] = target
        symbols_and_calls(graph, f, code, DEF_RES, alias_mod, {})
