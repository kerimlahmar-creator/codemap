"""C#: usings plus references to types in the same or enclosing namespaces."""

import re
from collections import defaultdict

from ..util import strip_c_like
from .base import Language
from .oo import IDENT, TYPE_DECL, link_visible_types

NAMESPACE = re.compile(r"\bnamespace\s+([\w.]+)")
USING = re.compile(r"^\s*(?:global\s+)?using\s+(static\s+)?(?:(\w+)\s*=\s*)?([\w.]+)\s*;", re.M)


class CSharp(Language):
    extensions = {".cs": "csharp"}

    def index(self, graph, files):
        self.types = defaultdict(dict)  # namespace -> {Type: file}
        self.file_ns = {}
        self.namespaces = set()
        self.code = {}
        for f in files:
            src = graph.sources.get(f)
            if src is None:
                continue
            code = self.code[f] = strip_c_like(src)
            nm = NAMESPACE.search(code)
            ns = nm.group(1) if nm else ""
            self.file_ns[f] = ns
            for t in TYPE_DECL.findall(code):
                self.types[ns].setdefault(t, f)
            bits = ns.split(".") if ns else []
            for i in range(1, len(bits) + 1):
                self.namespaces.add(".".join(bits[:i]))
        self.local_roots = {ns.split(".")[0] for ns in self.namespaces}

    def parse(self, graph, f, src):
        code = self.code.get(f)
        if code is None:
            return
        ns = self.file_ns.get(f, "")
        bits = ns.split(".") if ns else []
        spaces = [".".join(bits[:i]) for i in range(len(bits), 0, -1)] + [""]   # own + enclosing + global
        tokens = set(IDENT.findall(code))
        visible = {}
        for m in USING.finditer(code):
            static, alias, name = m.group(1), m.group(2), m.group(3)
            if not static and not alias and name in self.namespaces:
                spaces.append(name)
                continue
            owner, _, t = name.rpartition(".")            # using static X.Y.Type; / using A = X.Y.Type;
            tf = self.types.get(owner, {}).get(t)
            if tf:
                visible[alias or t] = tf
            elif name.split(".")[0] in self.local_roots:
                graph.unresolved[f].add(name)
            else:
                graph.external[f].add(name.split(".")[0])
        for space in spaces:
            for t, tf in self.types.get(space, {}).items():
                if tf != f and t in tokens:
                    visible.setdefault(t, tf)
        link_visible_types(graph, f, code, visible)
