# Phase 2: Scholarly Graph Anchors (and the Traps Nobody Tells You)

## 1. ORCID (Do First — Free, Fast, Central Hub)

ORCID is the join key that OpenAlex, DataCite, Crossref, Wikidata, and publishers use to resolve authorship.

- **Complete your profile:** Set Biography (public), Employment/Affiliation, Keywords, and add **every owned domain** under *Websites & social links*.
- **Work types matter:** Importing an OSF pre-registration by DOI often mis-tags it as a `preprint`. Re-type registrations as `research-technique` or `other` so your preprint list stays clean.
- **Avoid duplicate works when mirroring papers (e.g., Zenodo + SSRN):** Never add a mirror DOI as a second work in ORCID. Open the existing canonical work and use **"Add another identifier"** to attach the mirror DOI to the same group. Do this *before* enabling Crossref auto-update, or Crossref will import every mirror as a duplicate work.
- Run `audit_orcid` to verify biography, domain links, work grouping, and DOIs live.

## 2. Zenodo & the Undocumented `noindex` Trap

Zenodo mints free DataCite DOIs, but has **two critical visibility traps**:

1. **Unverified accounts get `noindex, nofollow`:** Zenodo silently injects `<meta  name="robots" content="noindex, nofollow">` (note the **double space** after `<meta` and the HTTP 403 on bare `curl` without a browser User-Agent) on records from accounts it has not verified as institutional. There is no UI indicator of verification status, and personal/new-organization domains generally do not pass verification.
2. **Google Scholar does not index Zenodo by design:** Even verified Zenodo records are excluded from Google Scholar because Zenodo allows changing resource types after publication.

**The proven fix (do NOT mint duplicate DOIs):**
- Keep your existing Zenodo DOI canonical (never mint a second DOI for an already-deposited paper—that creates split records in OpenAlex).
- Publish a **self-hosted DOI landing page** on your own domain for each paper carrying:
  - `citation_title`, `citation_author`, `citation_publication_date`, `citation_doi` (the existing Zenodo DOI), and `citation_pdf_url` (a searchable PDF under 5 MB on your domain or direct link).
  - Plain HTML links within 10 clicks of your homepage (no JS-only navigation).
- Use `audit_zenodo_indexability` to test your records live, and `generate_artifact` (`doi_landing_page`) to scaffold Google Scholar–compatible landing pages.
- For future publications where you want full control over DOI prefixes and landing pages, Crossref offers a low-cost small-organization membership tier (check current Crossref fee schedule before applying).

## 3. OpenAlex (Audit, Orphan Detection, and Repair)

OpenAlex powers a huge fraction of AI research assistants and bibliometric tools, and auto-generates author records with **four common defects**:

1. **Missing ORCID link:** Your OpenAlex author entity exists, but `orcid` is null, breaking downstream joins.
2. **Orphaned works (invisible on `/authors/{id}`):** OpenAlex can drop `author.id` on a work while keeping your ORCID on the authorship. Querying `/authors/{id}` looks clean while citations sit stranded! Always query `/works?filter=authorships.author.orcid:https://orcid.org/{ORCID}` (`audit_openalex` does this automatically).
3. **Duplicate titles:** Zenodo concept DOIs and version DOIs (or Zenodo + SSRN mirrors) often ingest as separate works, splitting citation counts across twins.
4. **Wrong auto-linked institution:** If your organization has no ROR ID, OpenAlex's affiliation parser often matches the string to an unrelated well-known ROR entity.

**How to repair OpenAlex cleanly:**
- Run `audit_openalex` to detect all four defects live.
- Use `generate_artifact` (`openalex_correction_packet`) to produce a concise, itemized correction packet listing exact OpenAlex Work IDs (`W...`), Author ID (`A...`), ORCID, duplicate pairs to merge, orphaned works to attach, and wrong institution links to strip.
- Submit via OpenAlex's Author Profile Change Request form / `support@openalex.org`. Note turnaround is typically 2–4 weeks; track a follow-up date and never spam duplicate tickets.

## 4. ROR (Research Organization Registry) Eligibility Trap

If you run an independent research organization or nonprofit, **run `audit_ror_readiness` BEFORE opening a ROR request**:

- ROR's inclusion bar requires the organization to be acknowledged as an affiliation by **multiple distinct authors** across **multiple reputable, non-self-published research outputs**.
- ROR maintainers explicitly exclude self-published deposits (including **Zenodo** and **OSF preregistrations**) from counting toward the author-count bar.
- Filing with 1 author or only Zenodo deposits stalls indefinitely in low-priority triage. Wait until at least two distinct authors have peer-reviewed or non-self-published outputs naming the organization.

## 5. Wikidata (Highest-Leverage Knowledge Graph Anchor)

Wikidata feeds Google's Knowledge Graph and major LLM training corpora.

- **Key properties for a researcher item:** `P31` (human `Q5`), `P496` (ORCID), `P856` (official website), `P10283` (OpenAlex ID), `P213` (ISNI, if held), `P2037` (GitHub username), `P106` (occupation), `P800` (notable work).
- **Norms:** Wikidata discourages promotional autobiography. Keep descriptions neutral, brief, and factual; prefer third-party corroboration where appropriate.
- **CRITICAL PRIVACY RULE:** Never cite state corporate/nonprofit business registry pages as Wikidata references if those pages display a home or personal registered-agent street address. Wikidata references are mirrored permanently into datasets and search caches and do not disappear when edited later. Cite your official site, ORCID, DOIs, and public registries that do not expose home addresses.
- Run `audit_wikidata` to verify an existing Q-item or `generate_artifact` (`wikidata_statement_sheet`) to prepare a clean, privacy-safe property sheet.

## 6. Complementary Scholarly Surfaces

- **Google Scholar:** Ensure you create the profile under a personal Google account you permanently control. If your papers live on Zenodo (not indexed by Scholar), index them via arXiv, SSRN, institutional/conference proceedings, or your own Scholar-compliant self-hosted landing pages.
- **Field-specific indexes:** PhilPeople/PhilPapers (philosophy), Humanities Commons / CORE (humanities), arXiv (CS/math/physics), SSRN (social sciences/law/humanities), Semantic Scholar (claim once indexed).
- **Affiliation date integrity:** Never back-date an organization's affiliation onto papers published *before* the organization legally existed—moderated archives (such as HAL) verify incorporation dates and will reject mismatched records.
