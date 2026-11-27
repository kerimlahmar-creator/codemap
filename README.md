# codemap

**Point it at any repo, get an interactive map of your code.** See which files talk to which, where data flows at runtime, where your import cycles are, and exactly what breaks if you change a file or function.

**No AI. No tokens. Your code never leaves your machine.** codemap reads your code directly, so the map is exact, takes seconds, and is the same every time you run it.

- One command, one HTML file that works offline. No server, no account, no telemetry.
- Zero Python dependencies: pure standard library (3.9+).
- Python, JavaScript/TypeScript, Go, Rust, Java, C# and Lua/Luau (including Roblox).

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/screenshot-light.png">
  <img alt="codemap showing everything in Python's asyncio that breaks if events.py changes" src="docs/screenshot-dark.png">
</picture>
<sub>*What breaks if I change `events.py`?* in Python's own `asyncio`: 18 of 30 files.</sub>

```bash
pip install git+https://github.com/kerimlahmar-creator/codemap
codemap path/to/repo
```

The map opens in your browser. [Try the live demo](https://kerimlahmar-creator.github.io/codemap/) (Python's asyncio). Or without installing:

```bash
git clone https://github.com/kerimlahmar-creator/codemap && cd codemap
python3 -m codemap path/to/repo
```

## Why not ask an AI to draw the map?

AI-drawn maps are great for a plain-English tour of an app. codemap is for when you need to trust the answer:

| | AI-drawn map | codemap |
|---|---|---|
| **Accuracy** | A summary of what the model read; it can miss or invent links | Every import and call it shows is in the code |
| **Same input, same map** | Can change between runs | Always identical, so it works in CI and code review |
| **Speed and cost** | Minutes, and uses AI credits | Seconds, free, even on thousands of files |
| **Privacy** | Your code is sent to an AI provider | Nothing leaves your machine; the map works offline |
| **Needs** | An AI coding tool and an account | Python |

They work well together: use an AI tour to learn what the parts are for, and codemap to see exactly what a change will break.

## What you get

| Feature | What it does |
|---|---|
| **File graph** | Every source file is a dot (sized by lines of code, coloured by folder); every import is an arrow. |
| **Blast radius** | Click a file, then *What breaks?* lights up every file that depends on it, directly or through other files. |
| **Function impact** | Click a function to see everything that calls it, as a list or as a call-chain graph, with its source code (`--source`). |
| **Data flow** | Runtime links that imports don't show: Roblox RemoteEvents and BindableEvents, Knit services, HTTP calls matched to the route that serves them (Express, FastAPI, Flask, Django, Next.js), and named events (`emit` → `on`). |
| **PR blast radius** | `--diff main` marks the files and functions a branch changed and everything they can break. |
| **Hotspots** | Uses git history to find files that change often, are big, and are widely used: the risky ones. |
| **Layouts** | *Force*, *Layers* (entry points on top, shared code at the bottom), *Folders* (files in nested folder boxes), *Hubs* and *Grid*. |
| **Big repos** | Large repos open with folders collapsed into single dots; double-click to open one. Labels appear as you zoom in. |
| **Obsidian export** | `--obsidian ~/MyVault` writes one linked note per file, so your code structure shows up in Obsidian's graph view next to your notes. |
| **Shareable views** | The URL keeps your selection (`#file=src/app.py&mode=impact`), so a view can be bookmarked or sent to someone. |

## Usage

```bash
codemap .                          # map the current repo and open it
codemap . --diff main              # what does my branch touch, and what can it break?
codemap . --source --editor vscode # show function code in the panel, with "open in editor" links
codemap . --obsidian ~/Notes       # also write notes into an Obsidian vault
codemap . -o docs/map.html         # save the map somewhere specific (doesn't auto-open)
codemap . -x 'tests/*' -x '*.gen.ts'
```

| Option | |
|---|---|
| `-o FILE` | Where to write the map. Without it, the map goes to your temp folder and opens, so nothing is left in the folder you ran it from. |
| `--diff REF` | Compare against the merge-base with a branch, tag or commit, including uncommitted and untracked files. |
| `--source` | Embed the source so the side panel can show each function. Makes the file bigger and contains your code: don't share it if the code is private. |
| `--editor vscode\|cursor\|zed\|idea` | Add *Open in editor* links. Embeds the repo's absolute path in the file. |
| `--obsidian VAULT` | Write notes to `VAULT/codemap/<repo>/`, replacing only that folder on later runs. Filter the graph view with `tag:#codemap`. |
| `--json FILE` | Also write the raw graph for your own tooling ([format](docs/json-format.md)). |
| `--cdn` | Load the graph libraries from the internet instead of bundling them: ~200 KB instead of ~1 MB, but needs a connection to open. |
| `-x GLOB` | Skip matching files (repeatable). `.gitignore` is respected; `node_modules`, `venv`, `dist`, Roblox `Packages` etc. are always skipped. |
| `--no-history`, `--max-files N`, `--open`, `--no-open` | Skip git history; cap the scan; force or prevent opening the browser. |

## In the map

- **Hover** a dot for details, **click** a file, folder or function to focus it, **double-click** a collapsed folder to open it.
- **Files / Functions** switches between the file graph and the call graph. **View** turns on data flow, hotspots and the diff.
- `/` search (fuzzy: `ustv` finds `UserService.ts`) · `F` fit · `Esc` clear. Light and dark themes follow your system.

## How it works

```
codemap/
  scan.py           find files, run each language plugin, add analyses
  lang/             one plugin per language: python.py, javascript.py, luau.py, go.py, rust.py, java.py, csharp.py
  graph.py          the graph the plugins fill in, cycle detection, JSON output
  analysis/         flow.py (runtime data flow), history.py (git hotspots and --diff)
  export/           html.py (the map), obsidian.py
  web/              the viewer: app.html, app.css, app.js, Lucide icons, vendored Cytoscape.js
```

1. **Files → files** from imports. Python is parsed with `ast`. JS/TS resolves relative paths, `index` files and `tsconfig.json` `paths`. Go resolves packages via `go.mod` and links to the files that define the names used. Rust follows `mod` declarations and `use crate::/self::/super::` paths. Java and C# resolve imports/usings plus same-package and same-namespace type references. Luau follows Rojo-style `script.Parent` / `WaitForChild` paths with a by-name fallback.
2. **Functions → functions** from calls resolved through imports (`mod.fn()`, `from x import fn`, `self.method()`, `pkg.Func()`, `Type.Method()`, `crate::m::f()`).
3. **Runtime data flow**: senders and receivers are matched by remote, service, route or event name.

### Adding a language

Create `codemap/lang/<name>.py` with a `Language` subclass: set `extensions`, optionally build lookups in `index()`, and in `parse()` call `graph.add_edge`, `graph.add_symbol` and `graph.add_call` (the shared `symbols_and_calls` helper does most of the work for C-like syntax). Add the class to `LANGUAGES` in `codemap/lang/__init__.py`, plus a fixture and a test.

### Limits

This is static analysis. Dynamic imports with computed paths, dependency injection, and calls through variables or interfaces aren't followed. Everything except Python uses careful pattern matching rather than a full parser, so treat the function graph and data flow as strong hints, not proof.

## Development

```bash
python3 -m unittest discover -s tests -t .
python3 -m codemap . -x 'tests/fixture/*' --cdn -o examples/codemap-self.html
```

CI runs the tests on Linux, macOS and Windows with Python 3.9–3.13.

## Roadmap

- [ ] GitHub Action that comments the blast radius on every pull request
- [ ] Kotlin, Swift, PHP, Ruby
- [ ] WebGL renderer for repos with tens of thousands of files

## Credits and license

codemap is MIT licensed. Maps bundle [Cytoscape.js](https://js.cytoscape.org/) with the [fCoSE](https://github.com/iVis-at-Bilkent/cytoscape.js-fcose) and [dagre](https://github.com/cytoscape/cytoscape.js-dagre) layouts (MIT) and [Lucide](https://lucide.dev) icons (ISC); their licences are in `codemap/web/vendor/licenses/` and inside every generated map.
