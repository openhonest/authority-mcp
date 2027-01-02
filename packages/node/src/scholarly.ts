import { normalizeOrcid } from "./state.js";

export const API_UA = "authority-mcp/0.1.2 (+https://github.com/openhonest/authority-mcp; mailto:contact@openhonest.org)";
export const BROWSER_UA =
  "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36";

const DEFAULT_MIN_INTERVAL_MS = 250;
const DEFAULT_MAX_PER_MINUTE = 30;
const MAX_RATE_LIMIT_RETRIES = 2;
const MAX_RETRY_AFTER_MS = 10000;

export class HostRateLimiter {
  private readonly minIntervalMs: number;
  private readonly maxPerMinute: number;
  private readonly lastReq = new Map<string, number>();
  private readonly windows = new Map<string, number[]>();

  constructor(minIntervalMs?: number, maxPerMinute = DEFAULT_MAX_PER_MINUTE) {
    const envRaw = process.env.AUTHORITY_MCP_RATE_LIMIT_MS?.trim();
    if (typeof minIntervalMs === "number") {
      this.minIntervalMs = Math.max(0, minIntervalMs);
    } else if (envRaw && /^\d+$/.test(envRaw)) {
      this.minIntervalMs = Math.max(0, Number.parseInt(envRaw, 10));
    } else {
      this.minIntervalMs = DEFAULT_MIN_INTERVAL_MS;
    }
    this.maxPerMinute = Math.max(1, maxPerMinute);
  }

  async wait(url: string): Promise<void> {
    let host = "";
    try {
      host = new URL(url).hostname.toLowerCase();
    } catch {
      return;
    }
    if (!host) return;

    while (true) {
      const now = Date.now();
      let win = this.windows.get(host);
      if (!win) {
        win = [];
        this.windows.set(host, win);
      }
      while (win.length > 0 && now - win[0] >= 60_000) {
        win.shift();
      }
      let sleepMs = 0;
      if (win.length >= this.maxPerMinute) {
        sleepMs = Math.max(sleepMs, 60_000 - (now - win[0]));
      }
      const last = this.lastReq.get(host);
      if (last !== undefined && this.minIntervalMs > 0) {
        const gap = this.minIntervalMs - (now - last);
        if (gap > sleepMs) sleepMs = gap;
      }
      if (sleepMs <= 0) {
        this.lastReq.set(host, now);
        win.push(now);
        return;
      }
      await new Promise((r) => setTimeout(r, Math.min(sleepMs, 5000)));
    }
  }
}

export const rateLimiter = new HostRateLimiter();

export async function rateLimitWait(url: string): Promise<void> {
  await rateLimiter.wait(url);
}

function retryAfterMs(headers: Headers, attempt: number): number {
  const raw = headers.get("retry-after");
  if (raw) {
    const secs = Number.parseFloat(raw.trim());
    if (Number.isFinite(secs)) {
      return Math.max(500, Math.min(Math.round(secs * 1000), MAX_RETRY_AFTER_MS));
    }
  }
  return Math.min(1000 * 2 ** attempt, MAX_RETRY_AFTER_MS);
}

async function fetchWithRateLimit(url: string, init: RequestInit): Promise<Response> {
  for (let attempt = 0; attempt <= MAX_RATE_LIMIT_RETRIES; attempt += 1) {
    await rateLimitWait(url);
    const resp = await fetch(url, init);
    if (resp.status === 429 && attempt < MAX_RATE_LIMIT_RETRIES) {
      const waitMs = retryAfterMs(resp.headers, attempt);
      await new Promise((r) => setTimeout(r, waitMs));
      continue;
    }
    return resp;
  }
  throw new Error(`Rate limited fetching ${url}`);
}

const ROBOTS_META_RE =
  /<meta\s+[^>]*name=["']robots["'][^>]*content=["']([^"']+)["']|<meta\s+[^>]*content=["']([^"']+)["'][^>]*name=["']robots["']/i;
const CITATION_META_RE = /<meta\s+[^>]*name=["'](citation_[a-z0-9_]+)["']/gi;
const RISKY_PRIVACY_URL_RE =
  /(sos\.[a-z]{2}\.gov|secretaryofstate|bsd\.sos\.|opencorporates|corp\.sec\.state|bizfileonline)/i;
const SELF_PUBLISHED_REPOS = ["zenodo", "osf", "figshare", "preprints.org", "github"];

export async function httpGetJson(url: string, timeoutMs = 20000): Promise<any> {
  const resp = await fetchWithRateLimit(url, {
    headers: { "User-Agent": API_UA, Accept: "application/json" },
    signal: AbortSignal.timeout(timeoutMs),
  });
  if (!resp.ok) {
    throw new Error(`HTTP ${resp.status} fetching ${url}`);
  }
  const text = await resp.text();
  return text.trim() ? JSON.parse(text) : {};
}

export async function httpGetHtml(
  url: string,
  useBrowserUa = false,
  timeoutMs = 20000
): Promise<{ status: number; body: string; headers: Record<string, string>; finalUrl: string }> {
  const resp = await fetchWithRateLimit(url, {
    headers: {
      "User-Agent": useBrowserUa ? BROWSER_UA : API_UA,
      Accept: "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    },
    redirect: "follow",
    signal: AbortSignal.timeout(timeoutMs),
  });
  const body = await resp.text();
  const headers: Record<string, string> = {};
  resp.headers.forEach((v, k) => {
    headers[k.toLowerCase()] = v;
  });
  return { status: resp.status, body, headers, finalUrl: resp.url || url };
}

function normalizeTitle(title: string): string {
  return (title || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
}

function surnameKey(name: string): string {
  const clean = (name || "").replace(/[^a-zA-Z,\s-]/g, "").trim();
  if (!clean) return "";
  if (clean.includes(",")) {
    const [sur, rest] = clean.split(",", 2).map((s) => s.trim());
    const first = rest.split(/\s+/)[0]?.[0]?.toLowerCase() || "";
    return `${sur.toLowerCase()}:${first}`;
  }
  const tokens = clean.split(/\s+/);
  if (tokens.length === 1) return tokens[0].toLowerCase();
  return `${tokens[tokens.length - 1].toLowerCase()}:${tokens[0][0].toLowerCase()}`;
}

export async function auditOrcid(orcid: string, expectedDomains?: string[]) {
  const oid = normalizeOrcid(orcid);
  if (!/^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$/.test(oid)) {
    return {
      ok: false,
      error: `Invalid ORCID format '${orcid}'. Expected 0000-0000-0000-0000 (or full https://orcid.org/... URL).`,
    };
  }
  let record: any;
  try {
    record = await httpGetJson(`https://pub.orcid.org/v3.0/${oid}/record`);
  } catch (e: any) {
    return { ok: false, orcid: oid, error: `ORCID API request failed: ${e?.message || e}` };
  }

  const person = record.person || {};
  const nameObj = person.name || {};
  const given = (nameObj["given-names"]?.value || "").trim();
  const family = (nameObj["family-name"]?.value || "").trim();
  const credit = (nameObj["credit-name"]?.value || "").trim();
  const displayName = credit || `${given} ${family}`.trim();
  const bio = (person.biography?.content || "").trim();

  const researcherUrls = (person["researcher-urls"]?.["researcher-url"] || []).map((u: any) => ({
    name: (u["url-name"] || "").trim(),
    url: (u.url?.value || "").trim(),
  }));
  const keywords = (person.keywords?.keyword || []).map((k: any) => (k.content || "").trim());

  const groups = record["activities-summary"]?.works?.group || [];
  const works: any[] = [];
  const titleCounts = new Map<string, string[]>();
  const typeCounts: Record<string, number> = {};
  const osfAsPreprint: any[] = [];

  for (const g of groups) {
    const summaries = g["work-summary"] || [];
    if (!summaries.length) continue;
    const s = summaries[0];
    const title = (s.title?.title?.value || "").trim();
    const wtype = (s.type || "unknown").trim();
    typeCounts[wtype] = (typeCounts[wtype] || 0) + 1;
    const extIds = g["external-ids"]?.["external-id"] || [];
    const dois: string[] = Array.from(
      new Set(
        extIds
          .filter((x: any) => String(x["external-id-type"] || "").toLowerCase() === "doi" && x["external-id-value"])
          .map((x: any) => String(x["external-id-value"]).toLowerCase().trim())
      )
    ).sort() as string[];
    works.push({ title, type: wtype, dois, merged_sources: summaries.length });
    const norm = normalizeTitle(title);
    if (norm) {
      const arr = titleCounts.get(norm) || [];
      arr.push(title);
      titleCounts.set(norm, arr);
    }
    if (wtype === "preprint" && dois.some((d) => d.includes("osf.io/"))) {
      osfAsPreprint.push({ title, dois });
    }
  }

  const duplicateTitles = Array.from(titleCounts.entries())
    .filter(([, arr]) => arr.length > 1)
    .map(([normalized, titles]) => ({ normalized, titles, count: titles.length }));

  const listedBlob = researcherUrls.map((u: any) => u.url.toLowerCase()).join(" ");
  const missingDomains: string[] = [];
  for (const dom of expectedDomains || []) {
    try {
      const u = new URL(dom.includes("://") ? dom : `https://${dom}`);
      const host = u.hostname.toLowerCase().replace(/^www\./, "");
      if (host && !listedBlob.includes(host)) missingDomains.push(host);
    } catch {
      // ignore malformed
    }
  }

  const warnings: string[] = [];
  const nextActions: string[] = [];
  if (bio.length < 80) {
    warnings.push(`Biography is short or empty (${bio.length} chars).`);
    nextActions.push("Add a clear, public 300-600 character biography to ORCID naming your core focus and domains.");
  }
  if (!keywords.length) {
    warnings.push("No ORCID keywords set.");
    nextActions.push("Add 5-10 ORCID keywords matching your core thesis terms and research domains.");
  }
  if (missingDomains.length) {
    warnings.push(`Owned domains missing from ORCID Websites & social links: ${missingDomains.join(", ")}`);
    nextActions.push(`Add missing domains to ORCID Websites & social links: ${missingDomains.join(", ")}`);
  }
  if (duplicateTitles.length) {
    warnings.push(
      `Found ${duplicateTitles.length} duplicate work group(s) with matching titles (likely ungrouped mirror DOIs such as Zenodo + SSRN).`
    );
    nextActions.push(
      "In ORCID, attach mirror DOIs via 'Add another identifier' on the canonical work rather than keeping separate work entries."
    );
  }
  if (osfAsPreprint.length) {
    warnings.push(
      `Found ${osfAsPreprint.length} OSF registration(s) typed as 'preprint'. DOI import often mis-tags registrations.`
    );
    nextActions.push("Re-type OSF pre-registrations in ORCID from 'preprint' to 'research-technique' or 'other'.");
  }

  return {
    ok: true,
    orcid: oid,
    orcid_url: `https://orcid.org/${oid}`,
    display_name: displayName,
    biography_chars: bio.length,
    keywords_count: keywords.length,
    researcher_urls: researcherUrls,
    missing_expected_domains: missingDomains,
    work_groups_count: works.length,
    work_types: typeCounts,
    duplicate_title_groups: duplicateTitles,
    osf_registrations_typed_as_preprint: osfAsPreprint,
    works_sample: works.slice(0, 25),
    warnings,
    next_actions: nextActions,
  };
}

export async function auditOpenAlex(orcid?: string, openalexId?: string, expectedInstitution?: string) {
  const oid = normalizeOrcid(orcid);
  const aid = (openalexId || "").trim().replace(/^https?:\/\/openalex\.org\//i, "").replace(/\/+$/, "");
  if (!oid && !aid) {
    return { ok: false, error: "Provide at least one of 'orcid' or 'openalex_id' to audit OpenAlex." };
  }

  const authorUrl = aid
    ? `https://api.openalex.org/authors/${encodeURIComponent(aid)}`
    : `https://api.openalex.org/authors/https://orcid.org/${encodeURIComponent(oid)}`;

  let author: any = null;
  let authorErr = "";
  try {
    author = await httpGetJson(authorUrl);
  } catch (e: any) {
    authorErr = e?.message || String(e);
  }

  const authorIdShort = author?.id ? String(author.id).split("/").pop() || aid : aid;
  const attachedOrcid = normalizeOrcid(author?.orcid);
  const institutions = (author?.last_known_institutions || []).map((inst: any) => ({
    id: String(inst.id || "").split("/").pop() || "",
    name: inst.display_name || "",
    ror: inst.ror || "",
    country: inst.country_code || "",
  }));

  let authorWorks: any[] = [];
  if (authorIdShort) {
    try {
      const aw = await httpGetJson(
        `https://api.openalex.org/works?filter=authorships.author.id:${encodeURIComponent(authorIdShort)}&per-page=100`
      );
      authorWorks = aw.results || [];
    } catch {
      authorWorks = [];
    }
  }

  const byTitle = new Map<string, any[]>();
  for (const w of authorWorks) {
    const norm = normalizeTitle(w.title || "");
    if (!norm) continue;
    const arr = byTitle.get(norm) || [];
    arr.push({
      id: String(w.id || "").split("/").pop() || "",
      title: w.title || "",
      doi: w.doi || "",
      year: w.publication_year ?? null,
      cited_by_count: w.cited_by_count || 0,
    });
    byTitle.set(norm, arr);
  }
  const duplicateTitles = Array.from(byTitle.entries())
    .filter(([, recs]) => recs.length > 1)
    .map(([normalized_title, records]) => ({ normalized_title, records }));

  const orphaned: any[] = [];
  let strandedCitations = 0;
  const splitAuthorIds = new Set<string>();
  let orcidWorksTotal = 0;

  if (oid) {
    try {
      const ow = await httpGetJson(
        `https://api.openalex.org/works?filter=authorships.author.orcid:https://orcid.org/${encodeURIComponent(oid)}&per-page=100`
      );
      orcidWorksTotal = ow.meta?.count ?? (ow.results || []).length;
      for (const w of ow.results || []) {
        const matched = (w.authorships || [])
          .map((a: any) => a.author || {})
          .filter((a: any) => normalizeOrcid(a.orcid) === oid);
        const linkedIds = matched
          .filter((a: any) => a.id)
          .map((a: any) => String(a.id).split("/").pop() || "");
        if (!linkedIds.length) {
          const cites = Number(w.cited_by_count || 0);
          strandedCitations += cites;
          orphaned.push({
            id: String(w.id || "").split("/").pop() || "",
            title: w.title || "(untitled)",
            doi: w.doi || "",
            cited_by_count: cites,
          });
        } else {
          for (const lid of linkedIds) {
            if (authorIdShort && lid !== authorIdShort) splitAuthorIds.add(lid);
          }
        }
      }
    } catch (e: any) {
      authorErr = authorErr ? `${authorErr}; orphan scan error: ${e?.message || e}` : `orphan scan error: ${e?.message || e}`;
    }
  }

  const warnings: string[] = [];
  const trapsDetected: string[] = [];
  const nextActions: string[] = [];

  if (!author) {
    warnings.push(`Could not load OpenAlex author record (${authorErr}).`);
    if (oid && orcidWorksTotal > 0) {
      trapsDetected.push("ORCID_NOT_ATTACHED_TO_AUTHOR_ENTITY");
      nextActions.push(
        `OpenAlex has ${orcidWorksTotal} work(s) carrying ORCID ${oid} but no author entity bound to that ORCID yet. File an OpenAlex Author Profile Change Request to link ORCID ${oid}.`
      );
    }
  } else if (oid && attachedOrcid !== oid) {
    trapsDetected.push("MISSING_ORCID_ON_AUTHOR_RECORD");
    warnings.push(`Author record ${authorIdShort} has ORCID '${attachedOrcid || "NONE"}', not '${oid}'.`);
    nextActions.push(`Request OpenAlex curation to attach ORCID ${oid} to author ${authorIdShort}.`);
  }

  if (orphaned.length) {
    trapsDetected.push("ORPHANED_WORKS_STRANDING_CITATIONS");
    warnings.push(
      `${orphaned.length} work(s) carry ORCID ${oid} but have NO attached OpenAlex author id, stranding ${strandedCitations} citation(s).`
    );
    nextActions.push(
      "Run generate_artifact with artifact_type='openalex_correction_packet' to draft an itemized OpenAlex support request attaching these orphaned works."
    );
  }
  if (splitAuthorIds.size) {
    trapsDetected.push("SPLIT_AUTHOR_RECORDS");
    const ids = Array.from(splitAuthorIds).sort();
    warnings.push(`ORCID ${oid} appears on additional OpenAlex author ID(s): ${ids.join(", ")} (besides ${authorIdShort}).`);
    nextActions.push(`Request OpenAlex merge of split author records (${ids.join(", ")}) into ${authorIdShort}.`);
  }
  if (duplicateTitles.length) {
    trapsDetected.push("DUPLICATE_WORKS_IN_OPENALEX");
    warnings.push(
      `Found ${duplicateTitles.length} duplicate title group(s) on ${authorIdShort} (common when Zenodo concept/version DOIs or SSRN mirrors ingest separately).`
    );
    nextActions.push("Include the duplicate Work ID pairs in an OpenAlex merge ticket.");
  }
  if (expectedInstitution && institutions.length) {
    const exp = expectedInstitution.toLowerCase().trim();
    const mismatched = institutions.filter((i: any) => !i.name.toLowerCase().includes(exp)).map((i: any) => i.name);
    if (mismatched.length) {
      trapsDetected.push("WRONG_AUTO_LINKED_INSTITUTION");
      warnings.push(
        `OpenAlex shows unexpected last_known_institutions: ${mismatched.join(", ")} (expected '${expectedInstitution}'). OpenAlex's parser often maps unindexed org names without a ROR ID to an unrelated institution.`
      );
      nextActions.push(
        "Email support@openalex.org listing the exact Work IDs with the mislinked institution string and request unlinking."
      );
    }
  }

  return {
    ok: true,
    author: {
      id: authorIdShort,
      url: authorIdShort ? `https://openalex.org/${authorIdShort}` : "",
      display_name: author?.display_name || "",
      attached_orcid: attachedOrcid,
      works_count: author?.works_count || 0,
      cited_by_count: author?.cited_by_count || 0,
      last_known_institutions: institutions,
    },
    orcid_works_total: orcidWorksTotal,
    distinct_titles_on_author: byTitle.size,
    duplicate_title_groups: duplicateTitles,
    orphaned_works: orphaned,
    stranded_citations: strandedCitations,
    split_author_ids: Array.from(splitAuthorIds).sort(),
    traps_detected: trapsDetected,
    warnings,
    next_actions: nextActions,
  };
}

export async function auditZenodoIndexability(
  orcid?: string,
  recordIds?: string[],
  landingPageUrls?: string[],
  maxRecords = 5
) {
  const oid = normalizeOrcid(orcid);
  const ids = (recordIds || []).map((r) => String(r).trim()).filter(Boolean);
  let apiError = "";

  if (oid && !ids.length) {
    try {
      const qs = new URLSearchParams({
        q: `creators.orcid:"${oid}"`,
        size: String(Math.max(1, Math.min(maxRecords, 25))),
      });
      const d = await httpGetJson(`https://zenodo.org/api/records?${qs.toString()}`);
      for (const h of d?.hits?.hits || []) {
        ids.push(String(h.id));
      }
    } catch (e: any) {
      apiError = e?.message || String(e);
    }
  }

  if (!ids.length && !(landingPageUrls || []).length) {
    return {
      ok: false,
      error: apiError || "Provide an 'orcid', 'record_ids', or 'landing_page_urls' to audit Zenodo indexability.",
    };
  }

  const zenodoResults: any[] = [];
  let noindexCount = 0;

  for (const rid of ids.slice(0, maxRecords)) {
    const url = `https://zenodo.org/records/${rid}`;
    try {
      const { status, body, finalUrl } = await httpGetHtml(url, true, 20000);
      const m = body.match(ROBOTS_META_RE);
      const robotsVal = ((m && (m[1] || m[2])) || "").trim();
      const hasNoindex = robotsVal.toLowerCase().includes("noindex") || body.slice(0, 15000).toLowerCase().includes("noindex");
      if (hasNoindex) noindexCount += 1;
      const citTags = Array.from(new Set(Array.from(body.matchAll(CITATION_META_RE)).map((x) => x[1].toLowerCase()))).sort();
      zenodoResults.push({
        record_id: rid,
        url: finalUrl,
        http_status: status,
        robots_meta: robotsVal || "(none)",
        noindex_detected: hasNoindex,
        has_citation_tags: citTags.includes("citation_title") && citTags.includes("citation_doi"),
      });
    } catch (e: any) {
      zenodoResults.push({ record_id: rid, url, error: e?.message || String(e) });
    }
  }

  const landingResults: any[] = [];
  for (const lp of landingPageUrls || []) {
    try {
      const { status, body, finalUrl } = await httpGetHtml(lp, false, 20000);
      const m = body.match(ROBOTS_META_RE);
      const robotsVal = ((m && (m[1] || m[2])) || "").trim();
      const citTags = Array.from(new Set(Array.from(body.matchAll(CITATION_META_RE)).map((x) => x[1].toLowerCase()))).sort();
      const required = ["citation_title", "citation_author", "citation_publication_date", "citation_doi"];
      const missingCit = required.filter((r) => !citTags.includes(r));
      landingResults.push({
        url: finalUrl,
        http_status: status,
        robots_meta: robotsVal || "(indexable)",
        noindex_detected: robotsVal.toLowerCase().includes("noindex"),
        citation_tags_found: citTags,
        missing_scholar_tags: missingCit,
        scholar_ready: status === 200 && !robotsVal.toLowerCase().includes("noindex") && missingCit.length === 0,
      });
    } catch (e: any) {
      landingResults.push({ url: lp, error: e?.message || String(e), scholar_ready: false });
    }
  }

  const trapsDetected: string[] = [];
  const warnings: string[] = [];
  const nextActions: string[] = [];
  if (noindexCount > 0) {
    trapsDetected.push("ZENODO_UNVERIFIED_ACCOUNT_NOINDEX");
    warnings.push(
      `${noindexCount} of ${zenodoResults.length} inspected Zenodo record(s) serve 'noindex' (unverified Zenodo account policy). In addition, Google Scholar does not index Zenodo by design.`
    );
    nextActions.push(
      "Do NOT mint duplicate DOIs. Publish self-hosted DOI landing pages on your own domain carrying citation_title, citation_author, citation_publication_date, citation_doi (the existing Zenodo DOI), and citation_pdf_url."
    );
    nextActions.push("Use generate_artifact with artifact_type='doi_landing_page' to scaffold compliant landing pages.");
  }
  for (const lp of landingResults) {
    if (!lp.scholar_ready) {
      warnings.push(`Landing page ${lp.url} is not Scholar-ready (missing: ${lp.missing_scholar_tags?.join(", ") || lp.error}).`);
    }
  }

  return {
    ok: true,
    orcid: oid,
    zenodo_records_checked: zenodoResults,
    landing_pages_checked: landingResults,
    noindex_count: noindexCount,
    traps_detected: trapsDetected,
    warnings,
    next_actions: nextActions,
  };
}

export async function auditWikidata(wikidataId?: string, queryName?: string, orcid?: string) {
  let qid = (wikidataId || "").trim().toUpperCase();
  if (qid && !qid.startsWith("Q")) qid = qid.split("/").pop()?.toUpperCase() || "";
  const oid = normalizeOrcid(orcid);
  let candidates: any[] = [];

  if (!qid && (queryName || oid)) {
    const q = oid || queryName || "";
    try {
      const qs = new URLSearchParams({
        action: "wbsearchentities",
        search: q,
        language: "en",
        format: "json",
        limit: "5",
      });
      const sr = await httpGetJson(`https://www.wikidata.org/w/api.php?${qs.toString()}`);
      candidates = (sr.search || []).map((item: any) => ({
        id: item.id,
        label: item.label,
        description: item.description || "",
        url: item.concepturi || "",
      }));
      if (candidates.length && oid) qid = candidates[0].id;
    } catch (e: any) {
      return { ok: false, error: `Wikidata search failed: ${e?.message || e}` };
    }
  }

  if (!qid) {
    return {
      ok: true,
      found: false,
      candidates,
      warnings: ["No Wikidata Q-item provided or matched yet."],
      next_actions: [
        "Use generate_artifact with artifact_type='wikidata_statement_sheet' to prepare a factual, privacy-safe researcher Q-item.",
      ],
    };
  }

  let data: any;
  try {
    const qs = new URLSearchParams({ action: "wbgetentities", ids: qid, format: "json" });
    data = await httpGetJson(`https://www.wikidata.org/w/api.php?${qs.toString()}`);
  } catch (e: any) {
    return { ok: false, wikidata_id: qid, error: `Wikidata fetch failed: ${e?.message || e}` };
  }

  const entity = data.entities?.[qid] || {};
  if ("missing" in entity) {
    return { ok: false, wikidata_id: qid, error: `Wikidata entity ${qid} does not exist.` };
  }

  const claims = entity.claims || {};
  const claimValues = (prop: string): string[] => {
    const vals: string[] = [];
    for (const c of claims[prop] || []) {
      const dv = c?.mainsnak?.datavalue?.value;
      if (typeof dv === "string") vals.push(dv);
      else if (dv && typeof dv === "object" && dv.id) vals.push(dv.id);
    }
    return vals;
  };

  const privacyRiskRefs: any[] = [];
  for (const [prop, clist] of Object.entries<any>(claims)) {
    for (const c of clist || []) {
      for (const ref of c.references || []) {
        for (const snak of ref?.snaks?.P854 || []) {
          const u = snak?.datavalue?.value || "";
          if (typeof u === "string" && RISKY_PRIVACY_URL_RE.test(u)) {
            privacyRiskRefs.push({ property: prop, reference_url: u });
          }
        }
      }
    }
  }

  const presentProps = {
    P31_instance_of: claimValues("P31"),
    P496_orcid: claimValues("P496"),
    P856_official_website: claimValues("P856"),
    P10283_openalex_id: claimValues("P10283"),
    P213_isni: claimValues("P213"),
    P2037_github: claimValues("P2037"),
    P106_occupation: claimValues("P106"),
    P800_notable_work: claimValues("P800"),
  };

  const warnings: string[] = [];
  const trapsDetected: string[] = [];
  const nextActions: string[] = [];

  if (!presentProps.P496_orcid.length) {
    warnings.push("Missing P496 (ORCID iD) on Wikidata item.");
    nextActions.push(`Add P496 (ORCID iD) to ${qid} so Wikidata joins cleanly to ORCID and OpenAlex.`);
  } else if (oid && !presentProps.P496_orcid.includes(oid)) {
    warnings.push(`Wikidata P496 (${presentProps.P496_orcid.join(", ")}) does not match expected ORCID ${oid}.`);
  }
  if (!presentProps.P856_official_website.length) {
    warnings.push("Missing P856 (official website) on Wikidata item.");
    nextActions.push(`Add P856 (official website) pointing to your canonical hub domain on ${qid}.`);
  }
  if (!presentProps.P10283_openalex_id.length) {
    warnings.push("Missing P10283 (OpenAlex ID) on Wikidata item.");
    nextActions.push(`Add P10283 (OpenAlex author ID) to ${qid} once your OpenAlex record is clean.`);
  }
  if (privacyRiskRefs.length) {
    trapsDetected.push("WIKIDATA_PRIVACY_REGISTRY_REFERENCE");
    warnings.push(
      `Found ${privacyRiskRefs.length} reference URL(s) pointing at state/corporate business registries that often expose home street addresses permanently.`
    );
    nextActions.push("Replace state corporate registry references with ORCID, DOIs, or your official site's about/llms.txt page.");
  }

  return {
    ok: true,
    found: true,
    wikidata_id: qid,
    url: `https://www.wikidata.org/wiki/${qid}`,
    label: entity.labels?.en?.value || "",
    description: entity.descriptions?.en?.value || "",
    properties: presentProps,
    privacy_risk_references: privacyRiskRefs,
    traps_detected: trapsDetected,
    warnings,
    next_actions: nextActions,
  };
}

export async function auditRorReadiness(organizationName: string) {
  const org = (organizationName || "").trim();
  if (!org) return { ok: false, error: "Provide 'organization_name' to check ROR eligibility." };

  const existingRor: any[] = [];
  try {
    const r = await httpGetJson(`https://api.ror.org/v2/organizations?query=${encodeURIComponent(org)}`);
    for (const item of (r.items || []).slice(0, 5)) {
      const names = (item.names || []).map((n: any) => n.value || "");
      if (names.some((n: string) => n.toLowerCase().includes(org.toLowerCase()))) {
        existingRor.push({ id: item.id, names });
      }
    }
  } catch {
    // ignore
  }

  const dcPeople = new Set<string>();
  const dcNonSelfPeople = new Set<string>();
  let dcTotalWorks = 0;
  let dcNonSelfWorks = 0;
  try {
    const dc = await httpGetJson(
      `https://api.datacite.org/dois?query=${encodeURIComponent(`creators.affiliation.name:"${org}"`)}&page[size]=100`
    );
    for (const item of dc.data || []) {
      const attrs = item.attributes || {};
      const pub = String(attrs.publisher || "").toLowerCase();
      const isSelf = SELF_PUBLISHED_REPOS.some((tok) => pub.includes(tok));
      dcTotalWorks += 1;
      if (!isSelf) dcNonSelfWorks += 1;
      for (const c of attrs.creators || []) {
        const affs = c.affiliation || [];
        const named = affs.some((af: any) =>
          String(typeof af === "object" ? af?.name || "" : af)
            .toLowerCase()
            .includes(org.toLowerCase())
        );
        if (!named) continue;
        const key = surnameKey(String(c.name || ""));
        if (key) {
          dcPeople.add(key);
          if (!isSelf) dcNonSelfPeople.add(key);
        }
      }
    }
  } catch {
    // ignore
  }

  const oaPeople = new Set<string>();
  const oaNonSelfPeople = new Set<string>();
  let oaNonSelfWorks = 0;
  try {
    const oa = await httpGetJson(
      `https://api.openalex.org/works?filter=${encodeURIComponent(`raw_affiliation_strings.search:"${org}"`)}&per-page=50`
    );
    for (const w of oa.results || []) {
      const src = String(w.primary_location?.source?.display_name || "").toLowerCase();
      const doi = String(w.doi || "").toLowerCase();
      const isSelf = SELF_PUBLISHED_REPOS.some((tok) => src.includes(tok) || doi.includes(tok));
      if (!isSelf) oaNonSelfWorks += 1;
      for (const a of w.authorships || []) {
        const raws: string[] = a.raw_affiliation_strings || [];
        if (raws.some((r) => r.toLowerCase().includes(org.toLowerCase()))) {
          const key = surnameKey(String(a.author?.display_name || ""));
          if (key) {
            oaPeople.add(key);
            if (!isSelf) oaNonSelfPeople.add(key);
          }
        }
      }
    }
  } catch {
    // ignore
  }

  const allNonSelf = new Set([...dcNonSelfPeople, ...oaNonSelfPeople]);
  const allAuthors = new Set([...dcPeople, ...oaPeople]);
  const eligibleNow = allNonSelf.size >= 2 && dcNonSelfWorks + oaNonSelfWorks >= 2;

  const trapsDetected: string[] = [];
  const warnings: string[] = [];
  const nextActions: string[] = [];

  if (existingRor.length) {
    nextActions.push(`Organization appears to match existing ROR record(s): ${existingRor.map((r) => r.id).join(", ")}.`);
  } else if (!eligibleNow) {
    trapsDetected.push("ROR_INCLUSION_BAR_NOT_MET");
    warnings.push(
      `Found ${allAuthors.size} total author(s) naming '${org}', but only ${allNonSelf.size} distinct author(s) across ${dcNonSelfWorks + oaNonSelfWorks} non-self-published output(s). ROR explicitly excludes self-published deposits (including Zenodo and OSF preregistrations) and requires multiple distinct authors.`
    );
    nextActions.push(
      "HOLD filing a ROR request until at least 2 distinct authors publish peer-reviewed or non-self-published research outputs naming the organization."
    );
  } else {
    nextActions.push(
      `Eligibility looks strong (${allNonSelf.size} distinct authors on non-self-published outputs). Ready to open a ROR curation request.`
    );
  }

  return {
    ok: true,
    organization: org,
    existing_ror_matches: existingRor,
    datacite_works: dcTotalWorks,
    datacite_distinct_authors: dcPeople.size,
    non_self_published_works: dcNonSelfWorks + oaNonSelfWorks,
    non_self_published_distinct_authors: allNonSelf.size,
    eligible_now: eligibleNow,
    traps_detected: trapsDetected,
    warnings,
    next_actions: nextActions,
  };
}
