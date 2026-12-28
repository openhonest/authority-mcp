# Phase 1: Identity Baseline & Coined-Phrase Collision Check

## 1. Lock Your Canonical Identity Triple

Before creating profiles or publishing markup, standardize:

- **Exact Name:** Pick one spelling (including middle name/initial if your first + last name is common) and use it identically across ORCID, papers, books, GitHub, LinkedIn, and JSON-LD.
- **Canonical Hub URL & `@id`:** Pick one domain you control permanently (`https://yourdomain.com`) and declare `https://yourdomain.com/#person` as the canonical `@id` in JSON-LD. Every other site you own should reference that exact `@id` rather than minting disconnected `Person` objects.
- **Account Ownership Discipline:** Never create a permanent scholarly profile (especially Google Scholar or ORCID) under a work, client, or employer email address you could lose access to. Always use a personal account you control permanently, and add institutional emails only as secondary emails.

## 2. Test Coined Phrases BEFORE Investing

A coined concept or thesis phrase is cheap to rename *before* you mint a DOI, register a domain, or write ten blog posts—and very expensive afterward.

Run `check_phrase_collision` on every phrase you plan to own. Watch for three failure modes:

1. **Established domain collision:** An existing discipline (finance, medicine, classical hardware, AI safety) already owns the phrase in textbooks and papers. Example pattern: a term like *"discount bias"* collides heavily with behavioral finance; renaming early to an uncontested, precise term (such as *"discredence bias"*) yields a clean namespace. Similarly, avoid phrasing that collides with famous adjacent terms (for instance, *"instrument convergence"* collides with Nick Bostrom's *"instrumental convergence"*).
2. **Acronym collision:** Short uppercase acronyms almost always collide with commercial products or standards unless paired with the full expanded phrase in `<title>`, `<h1>`, and `DefinedTerm` schema.
3. **Variant dilution:** Referring to the same concept by three slightly different nicknames across your own sites splits search and LLM entity resolution. Pick one exact phrase and use it verbatim everywhere.

## 3. Capture a Baseline First

Before publishing a canonical page for a new phrase, record whether leading search engines and AI models recognize it today (usually 0%). You can only measure a clean before-and-after signal if you capture the zero baseline before launch.

## 4. A Repository Is Not a Canonical Page

If a framework, specification, or list of principles lives only in a GitHub `README.md`, GitHub owns the domain and gets the citation—and models struggle to quote buried fragments.

Always pair the repository with **one canonical HTML page on a domain you control**:
- `<h1>` is the exact phrase.
- The body contains the full definition or enumeration (not a teaser summary).
- The repository README links to the canonical page in its opening lines, and the canonical page links back to the repository as source.
- Add `DefinedTerm` (or `DefinedTermSet`) + `TechArticle` + `FAQPage` JSON-LD tied to your canonical `@id`.
