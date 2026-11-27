"""JavaScript and TypeScript: import/export/require, tsconfig path aliases, functions and calls."""

import json
import os
import posixpath
import re

from ..files import read_text
from ..util import strip_c_like
from .base import Language, symbols_and_calls

JS_EXTS = [".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts"]
ASSET_EXTS = {
    ".css", ".scss", ".sass", ".less", ".svg", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico",
    ".json", ".md", ".mdx", ".html", ".txt", ".woff", ".woff2", ".ttf", ".otf", ".wasm", ".vue",
    ".svelte", ".astro", ".graphql", ".gql", ".yml", ".yaml", ".mp3", ".mp4", ".wav",
}
# The clause is a run of identifier/brace/comma/space characters. (Don't add an `as`
# alternative: \w already matches it, and the overlap made this pattern exponential.)
IMPORT_RE = re.compile(
    r"""(?:^|[;\n}])\s*(?:import|export)\s+(?:type\s+)?([\w$*{}\s,]*?)\s*(?:from\s*)?['"]([^'"\n]+)['"]""")
REQUIRE_RE = re.compile(
    r"""(?:(?:const|let|var)\s+(\w+)\s*=\s*)?(?:require|import)\s*\(\s*['"]([^'"\n]+)['"]\s*\)""")
DEF_RES = [
    ("function", re.compile(r"\bfunction\s*\*?\s*([A-Za-z_$][\w$]*)\s*\(")),
    ("class", re.compile(r"\bclass\s+([A-Za-z_$][\w$]*)")),
    ("function", re.compile(
        r"\b(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*(?::[^=\n]+)?=\s*(?:async\s+)?"
        r"(?:function\b|\([^)]*\)\s*(?::[^=\n]+)?=>|[A-Za-z_$][\w$]*\s*=>)")),
]


def package_name(spec):
    parts = spec.split("/")
    if spec.startswith("@") and len(parts) > 1:
        return parts[0] + "/" + parts[1]
    return parts[0]


def load_ts_aliases(root):
    """compilerOptions.paths from tsconfig.json / jsconfig.json (comments and trailing commas tolerated)."""
    aliases = []
    for name in ("tsconfig.json", "jsconfig.json"):
        text = read_text(os.path.join(root, name))
        if not text:
            continue
        text = re.sub(r",(\s*[}\]])", r"\1", strip_c_like(text))
        try:
            opts = json.loads(text).get("compilerOptions", {})
        except ValueError:
            continue
        base = opts.get("baseUrl", ".")
        for key, targets in (opts.get("paths") or {}).items():
            aliases.append((key.rstrip("*"), [posixpath.normpath(posixpath.join(base, t.rstrip("*"))) for t in targets]))
    return sorted(aliases, key=lambda a: -len(a[0]))


class JavaScript(Language):
    extensions = {
        ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
        ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript", ".cts": "typescript",
    }

    def index(self, graph, files):
        self.graph = graph
        self.aliases = load_ts_aliases(graph.root)

    def is_local(self, spec):
        return spec.startswith((".", "@/", "~/")) or any(
            spec == p.rstrip("/") or spec.startswith(p) for p, _ in self.aliases)

    def missing(self, f, spec):
        spec = spec.split("?")[0]
        if posixpath.splitext(spec)[1].lower() in ASSET_EXTS:
            return
        if self.is_local(spec):
            self.graph.unresolved[f].add(spec)
        else:
            self.graph.external[f].add(package_name(spec))

    def resolve(self, src, spec):
        spec = spec.split("?")[0]
        candidates = []
        if spec.startswith("."):
            candidates.append(posixpath.normpath(posixpath.join(posixpath.dirname(src), spec)))
        else:
            for prefix, targets in self.aliases:
                if spec == prefix.rstrip("/") or spec.startswith(prefix):
                    rest = spec[len(prefix):] if spec.startswith(prefix) else ""
                    candidates += [posixpath.normpath(posixpath.join(t, rest)) for t in targets]
            for prefix in ("@/", "~/"):
                if spec.startswith(prefix):
                    candidates += ["src/" + spec[2:], spec[2:]]
        for base in candidates:
            stem, ext = posixpath.splitext(base)
            options = [base]
            if ext in (".js", ".jsx", ".mjs", ".cjs"):  # TS ESM imports name the .js output
                options += [stem + e for e in JS_EXTS]
            options += [base + e for e in JS_EXTS] + [base + "/index" + e for e in JS_EXTS]
            for opt in options:
                if opt in self.graph.file_set:
                    return opt
        return None

    def parse(self, graph, f, src):
        code = strip_c_like(src)
        alias_mod, alias_sym = {}, {}
        for m in IMPORT_RE.finditer(code):
            clause, spec = (m.group(1) or "").strip(), m.group(2)
            target = self.resolve(f, spec)
            if not graph.add_edge(f, target):
                if target is None:
                    self.missing(f, spec)
                continue
            ns = re.search(r"\*\s+as\s+(\w+)", clause)
            if ns:
                alias_mod[ns.group(1)] = target
            named = re.search(r"\{([^}]*)\}", clause)
            if named:
                for item in named.group(1).split(","):
                    item = item.strip().replace("type ", "")
                    if item:
                        bits = re.split(r"\s+as\s+", item)
                        alias_sym[bits[-1].strip()] = (target, bits[0].strip())
            default = re.match(r"^(\w+)", clause)
            if default and default.group(1) != "type":
                alias_mod[default.group(1)] = target
        for m in REQUIRE_RE.finditer(code):
            target = self.resolve(f, m.group(2))
            if graph.add_edge(f, target):
                if m.group(1):
                    alias_mod[m.group(1)] = target
            elif target is None:
                self.missing(f, m.group(2))
        symbols_and_calls(graph, f, code, DEF_RES, alias_mod, alias_sym)
