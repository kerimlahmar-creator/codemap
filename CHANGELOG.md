# Changelog

## 0.1.0 — first release

- Interactive single-file map for Python, JavaScript/TypeScript, Go, Rust, Java, C# and Lua/Luau (Roblox).
- File graph, call graph, import cycles, and "what breaks if I change this?" for files and functions.
- Runtime data flow: Roblox RemoteEvents/BindableEvents, Knit services, HTTP calls to routes, named events.
- `--diff REF`: what a branch changed and what it can break. Hotspots from git history.
- `--obsidian VAULT`: one linked note per file.
- Works offline: graph libraries are bundled into each map (`--cdn` for a small online-only file).
- Shareable links: the URL keeps the current selection.
- Five layouts (Force, Layers, Folders, Hubs, Grid), light and dark themes, fuzzy search, hover details,
  optional function source (`--source`) and editor links (`--editor`).
- One plugin per language under `codemap/lang/`, documented JSON output (`docs/json-format.md`), CI on
  Linux/macOS/Windows.
