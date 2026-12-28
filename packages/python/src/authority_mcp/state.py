"""Local profile and 5-phase guided roadmap state stored in ~/.authority-mcp/profile.json."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
from typing import Any

VALID_STATUSES = ("pending", "in_progress", "done", "blocked", "skipped")

ROADMAP_STEPS: list[dict[str, str]] = [
    # Phase 1: Identity Baseline & Phrase Check
    {
        "id": "p1_identity_triple",
        "phase": "1",
        "phase_name": "Identity Baseline & Phrases",
        "title": "Lock canonical name, hub URL, and JSON-LD @id",
        "playbook": "authority://playbooks/01-identity-and-phrases",
        "recommended_tool": "init_profile",
        "why": "Every external registry and website must agree on one exact name, ORCID, and canonical @id.",
    },
    {
        "id": "p1_phrase_collisions",
        "phase": "1",
        "phase_name": "Identity Baseline & Phrases",
        "title": "Test coined concepts and thesis phrases for collisions",
        "playbook": "authority://playbooks/01-identity-and-phrases",
        "recommended_tool": "check_phrase_collision",
        "why": "Renaming a colliding term is free before minting DOIs or domains and expensive afterward.",
    },
    # Phase 2: Scholarly Graph Anchors
    {
        "id": "p2_orcid_buildout",
        "phase": "2",
        "phase_name": "Scholarly Graph Anchors",
        "title": "Build out ORCID (bio, all owned domains, clean work types & grouped DOIs)",
        "playbook": "authority://playbooks/02-scholarly-graph",
        "recommended_tool": "audit_orcid",
        "why": "ORCID is the free, central join key consumed by OpenAlex, DataCite, Crossref, and Wikidata.",
    },
    {
        "id": "p2_zenodo_landing_pages",
        "phase": "2",
        "phase_name": "Scholarly Graph Anchors",
        "title": "Check Zenodo deposits for noindex and publish self-hosted DOI landing pages",
        "playbook": "authority://playbooks/02-scholarly-graph",
        "recommended_tool": "audit_zenodo_indexability",
        "why": "Unverified Zenodo accounts serve noindex and Google Scholar never indexes Zenodo; self-hosted landing pages restore indexability without minting duplicate DOIs.",
    },
    {
        "id": "p2_openalex_repair",
        "phase": "2",
        "phase_name": "Scholarly Graph Anchors",
        "title": "Audit OpenAlex for missing ORCID, orphaned works, duplicates, and wrong institutions",
        "playbook": "authority://playbooks/02-scholarly-graph",
        "recommended_tool": "audit_openalex",
        "why": "Orphaned works strand citations invisibly and wrong institution links propagate into AI research tools.",
    },
    {
        "id": "p2_google_scholar",
        "phase": "2",
        "phase_name": "Scholarly Graph Anchors",
        "title": "Create or verify Google Scholar profile under a permanently owned personal account",
        "playbook": "authority://playbooks/02-scholarly-graph",
        "recommended_tool": "update_step_status",
        "why": "Avoid employer-controlled accounts and link co-authors plus indexed versions of your works.",
    },
    {
        "id": "p2_wikidata_item",
        "phase": "2",
        "phase_name": "Scholarly Graph Anchors",
        "title": "Create or audit Wikidata Q-item with privacy-safe references",
        "playbook": "authority://playbooks/02-scholarly-graph",
        "recommended_tool": "audit_wikidata",
        "why": "Wikidata anchors Google Knowledge Graph and LLM entity resolution; never cite state registry pages showing a home address.",
    },
    {
        "id": "p2_ror_check",
        "phase": "2",
        "phase_name": "Scholarly Graph Anchors",
        "title": "Verify ROR eligibility (if representing a research organization)",
        "playbook": "authority://playbooks/02-scholarly-graph",
        "recommended_tool": "audit_ror_readiness",
        "why": "ROR requires multiple distinct authors on non-self-published outputs (Zenodo/OSF do not count).",
    },
    # Phase 3: Web Entity Graph
    {
        "id": "p3_unified_person_id",
        "phase": "3",
        "phase_name": "Web Entity Graph",
        "title": "Wire unified canonical Person @id and bidirectional sameAs across all owned sites",
        "playbook": "authority://playbooks/03-web-entity-graph",
        "recommended_tool": "audit_site_entity_graph",
        "why": "Prevents search and AI engines from fragmenting your sites into disconnected Person nodes.",
    },
    {
        "id": "p3_defined_term_pages",
        "phase": "3",
        "phase_name": "Web Entity Graph",
        "title": "Publish canonical DefinedTerm + FAQPage pages for core thesis phrases",
        "playbook": "authority://playbooks/03-web-entity-graph",
        "recommended_tool": "generate_artifact",
        "why": "A repository README gives GitHub the citation; a canonical page with exact H1 and visible FAQ gives answer engines a quotable source on your domain.",
    },
    # Phase 4: AI Crawler Readiness & Edge
    {
        "id": "p4_llms_and_robots",
        "phase": "4",
        "phase_name": "AI & Search Readiness",
        "title": "Publish /llms.txt and verify /robots.txt permits AI crawlers",
        "playbook": "authority://playbooks/04-ai-crawler-and-edge",
        "recommended_tool": "audit_site_entity_graph",
        "why": "Makes canonical links and identifiers machine-discoverable and ensures answer engines can fetch every page.",
    },
    {
        "id": "p4_edge_and_cloudflare",
        "phase": "4",
        "phase_name": "AI & Search Readiness",
        "title": "Verify HTML edge caching (not DYNAMIC) and disable Cloudflare Email Obfuscation 404 trap",
        "playbook": "authority://playbooks/04-ai-crawler-and-edge",
        "recommended_tool": "audit_site_entity_graph",
        "why": "Eliminates slow-response crawler warnings and /cdn-cgi/l/email-protection 404 errors in Search Console.",
    },
    {
        "id": "p4_gsc_and_bing",
        "phase": "4",
        "phase_name": "AI & Search Readiness",
        "title": "Submit sitemaps and canonical URLs to Google Search Console and Bing Webmaster Tools",
        "playbook": "authority://playbooks/04-ai-crawler-and-edge",
        "recommended_tool": "update_step_status",
        "why": "Accelerates indexing across Google and the Bing-backed AI search ecosystem.",
    },
    # Phase 5: Books, Software & Ongoing Hygiene
    {
        "id": "p5_books_and_packages",
        "phase": "5",
        "phase_name": "Books, Software & Hygiene",
        "title": "Anchor books (ISBN + Open Library -> VIAF/ISNI) and software packages (PyPI/npm)",
        "playbook": "authority://playbooks/05-books-software-hygiene",
        "recommended_tool": "update_step_status",
        "why": "Creates authoritative cross-domain corroboration and a free path to ISNI via Open Library and VIAF.",
    },
    {
        "id": "p5_quarterly_hygiene",
        "phase": "5",
        "phase_name": "Books, Software & Hygiene",
        "title": "Run quarterly full audit (sameAs link rot, OpenAlex integrity, predatory-mail hygiene)",
        "playbook": "authority://playbooks/05-books-software-hygiene",
        "recommended_tool": "audit_site_entity_graph",
        "why": "Catches silent regressions like OpenAlex unlinking works, expired domains, or broken sameAs targets.",
    },
]

STEP_BY_ID: dict[str, dict[str, str]] = {s["id"]: s for s in ROADMAP_STEPS}


def profile_path() -> Path:
    base = Path(os.environ.get("AUTHORITY_MCP_HOME", str(Path.home() / ".authority-mcp")))
    return base / "profile.json"


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_state() -> dict[str, Any]:
    path = profile_path()
    if not path.exists():
        return {
            "version": 1,
            "profile": {},
            "steps": {s["id"]: {"status": "pending", "notes": "", "evidence_url": "", "updated_at": ""} for s in ROADMAP_STEPS},
            "updated_at": "",
        }
    data = json.loads(path.read_text(encoding="utf-8"))
    steps = data.setdefault("steps", {})
    for s in ROADMAP_STEPS:
        steps.setdefault(s["id"], {"status": "pending", "notes": "", "evidence_url": "", "updated_at": ""})
    return data


def save_state(state: dict[str, Any]) -> Path:
    path = profile_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    state["updated_at"] = _now_iso()
    path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    return path


def normalize_orcid(raw: str | None) -> str:
    if not raw:
        return ""
    cleaned = raw.strip().replace("https://orcid.org/", "").replace("http://orcid.org/", "").strip("/")
    return cleaned


def upsert_profile(updates: dict[str, Any]) -> dict[str, Any]:
    state = load_state()
    prof = state.setdefault("profile", {})
    for key, val in updates.items():
        if val is not None:
            if key == "orcid":
                prof[key] = normalize_orcid(str(val))
            elif key == "hub_url":
                prof[key] = str(val).strip().rstrip("/")
            else:
                prof[key] = val

    if prof.get("hub_url") and not prof.get("person_id"):
        prof["person_id"] = f"{prof['hub_url']}/#person"

    # Auto-mark p1_identity_triple if the core triple is filled
    if prof.get("name") and prof.get("hub_url") and state["steps"]["p1_identity_triple"]["status"] == "pending":
        state["steps"]["p1_identity_triple"] = {
            "status": "done",
            "notes": "Canonical name and hub_url initialized via init_profile.",
            "evidence_url": prof.get("hub_url", ""),
            "updated_at": _now_iso(),
        }

    saved_to = save_state(state)
    return build_roadmap_view(state, saved_to=str(saved_to))


def set_step_status(step_id: str, status: str, notes: str = "", evidence_url: str = "") -> dict[str, Any]:
    if step_id not in STEP_BY_ID:
        valid = ", ".join(STEP_BY_ID.keys())
        raise ValueError(f"Unknown step_id '{step_id}' in update_step_status. Expected one of: {valid}")
    if status not in VALID_STATUSES:
        raise ValueError(f"Invalid status '{status}' in update_step_status. Expected one of: {', '.join(VALID_STATUSES)}")

    state = load_state()
    state["steps"][step_id] = {
        "status": status,
        "notes": notes.strip(),
        "evidence_url": evidence_url.strip(),
        "updated_at": _now_iso(),
    }
    saved_to = save_state(state)
    return build_roadmap_view(state, saved_to=str(saved_to))


def build_roadmap_view(state: dict[str, Any], saved_to: str | None = None) -> dict[str, Any]:
    prof = state.get("profile", {})
    step_states = state.get("steps", {})
    items = []
    counts = {st: 0 for st in VALID_STATUSES}
    next_step = None

    for meta in ROADMAP_STEPS:
        st_obj = step_states.get(meta["id"], {"status": "pending", "notes": "", "evidence_url": "", "updated_at": ""})
        st = st_obj.get("status", "pending")
        if st in counts:
            counts[st] += 1
        entry = {
            **meta,
            "status": st,
            "notes": st_obj.get("notes", ""),
            "evidence_url": st_obj.get("evidence_url", ""),
            "updated_at": st_obj.get("updated_at", ""),
        }
        items.append(entry)
        if next_step is None and st in ("in_progress", "pending"):
            next_step = entry

    completed = counts["done"] + counts["skipped"]
    total = len(ROADMAP_STEPS)
    result: dict[str, Any] = {
        "profile": prof,
        "progress": {
            "completed": completed,
            "total": total,
            "percent": round((completed / total) * 100, 1) if total else 0.0,
            "counts": counts,
        },
        "next_recommended_step": next_step,
        "roadmap": items,
    }
    if saved_to:
        result["profile_path"] = saved_to
    return result
