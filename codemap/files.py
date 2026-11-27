"""Find the source files to scan and read them."""

import fnmatch
import os
import subprocess

# Third-party code and caches: skipped even when committed to git.
ALWAYS_SKIP = {
    ".git", ".hg", ".svn", "node_modules", "bower_components", "__pycache__", ".venv", "venv",
    "site-packages", ".mypy_cache", ".pytest_cache", ".tox", ".next", ".nuxt", ".turbo", ".cache",
    "coverage", "dist", "vendor", "Pods", "Packages", "DevPackages", "ServerPackages", "_Index",
}
# Usual build-output / tool folders. Only skipped when there's no git to say what's ignored,
# because real source also lives in folders with these names (src/bin/*.rs, bin/cli.js, build/...).
NO_GIT_SKIP = ALWAYS_SKIP | {"env", "build", "out", "target", "bin", "obj", "Library", "Temp", "Logs"}


def _git_files(root):
    try:
        out = subprocess.run(
            ["git", "-c", "core.quotepath=off", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=root, capture_output=True, timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    return [p for p in out.stdout.decode("utf-8", "replace").split("\0") if p]


def _walk_files(root):
    paths = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in NO_GIT_SKIP and not d.startswith(".")]
        rel_dir = os.path.relpath(dirpath, root)
        for name in filenames:
            rel = name if rel_dir == "." else os.path.join(rel_dir, name)
            paths.append(rel.replace(os.sep, "/"))
    return paths


def list_files(root, extensions, excludes=(), max_files=10000):
    """Repo-relative posix paths of source files with one of ``extensions``.

    Honours .gitignore when ``root`` is in a git repo. Returns ``(files, truncated)``.
    """
    paths = _git_files(root)
    skip = ALWAYS_SKIP
    if paths is None:
        paths, skip = _walk_files(root), NO_GIT_SKIP

    result, truncated = [], False
    for p in sorted(paths):
        parts = p.split("/")
        if any(part in skip for part in parts[:-1]):
            continue
        if os.path.splitext(p)[1].lower() not in extensions:
            continue
        if p.endswith(".d.ts") or ".min." in parts[-1]:
            continue
        if any(fnmatch.fnmatch(p, pat) or fnmatch.fnmatch(parts[-1], pat) for pat in excludes):
            continue
        if not os.path.isfile(os.path.join(root, p)):
            continue
        if len(result) >= max_files:
            truncated = True
            break
        result.append(p)
    return result, truncated


def read_text(path, limit=2_000_000):
    """File contents as text, or None for unreadable or huge (likely generated) files."""
    try:
        if os.path.getsize(path) > limit:
            return None
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None
