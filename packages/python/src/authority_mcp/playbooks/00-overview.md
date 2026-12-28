# Phase 0: The Closed-Loop Entity Authority Overview

## The Core Principle

For Generative Engine Optimization (GEO) and scholarly discoverability, classic "link juice" is secondary. Many high-authority profiles carry `nofollow` attributes. Their real value is **`sameAs` corroboration**: when independent, authoritative registries (ORCID, Wikidata, OpenAlex, Open Library, GitHub, and your own domains) all assert the same identity triple, search engines and AI answer engines reliably resolve scattered work to one entity.

Every source should agree on one **identity triple**:

1. **Canonical Name** — Exact spelling used consistently across papers, books, profiles, and schemas.
2. **Persistent Researcher ID** — Your ORCID iD (`https://orcid.org/0000-0000-0000-0000`).
3. **Canonical Web Hub** — Your primary personal or organizational domain with a stable JSON-LD `@id` (for example, `https://example.org/#person`).

## The Compounding Loop

Treat authority building as a closed loop, not a one-off checklist:

1. Establish your canonical web hub with a `Person` (and/or `Organization`) JSON-LD `@id`.
2. Build out each external scholarly or public anchor (ORCID, OpenAlex, Wikidata, Google Scholar, Open Library, GitHub, package registries).
3. Add each new profile URL to your hub's `sameAs` array and redeploy.
4. Link your hub and owned domains back from ORCID, Wikidata, and external profiles.

## Recommended Execution Order

1. **Phase 1 — Identity Baseline & Phrase Check:** Lock your canonical name, hub `@id`, and test any coined concepts for collisions *before* publishing DOIs or domains.
2. **Phase 2 — Scholarly Graph Anchors:** Complete ORCID first (free, fast, central hub), then audit/repair OpenAlex, resolve Zenodo `noindex` via self-hosted DOI landing pages, set up Google Scholar, create a well-sourced Wikidata item, and check ROR readiness only if you represent a multi-author research organization.
3. **Phase 3 — Web Entity Graph:** Wire the exact same canonical `@id` across every owned site, publish canonical `DefinedTerm` pages for key concepts, and verify every `sameAs` link resolves cleanly.
4. **Phase 4 — AI & Search Readiness:** Publish `llms.txt`, confirm `robots.txt` welcomes AI crawlers, enable HTML edge caching on Cloudflare (while disabling Email Address Obfuscation to avoid 404 traps), and submit updated URLs to Google Search Console and Bing Webmaster Tools.
5. **Phase 5 — Books, Software & Ongoing Hygiene:** Anchor books via ISBN + Open Library (free path to VIAF/ISNI), link software packages from PyPI/npm, filter predatory outreach, and monitor outside discovery rate rather than vanity traffic.

## Honest Caveats

- This is a **slow layer**. Knowledge-graph propagation takes weeks to months, not hours.
- Respect Wikidata and Wikipedia conflict-of-interest norms: keep statements strictly factual, verifiable, and third-party corroborated.
- Crawlability and structured data make work readable and attributable; authority and outside citations are what make answer engines recommend it.
