#!/usr/bin/env python3
"""Generate the A2A v1.0 Agent Card, agents.json catalog and Actor snapshot for Gutendex Books Scraper.

Reads the public Apify Store API (no key required):
    GET https://api.apify.com/v2/acts/benthepythondev~gutendex-books-scraper

Usage:
    python3 scripts/generate_card.py --write
    python3 scripts/generate_card.py --check

--write regenerates data/gutendex-books-scraper-actor.json, agent-card.json and agents.json.
--check compares live Store metadata with the committed files and exits non-zero on drift.
Use --base-url (or A2A_PUBLIC_URL) to change the deployment origin baked into the files.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import pathlib
import urllib.request
from datetime import datetime, timezone

ROOT = pathlib.Path(__file__).resolve().parents[1]
SNAPSHOT_PATH = ROOT / "data" / "gutendex-books-scraper-actor.json"
CARD_PATH = ROOT / "agent-card.json"
AGENTS_PATH = ROOT / "agents.json"

ACTOR_OWNER = "benthepythondev"
ACTOR_NAME = "gutendex-books-scraper"
ACTOR_API_URL = f"https://api.apify.com/v2/acts/{ACTOR_OWNER}~{ACTOR_NAME}"
ACTOR_PRODUCT_URL = f"https://apify.com/{ACTOR_OWNER}/{ACTOR_NAME}"
PROVIDER_ORG = "benthepythondev"
PROVIDER_URL = f"https://apify.com/{ACTOR_OWNER}"
REPO_URL = "https://github.com/benthepythondev00/apify-gutendex-books-scraper-a2a"
DEFAULT_BASE_URL = "https://apify-gutendex-books-scraper-a2a.example.com"
A2A_PATH = "/a2a"
CARD_VERSION = "1.0.0"

MIN_RESULTS = 1
MAX_RESULTS = 1000
DEFAULT_MAX_RESULTS = 3
DEFAULT_QUERY = "python"

SKILL_CATALOG_ID = "gutendex.search_books"
SKILL_SUMMARY_ID = "gutendex.catalog_summary"
CAPABILITY_CATALOG = "search_books"
CAPABILITY_SUMMARY = "catalog_summary"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _fetch_json(url: str) -> dict:
    request = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Accept": "application/json",
            "User-Agent": "gutendex-books-scraper-a2a-generator/1.0",
            "X-IE-Probe": "1",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def fetch_actor() -> dict:
    payload = _fetch_json(ACTOR_API_URL)
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, dict) or data.get("name") != ACTOR_NAME:
        raise RuntimeError(f"unexpected Apify Store response for {ACTOR_API_URL}")
    return data


def _current_pricing(actor: dict) -> dict:
    infos = actor.get("pricingInfos") or []
    if not infos:
        return {"model": "UNKNOWN", "events": []}
    current = sorted(infos, key=lambda item: item.get("startedAt") or item.get("createdAt") or "")[-1]
    events = []
    for key, event in (current.get("pricingPerEvent") or {}).get("actorChargeEvents", {}).items():
        tiered = event.get("eventTieredPricingUsd") or {}
        free_tier = tiered.get("FREE") or {}
        price = free_tier.get("tieredEventPriceUsd")
        if price is None:
            price = event.get("eventPriceUsd")
        events.append(
            {
                "key": key,
                "title": event.get("eventTitle") or key,
                "description": event.get("eventDescription") or "",
                "price_usd_free": price,
                "primary": bool(event.get("isPrimaryEvent")),
                "one_time": bool(event.get("isOneTimeEvent")),
            }
        )
    events.sort(key=lambda e: (not e["one_time"], e["key"]))
    return {"model": current.get("pricingModel") or "UNKNOWN", "events": events}


def _latest_version(actor: dict) -> str:
    latest = (actor.get("taggedBuilds") or {}).get("latest") or {}
    build = str(latest.get("buildNumber") or "").strip()
    if build and build.count(".") == 2:
        return build
    return CARD_VERSION


def _example_input(actor: dict) -> dict:
    raw = (actor.get("exampleRunInput") or {}).get("body") or "{}"
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = {}
    return parsed if isinstance(parsed, dict) else {}


def snapshot_from_actor(actor: dict) -> dict:
    stats = actor.get("stats") or {}
    return {
        "actor": f"{ACTOR_OWNER}/{ACTOR_NAME}",
        "actor_id": actor.get("id"),
        "name": actor.get("name"),
        "title": actor.get("title"),
        "username": actor.get("username"),
        "description": actor.get("description"),
        "categories": actor.get("categories") or [],
        "picture_url": actor.get("pictureUrl") or "",
        "store_url": ACTOR_PRODUCT_URL,
        "version": _latest_version(actor),
        "pricing": _current_pricing(actor),
        "example_input": _example_input(actor),
        "stats": {
            "total_runs": stats.get("totalRuns"),
            "total_users": stats.get("totalUsers"),
            "users_30d": stats.get("totalUsers30Days"),
        },
        "generated_at": _now(),
    }


def _input_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "default": DEFAULT_QUERY,
                "description": (
                    "Project Gutenberg search text matched by Gutendex against book titles and author "
                    f"names, for example python, Austen or Moby Dick. Default {DEFAULT_QUERY}. "
                    "An empty string uses the Actor default."
                ),
            },
            "maxResults": {
                "type": "integer",
                "minimum": MIN_RESULTS,
                "maximum": MAX_RESULTS,
                "default": DEFAULT_MAX_RESULTS,
                "description": (
                    f"Maximum normalized book records saved to the default dataset ({MIN_RESULTS} to "
                    f"{MAX_RESULTS}). Default {DEFAULT_MAX_RESULTS}."
                ),
            },
        },
        "required": [],
        "additionalProperties": False,
    }


_ROW_FIELDS = (
    "book_id, title, authors, subjects, languages, copyright, download_count, "
    "formats, book_url, source and scraped_at"
)


def _catalog_output_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "skill": {"type": "string"},
            "input": {"type": "object"},
            "count": {"type": "integer"},
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "description": (
                        f"One normalized Project Gutenberg book metadata record with fields {_ROW_FIELDS}. "
                        "Fields not returned for a record are null."
                    ),
                },
            },
            "runId": {"type": "string"},
            "datasetId": {"type": "string"},
            "source": {"type": "string"},
        },
    }


def _summary_output_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "skill": {"type": "string"},
            "input": {"type": "object"},
            "count": {"type": "integer"},
            "items": {"type": "array", "items": {"type": "object"}},
            "summary": {
                "type": "object",
                "properties": {
                    "result_count": {"type": "integer"},
                    "languages": {
                        "type": "object",
                        "properties": {
                            "count": {"type": "integer"},
                            "unique": {"type": "integer"},
                            "values": {"type": "array", "items": {"type": "string"}},
                        },
                    },
                    "by_language": {"type": "object"},
                    "copyright": {
                        "type": "object",
                        "properties": {
                            "true": {"type": "integer"},
                            "false": {"type": "integer"},
                            "unknown": {"type": "integer"},
                        },
                    },
                    "authors": {
                        "type": "object",
                        "properties": {
                            "count": {"type": "integer"},
                            "unique": {"type": "integer"},
                            "top": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "author": {"type": "string"},
                                        "results": {"type": "integer"},
                                    },
                                },
                            },
                        },
                    },
                    "subjects": {
                        "type": "object",
                        "properties": {
                            "count": {"type": "integer"},
                            "unique": {"type": "integer"},
                            "top": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "subject": {"type": "string"},
                                        "results": {"type": "integer"},
                                    },
                                },
                            },
                        },
                    },
                    "download_count": {
                        "type": "object",
                        "properties": {
                            "books": {"type": "integer"},
                            "total": {"type": ["number", "null"]},
                            "min": {"type": ["number", "null"]},
                            "max": {"type": ["number", "null"]},
                            "mean": {"type": ["number", "null"]},
                            "median": {"type": ["number", "null"]},
                        },
                    },
                    "top_downloaded": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "book_id": {"type": ["integer", "string", "null"]},
                                "title": {"type": ["string", "null"]},
                                "download_count": {"type": "number"},
                            },
                        },
                    },
                    "missing_fields": {"type": "object"},
                    "first_result": {"type": ["object", "null"]},
                    "note": {"type": "string"},
                },
            },
        },
    }


def _skills() -> list[dict]:
    return [
        {
            "id": SKILL_CATALOG_ID,
            "name": "Search Project Gutenberg books",
            "description": (
                "Run the Gutendex Books Scraper Apify Actor for a query and result count and return "
                "normalized Project Gutenberg book metadata records: book_id, title, authors, subjects, "
                "languages, copyright, download_count, formats, book_url, source and scraped_at. Maps "
                "directly to the Apify Actor input schema: query (title or author search text, default "
                "python) and maxResults (1 to 1000, default 3). The Actor reads the public Gutendex API "
                "over the Project Gutenberg catalogue and falls back to Internet Archive and Open Library "
                "records when Gutendex is unavailable. No login or API key."
            ),
            "tags": [
                "project-gutenberg",
                "gutenberg",
                "gutendex",
                "books",
                "ebooks",
                "public-domain",
                "metadata",
                "catalog",
                "apify",
            ],
            "examples": [
                "Search Project Gutenberg books for python",
                "Find books by Jane Austen limit 5",
                '{"query": "moby dick", "maxResults": 5}',
            ],
            "inputModes": ["application/json", "text/plain"],
            "outputModes": ["application/json", "text/plain"],
        },
        {
            "id": SKILL_SUMMARY_ID,
            "name": "Summarize Project Gutenberg book results",
            "description": (
                "Run the same Gutendex Books Scraper request and return deterministic findings "
                "computed only from the returned rows: result count, language code counts and sorted "
                "unique values, copyright counts, top author and subject values, numeric download_count "
                "totals and distribution, top downloaded books, missing value counts for the core output "
                "fields and a first-row digest. No figure is estimated or invented."
            ),
            "tags": [
                "gutenberg-summary",
                "books",
                "catalog-analytics",
                "languages",
                "authors",
                "subjects",
                "downloads",
                "apify",
            ],
            "examples": [
                "Summarize the Project Gutenberg books for science fiction",
                "Breakdown of languages and top authors for python",
                '{"skill": "gutendex.catalog_summary", "query": "python", "maxResults": 25}',
            ],
            "inputModes": ["application/json", "text/plain"],
            "outputModes": ["application/json", "text/plain"],
        },
    ]


def build_card(snapshot: dict, base_url: str) -> dict:
    clean = (base_url or DEFAULT_BASE_URL).rstrip("/")
    card = {
        "name": snapshot["title"],
        "description": snapshot["description"],
        "supportedInterfaces": [
            {"url": clean + A2A_PATH, "protocolBinding": "JSONRPC", "protocolVersion": "1.0"}
        ],
        "provider": {"organization": PROVIDER_ORG, "url": PROVIDER_URL},
        "version": snapshot["version"],
        "documentationUrl": snapshot["store_url"],
        "capabilities": {"streaming": False, "pushNotifications": False, "extendedAgentCard": False},
        "defaultInputModes": ["application/json", "text/plain"],
        "defaultOutputModes": ["application/json", "text/plain"],
        "skills": _skills(),
    }
    if snapshot.get("picture_url"):
        card["iconUrl"] = snapshot["picture_url"]
    return card


def build_agents(snapshot: dict, base_url: str) -> list[dict]:
    clean = (base_url or DEFAULT_BASE_URL).rstrip("/")
    input_schema = _input_schema()
    return [
        {
            "name": snapshot["title"],
            "description": snapshot["description"],
            "url": clean + A2A_PATH,
            "version": snapshot["version"],
            "capabilities": [
                {
                    "name": CAPABILITY_CATALOG,
                    "description": (
                        "Search the Project Gutenberg catalogue through the Gutendex API by title or "
                        "author text and return normalized book metadata rows."
                    ),
                    "input_schema": input_schema,
                    "output_schema": _catalog_output_schema(),
                },
                {
                    "name": CAPABILITY_SUMMARY,
                    "description": (
                        "Summarize the returned Project Gutenberg book rows by language, copyright, "
                        "author, subject, download counts, missing field counts and a first-row digest."
                    ),
                    "input_schema": input_schema,
                    "output_schema": _summary_output_schema(),
                },
            ],
            "authentication": {"type": "none"},
            "logo_url": snapshot.get("picture_url", ""),
            "agent_card_url": clean + "/.well-known/agent-card.json",
            "documentation_url": snapshot["store_url"],
        }
    ]


def _dump(path: pathlib.Path, payload) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _stable_snapshot(snapshot: dict) -> dict:
    data = copy.deepcopy(snapshot)
    data.pop("generated_at", None)
    data.pop("stats", None)
    return data


def _committed_base_url() -> str:
    if CARD_PATH.is_file():
        try:
            card = json.loads(CARD_PATH.read_text(encoding="utf-8"))
            url = (card.get("supportedInterfaces") or [{}])[0].get("url") or ""
            if url.endswith(A2A_PATH):
                return url[: -len(A2A_PATH)]
        except ValueError:
            pass
    return os.environ.get("A2A_PUBLIC_URL") or DEFAULT_BASE_URL


def write_all(base_url: str | None = None) -> dict:
    base = (base_url or os.environ.get("A2A_PUBLIC_URL") or _committed_base_url()).rstrip("/")
    snapshot = snapshot_from_actor(fetch_actor())
    SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
    _dump(SNAPSHOT_PATH, snapshot)
    _dump(CARD_PATH, build_card(snapshot, base))
    _dump(AGENTS_PATH, build_agents(snapshot, base))
    return snapshot


def check(base_url: str | None = None) -> tuple[bool, str]:
    base = (base_url or _committed_base_url()).rstrip("/")
    live = snapshot_from_actor(fetch_actor())
    committed = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
    card = json.loads(CARD_PATH.read_text(encoding="utf-8"))
    agents = json.loads(AGENTS_PATH.read_text(encoding="utf-8"))

    problems = []
    if _stable_snapshot(live) != _stable_snapshot(committed):
        for key in sorted(set(_stable_snapshot(live)) | set(_stable_snapshot(committed))):
            if _stable_snapshot(live).get(key) != _stable_snapshot(committed).get(key):
                problems.append(f"snapshot field drift: {key}")
    if card != build_card(live, base):
        problems.append("agent-card.json does not match live Store metadata")
    if agents != build_agents(live, base):
        problems.append("agents.json does not match live Store metadata")
    if problems:
        return False, "FAILED: " + "; ".join(problems)
    return True, (
        f"ok: {live['title']} v{live['version']} matches the committed snapshot, "
        f"agent-card.json and agents.json (base {base})"
    )


def validate_card(card: dict) -> list[str]:
    errors = []
    for field in ("name", "description", "version"):
        if not isinstance(card.get(field), str) or not card[field].strip():
            errors.append(f"missing required field: {field}")
    interfaces = card.get("supportedInterfaces")
    if not isinstance(interfaces, list) or not interfaces:
        errors.append("supportedInterfaces must be a non-empty array")
    else:
        first = interfaces[0]
        if not isinstance(first, dict):
            errors.append("supportedInterfaces[0] must be an object")
        else:
            if not str(first.get("url", "")).startswith("https://"):
                errors.append("supportedInterfaces[0].url must be an https URL")
            if first.get("protocolBinding") != "JSONRPC":
                errors.append("supportedInterfaces[0].protocolBinding must be JSONRPC")
            if first.get("protocolVersion") != "1.0":
                errors.append("supportedInterfaces[0].protocolVersion must be 1.0")
    provider = card.get("provider")
    if not isinstance(provider, dict) or not provider.get("organization") or not provider.get("url"):
        errors.append("provider.organization and provider.url are required")
    caps = card.get("capabilities")
    if not isinstance(caps, dict) or not all(isinstance(caps.get(k), bool) for k in ("streaming", "pushNotifications", "extendedAgentCard")):
        errors.append("capabilities must declare streaming, pushNotifications and extendedAgentCard booleans")
    for mode_field in ("defaultInputModes", "defaultOutputModes"):
        modes = card.get(mode_field)
        if not isinstance(modes, list) or not modes:
            errors.append(f"{mode_field} must be a non-empty array")
    skills = card.get("skills")
    if not isinstance(skills, list) or not skills:
        errors.append("skills must be a non-empty array")
    else:
        for idx, skill in enumerate(skills):
            for key in ("id", "name", "description", "tags"):
                if not skill.get(key):
                    errors.append(f"skills[{idx}].{key} is required")
    return errors


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate A2A discovery files for Gutendex Books Scraper")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--write", action="store_true", help="regenerate the committed files from the live Store API")
    mode.add_argument("--check", action="store_true", help="verify the committed files match the live Store API")
    parser.add_argument("--base-url", default=None, help="public deployment origin (default from agent-card.json or A2A_PUBLIC_URL)")
    args = parser.parse_args(argv)

    if args.check:
        ok, message = check(args.base_url)
        print(message)
        return 0 if ok else 1

    snapshot = write_all(args.base_url)
    card = json.loads(CARD_PATH.read_text(encoding="utf-8"))
    errors = validate_card(card)
    if errors:
        print("generated card failed validation: " + "; ".join(errors))
        return 1
    print(
        f"wrote agent-card.json, agents.json and data/gutendex-books-scraper-actor.json for {snapshot['title']} "
        f"(v{snapshot['version']}, {len(card['skills'])} skills)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
