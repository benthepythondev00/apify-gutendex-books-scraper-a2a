# Gutendex Books Scraper A2A Agent

The Gutendex Books Scraper A2A Agent is a self-hostable [Agent-to-Agent (A2A) protocol v1.0](https://a2a-protocol.org/latest/) server for the public [Gutendex Books Scraper - Gutenberg Metadata Apify Actor](https://apify.com/benthepythondev/gutendex-books-scraper). It serves an Agent Card at `/.well-known/agent-card.json`, an `agents.json` catalog at `/.well-known/agents.json` and a JSON-RPC 2.0 endpoint at `POST /a2a`. AI agents, research tools and publishing workflows use it to search the Project Gutenberg catalogue by title or author text and receive normalized book metadata rows or a deterministic summary of those rows.

The server runs the Apify Actor, waits for the run, reads the default dataset and returns each book record as an A2A task artifact. The default query is `"python"` and the default result cap is `3`, matching the Actor input schema. Everything uses the Python standard library (Python 3.9 or newer) with no third-party dependencies.

## What is in this repository

| File | Purpose |
| --- | --- |
| `server.py` | A2A v1.0 HTTP server: `GET /.well-known/agent-card.json`, `GET /.well-known/agents.json`, `POST /a2a` (JSON-RPC 2.0), `GET /health`, `GET /`. |
| `agent-card.json` | Committed A2A v1.0 Agent Card for the Gutendex Books Scraper agent. |
| `agents.json` | `agents.json` catalog entry (array format) with the agent's two capabilities and JSON Schemas. |
| `data/gutendex-books-scraper-actor.json` | Snapshot of the live Apify Store metadata used to build the card. |
| `scripts/generate_card.py` | Regenerates the card, catalog and snapshot from the public Apify Store API (`--write`, `--check`). |
| `tests/test_server.py` | Offline test suite: card schema, JSON-RPC methods, task lifecycle, cancellation, auth, catalog summary calculations and a local mock of the Apify API. |
| `Dockerfile` | Container entry point for the server. |

## Quick start

```bash
git clone https://github.com/benthepythondev00/apify-gutendex-books-scraper-a2a.git
cd apify-gutendex-books-scraper-a2a
python3 -m unittest discover -s tests -v

export APIFY_TOKEN=<your Apify API token>
export A2A_PUBLIC_URL=https://your-agent-host.example
python3 server.py --host 127.0.0.1 --port 8787
```

`GET /health` returns `{"status": "healthy"}`. The Agent Card is served at `http://127.0.0.1:8787/.well-known/agent-card.json`.

Environment variables:

| Variable | Required | Purpose |
| --- | --- | --- |
| `APIFY_TOKEN` | yes for requests | Apify API token used to run `benthepythondev/gutendex-books-scraper`. |
| `A2A_PUBLIC_URL` | recommended | Public HTTPS origin baked into the served card and catalog URLs. |
| `A2A_BEARER_TOKEN` | when exposed publicly | When set, `POST /a2a` requires `Authorization: Bearer <token>` and the served card declares the bearer scheme. |
| `APIFY_BASE_URL` | no | Override the Apify API base (default `https://api.apify.com`). |
| `A2A_ACTOR_ID` | no | Override the Actor id (default `benthepythondev~gutendex-books-scraper`). |
| `A2A_RUN_TIMEOUT` | no | Seconds to wait for one Actor run (default `240`). |

The committed `agent-card.json` and `agents.json` use the RFC 2606 reserved host `https://apify-gutendex-books-scraper-a2a.example.com` as the deployment placeholder. The server replaces that origin at request time with `A2A_PUBLIC_URL` (or the request `Host` header), so the card served at `/.well-known/agent-card.json` always advertises the real endpoint. If you deploy the server at `https://agent.example.org`, set `A2A_PUBLIC_URL=https://agent.example.org` and the served interface URL becomes `https://agent.example.org/a2a`.

## Agent Card

The card at `GET /.well-known/agent-card.json` follows the A2A v1.0 AgentCard shape:

- `supportedInterfaces`: one JSON-RPC interface (`protocolBinding: "JSONRPC"`, `protocolVersion: "1.0"`) at `/a2a`.
- `provider`: `benthepythondev`, `https://apify.com/benthepythondev`.
- `documentationUrl`: the live product page on apify.com.
- `capabilities`: `streaming`, `pushNotifications` and `extendedAgentCard` are `false`.
- `skills`: `gutendex.search_books` and `gutendex.catalog_summary`.
- Caching headers: `Cache-Control: public, max-age=3600` and an `ETag` (conditional `If-None-Match` returns 304).

The same server serves `GET /.well-known/agents.json`, an array-based multi-agent catalog entry with each capability's `input_schema` and `output_schema` (see the [agents.json spec](https://www.a2a-registry.org/resources/agents-json-spec)).

## Skills

Both skills map directly to the Apify Actor input:

| Field | Type | Required | Notes |
| --- | --- | --- | --- |
| `query` | string | no | Project Gutenberg search text matched by Gutendex against book titles and author names. Default `"python"`. Up to 200 printable characters. An empty string uses the Actor default. |
| `maxResults` | integer | no | 1 to 1000 book records. Default 3. |

The Actor queries the public Gutendex API (`https://gutendex.com/books/`) with the search text, follows pagination until it reaches `maxResults` or its internal 45 second deadline, and falls back to labelled Internet Archive and Open Library Project Gutenberg records when Gutendex is unavailable. The Actor fails the run with a clear message when no rows are returned; the A2A task then reports `TASK_STATE_FAILED` with the Actor message. A succeeded run with an empty dataset is returned as `count: 0`.

### `gutendex.search_books`

Returns the matching normalized Project Gutenberg book rows, one default-dataset item per record. Each row includes `book_id`, `title`, `authors`, `subjects`, `languages`, `copyright`, `download_count`, `formats`, `book_url` (`https://www.gutenberg.org/ebooks/<id>`), `source` and `scraped_at`.

Output artifact: JSON with `skill`, `input`, `count`, `items` and the `runId`, `datasetId` and `source` (the apify.com product URL), plus a plain-text summary part.

### `gutendex.catalog_summary`

Runs the same search request and computes findings from the returned rows only:

- `result_count`
- `languages`: count, unique count and sorted unique values for non-empty language codes
- `by_language`: row count per language code
- `copyright`: row counts for `true`, `false` and `unknown`
- `authors`: count, unique count and the ten most frequent exact author values with deterministic tie-breaking
- `subjects`: count, unique count and the ten most frequent exact subject values with deterministic tie-breaking
- `download_count`: books counted, total, minimum, maximum, mean and median over numeric `download_count` values
- `top_downloaded`: up to five rows ordered by `download_count` descending
- `missing_fields`: core output fields with at least one null or empty value
- `first_result`: digest of the first returned row (`book_id`, `title`, `authors`, `languages`, `download_count`)

No figure is estimated or invented. Project Gutenberg metadata comes from the Gutendex API and its fallback sources; verify bibliographic claims against https://www.gutenberg.org/ and the printed edition before publishing.

## JSON-RPC endpoint

Send JSON-RPC 2.0 requests to `POST /a2a` with the A2A `A2A-Version: 1.0` header. Methods implemented: `SendMessage`, `GetTask`, `ListTasks`, `CancelTask`. Unsupported capabilities return the A2A error codes: `-32004` for streaming and extended card requests, `-32003` for push notification configuration, `-32001` for unknown tasks, `-32002` for canceling a finished task, `-32009` for an unsupported `A2A-Version`.

Search example:

```bash
curl -s -X POST http://127.0.0.1:8787/a2a \
  -H 'Content-Type: application/json' \
  -H 'A2A-Version: 1.0' \
  -d '{
    "jsonrpc": "2.0",
    "id": 1,
    "method": "SendMessage",
    "params": {
      "message": {
        "messageId": "msg-1",
        "role": "ROLE_USER",
        "parts": [
          {"data": {"query": "python", "maxResults": 5}}
        ]
      }
    }
  }'
```

The response is `{"result": {"task": {...}}}` with `status.state` set to `TASK_STATE_COMPLETED` and the rows in `artifacts[0].parts[0].data`. A plain-text part also works: `"Find books by Jane Austen limit 25"` maps to `query: "Jane Austen"`, `maxResults: 25`, `"Search Project Gutenberg books for python limit 5"` maps to `query: "python"`, `maxResults: 5`, and `"Show the top 10 Project Gutenberg books"` uses the default query with `maxResults: 10`. Add `configuration.returnImmediately: true` to return the task before the Actor finishes, then poll `GetTask` or call `CancelTask`.

Summary example: include `"skill": "gutendex.catalog_summary"` in the data part, or write a request such as `"Summarize the Project Gutenberg books for python"` or `"Breakdown of languages for science fiction"`.

A task is kept in process memory (last 500 tasks) and is not persisted across restarts. Use `historyLength` and `includeArtifacts` on `GetTask` and `ListTasks` to control response size.

## Deploying

Run behind an HTTPS reverse proxy and set `A2A_PUBLIC_URL` to the public origin. Set `A2A_BEARER_TOKEN` whenever the endpoint is reachable from the public internet, because every successful request runs the paid Apify Actor on the server's Apify account.

```bash
docker build -t gutendex-books-a2a .
docker run --rm -p 8787:8787 \
  -e APIFY_TOKEN=<your Apify token> \
  -e A2A_PUBLIC_URL=https://your-agent-host.example \
  -e A2A_BEARER_TOKEN=<random token> \
  gutendex-books-a2a
```

## Registry discovery

- Agent Card: `https://<your-host>/.well-known/agent-card.json`
- Multi-agent catalog: `https://<your-host>/.well-known/agents.json`
- Public A2A registries can index the card URL once the server is reachable; the A2A protocol discovery guide lists well-known URI and registry mechanisms: https://a2a-protocol.org/latest/topics/agent-discovery/

## Keeping the card current

```bash
python3 scripts/generate_card.py --check   # compares live Apify Store metadata with the committed files
python3 scripts/generate_card.py --write   # refreshes data/gutendex-books-scraper-actor.json, agent-card.json and agents.json
```

The generator reads the public Apify Store API and needs no key. `--check` exits non-zero if the Actor title, description, version, icon, categories, pricing model or example input drifts from the committed snapshot.

## Pricing and terms

The Gutendex Books Scraper Actor is pay-per-event on Apify; the live prices, plan discounts, limits and terms are on the product page: https://apify.com/benthepythondev/gutendex-books-scraper

The Actor reads the public Gutendex API over the Project Gutenberg catalogue: https://gutendex.com/ and https://www.gutenberg.org/. Project Gutenberg is a trademark of the Project Gutenberg Literary Archive Foundation; this project is an independent wrapper and is not endorsed by Apify or Project Gutenberg. The Actor page on apify.com is the authoritative source for pricing and terms.

## License

MIT. See `LICENSE`.
