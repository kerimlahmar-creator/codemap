"""Git-derived signals: churn and hotspots from history, and the blast radius of a diff."""

import math
import re
import subprocess
from collections import defaultdict

from ..graph import callers_of, dependents


def git(root, *args):
    try:
        out = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 else None


def is_repo(root):
    return git(root, "rev-parse", "--is-inside-work-tree") is not None


def add_history(root, data, since="12 months ago"):
    """Add per-file ``churn`` (commits), ``authors`` and a 0..1 ``hotspot`` score.

    hotspot = how often a file changes x how big it is x how many files lean on it,
    normalised so the riskiest file in the repo scores 1.
    """
    if not is_repo(root):
        return
    log = git(root, "log", "--since=" + since, "--no-merges", "--no-renames", "--relative",
              "--name-only", "--pretty=format:\x01%an")
    if log is None:
        return
    churn, authors = defaultdict(int), defaultdict(set)
    author = None
    for line in log.splitlines():
        if line.startswith("\x01"):
            author = line[1:]
        elif line.strip():
            churn[line.strip()] += 1
            authors[line.strip()].add(author)

    importers = defaultdict(int)
    for e in data["edges"]:
        importers[e["target"]] += 1
    raw = {}
    for n in data["nodes"]:
        c = churn.get(n["id"], 0)
        n["churn"] = c
        n["authors"] = len(authors.get(n["id"], ()))
        raw[n["id"]] = c * math.log1p(n["loc"]) * math.sqrt(1 + importers[n["id"]])
    top = max(raw.values()) if raw else 0
    for n in data["nodes"]:
        n["hotspot"] = round(raw[n["id"]] / top, 3) if top else 0
    ranked = sorted((n for n in data["nodes"] if n["hotspot"] > 0), key=lambda n: -n["hotspot"])
    data["stats"]["hotspots"] = [n["id"] for n in ranked[:10]]
    data["stats"]["historySince"] = since


def _changed_lines(diff_text):
    """Parse ``git diff -U0`` output into {path: [[start, end], ...]} in new-file line numbers."""
    out, path = defaultdict(list), None
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            p = line[4:].strip()
            path = None if p == "/dev/null" else (p[2:] if p.startswith("b/") else p)
        elif line.startswith("@@") and path:
            m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line)
            if m:
                start, count = int(m.group(1)), int(m.group(2) or 1)
                out[path].append([start, start + max(count, 1) - 1])
    return out


def add_diff(root, data, ref):
    """Mark what changed since ``ref`` (committed + uncommitted + untracked) and what it can break."""
    if not is_repo(root):
        raise ValueError("--diff needs a git repository")
    if ref.startswith("-"):
        raise ValueError("not a git ref: " + ref)
    if git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}") is None:
        raise ValueError("unknown git ref: " + ref)
    base = (git(root, "merge-base", ref, "HEAD") or "").strip() or ref
    known = {n["id"]: n for n in data["nodes"]}

    lines = _changed_lines(git(root, "diff", "-U0", "--no-color", "--relative", base) or "")
    for p in (git(root, "ls-files", "--others", "--exclude-standard") or "").splitlines():
        if p in known:
            lines[p] = [[1, 10 ** 9]]
    changed_files = sorted(p for p in lines if p in known)

    changed_symbols = []
    for f in changed_files:
        for s in known[f]["symbols"]:
            end = s.get("end") or s["line"]
            if any(a <= end and b >= s["line"] for a, b in lines[f]):
                changed_symbols.append(f + "::" + s["name"])

    affected = sorted(dependents(data["edges"], changed_files))
    affected_symbols = sorted(callers_of(data["calls"], changed_symbols))
    data["diff"] = {
        "ref": ref,
        "base": base[:10],
        "files": changed_files,
        "symbols": sorted(changed_symbols),
        "affected": affected,
        "affectedSymbols": affected_symbols,
        "lines": {f: lines[f] for f in changed_files},
    }
    return data["diff"]
