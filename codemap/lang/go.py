"""Go: packages resolved through go.mod; links go to the file that defines the name used."""

import os
import posixpath
import re
from collections import defaultdict

from ..util import strip_c_like
from .base import Language, symbols_and_calls

IDENT = re.compile(r"\b[A-Za-z_]\w*\b")
IMPORT_BLOCK = re.compile(r"\bimport\s*\(([^)]*)\)", re.S)
IMPORT_ONE = re.compile(r'\bimport\s+(?:([\w.]+)\s+)?"([^"]+)"')
IMPORT_LINE = re.compile(r'^\s*(?:([\w.]+)\s+)?"([^"]+)"', re.M)
PACKAGE = re.compile(r"^\s*package\s+(\w+)", re.M)
TOPLEVEL = re.compile(
    r"^(?:func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)|type\s+([A-Za-z_]\w*)|(?:var|const)\s+([A-Za-z_]\w*))", re.M)
BLOCK = re.compile(r"^(?:const|var|type)\s*\((.*?)^\)", re.M | re.S)          # const ( A = 1 \n B = 2 )
BLOCK_NAMES = re.compile(r"^[ \t]*([A-Za-z_]\w*(?:[ \t]*,[ \t]*[A-Za-z_]\w*)*)", re.M)
DEF_RES = [
    ("function", re.compile(r"\bfunc\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\s*[\(\[]")),
    ("type", re.compile(r"^type\s+([A-Za-z_]\w*)(?:\[[^\]\n]*\])?\s+(?:struct|interface)\b", re.M)),
]
KEYWORDS = {"if", "for", "switch", "return", "func", "go", "defer", "select", "make", "new", "len",
            "cap", "append", "panic", "recover", "copy", "delete", "close", "print", "println", "range"}


class Go(Language):
    extensions = {".go": "go"}

    def index(self, graph, files):
        self.graph = graph
        self.dirs = defaultdict(list)    # package dir -> [file]
        self.defs = defaultdict(dict)    # package dir -> {top-level name: file}
        self.pkgname = {}                # package dir -> `package x` name
        self.modules = []                # [(module path, module dir)] from go.mod files
        self.code = {}
        seen_dirs = {}
        for f in files:
            src = graph.sources.get(f)
            if src is None:
                continue
            code = self.code[f] = strip_c_like(src)
            d = posixpath.dirname(f)
            self.dirs[d].append(f)
            pm = PACKAGE.search(code)
            if pm and not f.endswith("_test.go"):
                self.pkgname.setdefault(d, pm.group(1))
            names = [m.group(1) or m.group(2) or m.group(3) for m in TOPLEVEL.finditer(code)]
            for block in BLOCK.finditer(code):
                for nm in BLOCK_NAMES.finditer(block.group(1)):
                    names += [x.strip() for x in nm.group(1).split(",")]
            for name in names:
                if name and name not in ("main", "init", "_"):
                    self.defs[d].setdefault(name, f)
            self._find_go_mod(d, seen_dirs)
        self.modules.sort(key=lambda m: -len(m[0]))

    def _find_go_mod(self, d, seen):
        cur = d
        while cur not in seen:
            seen[cur] = True
            path = os.path.join(self.graph.root, cur, "go.mod")
            if os.path.isfile(path):
                with open(path, encoding="utf-8", errors="replace") as fh:
                    m = re.search(r"^module\s+(\S+)", fh.read(), re.M)
                if m:
                    self.modules.append((m.group(1), cur))
                return
            if not cur:
                return
            cur = posixpath.dirname(cur)

    def dir_for(self, path):
        """Import path -> package dir in this repo; False if it should be local but isn't; None if external."""
        for mod, moddir in self.modules:
            if path == mod or path.startswith(mod + "/"):
                rel = path[len(mod):].strip("/")
                d = posixpath.normpath(posixpath.join(moddir, rel)) if (moddir or rel) else ""
                d = "" if d == "." else d
                return d if d in self.dirs else False
        return None

    def parse(self, graph, f, src):
        code = self.code.get(f)
        if code is None:
            return
        here = posixpath.dirname(f)
        specs = []
        for m in IMPORT_BLOCK.finditer(code):
            specs += [(lm.group(1), lm.group(2)) for lm in IMPORT_LINE.finditer(m.group(1))]
        specs += [(m.group(1), m.group(2)) for m in IMPORT_ONE.finditer(code)]
        alias_dir = {}
        for alias, path in specs:
            d = self.dir_for(path)
            if d is None:
                bits = path.split("/")
                graph.external[f].add("/".join(bits[:3]) if "." in bits[0] else bits[0])
                continue
            if d is False:
                graph.unresolved[f].add(path)
                continue
            name = alias if alias and alias not in ("_", ".") else self.pkgname.get(d, posixpath.basename(path))
            alias_dir[name] = d
            used = set(re.findall(r"\b" + re.escape(name) + r"\.([A-Za-z_]\w*)", code))
            hits = {self.defs[d][u] for u in used if u in self.defs[d]}
            if not hits:  # only blank-imported or using something we can't see: link the package's main file
                files = sorted(x for x in self.dirs[d] if not x.endswith("_test.go")) or sorted(self.dirs[d])
                named = [x for x in files if posixpath.basename(x)[:-3] == posixpath.basename(d)]
                hits = {(named or files)[0]}
            for h in hits:
                graph.add_edge(f, h)
        tokens = set(IDENT.findall(code))
        for name, other in self.defs[here].items():   # same package: no import needed
            if other != f and name in tokens:
                graph.add_edge(f, other)

        def extra(owner, fn):
            if owner and owner in alias_dir:
                tf = self.defs[alias_dir[owner]].get(fn)
                return tf + "::" + fn if tf else None
            if not owner:
                tf = self.defs[here].get(fn)
                return tf + "::" + fn if tf and tf != f else None
            return None

        symbols_and_calls(graph, f, code, DEF_RES, {}, {}, extra, KEYWORDS)
