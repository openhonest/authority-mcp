import { API_UA, httpGetHtml, httpGetJson, rateLimitWait } from "./scholarly.js";

const AI_BOTS = ["GPTBot", "OAI-SearchBot", "ClaudeBot", "PerplexityBot", "Googlebot", "Bingbot"];

function extractMeta(html: string, attrName: "name" | "property", key: string): string {
  const re1 = new RegExp(`<meta\\s+[^>]*${attrName}=["']${key}["'][^>]*content=["']([^"']*)["']`, "i");
  const re2 = new RegExp(`<meta\\s+[^>]*content=["']([^"']*)["'][^>]*${attrName}=["']${key}["']`, "i");
  const m = html.match(re1) || html.match(re2);
  return m ? m[1].trim() : "";
}

function walkJsonLd(obj: any, types: Set<string>, ids: Set<string>, sameAs: Set<string>, dates: Record<string, string>) {
  if (Array.isArray(obj)) {
    for (const item of obj) walkJsonLd(item, types, ids, sameAs, dates);
  } else if (obj && typeof obj === "object") {
    const t = obj["@type"];
    if (typeof t === "string") types.add(t);
    else if (Array.isArray(t)) t.forEach((x) => typeof x === "string" && types.add(x));
    if (typeof obj["@id"] === "string") ids.add(obj["@id"]);
    const sa = obj.sameAs;
    if (typeof sa === "string" && sa.startsWith("http")) sameAs.add(sa);
    else if (Array.isArray(sa)) sa.forEach((x) => typeof x === "string" && x.startsWith("http") && sameAs.add(x));
    for (const dk of ["datePublished", "dateModified"]) {
      if (typeof obj[dk] === "string" && !dates[dk]) dates[dk] = obj[dk];
    }
    for (const v of Object.values(obj)) {
      if (v && typeof v === "object") walkJsonLd(v, types, ids, sameAs, dates);
    }
  }
}

async function checkUrlLive(url: string) {
  try {
    await rateLimitWait(url);
    const resp = await fetch(url, {
      method: "HEAD",
      headers: { "User-Agent": API_UA },
      redirect: "follow",
      signal: AbortSignal.timeout(15000),
    });
    if (resp.status === 403 || resp.status === 405) {
      return { url, status: resp.status, ok: true, note: "bot-protected (403/405), not necessarily dead" };
    }
    return { url, status: resp.status, ok: resp.status < 400, note: resp.status < 400 ? "" : `HTTP ${resp.status}` };
  } catch (e: any) {
    return { url, status: null, ok: false, note: e?.name || "FetchError" };
  }
}

async function checkOriginFiles(origin: string) {
  const llms = { url: `${origin}/llms.txt`, present: false, bytes: 0 };
  try {
    const { status, body } = await httpGetHtml(llms.url, false, 15000);
    if (status === 200 && body.trim().length > 20 && !body.slice(0, 300).toLowerCase().includes("<html")) {
      llms.present = true;
      llms.bytes = Buffer.byteLength(body, "utf-8");
    }
  } catch {
    // ignore
  }

  const robots = {
    url: `${origin}/robots.txt`,
    present: false,
    blocked_ai_bots: [] as string[],
    disallows_cdn_cgi: false,
  };
  try {
    const { status, body } = await httpGetHtml(robots.url, false, 15000);
    if (status === 200) {
      robots.present = true;
      robots.disallows_cdn_cgi = body.includes("/cdn-cgi/");
      let currentAgents: string[] = [];
      const blocked = new Set<string>();
      for (const raw of body.split(/\r?\n/)) {
        const line = raw.split("#", 1)[0].trim();
        if (!line || !line.includes(":")) continue;
        const idx = line.indexOf(":");
        const k = line.slice(0, idx).trim().toLowerCase();
        const v = line.slice(idx + 1).trim();
        if (k === "user-agent") {
          currentAgents.push(v);
        } else if (k === "disallow" && v === "/") {
          for (const ag of currentAgents) {
            for (const bot of AI_BOTS) {
              if (ag === "*" || ag.toLowerCase() === bot.toLowerCase()) blocked.add(bot);
            }
          }
        } else if (k === "allow" && v === "/") {
          for (const ag of currentAgents) {
            for (const bot of AI_BOTS) {
              if (ag.toLowerCase() === bot.toLowerCase()) blocked.delete(bot);
            }
          }
        } else if (!["user-agent", "disallow", "allow"].includes(k)) {
          currentAgents = [];
        }
      }
      robots.blocked_ai_bots = Array.from(blocked).sort();
    }
  } catch {
    // ignore
  }

  return { llms_txt: llms, robots_txt: robots };
}

export async function auditSiteEntityGraph(
  urls: string[],
  expectedPersonId?: string,
  checkSameasLinks = false
) {
  if (!urls.length) return { ok: false, error: "Provide at least one URL in 'urls' to audit." };

  const pages: any[] = [];
  const originsChecked: Record<string, any> = {};
  const allSameAs = new Set<string>();
  const trapsDetected = new Set<string>();
  const warnings: string[] = [];
  const nextActions: string[] = [];

  for (const rawUrl of urls.slice(0, 10)) {
    const url = rawUrl.includes("://") ? rawUrl : `https://${rawUrl}`;
    const parsed = new URL(url);
    const origin = `${parsed.protocol}//${parsed.host}`;
    if (!originsChecked[origin]) originsChecked[origin] = await checkOriginFiles(origin);

    let status: number;
    let html: string;
    let headers: Record<string, string>;
    let finalUrl: string;
    try {
      const res = await httpGetHtml(url, false, 20000);
      status = res.status;
      html = res.body;
      headers = res.headers;
      finalUrl = res.finalUrl;
    } catch (e: any) {
      pages.push({ url, ok: false, error: e?.message || String(e) });
      warnings.push(`Failed to fetch ${url}: ${e?.message || e}`);
      continue;
    }

    const titleMatch = html.match(/<title[^>]*>([\s\S]*?)<\/title>/i);
    const title = titleMatch ? titleMatch[1].replace(/\s+/g, " ").trim() : "";
    const h1Matches = Array.from(html.matchAll(/<h1[^>]*>([\s\S]*?)<\/h1>/gi)).map((m) =>
      m[1].replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim()
    );
    const metaDesc = extractMeta(html, "name", "description");
    const robots = extractMeta(html, "name", "robots");
    const ogUrl = extractMeta(html, "property", "og:url");
    const articlePublished = extractMeta(html, "property", "article:published_time");
    const articleModified = extractMeta(html, "property", "article:modified_time");
    const canonicalMatch =
      html.match(/<link\s+[^>]*rel=["'][^"']*\bcanonical\b[^"']*["'][^>]*href=["']([^"']+)["']/i) ||
      html.match(/<link\s+[^>]*href=["']([^"']+)["'][^>]*rel=["'][^"']*\bcanonical\b[^"']*["']/i);
    const canonical = canonicalMatch ? canonicalMatch[1].trim() : "";

    const ldMatches = Array.from(
      html.matchAll(/<script\s+[^>]*type=["']application\/ld\+json[^"']*["'][^>]*>([\s\S]*?)<\/script>/gi)
    );
    const types = new Set<string>();
    const ids = new Set<string>();
    const sameAs = new Set<string>();
    const dates: Record<string, string> = {};
    let invalidJsonLd = 0;
    for (const m of ldMatches) {
      try {
        walkJsonLd(JSON.parse(m[1]), types, ids, sameAs, dates);
      } catch {
        invalidJsonLd += 1;
      }
    }
    sameAs.forEach((u) => allSameAs.add(u));

    const visibleText = html
      .replace(/<script[\s\S]*?<\/script>/gi, " ")
      .replace(/<style[\s\S]*?<\/style>/gi, " ")
      .replace(/<[^>]+>/g, " ")
      .replace(/\s+/g, " ")
      .trim();

    const cfCache = headers["cf-cache-status"] || "";
    const hasEmailObf = html.includes("/cdn-cgi/l/email-protection");
    const jsShell = visibleText.length < 120 || (/>\s*loading\.{0,3}\s*</i.test(html) && visibleText.length < 400);
    const hasExpectedId = Boolean(expectedPersonId && ids.has(expectedPersonId));

    const pageWarnings: string[] = [];
    if (invalidJsonLd) pageWarnings.push(`${invalidJsonLd} invalid JSON-LD script block(s).`);
    if (!ldMatches.length) pageWarnings.push("No JSON-LD structured data found.");
    if (expectedPersonId && !hasExpectedId) {
      trapsDetected.add("DISCONNECTED_PERSON_ENTITY_ID");
      pageWarnings.push(`Canonical Person @id '${expectedPersonId}' not found in JSON-LD.`);
    }
    if (h1Matches.length !== 1) pageWarnings.push(`Expected exactly 1 <h1>, found ${h1Matches.length}.`);
    if (!metaDesc) pageWarnings.push("Missing <meta name='description'>.");
    else if (metaDesc.length > 155) pageWarnings.push(`Meta description is ${metaDesc.length} chars (recommended <= 155).`);
    if (canonical && ogUrl && canonical.replace(/\/+$/, "") !== ogUrl.replace(/\/+$/, "")) {
      pageWarnings.push(`canonical (${canonical}) != og:url (${ogUrl}).`);
    }
    if (jsShell) {
      trapsDetected.add("JS_ONLY_LOADING_SHELL");
      pageWarnings.push("Page looks like a JS-only loading shell (very little static HTML text for crawlers).");
    }
    if (hasEmailObf) {
      trapsDetected.add("CLOUDFLARE_EMAIL_OBFUSCATION_404_TRAP");
      pageWarnings.push("Detected /cdn-cgi/l/email-protection (Cloudflare Email Obfuscation causes GSC 404 errors).");
    }
    if (cfCache.toUpperCase() === "DYNAMIC") {
      trapsDetected.add("CLOUDFLARE_HTML_NOT_CACHED");
      pageWarnings.push("Cloudflare cf-cache-status is DYNAMIC (every AI/search crawler hits origin; add an HTML Cache Rule).");
    }
    if (robots.toLowerCase().includes("noindex")) {
      pageWarnings.push(`Page has robots noindex: ${robots}`);
    }

    pageWarnings.forEach((w) => warnings.push(`${url}: ${w}`));
    pages.push({
      url: finalUrl,
      http_status: status,
      title,
      title_len: title.length,
      h1_count: h1Matches.length,
      h1: h1Matches[0] || "",
      meta_description_len: metaDesc.length,
      canonical,
      og_url: ogUrl,
      cf_cache_status: cfCache || "(none)",
      jsonld_types: Array.from(types).sort(),
      jsonld_ids: Array.from(ids).sort(),
      has_expected_person_id: expectedPersonId ? hasExpectedId : null,
      dates: {
        article_published: articlePublished,
        article_modified: articleModified,
        ...dates,
      },
      same_as_count: sameAs.size,
      js_shell_suspected: jsShell,
      email_obfuscation_trap: hasEmailObf,
      warnings: pageWarnings,
    });
  }

  for (const [origin, ofiles] of Object.entries<any>(originsChecked)) {
    if (!ofiles.llms_txt.present) {
      warnings.push(`${origin}: missing /llms.txt`);
      nextActions.push(`Publish ${origin}/llms.txt using generate_artifact(artifact_type='llms_txt').`);
    }
    if (ofiles.robots_txt.blocked_ai_bots.length) {
      trapsDetected.add("AI_CRAWLERS_BLOCKED_IN_ROBOTS");
      warnings.push(`${origin}/robots.txt blocks AI crawler(s): ${ofiles.robots_txt.blocked_ai_bots.join(", ")}`);
    }
  }

  const sameasChecks: any[] = [];
  if (checkSameasLinks && allSameAs.size) {
    for (const u of Array.from(allSameAs).sort().slice(0, 25)) {
      const res = await checkUrlLive(u);
      sameasChecks.push(res);
      if (!res.ok) warnings.push(`Broken sameAs link: ${u} (${res.note})`);
    }
  }

  if (trapsDetected.has("CLOUDFLARE_HTML_NOT_CACHED")) {
    nextActions.push("Add Cloudflare Cache Rules for public HTML pages (excluding /login, /admin, /api, and session cookies).");
  }
  if (trapsDetected.has("CLOUDFLARE_EMAIL_OBFUSCATION_404_TRAP")) {
    nextActions.push("Turn off Cloudflare Scrape Shield -> Email Address Obfuscation and add Disallow: /cdn-cgi/ in robots.txt.");
  }
  if (trapsDetected.has("DISCONNECTED_PERSON_ENTITY_ID")) {
    nextActions.push(`Add canonical @id '${expectedPersonId}' to JSON-LD on every site that is missing it.`);
  }

  return {
    ok: true,
    pages,
    origins: originsChecked,
    same_as_checked: sameasChecks,
    traps_detected: Array.from(trapsDetected).sort(),
    warnings,
    next_actions: nextActions,
  };
}

export async function checkPhraseCollision(phrase: string) {
  const clean = (phrase || "").trim();
  if (clean.length < 2) return { ok: false, error: "Provide a phrase of at least 2 characters." };

  const quoted = `"${clean}"`;
  let oaCount = 0;
  let oaSample: any[] = [];
  try {
    const qs = new URLSearchParams({ search: quoted, "per-page": "5" });
    const oa = await httpGetJson(`https://api.openalex.org/works?${qs.toString()}`);
    oaCount = Number(oa?.meta?.count || 0);
    oaSample = (oa?.results || []).map((w: any) => ({
      title: w.title,
      year: w.publication_year,
      doi: w.doi,
    }));
  } catch {
    // ignore
  }

  let crCount = 0;
  try {
    const qs = new URLSearchParams({ "query.title": quoted, rows: "3" });
    const cr = await httpGetJson(`https://api.crossref.org/works?${qs.toString()}`);
    crCount = Number(cr?.message?.["total-results"] || 0);
  } catch {
    // ignore
  }

  let wdMatches: any[] = [];
  try {
    const qs = new URLSearchParams({
      action: "wbsearchentities",
      search: clean,
      language: "en",
      format: "json",
      limit: "5",
    });
    const wd = await httpGetJson(`https://www.wikidata.org/w/api.php?${qs.toString()}`);
    wdMatches = (wd?.search || []).map((x: any) => ({
      id: x.id,
      label: x.label,
      description: x.description || "",
    }));
  } catch {
    // ignore
  }

  let wikiCount = 0;
  let wikiTitles: string[] = [];
  try {
    const qs = new URLSearchParams({
      action: "query",
      list: "search",
      srsearch: quoted,
      format: "json",
      srlimit: "5",
    });
    const wk = await httpGetJson(`https://en.wikipedia.org/w/api.php?${qs.toString()}`);
    wikiCount = Number(wk?.query?.searchinfo?.totalhits || 0);
    wikiTitles = (wk?.query?.search || []).map((x: any) => x.title);
  } catch {
    // ignore
  }

  const exactWd = wdMatches.some((m) => String(m.label || "").toLowerCase() === clean.toLowerCase());
  let risk: "low" | "moderate" | "high";
  let advice: string;
  if (exactWd || oaCount >= 50 || wikiCount >= 25) {
    risk = "high";
    advice = `HIGH collision risk for '${clean}' (OpenAlex exact matches: ${oaCount}, Wikipedia hits: ${wikiCount}, exact Wikidata entity: ${exactWd}). Consider coining a cleaner, uncontested synonym before minting DOIs or registering domains.`;
  } else if (oaCount >= 5 || wikiCount >= 3 || wdMatches.length > 0) {
    risk = "moderate";
    advice = `MODERATE collision risk for '${clean}'. Inspect the existing hits; if they come from an unrelated discipline, either pair the phrase with a clear qualifier or pick a sharper term before publishing.`;
  } else {
    risk = "low";
    advice = `LOW collision risk for '${clean}' — clean namespace! Capture a zero-baseline in search/AI tools today, then publish one canonical page with <h1>${clean}</h1> and DefinedTerm + FAQPage JSON-LD.`;
  }

  return {
    ok: true,
    phrase: clean,
    collision_risk: risk,
    openalex_exact_works: oaCount,
    openalex_sample: oaSample,
    crossref_title_matches: crCount,
    wikidata_matches: wdMatches,
    wikipedia_exact_hits: wikiCount,
    wikipedia_top_titles: wikiTitles,
    advice,
  };
}
