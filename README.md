# Agent CLIs

Personal command-line tools for agent workflows. The goal is to replace narrow, read-heavy MCP usage with small CLIs that keep raw output out of the model context.

## Tools

| Command | Status | Replaces / reduces | Purpose |
|---|---|---|---|
| `ytx` | working | `youtube-transcript` MCP | Fetch YouTube transcripts and save wiki source notes. |
| `twitterx` | working; public retrieval verified | No MCP; X/Twitter | Export conversation text/JSON and images/videos with an isolated gallery-dl backend. See [docs/TWITTERX.md](docs/TWITTERX.md). |
| `searchx` | working, requires `EXA_API_KEY` | `exa` MCP | Compact Exa web search/fetch wrapper. |
| `docsx` | working, search requires `EXA_API_KEY` | Docs-search workflows; Exa-backed | Generic documentation search/read wrapper. |
| `refx` | working, requires `REF_API_KEY` and Ref credits | `ref` MCP | Ref-backed documentation lookup via Ref's MCP HTTP endpoint. |
| `semgrepx` | working, requires Semgrep CLI | `semgrep` MCP | Semgrep wrapper that returns concise findings. |
| `redditx` | working, reads public old.reddit pages (no API key; rate-limited) | `reddit` MCP | Reddit search/thread reader with cached raw data. |
| `figmax` | working, requires `FIGMA_TOKEN` | `figma` MCP for read-only inspection | Figma file/node summaries, comment reads, and node image exports. |
| `slackx` | working, requires Slack token | Slack MCP for read-only lookup | Read Slack messages/threads from permalinks, channel history, message search, and channel lists. |
| `gwsx` | built, not yet run against a live account; requires `gwscli` | Google Workspace MCP / connectors for read-only lookup | Search and read Gmail and Drive, and list Calendar events, through Google's official `gwscli`. |
| `corosx` | working, requires local COROS cache | `coros` MCP for read-only reports | COROS cache/reporting CLI. |
| `browserx` | partial | `playwright` / browser MCP for deterministic checks only | Link extraction and Playwright screenshots. |
| `tokensx` | working | No MCP replacement; measurement helper | Approximate token counts for saved outputs. |

See [ROADMAP.md](ROADMAP.md) for the build order.

## Shared Contract

Every CLI honours the same contract so an agent can branch on the result without
spending context reading output.

**Exit codes**

| Code | Meaning | Agent's next move |
|---|---|---|
| `0` | Success | Continue. |
| `1` | Ran and failed (bad URL, missing cache, network error) | The arguments were fine; the resource is not. |
| `2` | Called wrong (argparse usage error) | Re-read `--help` and retry with different arguments. |
| `130` | Interrupted | — |

**Errors** go to stderr as a single `error: ...` line, never a traceback, and
never with more than 200 characters of any HTTP response body. stdout carries
data only. Set `AGENT_CLIS_TRACEBACK=1` to re-raise the original exception when
debugging.

**Output** is capped by default on every read path (`--max-chars`, `--limit`)
with `--full` to opt out. `--format json` emits exactly one JSON document, so
results are pipeable to `jq`.

## Tests

```sh
python -m pytest
```

More detail:

- [Install guide](docs/INSTALL.md)
- [Secrets guide](docs/SECRETS.md)
- [Tool ideas](docs/TOOLS.md)
- [Token economy estimates](docs/TOKEN_ECONOMY.md)

## Token Savings Snapshot

Measured on 2026-05-09 with `tokensx`. These are approximate output-token counts, not billing-grade tokenizer numbers, and they exclude MCP startup/schema overhead.

| CLI task | Compared against | CLI output | Counterpart payload | Output reduction |
|---|---|---:|---:|---:|
| `searchx search` for Python argparse docs | Raw Exa search JSON, similar to what an Exa MCP call may expose if not compacted | 1,845 | 46,430 | 96% |
| `docsx read` Python argparse page | Full extracted documentation page text | 636 | 42,137 | 98% |
| `searchx fetch` Python argparse page | Raw Exa contents JSON, similar to an Exa fetch MCP payload if not compacted | 650 | 20,729 | 97% |
| `refx search` for Python argparse docs | Raw Ref MCP tool result plus estimated 400-1,000 token MCP startup/schema cost | 547 | 717-1,317 total | ~24-58% total savings; no output-only win |
| `redditx search` Claude Code posts | Raw Reddit public JSON search response | 1,624 | 5,158 | 69% |
| `semgrepx scan` with no findings | Raw Semgrep JSON output | 57 | 950 | 94% |
| `ytx transcript` | Timestamped YouTube transcript segments | 9,705 | 12,868 | 25% |

See [docs/TOKEN_ECONOMY.md](docs/TOKEN_ECONOMY.md) for the full methodology and MCP startup-cost estimates.

## Run Without Installing

From this repo on Windows:

```powershell
$env:PYTHONPATH = ".\src"
python -m agent_clis.ytx transcript YHk45NEpspE --no-header
python -m agent_clis.searchx search "agent cli tools" --limit 3
```

Or use the PowerShell launcher:

```powershell
.\bin\ytx.ps1 transcript YHk45NEpspE --no-header
```

From this repo on macOS/Linux:

```sh
export PYTHONPATH="$PWD/src"
python3 -m agent_clis.ytx transcript YHk45NEpspE --no-header
python3 -m agent_clis.searchx search "agent cli tools" --limit 3
```

Or use the shell launcher:

```sh
./bin/ytx transcript YHk45NEpspE --no-header
```

## Install For Local Use

The commands are exposed through Python package entry points, so the installed CLIs are cross-platform. From this repo on Windows:

```powershell
.\scripts\install.ps1
```

From this repo on macOS/Linux:

```sh
./scripts/install.sh
```

Then run from any directory:

```sh
ytx transcript YHk45NEpspE
searchx search "agent cli tools" --limit 3
```

The installers use `pipx` if available, otherwise `pip --user -e .`. Open a new terminal after install if the command is not immediately found.

## Secrets

No secrets are required for `ytx`, `semgrepx`, `redditx`, or most `browserx` commands. `redditx` reads public old.reddit.com pages and is rate-limited per IP, so space repeated calls a few seconds apart. `searchx` and `docsx search` read `EXA_API_KEY`; `refx` reads `REF_API_KEY`; `figmax` reads `FIGMA_TOKEN`; `slackx` reads `SLACK_TOKEN`, `SLACK_USER_TOKEN`, or `SLACK_BOT_TOKEN`; `gwsx` has no key of its own and uses the `gwscli` sign-in; see [docs/SECRETS.md](docs/SECRETS.md). `.env` is ignored, and `.env.example` contains only placeholders.

## Agent Config Guidance

These CLIs are intended to replace default-loaded MCPs for read-heavy workflows:

| Prefer CLI | Instead of default MCP | Notes |
|---|---|---|
| `ytx` | `youtube-transcript` | Transcript fetch and source-note capture. |
| `docsx` | Exa-backed docs search | First choice for library/framework/API docs. |
| `refx` | `ref` | Optional second try when `docsx` misses coverage. Needs paid Ref credits; skip it if there are none. |
| `searchx` | `exa` | Broader web search/fetch outside dedicated docs lookup. |
| `semgrepx` | `semgrep` | Native Semgrep scan output, capped and summarized. |
| `redditx` | `reddit` | Public Reddit search/thread reads. |
| `figmax` | `figma` | Read-only file/node inspection, comments, and image exports. |
| `slackx` | Slack MCP | Read-only permalink, channel history, search, and channel-list reads. |
| `gwsx` | Gmail, Drive, and Calendar MCPs | Read-only, on a machine where `gwscli` is signed in. In claude.ai cloud sessions, use the claude.ai connectors. |

Keep browser/Playwright and COROS MCPs optional rather than fully removed if you need exploratory browser control, live UI inspection, COROS auth/sync, workout creation, scheduling, or other write/live API workflows.

Documentation lookup priority:

```text
docsx -> refx (only with Ref credits) -> searchx
```

## Design Rules

- Keep default output short and readable.
- Add `--json` or `--format json` for machine-readable output.
- Add `--limit`, `--since`, `--fields`, or equivalent controls before commands can produce large output.
- Cache raw responses locally when they are expensive, large, or rate-limited. `gwsx` is the exception: it never saves private mail or files.
- Store secrets in environment variables or ignored local config, never in committed files.
- Build read-only commands first. Add write commands only with dry-run and explicit confirmation.
