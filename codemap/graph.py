"""The in-memory graph that language parsers fill in, and its JSON form."""

import os
from collections import defaultdict

from .util import reach, reverse_index

SCHEMA_VERSION = 1


class Graph:
    """Files, imports between them, the functions they define and the calls between those.

    Language parsers only talk to this class: ``add_edge``, ``add_symbol``, ``add_call``,
    ``external`` and ``unresolved``. Symbol ids are ``"path/to/file::name"``.
    """

    def __init__(self, root, files, lang_of):
        self.root = root
        self.files = files
        self.file_set = set(files)
        self.lang_of = lang_of
        self.sources = {}                   # file -> text (None if unreadable)
        self.loc = {}                       # file -> non-blank lines
        self.edges = defaultdict(set)       # file -> {imported file}
        self.symbols = defaultdict(list)    # file -> [{name, kind, line, end}]
        self.calls = defaultdict(set)       # symbol id -> {called symbol id}
        self.external = defaultdict(set)    # file -> {third-party package}
        self.unresolved = defaultdict(set)  # file -> {local-looking import that matched no file}

    def add_edge(self, src, dst):
        """Record that ``src`` imports ``dst``. Returns False for self-imports and unknown files."""
        if dst and dst != src and dst in self.file_set:
            self.edges[src].add(dst)
            return True
        return False

    def add_symbol(self, f, name, kind, line, end=None):
        self.symbols[f].append({"name": name, "kind": kind, "line": line, "end": max(line, end or line)})

    def add_call(self, src, dst):
        if src != dst:
            self.calls[src].add(dst)

    # ----------------------------------------------------------------- output
    def to_dict(self, flows=()):
        known = {f + "::" + s["name"] for f, syms in self.symbols.items() for s in syms}
        calls = {}
        for src, dsts in self.calls.items():
            good = sorted(d for d in dsts if d in known)
            if src in known and good:
                calls[src] = good

        edge_list = sorted((s, d) for s, ds in self.edges.items() for d in ds)
        cyclic = cycle_edges(self.files, self.edges)
        indeg = defaultdict(int)
        for _, d in edge_list:
            indeg[d] += 1
        groups = group_names(self.files)
        flows = list(flows)

        nodes = [{
            "id": f,
            "lang": self.lang_of(f),
            "loc": self.loc.get(f, 0),
            "group": groups[f],
            "symbols": sorted(self.symbols.get(f, []), key=lambda s: s["line"]),
            "external": sorted(self.external.get(f, [])),
            "unresolved": sorted(self.unresolved.get(f, [])),
        } for f in self.files]

        return {
            "schema": SCHEMA_VERSION,
            "root": os.path.basename(os.path.abspath(self.root)),
            "nodes": nodes,
            "edges": [{"source": s, "target": d, "cycle": (s, d) in cyclic} for s, d in edge_list],
            "calls": calls,
            "flows": flows,
            "stats": {
                "files": len(nodes),
                "edges": len(edge_list),
                "symbols": len(known),
                "calls": sum(len(v) for v in calls.values()),
                "cycleEdges": len(cyclic),
                "flows": len(flows),
                "unresolved": sum(len(v) for v in self.unresolved.values()),
                "loc": sum(self.loc.values()),
                "languages": sorted({self.lang_of(f) for f in self.files}),
                "mostImported": [f for f, _ in sorted(indeg.items(), key=lambda kv: (-kv[1], kv[0]))[:5]],
            },
        }


# ----------------------------------------------------------- queries on the JSON
def dependents(edges, files):
    """Every file that imports any of ``files``, directly or through other files."""
    rev = reverse_index((e["source"], e["target"]) for e in edges)
    return reach(files, lambda f: rev.get(f))


def callers_of(calls, symbols):
    """Every function that calls any of ``symbols``, directly or through other functions."""
    rev = reverse_index((s, d) for s, ds in calls.items() for d in ds)
    return reach(symbols, lambda s: rev.get(s))


# ------------------------------------------------------------------- helpers
def group_names(files):
    """Colour group per file: its top folder, or top two folders when one top folder holds most files."""
    top = defaultdict(int)
    for f in files:
        top[f.split("/")[0] if "/" in f else "(root)"] += 1
    dominant = max(top, key=top.get) if top else None
    split = dominant and dominant != "(root)" and top[dominant] > 0.6 * len(files)
    out = {}
    for f in files:
        parts = f.split("/")
        if len(parts) == 1:
            out[f] = "(root)"
        elif split and parts[0] == dominant and len(parts) > 2:
            out[f] = parts[0] + "/" + parts[1]
        else:
            out[f] = parts[0]
    return out


def cycle_edges(files, edges):
    """Edges that sit inside a strongly connected component, i.e. are part of an import cycle
    (iterative Tarjan, so deep import chains can't hit Python's recursion limit)."""
    index, low, on_stack, stack, comp = {}, {}, set(), [], {}
    counter = 0
    for start in files:
        if start in index:
            continue
        index[start] = low[start] = counter
        counter += 1
        stack.append(start)
        on_stack.add(start)
        work = [(start, iter(sorted(edges.get(start, ()))))]
        while work:
            node, it = work[-1]
            advanced = False
            for nxt in it:
                if nxt not in index:
                    index[nxt] = low[nxt] = counter
                    counter += 1
                    stack.append(nxt)
                    on_stack.add(nxt)
                    work.append((nxt, iter(sorted(edges.get(nxt, ())))))
                    advanced = True
                    break
                if nxt in on_stack:
                    low[node] = min(low[node], index[nxt])
            if advanced:
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index[node]:
                while True:
                    w = stack.pop()
                    on_stack.discard(w)
                    comp[w] = node
                    if w == node:
                        break
    return {(s, d) for s, ds in edges.items() for d in ds if comp.get(s) == comp.get(d)}
