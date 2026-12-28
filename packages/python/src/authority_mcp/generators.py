"""Profile-grounded artifact generators (JSON-LD, DOI landing page, llms.txt, OpenAlex ticket, Wikidata sheet)."""
from __future__ import annotations

from datetime import date
import html
import json
from typing import Any

from .state import load_state, normalize_orcid

VALID_ARTIFACTS = (
    "person_jsonld",
    "defined_term_jsonld",
    "doi_landing_page",
    "llms_txt",
    "openalex_correction_packet",
    "wikidata_statement_sheet",
)


def _merge_profile(params: dict[str, Any]) -> dict[str, Any]:
    saved = load_state().get("profile", {})
    merged = dict(saved)
    for k, v in params.items():
        if v is not None and v != "":
            merged[k] = v
    if merged.get("hub_url") and not merged.get("person_id"):
        merged["person_id"] = f"{str(merged['hub_url']).rstrip('/')}/#person"
    if merged.get("orcid"):
        merged["orcid"] = normalize_orcid(str(merged["orcid"]))
    return merged


def _same_as_list(p: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    if p.get("hub_url"):
        urls.append(str(p["hub_url"]).rstrip("/"))
    if p.get("orcid"):
        urls.append(f"https://orcid.org/{p['orcid']}")
    if p.get("wikidata_id"):
        qid = str(p["wikidata_id"]).strip().upper().rsplit("/", 1)[-1]
        urls.append(f"https://www.wikidata.org/wiki/{qid}")
    if p.get("openalex_id"):
        aid = str(p["openalex_id"]).strip().rsplit("/", 1)[-1]
        urls.append(f"https://openalex.org/{aid}")
    if p.get("github_handle"):
        urls.append(f"https://github.com/{str(p['github_handle']).lstrip('@')}")
    for u in p.get("same_as") or []:
        if u and u not in urls:
            urls.append(u)
    return urls


def generate_artifact(artifact_type: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    if artifact_type not in VALID_ARTIFACTS:
        raise ValueError(
            f"Unknown artifact_type '{artifact_type}' in generate_artifact. "
            f"Expected one of: {', '.join(VALID_ARTIFACTS)}"
        )

    p = _merge_profile(params or {})
    name = p.get("name") or "Jane Doe"
    hub_url = str(p.get("hub_url") or "https://example.org").rstrip("/")
    person_id = p.get("person_id") or f"{hub_url}/#person"
    today = date.today().isoformat()
    same_as = _same_as_list(p)

    if artifact_type == "person_jsonld":
        doc = {
            "@context": "https://schema.org",
            "@type": "Person",
            "@id": person_id,
            "name": name,
            "url": hub_url,
            "description": p.get("description") or f"Researcher and author ({name}).",
            "knowsAbout": p.get("key_phrases") or [],
            "sameAs": same_as,
        }
        if p.get("organization"):
            doc["affiliation"] = {"@type": "Organization", "name": p["organization"]}
        return {
            "ok": True,
            "artifact_type": artifact_type,
            "format": "html-script-ld-json",
            "content": f'<script type="application/ld+json">\n{json.dumps(doc, indent=2)}\n</script>',
        }

    if artifact_type == "defined_term_jsonld":
        term = p.get("term") or (p.get("key_phrases")[0] if p.get("key_phrases") else "Your Coined Concept")
        page_url = str(p.get("page_url") or f"{hub_url}/{term.lower().replace(' ', '-')}.html")
        definition = p.get("definition") or f"Concise 45-60 word canonical definition of {term}."
        faq_items = p.get("faq") or [
            {"q": f"What is {term}?", "a": definition},
            {"q": f"Why does {term} matter?", "a": f"Explain the concrete problem {term} names and what changes when you measure it."},
        ]
        doc = {
            "@context": "https://schema.org",
            "@graph": [
                {
                    "@type": "DefinedTerm",
                    "@id": f"{page_url}#term",
                    "name": term,
                    "description": definition,
                    "url": page_url,
                    "inDefinedTermSet": hub_url,
                },
                {
                    "@type": "TechArticle",
                    "@id": f"{page_url}#article",
                    "headline": term,
                    "description": definition,
                    "url": page_url,
                    "datePublished": p.get("date_published") or today,
                    "dateModified": today,
                    "author": {"@id": person_id},
                    "about": {"@id": f"{page_url}#term"},
                },
                {
                    "@type": "FAQPage",
                    "@id": f"{page_url}#faq",
                    "mainEntity": [
                        {
                            "@type": "Question",
                            "name": item["q"],
                            "acceptedAnswer": {"@type": "Answer", "text": item["a"]},
                        }
                        for item in faq_items
                    ],
                },
                {
                    "@type": "Person",
                    "@id": person_id,
                    "name": name,
                    "url": hub_url,
                    "sameAs": same_as,
                },
            ],
        }
        return {
            "ok": True,
            "artifact_type": artifact_type,
            "format": "html-script-ld-json",
            "reminder": "Ensure every FAQ question/answer in FAQPage JSON-LD also appears visibly on the HTML page.",
            "content": f'<script type="application/ld+json">\n{json.dumps(doc, indent=2)}\n</script>',
        }

    if artifact_type == "doi_landing_page":
        paper_title = p.get("paper_title") or "Paper Title"
        doi = str(p.get("doi") or "10.5281/zenodo.0000000").replace("https://doi.org/", "").strip()
        pub_date = p.get("publication_date") or today
        pdf_url = p.get("pdf_url") or f"{hub_url}/papers/paper.pdf"
        page_url = p.get("page_url") or f"{hub_url}/papers/paper.html"
        abstract = p.get("abstract") or "Concise abstract of the paper."
        esc = html.escape
        content = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(paper_title)} — {esc(name)}</title>
  <meta name="description" content="{esc(abstract[:155])}">
  <link rel="canonical" href="{esc(page_url)}">
  <!-- Google Scholar & academic crawler citation metadata (reuses existing canonical DOI; no duplicate DOI minted) -->
  <meta name="citation_title" content="{esc(paper_title)}">
  <meta name="citation_author" content="{esc(name)}">
  <meta name="citation_publication_date" content="{esc(pub_date)}">
  <meta name="citation_doi" content="{esc(doi)}">
  <meta name="citation_pdf_url" content="{esc(pdf_url)}">
  <script type="application/ld+json">
{json.dumps({
    "@context": "https://schema.org",
    "@type": "ScholarlyArticle",
    "headline": paper_title,
    "author": {"@type": "Person", "@id": person_id, "name": name, "sameAs": same_as},
    "datePublished": pub_date,
    "identifier": f"https://doi.org/{doi}",
    "sameAs": f"https://doi.org/{doi}",
    "url": page_url,
    "abstract": abstract,
}, indent=2)}
  </script>
</head>
<body>
  <main>
    <h1>{esc(paper_title)}</h1>
    <p><strong>Author:</strong> <a href="{esc(hub_url)}">{esc(name)}</a></p>
    <p><strong>Published:</strong> {esc(pub_date)} &middot; <strong>Canonical DOI:</strong> <a href="https://doi.org/{esc(doi)}">{esc(doi)}</a></p>
    <h2>Abstract</h2>
    <p>{esc(abstract)}</p>
    <p><a href="{esc(pdf_url)}">Download PDF</a></p>
  </main>
</body>
</html>
"""
        return {
            "ok": True,
            "artifact_type": artifact_type,
            "format": "html",
            "reminder": "Keep the PDF searchable and under 5 MB, and link this page within 10 plain HTML hops of your homepage.",
            "content": content,
        }

    if artifact_type == "llms_txt":
        domains = p.get("domains") or [hub_url]
        phrases = p.get("key_phrases") or []
        lines = [
            f"# {name}",
            "",
            f"> Canonical hub for {name}." + (f" Organization: {p['organization']}." if p.get("organization") else ""),
            "",
            "## Canonical Identifiers",
            f"- Hub: {hub_url} (JSON-LD `@id`: `{person_id}`)",
        ]
        if p.get("orcid"):
            lines.append(f"- ORCID: https://orcid.org/{p['orcid']}")
        if p.get("wikidata_id"):
            qid = str(p["wikidata_id"]).strip().upper().rsplit("/", 1)[-1]
            lines.append(f"- Wikidata: https://www.wikidata.org/wiki/{qid}")
        if p.get("openalex_id"):
            aid = str(p["openalex_id"]).strip().rsplit("/", 1)[-1]
            lines.append(f"- OpenAlex: https://openalex.org/{aid}")
        if p.get("github_handle"):
            lines.append(f"- GitHub: https://github.com/{str(p['github_handle']).lstrip('@')}")
        lines += ["", "## Owned Properties"]
        for d in domains:
            u = d if "://" in d else f"https://{d}"
            lines.append(f"- {u}")
        if phrases:
            lines += ["", "## Core Concepts & Canonical Terms"]
            for ph in phrases:
                lines.append(f"- {ph}")
        return {
            "ok": True,
            "artifact_type": artifact_type,
            "format": "markdown",
            "content": "\n".join(lines) + "\n",
        }

    if artifact_type == "openalex_correction_packet":
        aid = str(p.get("openalex_id") or "A0000000000").rsplit("/", 1)[-1]
        oid = p.get("orcid") or "0000-0000-0000-0000"
        orphans = p.get("orphaned_work_ids") or []
        dupes = p.get("duplicate_work_pairs") or []
        wrong_inst = p.get("wrong_institution") or ""
        wrong_works = p.get("wrong_institution_work_ids") or []
        lines = [
            f"Subject: Author record curation request — {name} ({aid} / ORCID {oid})",
            "",
            "Hello OpenAlex Curation Team,",
            "",
            f"Could you please apply the following corrections to my author record?",
            f"- Author Name: {name}",
            f"- OpenAlex Author ID: https://openalex.org/{aid}",
            f"- Canonical ORCID: https://orcid.org/{oid}",
            f"- Canonical Website: {hub_url}",
            "",
            "Requested corrections:",
            f"1. Confirm ORCID https://orcid.org/{oid} is attached to https://openalex.org/{aid}.",
        ]
        if orphans:
            lines.append(f"2. Attach orphaned works carrying my ORCID to {aid}: {', '.join(orphans)}")
        if dupes:
            lines.append(f"3. Merge duplicate work pairs (e.g., Zenodo concept/version or mirror DOIs): {dupes}")
        if wrong_inst:
            lines.append(
                f"4. Remove erroneous auto-linked institution '{wrong_inst}' from {aid}"
                + (f" (specifically on works: {', '.join(wrong_works)})" if wrong_works else "")
                + "."
            )
        lines += [
            "",
            "Thank you for maintaining OpenAlex as open scholarly infrastructure.",
            "",
            "Best regards,",
            name,
        ]
        return {
            "ok": True,
            "artifact_type": artifact_type,
            "format": "text",
            "reminder": "Submit via OpenAlex Author Profile Change Request form or support@openalex.org. Allow 2-4 weeks before following up.",
            "content": "\n".join(lines) + "\n",
        }

    # wikidata_statement_sheet
    oid = p.get("orcid") or "(add ORCID)"
    aid = str(p.get("openalex_id") or "(add OpenAlex ID)").rsplit("/", 1)[-1]
    gh = str(p.get("github_handle") or "(optional)").lstrip("@")
    sheet = "\n".join(
        [
            f"# Wikidata Researcher Statement Sheet — {name}",
            "",
            "> PRIVACY WARNING: Never cite state corporate or nonprofit registry pages that expose a home or registered-agent street address. Wikidata references are mirrored permanently across knowledge graphs.",
            "",
            "| Property | Label | Value | Safe Reference URL |",
            "|---|---|---|---|",
            f"| Label (en) | — | {name} | {hub_url} |",
            f"| Description (en) | — | researcher and author (keep neutral, lowercase, concise) | — |",
            f"| P31 | instance of | Q5 (human) | — |",
            f"| P496 | ORCID iD | {oid} | https://orcid.org/{oid} |",
            f"| P856 | official website | {hub_url} | {hub_url} |",
            f"| P10283 | OpenAlex ID | {aid} | https://openalex.org/{aid} |",
            f"| P2037 | GitHub username | {gh} | https://github.com/{gh} |",
            f"| P213 | ISNI | (add once assigned via VIAF/Open Library) | — |",
            f"| P800 | notable work | (link Q-items of published books/papers once created) | DOI URL |",
        ]
    )
    return {
        "ok": True,
        "artifact_type": artifact_type,
        "format": "markdown",
        "content": sheet + "\n",
    }
