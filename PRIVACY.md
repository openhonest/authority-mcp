# Privacy Policy — `authority-mcp`

**Effective Date:** January 2, 2027  
**Publisher:** Open Honest Foundation ([https://openhonest.org](https://openhonest.org))  
**Repository:** [https://github.com/openhonest/authority-mcp](https://github.com/openhonest/authority-mcp)  
**Contact:** `contact@openhonest.org`

## 1. Local Execution & Zero Telemetry

`authority-mcp` runs **strictly locally** on your machine over standard input/output (`stdio`). It does not open a network listening port, does not require user accounts or API keys, collects **zero analytics or telemetry**, and transmits **zero data to the Open Honest Foundation** or any third-party tracking service.

## 2. Local Data Storage

When you run `init_profile` or `update_step_status`, `authority-mcp` writes your entity-authority checklist and profile metadata to a local JSON file on your own machine:

- Default path: `~/.authority-mcp/profile.json`
- Optional override: `$AUTHORITY_MCP_HOME/profile.json`

This file remains strictly on your local filesystem and is never uploaded or shared by `authority-mcp`. You can inspect, edit, or delete it at any time.

## 3. Outbound Network Requests (Read-Only)

`authority-mcp` makes outbound read-only HTTP `GET` and `HEAD` requests **only when you explicitly invoke a diagnostic tool**. No credentials, cookies, or private profile files are sent. Each outbound request includes a polite identifying `User-Agent` (`authority-mcp/0.1.2 (+https://github.com/openhonest/authority-mcp; mailto:contact@openhonest.org)`) and is governed by a client-side per-host rate limiter (minimum `250 ms` spacing between requests to the same host, maximum `30` requests per minute per host, and bounded `429 Retry-After` backoff).

### Public scholarly and reference endpoints queried on demand
- `pub.orcid.org` — ORCID Public API (`audit_orcid`)
- `api.openalex.org` — OpenAlex API (`audit_openalex`, `audit_ror_readiness`, `check_phrase_collision`)
- `zenodo.org` — Zenodo public record pages & API (`audit_zenodo_indexability`)
- `www.wikidata.org` — Wikidata public entity JSON & search API (`audit_wikidata`, `check_phrase_collision`)
- `api.datacite.org` — DataCite public DOI metadata API (`audit_ror_readiness`)
- `api.crossref.org` — Crossref public works API (`check_phrase_collision`)
- `api.ror.org` — Research Organization Registry public API (`audit_ror_readiness`)
- `en.wikipedia.org` — Wikipedia public search API (`check_phrase_collision`)
- `doi.org` — Public DOI resolution (`audit_zenodo_indexability`)

### User-supplied web targets
- When you call `audit_site_entity_graph` or pass `landing_page_url` to `audit_zenodo_indexability`, `authority-mcp` fetches only the public URLs you explicitly provide (plus `/robots.txt`, `/llms.txt`, and `sameAs` links discovered in the page's public JSON-LD to check for link rot).

## 4. Data Retention & Deletion

Because the Open Honest Foundation never receives or stores your data, there is no remote data to retain or delete. Deleting `~/.authority-mcp/profile.json` removes all locally saved state.

## 5. Security & Privacy Contact

If you discover a privacy or security issue in `authority-mcp`, please contact `contact@openhonest.org` or open an issue at [https://github.com/openhonest/authority-mcp/issues](https://github.com/openhonest/authority-mcp/issues).
