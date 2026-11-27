# `--json` format (schema 1)

`codemap . --json map.json` writes the same data the HTML map uses. The top-level `schema` number
changes only when a field is removed or changes meaning; new fields can appear at any time.

```jsonc
{
  "schema": 1,
  "root": "my-repo",                       // folder name that was scanned
  "nodes": [{                              // one per source file
    "id": "src/app.py",                    // path relative to the repo, always with "/"
    "lang": "python",                      // python | javascript | typescript | luau | go | rust | java | csharp
    "loc": 120,                            // non-blank lines
    "group": "src",                        // colour group (top folder)
    "symbols": [{ "name": "App.run", "kind": "method", "line": 10, "end": 24 }],
    "external": ["requests"],              // third-party packages imported
    "unresolved": ["./missing"],           // imports that look local but match no file
    "churn": 7, "authors": 2, "hotspot": 0.83   // only when the repo has git history
  }],
  "edges": [{ "source": "src/app.py", "target": "src/db.py", "cycle": false }],   // source imports target
  "calls": { "src/app.py::App.run": ["src/db.py::query"] },                    // caller -> callees
  "flows": [{ "kind": "remote", "name": "BuyItem", "source": "client/Shop.luau", "target": "server/Shop.luau",
              "sourceLine": 6, "targetLine": 5 }],                                // kind: remote | bindable | knit | http | event
  "diff": {                                // only with --diff REF
    "ref": "main", "base": "a1b2c3d4e5", "files": [], "symbols": [],
    "affected": [], "affectedSymbols": [], "lines": { "src/app.py": [[10, 12]] }
  },
  "stats": { "files": 0, "edges": 0, "symbols": 0, "calls": 0, "cycleEdges": 0, "flows": 0,
             "unresolved": 0, "loc": 0, "languages": [], "mostImported": [], "hotspots": [], "truncated": false }
}
```

Symbol ids are `"<file id>::<symbol name>"`.
