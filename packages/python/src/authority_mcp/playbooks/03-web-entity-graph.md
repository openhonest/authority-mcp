# Phase 3: Web Entity Graph & Structured Data

## 1. One Canonical `@id` Across Every Property You Own

Most multi-site authors accidentally mint a separate, disconnected `Person` JSON-LD object on every website. Search engines and AI systems then have to guess whether those five `Person` nodes are the same human.

Instead:
- Choose one canonical `@id` on your hub domain: `https://yourdomain.com/#person`.
- On your **hub homepage**, publish the full `Person` entity with `name`, `url`, `jobTitle`, `description`, `knowsAbout`, and a comprehensive `sameAs` array listing ORCID, Wikidata, OpenAlex, Google Scholar, GitHub, LinkedIn, Open Library, and your key domains.
- On **every secondary site, blog, book site, and project site**, include the exact same `"@id": "https://yourdomain.com/#person"` in `author`, `creator`, or `publisher` (including the core `sameAs` anchors: ORCID, Wikidata, OpenAlex, GitHub).

## 2. Canonical Pages for Thesis Phrases & Coined Concepts

For every core concept you want search engines and AI models to associate with your work:

1. Create a dedicated URL on an owned domain (not buried 4 levels deep) with `<h1>` matching the exact phrase.
2. Put a crisp, 45–60 word **direct-answer definition** right under the `<h1>` so answer engines can quote it verbatim.
3. Include a **visible FAQ section** answering the 3–5 questions readers actually ask, paired with matching `FAQPage` JSON-LD (never put FAQ schema in JSON-LD without matching visible HTML—search engines penalize hidden schema).
4. Include `DefinedTerm` + `TechArticle` (or `Article`) JSON-LD with `author` pointing to your canonical `@id`, plus `datePublished` and `dateModified` (mirrored in `article:published_time` and `article:modified_time` meta tags).
5. Cross-link the canonical page from your homepage, nav, `sitemap.xml`, `llms.txt`, and related sites using the exact anchor phrase.

## 3. On-Page Hygiene That Breaks Crawlers Silently

Run `audit_site_entity_graph` across every owned site to catch the six most common silent failures:

1. **JS-only `"Loading..."` shells:** If raw HTTP `GET` returns a placeholder spinner or `"Loading..."` that relies on client-side JS fetch to render content, many AI crawlers and light indexers see an empty page. Pre-render static HTML at build time.
2. **Multiple `<h1>` tags:** Keep exactly one `<h1>` per page.
3. **Meta descriptions over 155 characters:** Truncated snippets reduce click-through rate and trigger site-audit warnings. Target 120–155 characters.
4. **Canonical vs. `og:url` mismatch:** Always ensure `<link rel="canonical">` and `<meta property="og:url">` match exact scheme (`https://`), host (`www` vs apex), and trailing slash.
5. **Incomplete `Organization` schema:** Include `name`, `url`, `logo`, `description`, and `sameAs`.
6. **Dead `sameAs` links:** Audit every URL in `sameAs` periodically. Distinguish true dead links (`404`/`410`) from bot-protected platforms (`403`/`405` on automated `HEAD` requests, common on LinkedIn or Cloudflare-fronted directories).
