"""Write the interactive map: one self-contained HTML file."""

import html
import json
import os

from .._version import __version__

WEB = os.path.join(os.path.dirname(os.path.dirname(__file__)), "web")

# (file in web/vendor, CDN path, licence file in web/vendor/licenses). Order matters: dependencies first.
LIBRARIES = [
    ("cytoscape.min.js", "cytoscape@3.35.0/dist/cytoscape.min.js", "cytoscape.txt"),
    ("layout-base.js", "layout-base@2.0.1/layout-base.js", "layout-base.txt"),
    ("cose-base.js", "cose-base@2.2.0/cose-base.js", "cose-base.txt"),
    ("cytoscape-fcose.js", "cytoscape-fcose@2.2.0/cytoscape-fcose.js", "cytoscape-fcose.txt"),
    ("dagre.min.js", "@dagrejs/dagre@3.1.4/dist/dagre.min.js", "dagre.txt"),
    ("cytoscape-dagre.min.js", "cytoscape-dagre@4.1.0/dist/cytoscape-dagre.min.js", "cytoscape-dagre.txt"),
]
CDN = "https://cdn.jsdelivr.net/npm/"


def _read(*parts):
    with open(os.path.join(WEB, *parts), encoding="utf-8") as fh:
        return fh.read()


def _script(code):
    # a literal "</script" inside a library would end the tag early
    return "<script>\n" + code.replace("</script", "<\\/script") + "\n</script>"


def _icons():
    """Lucide icons as an inline SVG sprite: <svg><use href="#i-search"/></svg>."""
    folder = os.path.join(WEB, "icons")
    out = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".svg"):
            continue
        svg = _read("icons", name)
        body = svg[svg.index(">", svg.index("<svg")) + 1: svg.rindex("</svg>")]
        out.append('<symbol id="i-{}" viewBox="0 0 24 24">{}</symbol>'.format(name[:-4], " ".join(body.split())))
    return '<svg xmlns="http://www.w3.org/2000/svg" style="display:none">' + "".join(out) + "</svg>"


def _licences():
    texts = ["codemap bundles these open-source libraries:"]
    for _, cdn, lic in LIBRARIES + [(None, "lucide-static@1.82.0 (icons)", "lucide.txt")]:
        texts.append("\n== " + cdn.split("/")[0] + " ==\n" + _read("vendor", "licenses", lic).strip())
    return "<!--\n" + "\n".join(texts).replace("--", "- -") + "\n-->"


def render(data, out_path, offline=True):
    """Write the map for ``data`` (from ``scan``) to ``out_path``.

    offline=True bundles the graph libraries into the file (~0.9 MB) so it opens without internet;
    offline=False loads them from a CDN instead, for a much smaller file.
    """
    page = _read("app.html")
    if offline:
        libs = "\n".join(_script(_read("vendor", name)) for name, _, _ in LIBRARIES)
    else:
        libs = "\n".join('<script src="{}{}"></script>'.format(CDN, cdn) for _, cdn, _ in LIBRARIES)
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    replacements = {
        "<!--CODEMAP_LIBS-->": libs,
        "<!--CODEMAP_ICONS-->": _icons(),
        "/*CODEMAP_CSS*/": _read("app.css"),
        "/*CODEMAP_JS*/": _read("app.js").replace("</script", "<\\/script"),
        "<!--CODEMAP_LICENSES-->": _licences() if offline else "",
        "__CODEMAP_TITLE__": html.escape(data.get("root", "repo")),
        "__CODEMAP_VERSION__": __version__,
        "__CODEMAP_DATA__": payload,  # last: the data itself may contain any of the markers above
    }
    for marker, value in replacements.items():
        page = page.replace(marker, value)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(page)
    return out_path
