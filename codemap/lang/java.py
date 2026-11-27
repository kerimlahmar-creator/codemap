"""Java: imports plus same-package type references (which need no import)."""

import posixpath
import re
from collections import defaultdict

from ..util import strip_c_like
from .base import Language
from .oo import IDENT, TYPE_DECL, link_visible_types

PACKAGE = re.compile(r"^\s*package\s+([\w.]+)\s*;", re.M)
IMPORT = re.compile(r"^\s*import\s+(static\s+)?([\w.]+?)(\.\*)?\s*;", re.M)


def _prefix(name):
    return ".".join(name.split(".")[:2])


class Java(Language):
    extensions = {".java": "java"}

    def index(self, graph, files):
        self.fq = {}                          # fully-qualified type -> file
        self.pkg_types = defaultdict(dict)    # package -> {Type: file}
        self.file_pkg = {}
        self.code = {}
        for f in files:
            src = graph.sources.get(f)
            if src is None:
                continue
            code = self.code[f] = strip_c_like(src)
            pm = PACKAGE.search(code)
            pkg = pm.group(1) if pm else ""
            self.file_pkg[f] = pkg
            for t in TYPE_DECL.findall(code) or [posixpath.basename(f)[:-5]]:
                self.pkg_types[pkg].setdefault(t, f)
                self.fq.setdefault((pkg + "." + t) if pkg else t, f)
        self.local_prefixes = {_prefix(p) for p in self.pkg_types if p}

    def parse(self, graph, f, src):
        code = self.code.get(f)
        if code is None:
            return
        tokens = set(IDENT.findall(code))
        visible = {}
        for m in IMPORT.finditer(code):
            static, name, star = m.group(1), m.group(2), m.group(3)
            if star and not static:                       # import com.acme.*;
                types = self.pkg_types.get(name)
                if types:
                    visible.update({t: tf for t, tf in types.items() if t in tokens and tf != f})
                elif _prefix(name) in self.local_prefixes:
                    graph.unresolved[f].add(name + ".*")
                else:
                    graph.external[f].add(_prefix(name))
                continue
            fq = name if (star or not static) else name.rsplit(".", 1)[0]   # static imports name a member
            tf = self.fq.get(fq)
            if tf:
                visible[fq.rsplit(".", 1)[-1]] = tf
            elif _prefix(fq) in self.local_prefixes:
                graph.unresolved[f].add(name)
            else:
                graph.external[f].add(_prefix(fq))
        for t, tf in self.pkg_types.get(self.file_pkg.get(f, ""), {}).items():
            if tf != f and t in tokens:
                visible.setdefault(t, tf)
        link_visible_types(graph, f, code, visible)
