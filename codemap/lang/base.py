"""What a language plugin looks like, plus the shared symbol/call extractor."""

import re

from ..util import LineIndex


class Language:
    """One supported language. Subclass it, then add the class to ``LANGUAGES`` in ``lang/__init__.py``.

    A fresh instance is made for every scan, so indexes can live on ``self``.
    """

    #: extension -> language name shown in the map, e.g. {".ts": "typescript"}
    extensions = {}

    def index(self, graph, files):
        """Look at all of this language's files before parsing (build name -> file lookups)."""

    def parse(self, graph, f, src):
        """Add this file's imports, symbols and calls to ``graph``."""
        raise NotImplementedError


CALL_RE = re.compile(r"(?:\b([A-Za-z_$][\w$]*)\s*(?:::|[.:])\s*)?\b([A-Za-z_$][\w$]*)\s*(?:::<[^>]*>\s*)?\(")
JS_KEYWORDS = {"if", "for", "while", "switch", "return", "function", "catch", "new", "typeof", "constructor"}


def symbols_and_calls(graph, f, code, def_res, alias_mod, alias_sym, extra=None, keywords=JS_KEYWORDS):
    """Regex-based symbol and call extraction shared by every language except Python.

    def_res    [(kind, regex)] whose group 1 is the symbol name (``Module.fn`` and ``obj:fn`` keep the last part)
    alias_mod  local name -> file it refers to          (``mod.fn()``  -> file::fn)
    alias_sym  local name -> (file, symbol) it refers to (``fn()``      -> file::symbol)
    extra      optional ``(owner, fn) -> symbol id`` tried first, for language-specific rules
    A symbol's body runs until the next symbol starts, which is good enough to attribute calls.
    """
    lines = LineIndex(code)
    found = {}
    for kind, rx in def_res:
        for m in rx.finditer(code):
            short = re.split(r"[.:]", m.group(1))[-1]
            if short in keywords or short in found:
                continue
            found[short] = (m.start(), kind)
    ordered = sorted(found.items(), key=lambda kv: kv[1][0])
    local_names = set(found)
    for idx, (name, (pos, kind)) in enumerate(ordered):
        end = ordered[idx + 1][1][0] if idx + 1 < len(ordered) else len(code)
        first = lines.line(pos)
        # a symbol runs until the next one's line starts, minus trailing blank lines
        stop = code.rfind("\n", 0, end) + 1 if idx + 1 < len(ordered) else end
        last = lines.line(max(pos, len(code[:stop].rstrip()) - 1))
        graph.add_symbol(f, name, kind, first, last)
        body = code[pos:end]
        body = body.split("(", 1)[1] if "(" in body else body  # skip the definition itself
        me = f + "::" + name
        for cm in CALL_RE.finditer(body):
            owner, fn = cm.group(1), cm.group(2)
            target = extra(owner, fn) if extra else None
            if target:
                pass
            elif owner:
                if owner in alias_mod:
                    target = alias_mod[owner] + "::" + fn
            elif fn in alias_sym:
                tf, ts = alias_sym[fn]
                target = tf + "::" + ts
            elif fn in local_names:
                target = f + "::" + fn
            if target:
                graph.add_call(me, target)
