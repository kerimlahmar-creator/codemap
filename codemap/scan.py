"""Scan a repository: find files, let each language plugin fill the graph, add analyses."""

import os

from .analysis import history as git_history
from .analysis.flow import FlowCollector
from .files import list_files, read_text
from .graph import Graph
from .lang import EXTENSIONS, LANGUAGES, lang_of


def scan(root, excludes=(), max_files=10000, history=True, diff_ref=None):
    """Scan ``root`` and return the map as a JSON-ready dict (see docs/json-format.md).

    history   add git churn / authors / hotspot scores when the folder is a git repo
    diff_ref  git ref (branch, tag, commit) to compare against; adds a ``diff`` section
    """
    root = os.path.abspath(root)
    files, truncated = list_files(root, EXTENSIONS, excludes, max_files)
    graph = Graph(root, files, lang_of)

    for f in files:
        src = read_text(os.path.join(root, f))
        graph.sources[f] = src
        graph.loc[f] = sum(1 for line in src.splitlines() if line.strip()) if src else 0

    plugins = {}
    for cls in LANGUAGES:
        plugin = cls()  # fresh per scan, so plugins can keep indexes on self
        plugin.index(graph, [f for f in files if os.path.splitext(f)[1].lower() in cls.extensions])
        plugins.update(dict.fromkeys(cls.extensions, plugin))

    flows = FlowCollector()
    for f in files:
        src = graph.sources[f]
        if src is None:
            continue
        plugins[os.path.splitext(f)[1].lower()].parse(graph, f, src)
        try:
            flows.collect(f, lang_of(f), src)
        except Exception:  # data-flow detection is best effort; never fail a whole scan over it
            pass
    graph.sources.clear()

    data = graph.to_dict(flows.pairs(graph.file_set))
    data["stats"]["truncated"] = truncated
    if history:
        git_history.add_history(root, data)
    if diff_ref:
        git_history.add_diff(root, data, diff_ref)
    return data
