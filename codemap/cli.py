"""Command-line interface: ``codemap [path] [options]``."""

import argparse
import json
import os
import re
import sys
import tempfile
import time
import webbrowser
from pathlib import Path

from ._version import __version__
from .export.html import render
from .files import read_text
from .scan import scan

EDITORS = {
    "vscode": "vscode://file/{path}:{line}",
    "cursor": "cursor://file/{path}:{line}",
    "zed": "zed://file/{path}:{line}",
    "idea": "idea://open?file={path}&line={line}",
}
SOURCE_LIMIT = 300_000  # bytes per file embedded with --source


def build_parser():
    p = argparse.ArgumentParser(
        prog="codemap",
        description="Turn a repository into an interactive map of which files and functions depend on which.",
    )
    p.add_argument("path", nargs="?", default=".", help="repository to scan (default: current folder)")
    p.add_argument("-o", "--out", metavar="FILE",
                   help="where to write the map. Default: a temp file that opens in your browser, "
                        "so nothing lands in the folder you're in")
    p.add_argument("--diff", metavar="REF",
                   help="highlight what changed since a git branch/tag/commit (e.g. main) and what it can break")
    p.add_argument("--obsidian", metavar="VAULT",
                   help="also export one linked note per file into this Obsidian vault (under codemap/<repo>/)")
    p.add_argument("--json", metavar="FILE", help="also write the raw graph as JSON (see docs/json-format.md)")
    p.add_argument("--source", action="store_true",
                   help="embed source code so the side panel can show each function (bigger file; "
                        "don't share it if the code is private)")
    p.add_argument("--editor", choices=sorted(EDITORS),
                   help="add 'open in editor' links (embeds this repo's absolute path in the file)")
    p.add_argument("--cdn", action="store_true",
                   help="load the graph libraries from the internet instead of bundling them (~0.9 MB smaller)")
    p.add_argument("--no-history", action="store_true", help="skip git history (churn and hotspots)")
    p.add_argument("-x", "--exclude", action="append", default=[], metavar="GLOB",
                   help="skip files matching this glob, e.g. -x 'tests/*' (repeatable)")
    p.add_argument("--max-files", type=int, default=10000, help="stop after this many files (default: 10000)")
    p.add_argument("--open", action="store_true", help="open the map in your browser (default when -o is not given)")
    p.add_argument("--no-open", action="store_true", help="never open a browser")
    p.add_argument("--version", action="version", version="codemap " + __version__)
    return p


def summary(data):
    s = data["stats"]
    parts = ["{files} files", "{edges} imports", "{symbols} functions/classes", "{calls} calls"]
    if s["flows"]:
        parts.append("{flows} data-flow links")
    if s["cycleEdges"]:
        parts.append("{cycleEdges} edges in import cycles")
    if s["unresolved"]:
        parts.append("{unresolved} unresolved imports")
    return ", ".join(parts).format(**s)


def main(argv=None):
    p = build_parser()
    args = p.parse_args(argv)
    if not os.path.isdir(args.path):
        p.error("not a folder: " + args.path)
    root = os.path.abspath(args.path)

    t0 = time.time()
    try:
        data = scan(root, excludes=args.exclude, max_files=args.max_files,
                    history=not args.no_history, diff_ref=args.diff)
    except ValueError as err:
        p.error(str(err))
    if not data["stats"]["files"]:
        print("codemap: no supported source files found in " + root, file=sys.stderr)
        return 1

    if args.source:
        data["sources"] = {}
        for n in data["nodes"]:
            text = read_text(os.path.join(root, n["id"]), SOURCE_LIMIT)
            if text is not None:
                data["sources"][n["id"]] = text
    if args.editor:
        data["editor"] = {"url": EDITORS[args.editor], "root": Path(root).as_posix()}

    out = args.out
    if not out:
        folder = os.path.join(tempfile.gettempdir(), "codemap")
        os.makedirs(folder, exist_ok=True)
        out = os.path.join(folder, re.sub(r"[^\w.-]+", "-", data["root"]) + ".html")
    render(data, out, offline=not args.cdn)
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=1)

    print("codemap: {} ({:.1f}s)".format(summary(data), time.time() - t0))
    if data["stats"].get("truncated"):
        print("codemap: warning: stopped at --max-files {}; the map is incomplete. Raise it or exclude "
              "folders with -x.".format(args.max_files), file=sys.stderr)
    if data.get("diff"):
        d = data["diff"]
        print("diff vs {}: {} files / {} functions changed, {} more files and {} functions can be affected".format(
            d["ref"], len(d["files"]), len(d["symbols"]), len(d["affected"]), len(d["affectedSymbols"])))
    print("wrote " + os.path.abspath(out))

    if args.obsidian:
        from .export.obsidian import export
        try:
            print("wrote Obsidian notes to " + export(data, args.obsidian))
        except (OSError, RuntimeError) as err:
            print("codemap: obsidian export failed: " + str(err), file=sys.stderr)
            return 1
    if (args.open or not args.out) and not args.no_open:
        webbrowser.open(Path(os.path.abspath(out)).as_uri())
    return 0
