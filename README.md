# FmusCoder

A modular Python AI coding assistant with a fast terminal UI, tool calling, and multi‑provider support.

## Highlights

- Multi‑provider support (OpenAI, Anthropic, Google Gemini, Groq, Cohere, and OpenAI‑compatible endpoints)
- Built‑in tools: file ops, shell, web fetch/search, tree‑sitter, LSP, tasks, batch, patch/diff
- Persistent sessions with summaries and auto‑compaction
- API key rotation (LRU) with error tracking
- Rich TUI with slash commands and completions

## Installation

### PyPI

```bash
pip install fmuscoder
```

### With provider extras

```bash
pip install "fmuscoder[openai]"
pip install "fmuscoder[anthropic]"
pip install "fmuscoder[google]"
pip install "fmuscoder[groq]"
pip install "fmuscoder[cohere]"
pip install "fmuscoder[all]"
```

### From source

```bash
git clone https://github.com/mexyusef/fmuscoder
cd fmuscoder
pip install -e ".[all,dev]"
```

## Quick Start

1. Initialize config:

```bash
fmus init
```

2. Set a key (example for OpenAI):

```bash
export FMSCODER_API_KEY="your-api-key"
```

3. Start chat:

```bash
fmus chat
```

## Configuration

Config files (priority order):

- `~/.fmuscoder/config.toml`
- `./.fmuscoder/config.toml` (project)
- `FMSCODER_*` environment variables

Example:

```toml
# ~/.fmuscoder/config.toml
model = "gpt-4o-mini"
provider = "openai"

auto_api_keys = true

[providers.openai]
api_key = ""
```

Example in [docs/config.toml](docs/config.toml)

## API Key Rotation

FmusCoder can rotate multiple keys from JSON files in your home directory:

- `~/OPENAI_API_KEYS.json`
- `~/ANTHROPIC_API_KEYS.json`
- `~/GOOGLE_GEMINI_API_KEYS.json`
- `~/GROQ_API_KEYS.json`

Each file is a JSON array of key objects:

```json
[
  {
    "name": "key1",
    "key": "sk-...",
    "is_valid": true,
    "error_count": 0,
    "uses": 0
  }
]
```

Use `fmus keys` to inspect key status.

## Commands (selected)

- `fmus chat` — interactive TUI
- `fmus run "<prompt>"` — one‑shot prompt
- `fmus tools-list` — list tools
- `fmus keys` — key rotation status
- `fmus session` — list sessions

## Slash Commands (selected)

- `/help`, `/clear`, `/model <name>`, `/provider <name>`, `/agent <name>`, `/tools`, `/keys`, `/exit`

## Tools (selected)

- `read`, `write`, `edit`, `multiedit`
- `glob`, `grep`, `list`
- `bash`
- `webfetch`, `websearch`
- `lsp`, `task`, `batch`, `apply_patch`, `diff`
- `todoread`, `todowrite`

## License

MIT. See `LICENSE`.

## Contributing

See `CONTRIBUTING.md`.

## Security

See `SECURITY.md`.
