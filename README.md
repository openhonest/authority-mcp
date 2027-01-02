# authority-mcp

[![M8ven Score](https://m8ven.ai/badge/mcp/openhonest/authority-mcp)](https://m8ven.ai/mcp/openhonest/authority-mcp?s=readme)

An open-source Model Context Protocol (MCP) server from the [Open Honest Foundation](https://openhonest.org) that guides researchers, authors, founders, and programmers through building a coherent, verifiable public identity across scholarly knowledge graphs, search engines, and AI answer engines (GEO).

Instead of handing out a generic SEO checklist, `authority-mcp` encodes empirically discovered failure modes—Zenodo `noindex` traps, OpenAlex orphaned works and wrong auto-linked institutions, ROR multi-author eligibility rules, Wikidata privacy hazards, coined-phrase collisions, Cloudflare HTML caching and email-obfuscation 404 traps—and lets your AI assistant **run live read-only audits against your real profiles and websites**, track your progress phase by phase, and generate ready-to-use fix artifacts.

Available in **both Python (`uvx`) and TypeScript/Node (`npx`)**—same tools, same playbooks, same behavior, user's choice.

## Quick Start

### Option A: Python (`uvx`)

```json
{
  "mcpServers": {
    "authority": {
      "command": "uvx",
      "args": ["authority-mcp"]
    }
  }
}
```

### Option B: Node.js (`npx`)

```json
{
  "mcpServers": {
    "authority": {
      "command": "npx",
      "args": ["-y", "authority-mcp"]
    }
  }
}
```

Once connected in Claude Desktop, Claude Code, Cursor, Antigravity, or any MCP client, start with:

> "Run the `start-authority-onboarding` prompt and guide me through building my entity authority step by step."

All live diagnostics use public, zero-auth APIs (ORCID Public API, OpenAlex API, Wikidata API, Zenodo API, DataCite API, Crossref API, and direct HTTP inspection). Your progress is saved locally in `~/.authority-mcp/profile.json` and never leaves your machine.

## What It Does

### 11 Live Tools
| Tool | What it checks or generates |
|---|---|
| `init_profile` | Creates/updates your local identity profile (`~/.authority-mcp/profile.json`) and initializes the 5-phase checklist |
| `get_roadmap` | Shows completed vs. pending steps and returns the single highest-leverage next action |
| `update_step_status` | Marks steps `pending`, `in_progress`, `done`, `blocked`, or `skipped` with evidence URLs |
| `audit_orcid` | Audits your live ORCID public record: biography, owned domain links, works, DOIs, missing types, duplicates |
| `audit_openalex` | Audits your OpenAlex author record AND queries works by ORCID to catch **orphaned works**, **stranded citations**, **duplicate titles**, and **wrong auto-linked institutions** |
| `audit_zenodo_indexability` | Checks your Zenodo deposits for the undocumented `<meta  name="robots" content="noindex, nofollow">` trap and verifies self-hosted DOI landing pages |
| `audit_wikidata` | Checks a Wikidata Q-item for key identity properties (`P496` ORCID, `P856` website, `P10283` OpenAlex, `P213` ISNI, `P2037` GitHub) and flags references that risk exposing private addresses |
| `audit_ror_readiness` | Queries DataCite and OpenAlex to count distinct authors and separate self-published outlets (Zenodo/OSF) from publisher outputs *before* you file a ROR request |
| `audit_site_entity_graph` | Inspects your live pages for JSON-LD `@id` consistency, live `sameAs` link rot, single `<h1>`, meta description length, JS-only shells, `/llms.txt`, `/robots.txt` AI crawler rules, Cloudflare HTML caching (`DYNAMIC` vs `HIT`), and `/cdn-cgi/l/email-protection` 404 traps |
| `check_phrase_collision` | Tests a candidate coined phrase against OpenAlex, Crossref, Wikidata, and Wikipedia *before* you commit a DOI or domain to it |
| `generate_artifact` | Generates profile-grounded `person_jsonld`, `defined_term_jsonld`, `doi_landing_page` (Google Scholar–compatible), `llms_txt`, `openalex_correction_packet`, or `wikidata_statement_sheet` |

### 6 Guided Playbook Resources (`authority://playbooks/...`)
- `00-overview` — The closed-loop identity triple (`Name + ORCID + Canonical @id`) and execution order
- `01-identity-and-phrases` — Choosing a canonical hub and testing coined phrases before investing
- `02-scholarly-graph` — ORCID, Zenodo `noindex` workaround, OpenAlex orphan/duplicate/institution repairs, ROR eligibility, Wikidata privacy rules, SSRN/Google Scholar/arXiv
- `03-web-entity-graph` — Unified `@id`, bidirectional `sameAs`, `DefinedTerm` + `FAQPage` JSON-LD, self-hosted DOI landing pages
- `04-ai-crawler-and-edge` — `llms.txt`, AI crawler `robots.txt`, Cloudflare HTML Cache Rules, Email Obfuscation trap, GSC & Bing submission
- `05-books-software-hygiene` — ISBN / Open Library / VIAF / ISNI, PyPI & npm backlinks, predatory-outreach screening, discovery-rate hygiene

### 3 Guided Prompts
- `start-authority-onboarding` — Interactive interview and baseline audit
- `run-full-authority-audit` — Full scholarly + web diagnostic pass with prioritized fixes
- `fix-openalex-and-zenodo` — Targeted repair workflow for orphaned citations, duplicate DOIs, institution mismatches, and Zenodo `noindex`

## Development & Contract Testing

Both runtimes share `shared/playbooks/` and are verified against the same stdio JSON-RPC contract test suite:

```bash
# Sync shared playbooks into both packages
python3 scripts/sync_playbooks.py

# Run cross-runtime contract tests (tests both Python and Node servers)
python3 spec/contract_test.py
```

## Privacy, Network & Rate Limiting

`authority-mcp` runs locally over `stdio`, collects zero telemetry, and keeps `~/.authority-mcp/profile.json` strictly on your machine. Outbound HTTP requests are read-only queries to public scholarly/reference APIs (`pub.orcid.org`, `api.openalex.org`, `zenodo.org`, `www.wikidata.org`, `api.datacite.org`, `api.crossref.org`, `api.ror.org`, `en.wikipedia.org`, `doi.org`) plus any public website URLs you explicitly ask `audit_site_entity_graph` to inspect. All outbound requests pass through a per-host client-side rate limiter (`250 ms` minimum spacing, `30 req/min` cap per host, bounded `429 Retry-After` backoff; configurable via `AUTHORITY_MCP_RATE_LIMIT_MS`).

Full details: [PRIVACY.md](https://github.com/openhonest/authority-mcp/blob/main/PRIVACY.md).

## License

Apache-2.0 — Copyright 2026 [Open Honest Foundation](https://openhonest.org).
