"""Shared by Java and C#: type and method patterns, and turning visible types into links."""

import re

from .base import symbols_and_calls

IDENT = re.compile(r"\b[A-Za-z_]\w*\b")
TYPE_DECL = re.compile(r"\b(?:class|interface|enum|record|struct)\s+([A-Z]\w*)")
METHOD_DEF = re.compile(
    r"^[ \t]*(?:\[[^\]\n]*\]\s*|@\w+(?:\([^)\n]*\))?\s+)*"
    r"(?:(?:public|private|protected|internal|static|final|abstract|synchronized|native|default|"
    r"override|virtual|async|sealed|extern|unsafe|new|partial|readonly)\s+)*"
    r"(?:<[^>\n]+>\s+)?[\w<>\[\],.?]+(?:<[^>\n]*>)?\s+([A-Za-z_]\w*)\s*(?:<[^>\n]*>)?\s*\([^;{]*?\)\s*"
    r"(?:throws\s+[\w.,\s]+)?(?:where[^{\n]*)?(?:\{|=>)",
    re.M,
)
DEF_RES = [("class", TYPE_DECL), ("method", METHOD_DEF)]
KEYWORDS = {"if", "for", "foreach", "while", "switch", "catch", "return", "new", "else", "using",
            "lock", "synchronized", "throw", "typeof", "sizeof", "nameof", "base", "this", "super"}


def link_visible_types(graph, f, code, visible):
    """``visible``: type name -> file, for every type this file can see and actually mentions."""
    for tf in set(visible.values()):
        graph.add_edge(f, tf)
    alias_sym = {t: (tf, t) for t, tf in visible.items()}   # new Type(...) -> the class

    def extra(owner, fn):                                    # Type.staticMethod(...)
        if owner and owner in visible:
            return visible[owner] + "::" + fn
        return None

    symbols_and_calls(graph, f, code, DEF_RES, {}, alias_sym, extra, KEYWORDS)
