"""Python: parsed with ``ast``, so imports, definitions and calls are exact."""

import ast
from collections import defaultdict

from .base import Language


class Python(Language):
    extensions = {".py": "python"}

    def index(self, graph, files):
        self.graph = graph
        self.modules = defaultdict(list)  # dotted suffix ("pkg.mod", "mod") -> [file]
        self.packages = set()             # dotted package names that exist locally
        for f in files:
            parts = f[:-3].split("/")
            if parts[-1] == "__init__":
                parts = parts[:-1]
            for i in range(len(parts)):
                self.modules[".".join(parts[i:])].append(f)
            dirs = f.split("/")[:-1]
            for i in range(len(dirs)):
                self.packages.add(".".join(dirs[i:]))

    # ------------------------------------------------------------ resolution
    def resolve(self, dotted, src=None):
        """Absolute module name -> file. With several matches (two ``utils.py``), prefer the one
        sharing the most folders with the importing file, then the shallowest."""
        cands = self.modules.get(dotted)
        if not cands:
            return None
        here = src.split("/")[:-1] if src else []

        def shared(c):
            n = 0
            for a, b in zip(here, c.split("/")[:-1]):
                if a != b:
                    break
                n += 1
            return n
        return min(cands, key=lambda c: (-shared(c), c.count("/"), c))

    def resolve_relative(self, src, module, level):
        base = src.split("/")[:-1]
        if level > 1:
            base = base[: len(base) - (level - 1)]
        parts = base + (module.split(".") if module else [])
        for cand in ("/".join(parts) + ".py", "/".join(parts + ["__init__.py"])):
            if cand in self.graph.file_set:
                return cand
        return None

    def missing(self, f, module, level):
        if level:
            self.graph.unresolved[f].add("." * level + (module or ""))
        elif module:
            top = module.split(".")[0]
            if "." in module and top in self.packages:
                self.graph.unresolved[f].add(module)
            else:
                self.graph.external[f].add(top)

    # ----------------------------------------------------------------- parse
    def parse(self, graph, f, src):
        try:
            tree = ast.parse(src)
        except (SyntaxError, ValueError):
            return
        alias_mod = {}   # local name -> file
        alias_sym = {}   # local name -> (file, symbol)

        def resolve(module, level):
            if level:
                return self.resolve_relative(f, module, level)
            return self.resolve(module, f) if module else None

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for a in node.names:
                    target = self.resolve(a.name, f)
                    if graph.add_edge(f, target):
                        alias_mod[a.asname or a.name] = target
                    elif target is None:
                        self.missing(f, a.name, 0)
            elif isinstance(node, ast.ImportFrom):
                base = node.module or ""
                base_file = resolve(base, node.level)
                found_any = False
                for a in node.names:
                    local = a.asname or a.name
                    if a.name != "*":
                        sub = resolve((base + "." + a.name) if base else a.name, node.level)
                        if sub and sub != f:
                            graph.add_edge(f, sub)
                            alias_mod[local] = sub
                            found_any = True
                            continue
                    if base_file and base_file != f:
                        graph.add_edge(f, base_file)
                        if a.name != "*":
                            alias_sym[local] = (base_file, a.name)
                        found_any = True
                if not found_any:
                    self.missing(f, base, node.level)

        def end(node):
            return getattr(node, "end_lineno", None) or node.lineno

        top_names, defs = set(), []  # defs: (qualified name, node, class name)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                top_names.add(node.name)
                defs.append((node.name, node, None))
                graph.add_symbol(f, node.name, "function", node.lineno, end(node))
            elif isinstance(node, ast.ClassDef):
                top_names.add(node.name)
                graph.add_symbol(f, node.name, "class", node.lineno, end(node))
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        q = node.name + "." + item.name
                        defs.append((q, item, node.name))
                        graph.add_symbol(f, q, "method", item.lineno, end(item))

        for qname, dnode, cls in defs:
            me = f + "::" + qname

            def ref(expr, cls=cls):
                """The symbol id an expression refers to, if we can tell."""
                if isinstance(expr, ast.Name):
                    if expr.id in top_names:
                        return f + "::" + expr.id
                    if expr.id in alias_sym:
                        tf, ts = alias_sym[expr.id]
                        return tf + "::" + ts
                    return None
                if isinstance(expr, ast.Attribute):
                    owner = expr.value
                    if isinstance(owner, ast.Name):
                        if owner.id in ("self", "cls") and cls:
                            return f + "::" + cls + "." + expr.attr
                        if owner.id in alias_mod:
                            return alias_mod[owner.id] + "::" + expr.attr
                    inner = ref(owner.func if isinstance(owner, ast.Call) else owner)  # Cls().method()
                    return inner + "." + expr.attr if inner else None
                return None

            for sub in ast.walk(dnode):
                if isinstance(sub, ast.Call):
                    target = ref(sub.func)
                    if target:
                        graph.add_call(me, target)
