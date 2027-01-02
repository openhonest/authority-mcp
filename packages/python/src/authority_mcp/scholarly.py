"""Live public-API diagnostics for scholarly knowledge graphs (ORCID, OpenAlex, Zenodo, Wikidata, DataCite/ROR)."""
from __future__ import annotations

from collections import deque
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .state import normalize_orcid

API_UA = "authority-mcp/0.1.2 (+https://github.com/openhonest/authority-mcp; mailto:contact@openhonest.org)"
BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)

DEFAULT_MIN_INTERVAL_MS = 250
DEFAULT_MAX_PER_MINUTE = 30
MAX_RATE_LIMIT_RETRIES = 2
MAX_RETRY_AFTER_S = 10.0


class HostRateLimiter:
    """Polite per-host client-side rate limiter (min interval + 60s sliding window)."""

    def __init__(self, min_interval_ms: int | None = None, max_per_minute: int = DEFAULT_MAX_PER_MINUTE) -> None:
        env_ms = os.environ.get("AUTHORITY_MCP_RATE_LIMIT_MS")
        if min_interval_ms is not None:
            interval_ms = max(0, min_interval_ms)
        elif env_ms is not None and env_ms.strip().isdigit():
            interval_ms = max(0, int(env_ms.strip()))
        else:
            interval_ms = DEFAULT_MIN_INTERVAL_MS
        self.min_interval_s = interval_ms / 1000.0
        self.max_per_minute = max(1, max_per_minute)
        self._lock = threading.Lock()
        self._last_req: dict[str, float] = {}
        self._windows: dict[str, deque[float]] = {}

    def wait(self, url: str) -> None:
        host = (urllib.parse.urlparse(url).hostname or "").lower()
        if not host:
            return
        while True:
            sleep_for = 0.0
            with self._lock:
                now = time.monotonic()
                win = self._windows.setdefault(host, deque())
                while win and (now - win[0]) >= 60.0:
                    win.popleft()
                if len(win) >= self.max_per_minute:
                    sleep_for = max(sleep_for, 60.0 - (now - win[0]))
                last = self._last_req.get(host)
                if last is not None and self.min_interval_s > 0:
                    gap = self.min_interval_s - (now - last)
                    if gap > sleep_for:
                        sleep_for = gap
                if sleep_for <= 0:
                    self._last_req[host] = now
                    win.append(now)
                    return
            time.sleep(min(sleep_for, 5.0))


RATE_LIMITER = HostRateLimiter()


def rate_limit_wait(url: str) -> None:
    RATE_LIMITER.wait(url)


def _retry_after_seconds(headers: Any, attempt: int) -> float:
    raw = None
    if headers is not None:
        try:
            raw = headers.get("Retry-After") or headers.get("retry-after")
        except Exception:
            raw = None
    if raw is not None:
        try:
            return max(0.5, min(float(str(raw).strip()), MAX_RETRY_AFTER_S))
        except ValueError:
            pass
    return min(1.0 * (2 ** attempt), MAX_RETRY_AFTER_S)


def _urlopen_with_rate_limit(req: urllib.request.Request, timeout: int) -> Any:
    url = req.full_url
    for attempt in range(MAX_RATE_LIMIT_RETRIES + 1):
        rate_limit_wait(url)
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < MAX_RATE_LIMIT_RETRIES:
                wait_s = _retry_after_seconds(e.headers, attempt)
                e.close()
                time.sleep(wait_s)
                continue
            raise

ROBOTS_META_RE = re.compile(
    r'<meta\s+[^>]*name=["\']robots["\'][^>]*content=["\']([^"\']+)["\']|'
    r'<meta\s+[^>]*content=["\']([^"\']+)["\'][^>]*name=["\']robots["\']',
    re.I,
)
CITATION_META_RE = re.compile(r'<meta\s+[^>]*name=["\'](citation_[a-z0-9_]+)["\']', re.I)
RISKY_PRIVACY_URL_RE = re.compile(
    r"(sos\.[a-z]{2}\.gov|secretaryofstate|bsd\.sos\.|opencorporates|corp\.sec\.state|bizfileonline)",
    re.I,
)
SELF_PUBLISHED_REPOS = ("zenodo", "osf", "figshare", "preprints.org", "github")


def http_get_json(url: str, headers: dict[str, str] | None = None, timeout: int = 20) -> dict[str, Any]:
    req_headers = {"User-Agent": API_UA, "Accept": "application/json"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with _urlopen_with_rate_limit(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {}


def http_get_html(url: str, use_browser_ua: bool = False, timeout: int = 20) -> tuple[int, str, dict[str, str], str]:
    req_headers = {
        "User-Agent": BROWSER_UA if use_browser_ua else API_UA,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
    }
    req = urllib.request.Request(url, headers=req_headers)
    with _urlopen_with_rate_limit(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="replace")
        hdrs = {k.lower(): v for k, v in resp.headers.items()}
        return resp.status, body, hdrs, resp.geturl()


def _normalize_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def _surname_key(name: str) -> str:
    clean = re.sub(r"[^a-zA-Z,\s-]", "", name or "").strip()
    if not clean:
        return ""
    if "," in clean:
        parts = [p.strip() for p in clean.split(",", 1)]
        surname = parts[0].lower()
        first = (parts[1].split()[0][0].lower() if parts[1].split() else "")
        return f"{surname}:{first}"
    tokens = clean.split()
    if len(tokens) == 1:
        return tokens[0].lower()
    return f"{tokens[-1].lower()}:{tokens[0][0].lower()}"


def audit_orcid(orcid: str, expected_domains: list[str] | None = None) -> dict[str, Any]:
    oid = normalize_orcid(orcid)
    if not re.match(r"^\d{4}-\d{4}-\d{4}-\d{3}[\dX]$", oid):
        return {
            "ok": False,
            "error": f"Invalid ORCID format '{orcid}'. Expected 0000-0000-0000-0000 (or full https://orcid.org/... URL).",
        }

    try:
        record = http_get_json(f"https://pub.orcid.org/v3.0/{oid}/record")
    except urllib.error.HTTPError as e:
        return {"ok": False, "orcid": oid, "error": f"ORCID API returned HTTP {e.code} for {oid}."}
    except Exception as e:
        return {"ok": False, "orcid": oid, "error": f"ORCID API request failed: {e}"}

    person = record.get("person") or {}
    name_obj = person.get("name") or {}
    given = ((name_obj.get("given-names") or {}).get("value") or "").strip()
    family = ((name_obj.get("family-name") or {}).get("value") or "").strip()
    credit = ((name_obj.get("credit-name") or {}).get("value") or "").strip()
    display_name = credit or f"{given} {family}".strip()

    bio = ((person.get("biography") or {}).get("content") or "").strip()
    researcher_urls = [
        {
            "name": (u.get("url-name") or "").strip(),
            "url": ((u.get("url") or {}).get("value") or "").strip(),
        }
        for u in ((person.get("researcher-urls") or {}).get("researcher-url") or [])
    ]
    keywords = [
        (k.get("content") or "").strip()
        for k in ((person.get("keywords") or {}).get("keyword") or [])
    ]

    groups = (((record.get("activities-summary") or {}).get("works") or {}).get("group") or [])
    works = []
    title_counts: dict[str, list[str]] = {}
    type_counts: dict[str, int] = {}
    osf_as_preprint = []

    for g in groups:
        summaries = g.get("work-summary") or []
        if not summaries:
            continue
        s = summaries[0]
        title = (((s.get("title") or {}).get("title") or {}).get("value") or "").strip()
        wtype = (s.get("type") or "unknown").strip()
        type_counts[wtype] = type_counts.get(wtype, 0) + 1
        ext_ids = ((g.get("external-ids") or {}).get("external-id") or [])
        dois = sorted(
            {
                str(x.get("external-id-value", "")).lower().strip()
                for x in ext_ids
                if str(x.get("external-id-type", "")).lower() == "doi" and x.get("external-id-value")
            }
        )
        works.append({"title": title, "type": wtype, "dois": dois, "merged_sources": len(summaries)})
        norm = _normalize_title(title)
        if norm:
            title_counts.setdefault(norm, []).append(title)
        if wtype == "preprint" and any("osf.io/" in d for d in dois):
            osf_as_preprint.append({"title": title, "dois": dois})

    duplicate_titles = [
        {"normalized": k, "titles": v, "count": len(v)}
        for k, v in title_counts.items()
        if len(v) > 1
    ]

    missing_domains = []
    listed_url_blob = " ".join(u["url"].lower() for u in researcher_urls)
    for dom in (expected_domains or []):
        host = urllib.parse.urlparse(dom if "://" in dom else f"https://{dom}").netloc.lower().removeprefix("www.")
        if host and host not in listed_url_blob:
            missing_domains.append(host)

    warnings = []
    next_actions = []
    if len(bio) < 80:
        warnings.append(f"Biography is short or empty ({len(bio)} chars).")
        next_actions.append("Add a clear, public 300-600 character biography to ORCID naming your core focus and domains.")
    if not keywords:
        warnings.append("No ORCID keywords set.")
        next_actions.append("Add 5-10 ORCID keywords matching your core thesis terms and research domains.")
    if missing_domains:
        warnings.append(f"Owned domains missing from ORCID Websites & social links: {', '.join(missing_domains)}")
        next_actions.append(f"Add missing domains to ORCID Websites & social links: {', '.join(missing_domains)}")
    if duplicate_titles:
        warnings.append(
            f"Found {len(duplicate_titles)} duplicate work group(s) with matching titles (likely ungrouped mirror DOIs such as Zenodo + SSRN)."
        )
        next_actions.append(
            "In ORCID, attach mirror DOIs via 'Add another identifier' on the canonical work rather than keeping separate work entries."
        )
    if osf_as_preprint:
        warnings.append(
            f"Found {len(osf_as_preprint)} OSF registration(s) typed as 'preprint'. DOI import often mis-tags registrations."
        )
        next_actions.append("Re-type OSF pre-registrations in ORCID from 'preprint' to 'research-technique' or 'other'.")

    return {
        "ok": True,
        "orcid": oid,
        "orcid_url": f"https://orcid.org/{oid}",
        "display_name": display_name,
        "biography_chars": len(bio),
        "keywords_count": len(keywords),
        "researcher_urls": researcher_urls,
        "missing_expected_domains": missing_domains,
        "work_groups_count": len(works),
        "work_types": type_counts,
        "duplicate_title_groups": duplicate_titles,
        "osf_registrations_typed_as_preprint": osf_as_preprint,
        "works_sample": works[:25],
        "warnings": warnings,
        "next_actions": next_actions,
    }


def audit_openalex(
    orcid: str | None = None,
    openalex_id: str | None = None,
    expected_institution: str | None = None,
) -> dict[str, Any]:
    oid = normalize_orcid(orcid)
    aid = (openalex_id or "").strip().replace("https://openalex.org/", "").strip("/")
    if not oid and not aid:
        return {
            "ok": False,
            "error": "Provide at least one of 'orcid' or 'openalex_id' to audit OpenAlex.",
        }

    author_url = (
        f"https://api.openalex.org/authors/{urllib.parse.quote(aid)}"
        if aid
        else f"https://api.openalex.org/authors/https://orcid.org/{urllib.parse.quote(oid)}"
    )
    author = None
    author_err = None
    try:
        author = http_get_json(author_url)
    except urllib.error.HTTPError as e:
        author_err = f"HTTP {e.code} fetching {author_url}"
    except Exception as e:
        author_err = str(e)

    # Fallback: search by ORCID on works if author lookup by ORCID 404s (happens when ORCID isn't attached yet!)
    author_id_short = (author.get("id") or "").rsplit("/", 1)[-1] if author else aid
    attached_orcid = normalize_orcid((author or {}).get("orcid"))
    institutions = [
        {
            "id": (inst.get("id") or "").rsplit("/", 1)[-1],
            "name": inst.get("display_name") or "",
            "ror": inst.get("ror") or "",
            "country": inst.get("country_code") or "",
        }
        for inst in ((author or {}).get("last_known_institutions") or [])
    ]

    # Fetch works on author record
    author_works: list[dict[str, Any]] = []
    if author_id_short:
        try:
            aw = http_get_json(
                f"https://api.openalex.org/works?filter=authorships.author.id:{urllib.parse.quote(author_id_short)}&per-page=100"
            )
            author_works = aw.get("results") or []
        except Exception:
            author_works = []

    # Check duplicate titles on author record
    by_title: dict[str, list[dict[str, Any]]] = {}
    for w in author_works:
        norm = _normalize_title(w.get("title") or "")
        if not norm:
            continue
        by_title.setdefault(norm, []).append(
            {
                "id": (w.get("id") or "").rsplit("/", 1)[-1],
                "title": w.get("title") or "",
                "doi": w.get("doi") or "",
                "year": w.get("publication_year"),
                "cited_by_count": w.get("cited_by_count", 0),
            }
        )
    duplicate_titles = [
        {"normalized_title": k, "records": v}
        for k, v in by_title.items()
        if len(v) > 1
    ]

    # Critical orphan check: works carrying the ORCID with author.id == None (or different author id)
    orphaned = []
    stranded_citations = 0
    split_author_ids: set[str] = set()
    orcid_works_total = 0

    if oid:
        try:
            ow = http_get_json(
                f"https://api.openalex.org/works?filter=authorships.author.orcid:https://orcid.org/{urllib.parse.quote(oid)}&per-page=100"
            )
            orcid_works_total = (ow.get("meta") or {}).get("count", len(ow.get("results") or []))
            for w in (ow.get("results") or []):
                matched_authorships = [
                    a.get("author") or {}
                    for a in (w.get("authorships") or [])
                    if normalize_orcid((a.get("author") or {}).get("orcid")) == oid
                ]
                linked_ids = [
                    (a.get("id") or "").rsplit("/", 1)[-1]
                    for a in matched_authorships
                    if a.get("id")
                ]
                if not linked_ids:
                    cites = int(w.get("cited_by_count") or 0)
                    stranded_citations += cites
                    orphaned.append(
                        {
                            "id": (w.get("id") or "").rsplit("/", 1)[-1],
                            "title": w.get("title") or "(untitled)",
                            "doi": w.get("doi") or "",
                            "cited_by_count": cites,
                        }
                    )
                else:
                    for lid in linked_ids:
                        if author_id_short and lid != author_id_short:
                            split_author_ids.add(lid)
        except Exception as e:
            author_err = f"{author_err}; orphan scan error: {e}" if author_err else f"orphan scan error: {e}"

    warnings = []
    traps_detected = []
    next_actions = []

    if author is None:
        warnings.append(f"Could not load OpenAlex author record ({author_err}).")
        if oid and orcid_works_total > 0:
            traps_detected.append("ORCID_NOT_ATTACHED_TO_AUTHOR_ENTITY")
            next_actions.append(
                f"OpenAlex has {orcid_works_total} work(s) carrying ORCID {oid} but no author entity bound to that ORCID yet. File an OpenAlex Author Profile Change Request to link ORCID {oid}."
            )
    else:
        if oid and attached_orcid != oid:
            traps_detected.append("MISSING_ORCID_ON_AUTHOR_RECORD")
            warnings.append(
                f"Author record {author_id_short} has ORCID '{attached_orcid or 'NONE'}', not '{oid}'."
            )
            next_actions.append(f"Request OpenAlex curation to attach ORCID {oid} to author {author_id_short}.")

    if orphaned:
        traps_detected.append("ORPHANED_WORKS_STRANDING_CITATIONS")
        warnings.append(
            f"{len(orphaned)} work(s) carry ORCID {oid} but have NO attached OpenAlex author id, stranding {stranded_citations} citation(s)."
        )
        next_actions.append(
            "Run generate_artifact with artifact_type='openalex_correction_packet' to draft an itemized OpenAlex support request attaching these orphaned works."
        )

    if split_author_ids:
        traps_detected.append("SPLIT_AUTHOR_RECORDS")
        warnings.append(
            f"ORCID {oid} appears on additional OpenAlex author ID(s): {', '.join(sorted(split_author_ids))} (besides {author_id_short})."
        )
        next_actions.append(
            f"Request OpenAlex merge of split author records ({', '.join(sorted(split_author_ids))}) into {author_id_short}."
        )

    if duplicate_titles:
        traps_detected.append("DUPLICATE_WORKS_IN_OPENALEX")
        warnings.append(
            f"Found {len(duplicate_titles)} duplicate title group(s) on {author_id_short} (common when Zenodo concept/version DOIs or SSRN mirrors ingest separately)."
        )
        next_actions.append("Include the duplicate Work ID pairs in an OpenAlex merge ticket.")

    if expected_institution and institutions:
        exp_l = expected_institution.lower().strip()
        mismatched = [i["name"] for i in institutions if exp_l not in i["name"].lower()]
        if mismatched:
            traps_detected.append("WRONG_AUTO_LINKED_INSTITUTION")
            warnings.append(
                f"OpenAlex shows unexpected last_known_institutions: {', '.join(mismatched)} (expected '{expected_institution}'). "
                "OpenAlex's parser often maps unindexed org names without a ROR ID to an unrelated institution."
            )
            next_actions.append(
                "Email support@openalex.org listing the exact Work IDs with the mislinked institution string and request unlinking."
            )

    return {
        "ok": True,
        "author": {
            "id": author_id_short,
            "url": f"https://openalex.org/{author_id_short}" if author_id_short else "",
            "display_name": (author or {}).get("display_name") or "",
            "attached_orcid": attached_orcid,
            "works_count": (author or {}).get("works_count", 0),
            "cited_by_count": (author or {}).get("cited_by_count", 0),
            "last_known_institutions": institutions,
        },
        "orcid_works_total": orcid_works_total,
        "distinct_titles_on_author": len(by_title),
        "duplicate_title_groups": duplicate_titles,
        "orphaned_works": orphaned,
        "stranded_citations": stranded_citations,
        "split_author_ids": sorted(split_author_ids),
        "traps_detected": traps_detected,
        "warnings": warnings,
        "next_actions": next_actions,
    }


def audit_zenodo_indexability(
    orcid: str | None = None,
    record_ids: list[str] | None = None,
    landing_page_urls: list[str] | None = None,
    max_records: int = 5,
) -> dict[str, Any]:
    oid = normalize_orcid(orcid)
    ids: list[str] = [str(r).strip() for r in (record_ids or []) if str(r).strip()]

    api_error = None
    if oid and not ids:
        try:
            qs = urllib.parse.urlencode({"q": f'creators.orcid:"{oid}"', "size": max(1, min(max_records, 25))})
            d = http_get_json(f"https://zenodo.org/api/records?{qs}")
            for h in (d.get("hits") or {}).get("hits") or []:
                ids.append(str(h.get("id")))
        except Exception as e:
            api_error = str(e)

    if not ids and not landing_page_urls:
        return {
            "ok": False,
            "error": api_error or "Provide an 'orcid', 'record_ids', or 'landing_page_urls' to audit Zenodo indexability.",
        }

    zenodo_results = []
    noindex_count = 0
    for rid in ids[:max_records]:
        url = f"https://zenodo.org/records/{rid}"
        try:
            status, html, _, final_url = http_get_html(url, use_browser_ua=True, timeout=20)
            m = ROBOTS_META_RE.search(html)
            robots_val = (m.group(1) or m.group(2) or "").strip() if m else ""
            has_noindex = ("noindex" in robots_val.lower()) or ("noindex" in html[:15000].lower())
            if has_noindex:
                noindex_count += 1
            cit_tags = sorted({t.lower() for t in CITATION_META_RE.findall(html)})
            zenodo_results.append(
                {
                    "record_id": rid,
                    "url": final_url,
                    "http_status": status,
                    "robots_meta": robots_val or "(none)",
                    "noindex_detected": has_noindex,
                    "has_citation_tags": "citation_title" in cit_tags and "citation_doi" in cit_tags,
                }
            )
        except urllib.error.HTTPError as e:
            zenodo_results.append({"record_id": rid, "url": url, "http_status": e.code, "error": f"HTTP {e.code}"})
        except Exception as e:
            zenodo_results.append({"record_id": rid, "url": url, "error": str(e)})

    landing_results = []
    for lp in (landing_page_urls or []):
        try:
            status, html, _, final_url = http_get_html(lp, use_browser_ua=False, timeout=20)
            m = ROBOTS_META_RE.search(html)
            robots_val = (m.group(1) or m.group(2) or "").strip() if m else ""
            cit_tags = sorted({t.lower() for t in CITATION_META_RE.findall(html)})
            required = {"citation_title", "citation_author", "citation_publication_date", "citation_doi"}
            missing_cit = sorted(required - set(cit_tags))
            landing_results.append(
                {
                    "url": final_url,
                    "http_status": status,
                    "robots_meta": robots_val or "(indexable)",
                    "noindex_detected": "noindex" in robots_val.lower(),
                    "citation_tags_found": cit_tags,
                    "missing_scholar_tags": missing_cit,
                    "scholar_ready": status == 200 and ("noindex" not in robots_val.lower()) and not missing_cit,
                }
            )
        except Exception as e:
            landing_results.append({"url": lp, "error": str(e), "scholar_ready": False})

    traps_detected = []
    warnings = []
    next_actions = []
    if noindex_count > 0:
        traps_detected.append("ZENODO_UNVERIFIED_ACCOUNT_NOINDEX")
        warnings.append(
            f"{noindex_count} of {len(zenodo_results)} inspected Zenodo record(s) serve 'noindex' (unverified Zenodo account policy). "
            "In addition, Google Scholar does not index Zenodo by design."
        )
        next_actions.append(
            "Do NOT mint duplicate DOIs. Publish self-hosted DOI landing pages on your own domain carrying citation_title, citation_author, citation_publication_date, citation_doi (the existing Zenodo DOI), and citation_pdf_url."
        )
        next_actions.append("Use generate_artifact with artifact_type='doi_landing_page' to scaffold compliant landing pages.")

    for lp in landing_results:
        if not lp.get("scholar_ready"):
            warnings.append(f"Landing page {lp.get('url')} is not Scholar-ready (missing: {lp.get('missing_scholar_tags') or lp.get('error')}).")

    return {
        "ok": True,
        "orcid": oid,
        "zenodo_records_checked": zenodo_results,
        "landing_pages_checked": landing_results,
        "noindex_count": noindex_count,
        "traps_detected": traps_detected,
        "warnings": warnings,
        "next_actions": next_actions,
    }


def audit_wikidata(
    wikidata_id: str | None = None,
    query_name: str | None = None,
    orcid: str | None = None,
) -> dict[str, Any]:
    qid = (wikidata_id or "").strip().upper()
    if qid and not qid.startswith("Q"):
        qid = qid.rsplit("/", 1)[-1].upper()
    oid = normalize_orcid(orcid)

    candidates = []
    if not qid and (query_name or oid):
        q = oid or query_name or ""
        try:
            sr = http_get_json(
                "https://www.wikidata.org/w/api.php?"
                + urllib.parse.urlencode(
                    {"action": "wbsearchentities", "search": q, "language": "en", "format": "json", "limit": 5}
                )
            )
            candidates = [
                {
                    "id": item.get("id"),
                    "label": item.get("label"),
                    "description": item.get("description") or "",
                    "url": item.get("concepturi") or "",
                }
                for item in (sr.get("search") or [])
            ]
            if candidates and oid:
                qid = candidates[0]["id"]
        except Exception as e:
            return {"ok": False, "error": f"Wikidata search failed: {e}"}

    if not qid:
        return {
            "ok": True,
            "found": False,
            "candidates": candidates,
            "warnings": ["No Wikidata Q-item provided or matched yet."],
            "next_actions": [
                "Use generate_artifact with artifact_type='wikidata_statement_sheet' to prepare a factual, privacy-safe researcher Q-item."
            ],
        }

    try:
        data = http_get_json(
            "https://www.wikidata.org/w/api.php?"
            + urllib.parse.urlencode({"action": "wbgetentities", "ids": qid, "format": "json"})
        )
    except Exception as e:
        return {"ok": False, "wikidata_id": qid, "error": f"Wikidata fetch failed: {e}"}

    entity = (data.get("entities") or {}).get(qid) or {}
    if "missing" in entity:
        return {"ok": False, "wikidata_id": qid, "error": f"Wikidata entity {qid} does not exist."}

    claims = entity.get("claims") or {}

    def _claim_values(prop: str) -> list[str]:
        vals = []
        for c in claims.get(prop) or []:
            dv = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value")
            if isinstance(dv, str):
                vals.append(dv)
            elif isinstance(dv, dict) and "id" in dv:
                vals.append(dv["id"])
        return vals

    # Scan reference URLs (P854) for state corporate registry privacy hazards
    privacy_risk_refs = []
    for prop, clist in claims.items():
        for c in clist:
            for ref in c.get("references") or []:
                for snak in (ref.get("snaks") or {}).get("P854") or []:
                    u = ((snak.get("datavalue") or {}).get("value") or "")
                    if isinstance(u, str) and RISKY_PRIVACY_URL_RE.search(u):
                        privacy_risk_refs.append({"property": prop, "reference_url": u})

    present_props = {
        "P31_instance_of": _claim_values("P31"),
        "P496_orcid": _claim_values("P496"),
        "P856_official_website": _claim_values("P856"),
        "P10283_openalex_id": _claim_values("P10283"),
        "P213_isni": _claim_values("P213"),
        "P2037_github": _claim_values("P2037"),
        "P106_occupation": _claim_values("P106"),
        "P800_notable_work": _claim_values("P800"),
    }

    warnings = []
    traps_detected = []
    next_actions = []

    if not present_props["P496_orcid"]:
        warnings.append("Missing P496 (ORCID iD) on Wikidata item.")
        next_actions.append(f"Add P496 (ORCID iD) to {qid} so Wikidata joins cleanly to ORCID and OpenAlex.")
    elif oid and oid not in present_props["P496_orcid"]:
        warnings.append(f"Wikidata P496 ({present_props['P496_orcid']}) does not match expected ORCID {oid}.")

    if not present_props["P856_official_website"]:
        warnings.append("Missing P856 (official website) on Wikidata item.")
        next_actions.append(f"Add P856 (official website) pointing to your canonical hub domain on {qid}.")
    if not present_props["P10283_openalex_id"]:
        warnings.append("Missing P10283 (OpenAlex ID) on Wikidata item.")
        next_actions.append(f"Add P10283 (OpenAlex author ID) to {qid} once your OpenAlex record is clean.")
    if privacy_risk_refs:
        traps_detected.append("WIKIDATA_PRIVACY_REGISTRY_REFERENCE")
        warnings.append(
            f"Found {len(privacy_risk_refs)} reference URL(s) pointing at state/corporate business registries that often expose home street addresses permanently."
        )
        next_actions.append("Replace state corporate registry references with ORCID, DOIs, or your official site's about/llms.txt page.")

    return {
        "ok": True,
        "found": True,
        "wikidata_id": qid,
        "url": f"https://www.wikidata.org/wiki/{qid}",
        "label": ((entity.get("labels") or {}).get("en") or {}).get("value") or "",
        "description": ((entity.get("descriptions") or {}).get("en") or {}).get("value") or "",
        "properties": present_props,
        "privacy_risk_references": privacy_risk_refs,
        "traps_detected": traps_detected,
        "warnings": warnings,
        "next_actions": next_actions,
    }


def audit_ror_readiness(organization_name: str) -> dict[str, Any]:
    org = (organization_name or "").strip()
    if not org:
        return {"ok": False, "error": "Provide 'organization_name' to check ROR eligibility."}

    # 1. Check if already in ROR
    existing_ror = []
    try:
        r = http_get_json(f"https://api.ror.org/v2/organizations?query={urllib.parse.quote(org)}")
        for item in (r.get("items") or [])[:5]:
            names = [n.get("value", "") for n in (item.get("names") or [])]
            if any(org.lower() == n.lower() or org.lower() in n.lower() for n in names):
                existing_ror.append({"id": item.get("id"), "names": names})
    except Exception:
        pass

    # 2. Query DataCite (what ROR's triage bot inspects for DOI affiliations)
    dc_people: dict[str, set[str]] = {}
    dc_total_works = 0
    dc_non_selfpub_people: dict[str, set[str]] = {}
    dc_non_selfpub_works = 0
    try:
        dc = http_get_json(
            "https://api.datacite.org/dois?query="
            + urllib.parse.quote(f'creators.affiliation.name:"{org}"')
            + "&page[size]=100"
        )
        for item in dc.get("data") or []:
            attrs = item.get("attributes") or {}
            pub = str(attrs.get("publisher") or "").lower()
            is_selfpub = any(tok in pub for tok in SELF_PUBLISHED_REPOS)
            dc_total_works += 1
            if not is_selfpub:
                dc_non_selfpub_works += 1
            for c in attrs.get("creators") or []:
                affs = c.get("affiliation") or []
                named = any(
                    org.lower() in (af.get("name", "") if isinstance(af, dict) else str(af)).lower()
                    for af in affs
                )
                if not named:
                    continue
                nm = str(c.get("name") or "").strip()
                key = _surname_key(nm)
                if key:
                    dc_people.setdefault(key, set()).add(nm)
                    if not is_selfpub:
                        dc_non_selfpub_people.setdefault(key, set()).add(nm)
    except Exception:
        pass

    # 3. Query OpenAlex works with raw affiliation string matching org
    oa_people: dict[str, set[str]] = {}
    oa_non_selfpub_works = 0
    oa_non_selfpub_people: dict[str, set[str]] = {}
    try:
        oa = http_get_json(
            "https://api.openalex.org/works?filter="
            + urllib.parse.quote(f'raw_affiliation_strings.search:"{org}"')
            + "&per-page=50"
        )
        for w in oa.get("results") or []:
            src = (((w.get("primary_location") or {}).get("source") or {}).get("display_name") or "").lower()
            doi = str(w.get("doi") or "").lower()
            is_selfpub = any(tok in src or tok in doi for tok in SELF_PUBLISHED_REPOS)
            if not is_selfpub:
                oa_non_selfpub_works += 1
            for a in w.get("authorships") or []:
                raws = a.get("raw_affiliation_strings") or []
                if any(org.lower() in r.lower() for r in raws):
                    nm = ((a.get("author") or {}).get("display_name") or "").strip()
                    key = _surname_key(nm)
                    if key:
                        oa_people.setdefault(key, set()).add(nm)
                        if not is_selfpub:
                            oa_non_selfpub_people.setdefault(key, set()).add(nm)
    except Exception:
        pass

    all_non_selfpub_authors = set(dc_non_selfpub_people.keys()) | set(oa_non_selfpub_people.keys())
    all_authors = set(dc_people.keys()) | set(oa_people.keys())
    eligible_now = len(all_non_selfpub_authors) >= 2 and (dc_non_selfpub_works + oa_non_selfpub_works) >= 2

    traps_detected = []
    warnings = []
    next_actions = []

    if existing_ror:
        next_actions.append(f"Organization appears to match existing ROR record(s): {[r['id'] for r in existing_ror]}.")
    elif not eligible_now:
        traps_detected.append("ROR_INCLUSION_BAR_NOT_MET")
        warnings.append(
            f"Found {len(all_authors)} total author(s) naming '{org}', but only {len(all_non_selfpub_authors)} distinct author(s) "
            f"across {dc_non_selfpub_works + oa_non_selfpub_works} non-self-published output(s). "
            "ROR explicitly excludes self-published deposits (including Zenodo and OSF preregistrations) and requires multiple distinct authors."
        )
        next_actions.append(
            "HOLD filing a ROR request until at least 2 distinct authors publish peer-reviewed or non-self-published research outputs naming the organization."
        )
    else:
        next_actions.append(
            f"Eligibility looks strong ({len(all_non_selfpub_authors)} distinct authors on non-self-published outputs). Ready to open a ROR curation request."
        )

    return {
        "ok": True,
        "organization": org,
        "existing_ror_matches": existing_ror,
        "datacite_works": dc_total_works,
        "datacite_distinct_authors": len(dc_people),
        "non_self_published_works": dc_non_selfpub_works + oa_non_selfpub_works,
        "non_self_published_distinct_authors": len(all_non_selfpub_authors),
        "eligible_now": eligible_now,
        "traps_detected": traps_detected,
        "warnings": warnings,
        "next_actions": next_actions,
    }
