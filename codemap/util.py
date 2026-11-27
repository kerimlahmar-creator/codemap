"""Small helpers shared by the language parsers, analyses and exporters."""

import re
from collections import deque

# --------------------------------------------------------------------- comments
# Each stripper keeps string literals and replaces comments with the same number of newlines,
# so line numbers found afterwards still match the original file.

_C_TOKENS = re.compile(
    r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n]){1,4}\'|`[^`]*`|//[^\n]*|/\*.*?\*/',
    re.S,
)
_LUA_TOKENS = re.compile(
    r'"(?:\\.|[^"\\\n])*"|\'(?:\\.|[^\'\\\n])*\'|--\[(=*)\[.*?\]\1\]|--[^\n]*|\[(=*)\[.*?\]\2\]',
    re.S,
)


def _keep_lines(text):
    return "\n" * text.count("\n")


def strip_c_like(src):
    """Remove // and /* */ comments (C, C#, Java, Go, Rust, JS/TS), keeping strings."""
    def repl(m):
        t = m.group(0)
        return _keep_lines(t) if t.startswith(("//", "/*")) else t
    return _C_TOKENS.sub(repl, src)


def strip_lua(src):
    """Remove -- and --[[ ]] comments, keeping strings (so "a--b" survives)."""
    def repl(m):
        t = m.group(0)
        return _keep_lines(t) if t.startswith("--") else t
    return _LUA_TOKENS.sub(repl, src)


def strip_hash_lines(src):
    """Remove whole-line # comments (Python, shell-like configs)."""
    return re.sub(r"(?m)^[ \t]*#.*$", "", src)


# ------------------------------------------------------------------------ lines
class LineIndex:
    """Map a character offset in ``text`` to its 1-based line number."""

    def __init__(self, text):
        self.starts = [0] + [m.end() for m in re.finditer(r"\n", text)]

    def line(self, pos):
        lo, hi = 0, len(self.starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.starts[mid] <= pos:
                lo = mid
            else:
                hi = mid - 1
        return lo + 1


# ------------------------------------------------------------------------ graphs
def reach(starts, neighbours):
    """Everything reachable from ``starts`` by repeatedly following ``neighbours(node)``,
    not counting the starts themselves."""
    starts = list(starts)
    seen, queue = set(starts), deque(starts)
    while queue:
        for nxt in neighbours(queue.popleft()) or ():
            if nxt not in seen:
                seen.add(nxt)
                queue.append(nxt)
    return seen - set(starts)


def reverse_index(pairs):
    """[(a, b), ...] -> {b: {a, ...}}"""
    out = {}
    for a, b in pairs:
        out.setdefault(b, set()).add(a)
    return out
