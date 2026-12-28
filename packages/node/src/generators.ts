import { loadState, normalizeOrcid } from "./state.js";

export const VALID_ARTIFACTS = [
  "person_jsonld",
  "defined_term_jsonld",
  "doi_landing_page",
  "llms_txt",
  "openalex_correction_packet",
  "wikidata_statement_sheet",
] as const;

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function mergeProfile(params: Record<string, any>) {
  const saved = loadState().profile || {};
  const merged: Record<string, any> = { ...saved };
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") merged[k] = v;
  }
  if (merged.hub_url && !merged.person_id) {
    merged.person_id = `${String(merged.hub_url).replace(/\/+$/, "")}/#person`;
  }
  if (merged.orcid) merged.orcid = normalizeOrcid(String(merged.orcid));
  return merged;
}

function sameAsList(p: Record<string, any>): string[] {
  const urls: string[] = [];
  if (p.hub_url) urls.push(String(p.hub_url).replace(/\/+$/, ""));
  if (p.orcid) urls.push(`https://orcid.org/${p.orcid}`);
  if (p.wikidata_id) {
    const qid = String(p.wikidata_id).trim().toUpperCase().split("/").pop();
    if (qid) urls.push(`https://www.wikidata.org/wiki/${qid}`);
  }
  if (p.openalex_id) {
    const aid = String(p.openalex_id).trim().split("/").pop();
    if (aid) urls.push(`https://openalex.org/${aid}`);
  }
  if (p.github_handle) urls.push(`https://github.com/${String(p.github_handle).replace(/^@/, "")}`);
  for (const u of p.same_as || []) {
    if (u && !urls.includes(u)) urls.push(u);
  }
  return urls;
}

export function generateArtifact(artifactType: string, params: Record<string, any> = {}) {
  if (!(VALID_ARTIFACTS as readonly string[]).includes(artifactType)) {
    throw new Error(
      `Unknown artifact_type '${artifactType}' in generate_artifact. Expected one of: ${VALID_ARTIFACTS.join(", ")}`
    );
  }
  const p = mergeProfile(params);
  const name = p.name || "Jane Doe";
  const hubUrl = String(p.hub_url || "https://example.org").replace(/\/+$/, "");
  const personId = p.person_id || `${hubUrl}/#person`;
  const today = new Date().toISOString().slice(0, 10);
  const sameAs = sameAsList(p);

  if (artifactType === "person_jsonld") {
    const doc: Record<string, any> = {
      "@context": "https://schema.org",
      "@type": "Person",
      "@id": personId,
      name,
      url: hubUrl,
      description: p.description || `Researcher and author (${name}).`,
      knowsAbout: p.key_phrases || [],
      sameAs,
    };
    if (p.organization) doc.affiliation = { "@type": "Organization", name: p.organization };
    return {
      ok: true,
      artifact_type: artifactType,
      format: "html-script-ld-json",
      content: `<script type="application/ld+json">\n${JSON.stringify(doc, null, 2)}\n</script>`,
    };
  }

  if (artifactType === "defined_term_jsonld") {
    const term = p.term || (p.key_phrases && p.key_phrases[0]) || "Your Coined Concept";
    const pageUrl = String(p.page_url || `${hubUrl}/${term.toLowerCase().replace(/\s+/g, "-")}.html`);
    const definition = p.definition || `Concise 45-60 word canonical definition of ${term}.`;
    const faqItems = p.faq || [
      { q: `What is ${term}?`, a: definition },
      { q: `Why does ${term} matter?`, a: `Explain the concrete problem ${term} names and what changes when you measure it.` },
    ];
    const doc = {
      "@context": "https://schema.org",
      "@graph": [
        { "@type": "DefinedTerm", "@id": `${pageUrl}#term`, name: term, description: definition, url: pageUrl, inDefinedTermSet: hubUrl },
        {
          "@type": "TechArticle",
          "@id": `${pageUrl}#article`,
          headline: term,
          description: definition,
          url: pageUrl,
          datePublished: p.date_published || today,
          dateModified: today,
          author: { "@id": personId },
          about: { "@id": `${pageUrl}#term` },
        },
        {
          "@type": "FAQPage",
          "@id": `${pageUrl}#faq`,
          mainEntity: faqItems.map((item: any) => ({
            "@type": "Question",
            name: item.q,
            acceptedAnswer: { "@type": "Answer", text: item.a },
          })),
        },
        { "@type": "Person", "@id": personId, name, url: hubUrl, sameAs },
      ],
    };
    return {
      ok: true,
      artifact_type: artifactType,
      format: "html-script-ld-json",
      reminder: "Ensure every FAQ question/answer in FAQPage JSON-LD also appears visibly on the HTML page.",
      content: `<script type="application/ld+json">\n${JSON.stringify(doc, null, 2)}\n</script>`,
    };
  }

  if (artifactType === "doi_landing_page") {
    const paperTitle = p.paper_title || "Paper Title";
    const doi = String(p.doi || "10.5281/zenodo.0000000").replace(/^https?:\/\/doi\.org\//i, "").trim();
    const pubDate = p.publication_date || today;
    const pdfUrl = p.pdf_url || `${hubUrl}/papers/paper.pdf`;
    const pageUrl = p.page_url || `${hubUrl}/papers/paper.html`;
    const abstract = p.abstract || "Concise abstract of the paper.";
    const ld = JSON.stringify(
      {
        "@context": "https://schema.org",
        "@type": "ScholarlyArticle",
        headline: paperTitle,
        author: { "@type": "Person", "@id": personId, name, sameAs },
        datePublished: pubDate,
        identifier: `https://doi.org/${doi}`,
        sameAs: `https://doi.org/${doi}`,
        url: pageUrl,
        abstract,
      },
      null,
      2
    );
    const content = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>${escapeHtml(paperTitle)} — ${escapeHtml(name)}</title>
  <meta name="description" content="${escapeHtml(abstract.slice(0, 155))}">
  <link rel="canonical" href="${escapeHtml(pageUrl)}">
  <!-- Google Scholar & academic crawler citation metadata (reuses existing canonical DOI; no duplicate DOI minted) -->
  <meta name="citation_title" content="${escapeHtml(paperTitle)}">
  <meta name="citation_author" content="${escapeHtml(name)}">
  <meta name="citation_publication_date" content="${escapeHtml(pubDate)}">
  <meta name="citation_doi" content="${escapeHtml(doi)}">
  <meta name="citation_pdf_url" content="${escapeHtml(pdfUrl)}">
  <script type="application/ld+json">
${ld}
  </script>
</head>
<body>
  <main>
    <h1>${escapeHtml(paperTitle)}</h1>
    <p><strong>Author:</strong> <a href="${escapeHtml(hubUrl)}">${escapeHtml(name)}</a></p>
    <p><strong>Published:</strong> ${escapeHtml(pubDate)} &middot; <strong>Canonical DOI:</strong> <a href="https://doi.org/${escapeHtml(doi)}">${escapeHtml(doi)}</a></p>
    <h2>Abstract</h2>
    <p>${escapeHtml(abstract)}</p>
    <p><a href="${escapeHtml(pdfUrl)}">Download PDF</a></p>
  </main>
</body>
</html>
`;
    return {
      ok: true,
      artifact_type: artifactType,
      format: "html",
      reminder: "Keep the PDF searchable and under 5 MB, and link this page within 10 plain HTML hops of your homepage.",
      content,
    };
  }

  if (artifactType === "llms_txt") {
    const domains: string[] = p.domains || [hubUrl];
    const phrases: string[] = p.key_phrases || [];
    const lines = [
      `# ${name}`,
      "",
      `> Canonical hub for ${name}.` + (p.organization ? ` Organization: ${p.organization}.` : ""),
      "",
      "## Canonical Identifiers",
      `- Hub: ${hubUrl} (JSON-LD \`@id\`: \`${personId}\`)`,
    ];
    if (p.orcid) lines.push(`- ORCID: https://orcid.org/${p.orcid}`);
    if (p.wikidata_id) lines.push(`- Wikidata: https://www.wikidata.org/wiki/${String(p.wikidata_id).trim().toUpperCase().split("/").pop()}`);
    if (p.openalex_id) lines.push(`- OpenAlex: https://openalex.org/${String(p.openalex_id).trim().split("/").pop()}`);
    if (p.github_handle) lines.push(`- GitHub: https://github.com/${String(p.github_handle).replace(/^@/, "")}`);
    lines.push("", "## Owned Properties");
    for (const d of domains) lines.push(`- ${d.includes("://") ? d : `https://${d}`}`);
    if (phrases.length) {
      lines.push("", "## Core Concepts & Canonical Terms");
      for (const ph of phrases) lines.push(`- ${ph}`);
    }
    return { ok: true, artifact_type: artifactType, format: "markdown", content: lines.join("\n") + "\n" };
  }

  if (artifactType === "openalex_correction_packet") {
    const aid = String(p.openalex_id || "A0000000000").split("/").pop();
    const oid = p.orcid || "0000-0000-0000-0000";
    const orphans: string[] = p.orphaned_work_ids || [];
    const dupes = p.duplicate_work_pairs || [];
    const wrongInst = p.wrong_institution || "";
    const wrongWorks: string[] = p.wrong_institution_work_ids || [];
    const lines = [
      `Subject: Author record curation request — ${name} (${aid} / ORCID ${oid})`,
      "",
      "Hello OpenAlex Curation Team,",
      "",
      "Could you please apply the following corrections to my author record?",
      `- Author Name: ${name}`,
      `- OpenAlex Author ID: https://openalex.org/${aid}`,
      `- Canonical ORCID: https://orcid.org/${oid}`,
      `- Canonical Website: ${hubUrl}`,
      "",
      "Requested corrections:",
      `1. Confirm ORCID https://orcid.org/${oid} is attached to https://openalex.org/${aid}.`,
    ];
    if (orphans.length) lines.push(`2. Attach orphaned works carrying my ORCID to ${aid}: ${orphans.join(", ")}`);
    if (dupes.length) lines.push(`3. Merge duplicate work pairs (e.g., Zenodo concept/version or mirror DOIs): ${JSON.stringify(dupes)}`);
    if (wrongInst) {
      lines.push(
        `4. Remove erroneous auto-linked institution '${wrongInst}' from ${aid}` +
          (wrongWorks.length ? ` (specifically on works: ${wrongWorks.join(", ")})` : "") +
          "."
      );
    }
    lines.push("", "Thank you for maintaining OpenAlex as open scholarly infrastructure.", "", "Best regards,", name);
    return {
      ok: true,
      artifact_type: artifactType,
      format: "text",
      reminder: "Submit via OpenAlex Author Profile Change Request form or support@openalex.org. Allow 2-4 weeks before following up.",
      content: lines.join("\n") + "\n",
    };
  }

  const oid = p.orcid || "(add ORCID)";
  const aid = String(p.openalex_id || "(add OpenAlex ID)").split("/").pop();
  const gh = String(p.github_handle || "(optional)").replace(/^@/, "");
  const sheet = [
    `# Wikidata Researcher Statement Sheet — ${name}`,
    "",
    "> PRIVACY WARNING: Never cite state corporate or nonprofit registry pages that expose a home or registered-agent street address. Wikidata references are mirrored permanently across knowledge graphs.",
    "",
    "| Property | Label | Value | Safe Reference URL |",
    "|---|---|---|---|",
    `| Label (en) | — | ${name} | ${hubUrl} |`,
    "| Description (en) | — | researcher and author (keep neutral, lowercase, concise) | — |",
    "| P31 | instance of | Q5 (human) | — |",
    `| P496 | ORCID iD | ${oid} | https://orcid.org/${oid} |`,
    `| P856 | official website | ${hubUrl} | ${hubUrl} |`,
    `| P10283 | OpenAlex ID | ${aid} | https://openalex.org/${aid} |`,
    `| P2037 | GitHub username | ${gh} | https://github.com/${gh} |`,
    "| P213 | ISNI | (add once assigned via VIAF/Open Library) | — |",
    "| P800 | notable work | (link Q-items of published books/papers once created) | DOI URL |",
  ].join("\n");
  return { ok: true, artifact_type: artifactType, format: "markdown", content: sheet + "\n" };
}
