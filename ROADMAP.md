# Roadmap

Build order is based on context savings, implementation risk, and how often the workflow appears in the research wiki.

## 1. `ytx` - YouTube Transcripts

Status: working.

Replaces routine use of the `youtube-transcript` MCP for read-only transcript capture.

Commands:

```sh
ytx transcript <url-or-video-id>
ytx transcript <url-or-video-id> --format json
ytx save-source <url-or-video-id> --title "..." -o path/to/source.md
```

Next improvements:

- Add `--summary` only after choosing a non-Anthropic summarizer or local summarization path.
- Add optional source filename helper for the research wiki.

## 2. `searchx` - Web Search / Fetch

Status: working v1. Requires `EXA_API_KEY`.

Goal: reduce routine Exa MCP usage.

Initial commands:

```sh
searchx search "query" --limit 5
searchx fetch "https://example.com" --max-chars 4000
```

Requirements:

- Read API key from `EXA_API_KEY`.
- Return compact Markdown by default.
- Store raw responses under ignored `cache/searchx/`.
- Never print full page text unless `--full` is passed.

## 3. `docsx` - Exa-backed Documentation Lookup

Status: working v1. `read` needs no key; `search` uses Exa and requires `EXA_API_KEY`.

Goal: cover generic docs lookup with Exa search plus direct URL reads. This is useful even when Ref is not configured, but it is not the true Ref backend.

Initial commands:

```sh
docsx search "python fastapi dependency overrides" --limit 5
docsx read "<exact-doc-url>" --max-chars 4000
```

Requirements:

- Prefer official docs when query includes a library/framework.
- Output URL, title, and concise excerpts.
- Keep exact fetched content in cache for repeat reads.

## 4. `refx` - Ref-backed Documentation Lookup

Status: working v1. Requires `REF_API_KEY` and available Ref credits. `tools/list` has been verified locally; search/read may return Ref's "Not enough credits" account-level error.

Goal: replace routine Ref MCP usage without loading Ref's MCP tool definitions into the agent session. `refx` talks to Ref's documented MCP HTTP endpoint and returns compact CLI output.

Initial commands:

```sh
refx search "python fastapi dependency overrides"
refx read "https://docs.python.org/3/library/argparse.html" --max-chars 4000
refx tools
```

Requirements:

- Read API key from `REF_API_KEY`.
- Use Ref's MCP HTTP endpoint at `https://api.ref.tools/mcp`.
- Cache raw tool results under ignored `cache/refx/`.
- Keep default output capped and readable.

## 5. `semgrepx` - Semgrep Wrapper

Status: working v1. Requires `semgrep` on PATH. Semgrep registry configs may report pseudonymous rule metrics to Semgrep, per Semgrep's own CLI behavior.

Goal: replace Semgrep MCP with native CLI use.

Initial commands:

```sh
semgrepx scan --config auto
semgrepx scan --severity ERROR
```

Requirements:

- Call Semgrep CLI.
- Return only file, line, severity, rule, and message by default.
- Save full JSON to cache for later inspection.

## 6. `redditx` - Reddit Research

Status: working v1 using public Reddit JSON endpoints.

Goal: reduce Reddit MCP use for read-only research.

Initial commands:

```sh
redditx search "query" --subreddit ClaudeAI --limit 10
redditx thread "<url>" --top 20
```

Requirements:

- Cache thread JSON.
- Print top comments and score metadata.
- Add hard output caps.

## 7. `corosx` - COROS Reports

Status: working v1 against the local SQLite cache at `~/.config/coros-mcp/cache.db`.

Goal: use the existing COROS local cache for routine reports without loading COROS MCP tools.

Initial commands:

```sh
corosx daily --weeks 4
corosx sleep --weeks 4
corosx activities --from 20260501 --to 20260509
```

Requirements:

- Read from the existing SQLite cache where possible.
- Avoid live API calls unless `--sync` is passed.
- Keep workout creation/scheduling in MCP until write safety is designed.

## 8. `browserx` - Repeatable Browser Checks

Status: partial v1. `links` is built. `screenshot` shells to Playwright via `npx`. `console` remains MCP/manual for now.

Goal: reduce Playwright MCP usage for deterministic checks.

Initial commands:

```sh
browserx screenshot http://localhost:3000 --out screenshot.png
browserx console http://localhost:3000
browserx links http://localhost:3000
```

Requirements:

- Keep MCP for exploratory UI control.
- Use CLI only for fixed smoke checks, screenshots, console errors, and link crawling.

## 9. `gwsx` - Google Workspace Reads

Status: built v1, not yet run against a live account. Requires Google's `gwscli` on PATH, signed in with read-only access. Takes the place of the planned `googlex`.

Goal: read Gmail, Drive, and Calendar without loading their MCP tools or printing `gwscli`'s full JSON.

Initial commands:

```sh
gwsx mail search "in:inbox" --limit 10
gwsx mail read <thread-id>
gwsx drive search "quarterly plan"
gwsx drive read <file-id>
gwsx cal list --days 7
```

Requirements:

- Call only an explicit allowlist of read commands.
- Print one line per result and capped plain text for reads.
- Keep Google accounts apart with `--profile`.
- Treat fetched content as untrusted.

Next improvements:

- Verify against a live account and on Windows.
- Measure output size with `tokensx` before making any savings claim.

## Later

- `slackx`: working read-only permalink message/thread, channel history, search, and channel-list reads. Writes require dry-run and confirmation.
- `atlassianx`: Jira/Confluence reads; writes require explicit audit logging.

## Packaging

The repo should stay clone-and-install simple:

Windows:

```powershell
git clone <repo-url>
cd agent-clis
.\scripts\install.ps1
ytx --help
```

macOS/Linux:

```sh
git clone <repo-url>
cd agent-clis
./scripts/install.sh
ytx --help
```

No API keys belong in Git. Add required future credentials as environment variables documented in `docs/SECRETS.md`.
