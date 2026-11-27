"""Rust: ``mod`` declarations and ``use crate::/self::/super::`` paths within each crate."""

import re

from ..util import strip_c_like
from .base import Language, symbols_and_calls

MOD = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+(\w+)\s*;", re.M)
USE = re.compile(r"\b(?:pub(?:\([^)]*\))?\s+)?use\s+([^;]+);")
INLINE_PATH = re.compile(r"\b((?:crate|super|self)(?:::[A-Za-z_]\w*)+)")
DEF_RES = [
    ("function", re.compile(r"\bfn\s+([A-Za-z_]\w*)")),
    ("type", re.compile(r"\b(?:struct|enum|trait|union)\s+([A-Za-z_]\w*)")),
]
KEYWORDS = {"if", "for", "while", "loop", "match", "return", "fn", "Some", "Ok", "Err", "None",
            "Box", "Vec", "String", "println", "format", "vec", "panic", "assert", "write", "writeln"}
STD = {"std", "core", "alloc"}


def expand_use(text):
    """``a::{b, c::d as e, self}`` -> [(["a","b"], "b"), (["a","c","d"], "e"), (["a"], "a")]."""
    text = " ".join(text.split())
    if "{" in text and text.endswith("}"):
        i = text.index("{")
        prefix = [p for p in text[:i].strip().rstrip(":").split("::") if p]
        out = []
        for item in split_top(text[i + 1:-1]):
            for segs, alias in expand_use(item):
                if segs == ["self"]:
                    out.append((prefix, prefix[-1] if prefix else alias))
                else:
                    out.append((prefix + segs, alias))
        return out
    m = re.match(r"(.*?)\s+as\s+(\w+)$", text)
    alias = None
    if m:
        text, alias = m.group(1), m.group(2)
    segs = [p.strip() for p in text.split("::") if p.strip()]
    return [(segs, alias or segs[-1])] if segs else []


def split_top(text):
    """Split on commas that aren't inside braces."""
    depth, cur, out = 0, "", []
    for ch in text:
        depth += (ch == "{") - (ch == "}")
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    out.append(cur)
    return [o.strip() for o in out if o.strip()]


def inline_mod_ranges(code):
    """Character ranges of inline ``mod name { ... }`` blocks (e.g. ``mod tests``)."""
    out = []
    for m in re.finditer(r"\bmod\s+\w+\s*\{", code):
        depth, i = 1, m.end()
        while i < len(code) and depth:
            depth += (code[i] == "{") - (code[i] == "}")
            i += 1
        out.append((m.end(), i))
    return out


def module_path(f):
    """(crate root key, module path) for a .rs file, or (None, None) outside a crate's src/."""
    parts = f.split("/")
    if "src" not in parts[:-1]:
        return None, None
    i = len(parts) - 1 - parts[::-1].index("src")
    root, rel = "/".join(parts[: i + 1]), parts[i + 1:]
    if rel[0] == "bin":                      # each binary is its own crate root
        return root + "/" + "/".join(rel), []
    if rel in (["lib.rs"], ["main.rs"]):
        return root, []
    if rel[-1] == "mod.rs":
        return root, rel[:-1]
    return root, rel[:-1] + [rel[-1][:-3]]


class Rust(Language):
    extensions = {".rs": "rust"}

    def index(self, graph, files):
        self.graph = graph
        self.mods = {}  # (crate root, module path tuple) -> file
        for f in files:
            root, path = module_path(f)
            if root is not None:
                key = (root, tuple(path))
                if key not in self.mods or f.endswith("lib.rs"):
                    self.mods[key] = f

    def resolve(self, f, segs):
        """Return (file, remaining segments, is_local) for a path like crate::a::b::Item."""
        root, here = module_path(f)
        if root is None or not segs:
            return None, [], False
        head, rest = segs[0], list(segs[1:])
        if head == "crate":
            base = []
        elif head == "self":
            base = list(here)
        elif head == "super":
            base = list(here[:-1])
            while rest and rest[0] == "super":
                base, rest = base[:-1], rest[1:]
        elif (root, tuple(here) + (head,)) in self.mods:   # a child module in scope
            base, rest = list(here), list(segs)
        elif (root, (head,)) in self.mods:                 # a top-level module of this crate
            base, rest = [], list(segs)
        else:
            return None, [], False
        for k in range(len(rest), -1, -1):
            hit = self.mods.get((root, tuple(base + rest[:k])))
            if hit:
                return hit, rest[k:], True
        return None, [], True

    def parse(self, graph, f, src):
        code = strip_c_like(src)
        root, here = module_path(f)
        alias_mod, alias_sym = {}, {}
        if root is not None:
            for m in MOD.finditer(code):
                hit = self.mods.get((root, tuple(here) + (m.group(1),)))
                if hit:
                    graph.add_edge(f, hit)
                    alias_mod[m.group(1)] = hit
                else:
                    graph.unresolved[f].add("mod " + m.group(1))
        inline = inline_mod_ranges(code)
        for m in USE.finditer(code):
            depth = sum(1 for a, b in inline if a <= m.start() < b)
            for segs, alias in expand_use(m.group(1)):
                if segs and segs[-1] == "*":
                    segs = segs[:-1]
                if depth and segs and segs[0] == "super":
                    # inside `mod tests { use super::*; }` each enclosing inline module absorbs one `super`
                    ups = 0
                    while ups < len(segs) and segs[ups] == "super":
                        ups += 1
                    segs = (["super"] * (ups - depth) if ups > depth else ["self"]) + segs[ups:]
                if not segs:
                    continue
                target, rest, local = self.resolve(f, segs)
                if target:
                    if graph.add_edge(f, target) or target == f:
                        if rest:
                            alias_sym[alias] = (target, rest[0])
                        else:
                            alias_mod[alias] = target
                elif local:
                    graph.unresolved[f].add("::".join(segs))
                elif segs[0] not in STD and segs[0] not in ("crate", "self", "super"):
                    graph.external[f].add(segs[0])
        for m in INLINE_PATH.finditer(code):
            segs = m.group(1).split("::")
            target, rest, _ = self.resolve(f, segs)
            if target:
                graph.add_edge(f, target)
                if len(rest) <= 1 and len(segs) >= 2:  # crate::util::helper() -> calls through "util"
                    alias_mod.setdefault(segs[-2] if rest else segs[-1], target)

        def extra(owner, fn):  # Type::new() where Type was imported with `use`
            if owner and owner in alias_sym:
                return alias_sym[owner][0] + "::" + fn
            return None

        symbols_and_calls(graph, f, code, DEF_RES, alias_mod, alias_sym, extra, KEYWORDS)
