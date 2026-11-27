"""Find where data flows between files at runtime, beyond imports.

Each detector records *senders* and *receivers* under a key; files on both sides of the
same key are linked. Detected kinds:

  remote    Roblox RemoteEvent / RemoteFunction   FireServer -> OnServerEvent, FireClient -> OnClientEvent
  bindable  Roblox BindableEvent                  :Fire() -> .Event:Connect
  knit      Knit services / controllers           GetService("X") -> CreateService{Name="X"}
  http      HTTP calls -> route handlers          fetch/axios/requests -> Express/FastAPI/Flask/Django/Next.js
  event     Named events                          .emit("x") -> .on("x")  (Node, Socket.IO)
"""

import re
from collections import defaultdict

from ..util import LineIndex, strip_c_like, strip_hash_lines, strip_lua

# ---------------------------------------------------------------- Roblox
# identifier, then any number of .name / :name / ("string", ...) steps. Written so each step
# starts with a separator: no two ways to split the same text, so no catastrophic backtracking.
_EXPR = r"((?<![\w.:])[A-Za-z_]\w*(?:\s*[.:]\s*[A-Za-z_]\w*|\s*\(\s*[\"'][^\"'\n]*[\"'][^()\n]*\))*)"
REMOTE_SEND = re.compile(_EXPR + r"\s*:\s*(FireServer|InvokeServer|FireClient|FireAllClients|InvokeClient)\s*\(")
REMOTE_RECV = re.compile(_EXPR + r"\.(OnServerEvent|OnClientEvent)\s*:\s*Connect\b|"
                         + _EXPR + r"\.(OnServerInvoke|OnClientInvoke)\s*=")
BINDABLE_SEND = re.compile(_EXPR + r"\s*:\s*Fire\s*\(")
BINDABLE_RECV = re.compile(_EXPR + r"\.Event\s*:\s*Connect\b")
LUA_ASSIGN = re.compile(r"^[ \t]*(?:local\s+)?([\w.]+)\s*(?::\s*[\w?<>.]+\s*)?=\s*([^\n]+)$", re.M)
KNIT_CREATE = re.compile(r"Knit\.Create(Service|Controller)\s*\(?\s*\{[^}]*?\bName\s*=\s*[\"'](\w+)[\"']", re.S)
KNIT_GET = re.compile(r"Knit\.Get(Service|Controller)\s*\(\s*[\"'](\w+)[\"']\s*\)")
TO_SERVER = {"FireServer", "InvokeServer"}
INSTANCE_CLASSES = {"RemoteEvent", "RemoteFunction", "UnreliableRemoteEvent", "BindableEvent", "BindableFunction"}

# ------------------------------------------------------------------ HTTP
_Q = r"([`'\"])"
JS_FETCH = re.compile(r"\bfetch\s*\(\s*" + _Q + r"(.*?)\1")
JS_CLIENT_CALL = re.compile(r"\b([\w$]+)\.(get|post|put|patch|delete)\s*(?:<[^>\n]*>)?\(\s*" + _Q + r"(.*?)\3")
JS_ROUTE = re.compile(r"\b([\w$]+)\.(get|post|put|patch|delete|all)\s*\(\s*" + _Q + r"(/.*?)\3\s*,")
PY_CALL = re.compile(r"\b([\w.]+)\.(get|post|put|patch|delete)\s*\(\s*f?" + _Q + r"(.*?)\3")
PY_ROUTE = re.compile(r"@([\w.]+)\.(get|post|put|patch|delete|route|api_route|websocket)\s*\(\s*" + _Q + r"(/.*?)\3"
                      r"([^)\n]*)")
DJANGO_PATH = re.compile(r"\b(?:re_)?path\s*\(\s*r?" + _Q + r"(.*?)\1")
NEXT_METHOD = re.compile(r"export\s+(?:async\s+)?(?:function|const)\s+(GET|POST|PUT|PATCH|DELETE)\b")
SENDER_OBJECTS = {"axios", "api", "http", "client", "request", "ky", "$http", "instance", "fetcher",
                  "requests", "httpx", "session", "self.client", "self.session", "superagent"}
ROUTER_OBJECTS = {"app", "router", "server", "fastify", "route", "routes", "r", "express", "hono", "koa"}

# ---------------------------------------------------------------- events
EVENT_SEND = re.compile(r"\.emit\s*\(\s*" + _Q + r"([\w:./-]+)\1")
EVENT_RECV = re.compile(r"\.(?:on|once|addListener)\s*\(\s*" + _Q + r"([\w:./-]+)\1")
GENERIC_EVENTS = {
    "data", "end", "error", "close", "open", "message", "connection", "connect", "disconnect", "click",
    "load", "ready", "exit", "change", "input", "submit", "finish", "drain", "readable", "request",
    "response", "listening", "timeout", "keydown", "keyup", "resize", "scroll", "SIGINT", "SIGTERM",
    "uncaughtException", "unhandledRejection", "beforeExit", "warning", "pipe", "unpipe", "close",
}

MAX_PER_KEY = 200


def remote_name(expr, varmap):
    """Best guess at a remote's name from the expression it is used through, or None."""
    expr = re.sub(r"\s+", "", expr).strip(".:")
    if expr in varmap:
        return varmap[expr]
    m = re.search(r"\(\s*[\"']([^\"']+)[\"'][^()]*\)$", expr)
    if m:
        return m.group(1)
    parts = [p for p in re.split(r"[.:]", expr) if p]
    if len(parts) < 2 or (len(parts) == 2 and parts[0] == "self"):
        return None  # a bare variable we could not trace: guessing would link unrelated files
    return parts[-1]


def norm_route(path):
    """'/api/users/${id}?x=1' -> ('api', 'users', '*'); None for external or non-path strings."""
    p = path.strip()
    m = re.match(r"https?://([^/]+)(/.*)?$", p)
    if m:
        if not re.match(r"(localhost|127\.0\.0\.1|0\.0\.0\.0)(:\d+)?$", m.group(1)):
            return None
        p = m.group(2) or "/"
    p = re.sub(r"^(\$\{[^}]*\}|\{[^}]*\})+", "", p)
    p = p.split("?")[0].split("#")[0]
    if not p.startswith("/"):
        if re.match(r"^[\w-]+/", p):
            p = "/" + p
        else:
            return None
    segs = []
    for s in p.split("/"):
        if not s:
            continue
        if s.startswith((":", "{", "<", "[", "$", "*")) or "${" in s or "{" in s:
            segs.append("*")
        else:
            segs.append(s.lower())
    return tuple(segs)


def routes_match(send, recv):
    def same(a, b):
        return len(a) == len(b) and all(x == y or x == "*" or y == "*" for x, y in zip(a, b))
    if same(send, recv):
        return True
    return len(recv) >= 2 and len(send) > len(recv) and same(send[-len(recv):], recv)


def methods_match(a, b):
    loose = (None, "ALL", "ROUTE", "API_ROUTE", "USE")
    return a in loose or b in loose or a == b


class FlowCollector:
    def __init__(self):
        self.send = defaultdict(list)   # (kind, key) -> [(file, line)]
        self.recv = defaultdict(list)
        self.http_send = []             # (file, line, method, route, label)
        self.http_recv = []

    # -------------------------------------------------------------- collect
    def collect(self, f, lang, src):
        if lang == "luau":
            code = strip_lua(src)
            self._line = LineIndex(code).line
            self._roblox(f, code)
        elif lang in ("javascript", "typescript"):
            code = strip_c_like(src)
            self._line = LineIndex(code).line
            self._js_http(f, code)
            self._events(f, code)
        elif lang == "python":
            code = strip_hash_lines(src)
            self._line = LineIndex(code).line
            self._py_http(f, code)
            self._events(f, code)

    def _roblox(self, f, code):
        varmap = {}
        for m in LUA_ASSIGN.finditer(code):
            lhs, value = m.group(1), re.sub(r"\s*::.*$", "", m.group(2).strip())
            if value.startswith("Instance.new"):
                # Module.Changed = Instance.new("BindableEvent") -> known by its field name
                if "." in lhs:
                    varmap[lhs] = lhs.rsplit(".", 1)[1]
                continue
            name = remote_name(value, {})
            if name and name not in INSTANCE_CLASSES:
                varmap[lhs] = name
        for m in REMOTE_SEND.finditer(code):
            name = remote_name(m.group(1), varmap)
            if name:
                side = "server" if m.group(2) in TO_SERVER else "client"
                self.send[("remote", side + ":" + name)].append((f, self._line(m.start())))
        for m in REMOTE_RECV.finditer(code):
            expr, which = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
            name = remote_name(expr, varmap)
            if name:
                side = "server" if "Server" in which else "client"
                self.recv[("remote", side + ":" + name)].append((f, self._line(m.start())))
        for m in BINDABLE_SEND.finditer(code):
            name = remote_name(m.group(1), varmap)
            if name:
                self.send[("bindable", name)].append((f, self._line(m.start())))
        for m in BINDABLE_RECV.finditer(code):
            name = remote_name(m.group(1), varmap)
            if name:
                self.recv[("bindable", name)].append((f, self._line(m.start())))
        for m in KNIT_CREATE.finditer(code):
            self.recv[("knit", m.group(1).lower() + ":" + m.group(2))].append((f, self._line(m.start())))
        for m in KNIT_GET.finditer(code):
            self.send[("knit", m.group(1).lower() + ":" + m.group(2))].append((f, self._line(m.start())))

    def _js_http(self, f, code):
        for m in JS_FETCH.finditer(code):
            route = norm_route(m.group(2))
            if route is not None:
                tail = code[m.end():m.end() + 300]
                mm = re.search(r"method\s*:\s*['\"`](\w+)", tail.split("fetch(")[0])
                method = mm.group(1).upper() if mm else "GET"
                self.http_send.append((f, self._line(m.start()), method, route, m.group(2)))
        for m in JS_CLIENT_CALL.finditer(code):
            obj = m.group(1)
            if obj in SENDER_OBJECTS or obj.endswith(("Api", "API", "Client", "client")):
                route = norm_route(m.group(4))
                if route is not None:
                    self.http_send.append((f, self._line(m.start()), m.group(2).upper(), route, m.group(4)))
        for m in JS_ROUTE.finditer(code):
            obj = m.group(1)
            if obj in ROUTER_OBJECTS or obj.endswith(("Router", "router", "App", "app")):
                route = norm_route(m.group(4))
                if route is not None:
                    self.http_recv.append((f, self._line(m.start()), m.group(2).upper(), route, m.group(4)))
        nm = re.search(r"(?:^|/)pages/api/(.+?)(?:/index)?\.(?:ts|tsx|js|jsx)$", f) or \
            re.search(r"(?:^|/)app/(?:(.*)/)?route\.(?:ts|js)$", f) or \
            re.search(r"(?:^|/)routes/(?:(.*)/)?\+server\.(?:ts|js)$", f)
        if nm:
            path = "/" + "/".join(p for p in (nm.group(1) or "").split("/") if not p.startswith("("))
            if "pages/api/" in f:
                path = "/api" + path
            route = norm_route(path)
            methods = NEXT_METHOD.findall(code) or [None]
            for method in methods:
                self.http_recv.append((f, 1, method, route, path))

    def _py_http(self, f, code):
        for m in PY_CALL.finditer(code):
            obj = m.group(1)
            if obj in SENDER_OBJECTS or obj.endswith(("client", "session")):
                route = norm_route(m.group(4))
                if route is not None:
                    self.http_send.append((f, self._line(m.start()), m.group(2).upper(), route, m.group(4)))
        for m in PY_ROUTE.finditer(code):
            method = m.group(2).upper()
            if method == "ROUTE":
                mm = re.search(r"methods\s*=\s*\[\s*['\"](\w+)", m.group(5))
                method = mm.group(1).upper() if mm else None
            route = norm_route(m.group(4))
            if route is not None:
                self.http_recv.append((f, self._line(m.start()), method, route, m.group(4)))
        if f.endswith("urls.py"):
            for m in DJANGO_PATH.finditer(code):
                raw = m.group(2).lstrip("^").rstrip("$")
                route = norm_route("/" + raw)
                if route:
                    self.http_recv.append((f, self._line(m.start()), None, route, "/" + raw))

    def _events(self, f, code):
        for m in EVENT_SEND.finditer(code):
            if m.group(2) not in GENERIC_EVENTS:
                self.send[("event", m.group(2))].append((f, self._line(m.start())))
        for m in EVENT_RECV.finditer(code):
            if m.group(2) not in GENERIC_EVENTS:
                self.recv[("event", m.group(2))].append((f, self._line(m.start())))

    # ---------------------------------------------------------------- pair
    def pairs(self, file_set):
        out = {}

        def add(kind, name, sf, sl, rf, rl):
            if sf == rf or sf not in file_set or rf not in file_set:
                return
            key = (kind, name, sf, rf)
            if key not in out:
                out[key] = {"kind": kind, "name": name, "source": sf, "target": rf,
                            "sourceLine": sl, "targetLine": rl}

        for key, senders in self.send.items():
            receivers = self.recv.get(key)
            if not receivers:
                continue
            kind, name = key
            label = name.split(":", 1)[1] if kind in ("remote", "knit") else name
            count = 0
            for sf, sl in senders:
                for rf, rl in receivers:
                    if count >= MAX_PER_KEY:
                        break
                    add(kind, label, sf, sl, rf, rl)
                    count += 1
        for sf, sl, sm, sroute, slabel in self.http_send:
            for rf, rl, rm, rroute, rlabel in self.http_recv:
                if methods_match(sm, rm) and routes_match(sroute, rroute):
                    add("http", (sm or "ANY") + " " + rlabel, sf, sl, rf, rl)
        return sorted(out.values(), key=lambda x: (x["kind"], x["name"], x["source"], x["target"]))
