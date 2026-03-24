# harmony

[![Built with Claude Code](https://img.shields.io/badge/Built%20with-Claude%20Code-blue?logo=anthropic&logoColor=white)](https://claude.ai/code)


AI-assisted git merge conflict resolver with semantic understanding.

## Features

- **Smart conflict classification**: whitespace, imports, config, package deps, comments, formatting, semantic
- **Auto-resolve safe conflicts**: whitespace, import sorting, config key merging, package.json deps
- **AI-assisted resolution**: send conflicts to OpenAI, Anthropic, or Ollama for suggestions
- **Interactive UI**: side-by-side ours/theirs view with keyboard shortcuts
- **3-way merge support**: parse and display base (common ancestor) content
- **File type awareness**: language-specific import sorting, config merging
- **Configurable**: `.harmony.json` for AI backend, auto-resolve rules, file overrides

## Installation

```bash
pip install -e .
```

## Quick Start

```bash
# Auto-resolve all safe conflicts
harmony auto

# Interactive resolution (conflict by conflict)
harmony resolve

# Preview conflicts in a file
harmony preview src/main.py

# View conflict statistics
harmony stats
```

## Interactive Controls

| Key | Action |
|-----|--------|
| `o` | Take **ours** (current branch) |
| `t` | Take **theirs** (incoming branch) |
| `b` | Take **both** (ours + theirs) |
| `a` | Ask **AI** for resolution |
| `e` | **Edit** manually |
| `n` | **Next** (skip this conflict) |
| `s` | **Skip** |
| `q` | **Quit** |

## Conflict Types Detected

| Type | Auto-Resolvable | Strategy |
|------|:---------------:|----------|
| Whitespace only | Yes | Take ours |
| Formatting only | Yes | Take ours |
| Comment changes | Yes | Merge both |
| Import ordering | Yes | Merge + sort |
| Package dependencies | Yes | Merge alphabetically |
| Config keys | Yes | Merge unique keys |
| Both added different | No | AI or manual |
| Semantic conflict | No | AI or manual |

## Configuration

Create `.harmony.json` in your project root:

```json
{
  "ai_backend": "openai",
  "openai_model": "gpt-4o-mini",
  "auto_resolve": {
    "whitespace": true,
    "imports": true,
    "config_keys": true
  },
  "file_overrides": {
    "*.lock": {"strategy": "theirs", "reason": "Lock files from latest"},
    "*.min.js": {"strategy": "theirs", "reason": "Regenerated"}
  }
}
```

Set API key via environment:
```bash
export OPENAI_API_KEY=sk-...
# or
export ANTHROPIC_API_KEY=sk-ant-...
```

## License

MIT
