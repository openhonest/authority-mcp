# Phase 5: Books, Software Facets, and Ongoing Hygiene

## 1. Books Facet (The Free Path to VIAF & ISNI)

Books without ISBNs suffer the same identifier gap as papers without DOIs.

- **ISBNs:** Confirm print editions carry an ISBN (platforms like Lulu/IngramSpark/Bowker assign them) and record them on your hub's `Book` JSON-LD.
- **Open Library (Internet Archive):** Create an author record and add every book with ISBN, description, and subjects. Open Library is open, crawlable, and feeds **VIAF** (Virtual International Authority File), which provides a free pathway to an **ISNI** without paying commercial registration fees.
- **Amazon Author Central & Goodreads:** Claim your author profile and combine duplicate editions cleanly via the Goodreads Librarians Group if needed, then add both URLs to your hub `sameAs`.

## 2. Software Facet

- **Package Registries (PyPI, npm, crates.io):** Published packages create durable, high-authority backlinks. Ensure package metadata (`Homepage`, `Repository`, `Documentation`) and the opening lines of the README link directly to your canonical pages and author hub.
- **Lightweight Web Directories:** If your static sites are genuinely fast and lean (under 512 KiB or 1 MiB full-frame transfer), directories like `512kb.club` and `1mb.club` provide authentic, human-curated discovery traffic.

## 3. Predatory Outreach & Scam Hygiene

Once your ORCID, DOIs, books, and email are public, automated scrapers will flood your inbox with:
- Predatory journals offering "fast-track peer review" with flattering summaries of a recent preprint.
- Fake "book club / 3,000 passionate readers / 2027 Readers' Discussion" emails scraped from Goodreads/Amazon book blurbs that pivot to paid "promotion packages" once you reply.
- Conference invitations from unrelated fields asking for speaker registration fees.

**Rule of thumb:** Legitimate journals, book groups, and conferences never cold-email generic praise paraphrased straight from your blurb and then ask for a fee to be featured. Filter known predatory domains at the mail-server level (e.g., Sieve rules) and never reply to verify an active address.

## 4. Quarterly Maintenance Loop

Run `run-full-authority-audit` once a quarter (or automate the checks):
1. `audit_orcid` — confirm all recent works are grouped cleanly with no duplicate mirror DOIs.
2. `audit_openalex` — confirm 0 orphaned works, 0 duplicate titles, and accurate institution links.
3. `audit_zenodo_indexability` — confirm self-hosted DOI landing pages remain HTTP 200 with valid `citation_*` tags.
4. `audit_site_entity_graph` — confirm 0 broken `sameAs` links, valid JSON-LD, active HTML edge caching, and healthy `llms.txt`/`robots.txt`.
5. Track hard legal/administrative deadlines (domain renewals, nonprofit filings, open curation tickets) in one place so nothing silently lapses.
