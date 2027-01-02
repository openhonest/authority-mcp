"""Live HTTP diagnostics for web entity graph, AI crawler readiness, Cloudflare traps, and phrase collisions."""
from __future__ import annotations

from html.parser import HTMLParser
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .scholarly import API_UA, http_get_html, http_get_json, rate_limit_wait

AI_BOTS = ("GPTBot", "OAI-SearchBot", "ClaudeBot", "PerplexityBot", "Googlebot", "Bingbot")


class _PageInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_title = False
        self.in_h1 = False
        self.in_ldjson = False
        self.title_parts: list[str] = []
        self.h1_list: list[str] = []
        self._cur_h1: list[str] = []
        self.ldjson_raw: list[str] = []
        self._cur_ld: list[str] = []
        self.meta_desc = ""
        self.canonical = ""
        self.og_url = ""
        self.article_published = ""
        self.article_modified = ""
        self.robots = ""
        self.text_len = 0
        self.in_script_or_style = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        amap = {k.lower(): (v or "") for k, v in attrs}
        if t == "title":
            self.in_title = True
        elif t == "h1":
            self.in_h1 = True
            self._cur_h1 = []
        elif t == "script":
            self.in_script_or_style = True
            if amap.get("type", "").lower().startswith("application/ld+json"):
                self.in_ldjson = True
                self._cur_ld = []
        elif t == "style":
            self.in_script_or_style = True
        elif t == "meta":
            name = amap.get("name", "").lower()
            prop = amap.get("property", "").lower()
            content = amap.get("content", "").strip()
            if name == "description" and not self.meta_desc:
                self.meta_desc = content
            elif name == "robots":
                self.robots = content
            elif prop == "og:url":
                self.og_url = content
            elif prop == "article:published_time":
                self.article_published = content
            elif prop == "article:modified_time":
                self.article_modified = content
        elif t == "link":
            if "canonical" in amap.get("rel", "").lower().split():
                self.canonical = amap.get("href", "").strip()

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t == "title":
            self.in_title = False
        elif t == "h1":
            self.in_h1 = False
            self.h1_list.append("".join(self._cur_h1).strip())
        elif t == "script":
            if self.in_ldjson:
                self.ldjson_raw.append("".join(self._cur_ld))
                self.in_ldjson = False
            self.in_script_or_style = False
        elif t == "style":
            self.in_script_or_style = False

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        if self.in_h1:
            self._cur_h1.append(data)
        if self.in_ldjson:
            self._cur_ld.append(data)
        elif not self.in_script_or_style:
            self.text_len += len(data.strip())


def _walk_jsonld(obj: Any, types: set[str], ids: set[str], same_as: set[str], dates: dict[str, str]) -> None:
    if isinstance(obj, list):
        for item in obj:
            _walk_jsonld(item, types, ids, same_as, dates)
    elif isinstance(obj, dict):
        t = obj.get("@type")
        if isinstance(t, str):
            types.add(t)
        elif isinstance(t, list):
            for x in t:
                if isinstance(x, str):
                    types.add(x)
        if isinstance(obj.get("@id"), str):
            ids.add(obj["@id"])
        sa = obj.get("sameAs")
        if isinstance(sa, str) and sa.startswith("http"):
            same_as.add(sa)
        elif isinstance(sa, list):
            for x in sa:
                if isinstance(x, str) and x.startswith("http"):
                    same_as.add(x)
        for dk in ("datePublished", "dateModified"):
            if isinstance(obj.get(dk), str) and dk not in dates:
                dates[dk] = obj[dk]
        for v in obj.values():
            if isinstance(v, (dict, list)):
                _walk_jsonld(v, types, ids, same_as, dates)


def _check_url_live(url: str) -> dict[str, Any]:
    try:
        rate_limit_wait(url)
        req = urllib.request.Request(url, headers={"User-Agent": API_UA}, method="HEAD")
        with urllib.request.urlopen(req, timeout=15) as r:
            return {"url": url, "status": r.status, "ok": r.status < 400, "note": ""}
    except urllib.error.HTTPError as e:
        if e.code in (403, 405):
            return {"url": url, "status": e.code, "ok": True, "note": "bot-protected (403/405), not necessarily dead"}
        return {"url": url, "status": e.code, "ok": False, "note": f"HTTP {e.code}"}
    except Exception as e:
        return {"url": url, "status": None, "ok": False, "note": type(e).__name__}


def _check_origin_files(origin: str) -> dict[str, Any]:
    llms = {"url": f"{origin}/llms.txt", "present": False, "bytes": 0}
    try:
        st, body, _, _ = http_get_html(llms["url"], timeout=15)
        if st == 200 and len(body.strip()) > 20 and "<html" not in body[:300].lower():
            llms["present"] = True
            llms["bytes"] = len(body.encode("utf-8"))
    except Exception:
        pass

    robots = {"url": f"{origin}/robots.txt", "present": False, "blocked_ai_bots": [], "disallows_cdn_cgi": False}
    try:
        st, body, _, _ = http_get_html(robots["url"], timeout=15)
        if st == 200:
            robots["present"] = True
            robots["disallows_cdn_cgi"] = "/cdn-cgi/" in body
            current_agents: list[str] = []
            blocked: set[str] = set()
            for raw in body.splitlines():
                line = raw.split("#", 1)[0].strip()
                if not line or ":" not in line:
                    continue
                k, v = [p.strip() for p in line.split(":", 1)]
                kl = k.lower()
                if kl == "user-agent":
                    current_agents.append(v)
                elif kl == "disallow":
                    if v == "/":
                        for ag in current_agents:
                            for bot in AI_BOTS:
                                if ag == "*" or ag.lower() == bot.lower():
                                    blocked.add(bot)
                elif kl == "allow" and v == "/":
                    for ag in current_agents:
                        for bot in AI_BOTS:
                            if ag.lower() == bot.lower() and bot in blocked:
                                blocked.discard(bot)
                if kl not in ("user-agent", "disallow", "allow"):
                    current_agents = []
            robots["blocked_ai_bots"] = sorted(blocked)
    except Exception:
        pass
    return {"llms_txt": llms, "robots_txt": robots}


def audit_site_entity_graph(
    urls: list[str],
    expected_person_id: str | None = None,
    check_sameas_links: bool = False,
) -> dict[str, Any]:
    if not urls:
        return {"ok": False, "error": "Provide at least one URL in 'urls' to audit."}

    pages = []
    origins_checked: dict[str, dict[str, Any]] = {}
    all_same_as: set[str] = set()
    traps_detected: set[str] = set()
    warnings: list[str] = []
    next_actions: list[str] = []

    for raw_url in urls[:10]:
        url = raw_url if "://" in raw_url else f"https://{raw_url}"
        parsed = urllib.parse.urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in origins_checked:
            origins_checked[origin] = _check_origin_files(origin)

        try:
            status, html, headers, final_url = http_get_html(url, timeout=20)
        except Exception as e:
            pages.append({"url": url, "ok": False, "error": str(e)})
            warnings.append(f"Failed to fetch {url}: {e}")
            continue

        insp = _PageInspector()
        insp.feed(html)
        title = "".join(insp.title_parts).strip()

        types: set[str] = set()
        ids: set[str] = set()
        same_as: set[str] = set()
        dates: dict[str, str] = {}
        invalid_jsonld = 0
        for raw_ld in insp.ldjson_raw:
            try:
                _walk_jsonld(json.loads(raw_ld), types, ids, same_as, dates)
            except Exception:
                invalid_jsonld += 1
        all_same_as |= same_as

        cf_cache = headers.get("cf-cache-status", "")
        has_email_obf = "/cdn-cgi/l/email-protection" in html
        js_shell = insp.text_len < 120 or bool(re.search(r">\s*loading\.{0,3}\s*<", html, re.I)) and insp.text_len < 400
        has_expected_id = bool(expected_person_id and expected_person_id in ids)

        page_warnings = []
        if invalid_jsonld:
            page_warnings.append(f"{invalid_jsonld} invalid JSON-LD script block(s).")
        if not insp.ldjson_raw:
            page_warnings.append("No JSON-LD structured data found.")
        if expected_person_id and not has_expected_id:
            traps_detected.add("DISCONNECTED_PERSON_ENTITY_ID")
            page_warnings.append(f"Canonical Person @id '{expected_person_id}' not found in JSON-LD.")
        if len(insp.h1_list) != 1:
            page_warnings.append(f"Expected exactly 1 <h1>, found {len(insp.h1_list)}.")
        if not insp.meta_desc:
            page_warnings.append("Missing <meta name='description'>.")
        elif len(insp.meta_desc) > 155:
            page_warnings.append(f"Meta description is {len(insp.meta_desc)} chars (recommended <= 155).")
        if insp.canonical and insp.og_url and insp.canonical.rstrip("/") != insp.og_url.rstrip("/"):
            page_warnings.append(f"canonical ({insp.canonical}) != og:url ({insp.og_url}).")
        if js_shell:
            traps_detected.add("JS_ONLY_LOADING_SHELL")
            page_warnings.append("Page looks like a JS-only loading shell (very little static HTML text for crawlers).")
        if has_email_obf:
            traps_detected.add("CLOUDFLARE_EMAIL_OBFUSCATION_404_TRAP")
            page_warnings.append("Detected /cdn-cgi/l/email-protection (Cloudflare Email Obfuscation causes GSC 404 errors).")
        if cf_cache.upper() == "DYNAMIC":
            traps_detected.add("CLOUDFLARE_HTML_NOT_CACHED")
            page_warnings.append("Cloudflare cf-cache-status is DYNAMIC (every AI/search crawler hits origin; add an HTML Cache Rule).")
        if "noindex" in insp.robots.lower():
            page_warnings.append(f"Page has robots noindex: {insp.robots}")

        warnings.extend(f"{url}: {w}" for w in page_warnings)
        pages.append(
            {
                "url": final_url,
                "http_status": status,
                "title": title,
                "title_len": len(title),
                "h1_count": len(insp.h1_list),
                "h1": insp.h1_list[0] if insp.h1_list else "",
                "meta_description_len": len(insp.meta_desc),
                "canonical": insp.canonical,
                "og_url": insp.og_url,
                "cf_cache_status": cf_cache or "(none)",
                "jsonld_types": sorted(types),
                "jsonld_ids": sorted(ids),
                "has_expected_person_id": has_expected_id if expected_person_id else None,
                "dates": {
                    "article_published": insp.article_published,
                    "article_modified": insp.article_modified,
                    **dates,
                },
                "same_as_count": len(same_as),
                "js_shell_suspected": js_shell,
                "email_obfuscation_trap": has_email_obf,
                "warnings": page_warnings,
            }
        )

    for origin, ofiles in origins_checked.items():
        if not ofiles["llms_txt"]["present"]:
            warnings.append(f"{origin}: missing /llms.txt")
            next_actions.append(f"Publish {origin}/llms.txt using generate_artifact(artifact_type='llms_txt').")
        if ofiles["robots_txt"]["blocked_ai_bots"]:
            traps_detected.add("AI_CRAWLERS_BLOCKED_IN_ROBOTS")
            warnings.append(
                f"{origin}/robots.txt blocks AI crawler(s): {', '.join(ofiles['robots_txt']['blocked_ai_bots'])}"
            )

    sameas_checks = []
    if check_sameas_links and all_same_as:
        for u in sorted(all_same_as)[:25]:
            res = _check_url_live(u)
            sameas_checks.append(res)
            if not res["ok"]:
                warnings.append(f"Broken sameAs link: {u} ({res['note']})")

    if "CLOUDFLARE_HTML_NOT_CACHED" in traps_detected:
        next_actions.append("Add Cloudflare Cache Rules for public HTML pages (excluding /login, /admin, /api, and session cookies).")
    if "CLOUDFLARE_EMAIL_OBFUSCATION_404_TRAP" in traps_detected:
        next_actions.append("Turn off Cloudflare Scrape Shield -> Email Address Obfuscation and add Disallow: /cdn-cgi/ in robots.txt.")
    if "DISCONNECTED_PERSON_ENTITY_ID" in traps_detected:
        next_actions.append(f"Add canonical @id '{expected_person_id}' to JSON-LD on every site that is missing it.")

    return {
        "ok": True,
        "pages": pages,
        "origins": origins_checked,
        "same_as_checked": sameas_checks,
        "traps_detected": sorted(traps_detected),
        "warnings": warnings,
        "next_actions": next_actions,
    }


def check_phrase_collision(phrase: str) -> dict[str, Any]:
    clean = (phrase or "").strip()
    if len(clean) < 2:
        return {"ok": False, "error": "Provide a phrase of at least 2 characters."}

    quoted = f'"{clean}"'
    oa_count = 0
    oa_sample = []
    try:
        oa = http_get_json(
            "https://api.openalex.org/works?"
            + urllib.parse.urlencode({"search": quoted, "per-page": 5})
        )
        oa_count = int((oa.get("meta") or {}).get("count", 0))
        oa_sample = [
            {"title": w.get("title"), "year": w.get("publication_year"), "doi": w.get("doi")}
            for w in (oa.get("results") or [])
        ]
    except Exception:
        pass

    cr_count = 0
    try:
        cr = http_get_json(
            "https://api.crossref.org/works?"
            + urllib.parse.urlencode({"query.title": quoted, "rows": 3})
        )
        cr_count = int(((cr.get("message") or {}).get("total-results")) or 0)
    except Exception:
        pass

    wd_matches = []
    try:
        wd = http_get_json(
            "https://www.wikidata.org/w/api.php?"
            + urllib.parse.urlencode(
                {"action": "wbsearchentities", "search": clean, "language": "en", "format": "json", "limit": 5}
            )
        )
        wd_matches = [
            {"id": x.get("id"), "label": x.get("label"), "description": x.get("description") or ""}
            for x in (wd.get("search") or [])
        ]
    except Exception:
        pass

    wiki_count = 0
    wiki_titles = []
    try:
        wk = http_get_json(
            "https://en.wikipedia.org/w/api.php?"
            + urllib.parse.urlencode(
                {"action": "query", "list": "search", "srsearch": quoted, "format": "json", "srlimit": 5}
            )
        )
        wiki_count = int((((wk.get("query") or {}).get("searchinfo") or {}).get("totalhits")) or 0)
        wiki_titles = [x.get("title") for x in ((wk.get("query") or {}).get("search") or [])]
    except Exception:
        pass

    exact_wd = any((m.get("label") or "").lower() == clean.lower() for m in wd_matches)
    if exact_wd or oa_count >= 50 or wiki_count >= 25:
        risk = "high"
        advice = (
            f"HIGH collision risk for '{clean}' (OpenAlex exact matches: {oa_count}, Wikipedia hits: {wiki_count}, exact Wikidata entity: {exact_wd}). "
            "Consider coining a cleaner, uncontested synonym before minting DOIs or registering domains."
        )
    elif oa_count >= 5 or wiki_count >= 3 or len(wd_matches) > 0:
        risk = "moderate"
        advice = (
            f"MODERATE collision risk for '{clean}'. Inspect the existing hits; if they come from an unrelated discipline, "
            "either pair the phrase with a clear qualifier or pick a sharper term before publishing."
        )
    else:
        risk = "low"
        advice = (
            f"LOW collision risk for '{clean}' — clean namespace! Capture a zero-baseline in search/AI tools today, "
            "then publish one canonical page with <h1>{clean}</h1> and DefinedTerm + FAQPage JSON-LD."
        )

    return {
        "ok": True,
        "phrase": clean,
        "collision_risk": risk,
        "openalex_exact_works": oa_count,
        "openalex_sample": oa_sample,
        "crossref_title_matches": cr_count,
        "wikidata_matches": wd_matches,
        "wikipedia_exact_hits": wiki_count,
        "wikipedia_top_titles": wiki_titles,
        "advice": advice,
    }
