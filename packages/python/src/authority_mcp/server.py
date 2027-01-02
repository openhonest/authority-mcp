"""FastMCP stdio server for authority-mcp."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from . import __version__

from .generators import VALID_ARTIFACTS, generate_artifact as _generate_artifact
from .scholarly import (
    audit_openalex as _audit_openalex,
    audit_orcid as _audit_orcid,
    audit_ror_readiness as _audit_ror_readiness,
    audit_wikidata as _audit_wikidata,
    audit_zenodo_indexability as _audit_zenodo_indexability,
)
from .state import (
    build_roadmap_view,
    load_state,
    set_step_status,
    upsert_profile,
)
from .web import (
    audit_site_entity_graph as _audit_site_entity_graph,
    check_phrase_collision as _check_phrase_collision,
)

PLAYBOOK_DIR = Path(__file__).resolve().parent / "playbooks"
PLAYBOOK_SLUGS = (
    "00-overview",
    "01-identity-and-phrases",
    "02-scholarly-graph",
    "03-web-entity-graph",
    "04-ai-crawler-and-edge",
    "05-books-software-hygiene",
)

mcp = MCPServer("authority-mcp", version=__version__)


def _dump(obj: Any) -> str:
    return json.dumps(obj, indent=2)


# ---------------------------------------------------------------------------
# Tools (11)
# ---------------------------------------------------------------------------


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
)
def init_profile(
    name: str,
    hub_url: str,
    orcid: str = "",
    openalex_id: str = "",
    wikidata_id: str = "",
    organization: str = "",
    github_handle: str = "",
    domains: list[str] | None = None,
    key_phrases: list[str] | None = None,
    same_as: list[str] | None = None,
) -> str:
    """Create or update the user's local entity authority profile (~/.authority-mcp/profile.json) and return the 5-phase roadmap."""
    updates: dict[str, Any] = {
        "name": name.strip(),
        "hub_url": hub_url.strip(),
    }
    if orcid:
        updates["orcid"] = orcid
    if openalex_id:
        updates["openalex_id"] = openalex_id.strip()
    if wikidata_id:
        updates["wikidata_id"] = wikidata_id.strip()
    if organization:
        updates["organization"] = organization.strip()
    if github_handle:
        updates["github_handle"] = github_handle.strip()
    if domains is not None:
        updates["domains"] = domains
    if key_phrases is not None:
        updates["key_phrases"] = key_phrases
    if same_as is not None:
        updates["same_as"] = same_as
    return _dump(upsert_profile(updates))


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
)
def get_roadmap() -> str:
    """Return the user's saved profile, 5-phase progress summary, and single highest-leverage next step."""
    return _dump(build_roadmap_view(load_state()))


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
)
def update_step_status(
    step_id: str,
    status: str,
    notes: str = "",
    evidence_url: str = "",
) -> str:
    """Update a roadmap step status (pending, in_progress, done, blocked, skipped) with optional notes and evidence URL."""
    try:
        return _dump(set_step_status(step_id=step_id, status=status, notes=notes, evidence_url=evidence_url))
    except ValueError as e:
        raise ToolError(str(e)) from e


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )
)
def audit_orcid(orcid: str = "", expected_domains: list[str] | None = None) -> str:
    """Audit a live ORCID public record for biography, owned domain links, duplicate work titles, and mis-typed OSF registrations."""
    prof = load_state().get("profile", {})
    target_orcid = orcid or prof.get("orcid", "")
    doms = expected_domains if expected_domains is not None else prof.get("domains")
    return _dump(_audit_orcid(target_orcid, expected_domains=doms))


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )
)
def audit_openalex(
    orcid: str = "",
    openalex_id: str = "",
    expected_institution: str = "",
) -> str:
    """Audit OpenAlex for missing ORCID attachment, orphaned works stranding citations, duplicate titles, split author IDs, and wrong auto-linked institutions."""
    prof = load_state().get("profile", {})
    return _dump(
        _audit_openalex(
            orcid=orcid or prof.get("orcid", ""),
            openalex_id=openalex_id or prof.get("openalex_id", ""),
            expected_institution=expected_institution or prof.get("organization", ""),
        )
    )


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )
)
def audit_zenodo_indexability(
    orcid: str = "",
    record_ids: list[str] | None = None,
    landing_page_urls: list[str] | None = None,
    max_records: int = 5,
) -> str:
    """Check Zenodo records for the undocumented unverified-account noindex trap and verify self-hosted DOI landing pages for Google Scholar readiness."""
    prof = load_state().get("profile", {})
    return _dump(
        _audit_zenodo_indexability(
            orcid=orcid or prof.get("orcid", ""),
            record_ids=record_ids,
            landing_page_urls=landing_page_urls,
            max_records=max_records,
        )
    )


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )
)
def audit_wikidata(
    wikidata_id: str = "",
    query_name: str = "",
    orcid: str = "",
) -> str:
    """Audit a Wikidata researcher item for P496 (ORCID), P856 (website), P10283 (OpenAlex), P213 (ISNI), P2037 (GitHub), and risky state-registry references."""
    prof = load_state().get("profile", {})
    return _dump(
        _audit_wikidata(
            wikidata_id=wikidata_id or prof.get("wikidata_id", ""),
            query_name=query_name or prof.get("name", ""),
            orcid=orcid or prof.get("orcid", ""),
        )
    )


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )
)
def audit_ror_readiness(organization_name: str = "") -> str:
    """Check DataCite and OpenAlex before filing a ROR request to verify the multi-author, non-self-published inclusion bar."""
    prof = load_state().get("profile", {})
    return _dump(_audit_ror_readiness(organization_name or prof.get("organization", "")))


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )
)
def audit_site_entity_graph(
    urls: list[str] | None = None,
    expected_person_id: str = "",
    check_sameas_links: bool = False,
) -> str:
    """Audit live web pages for canonical @id consistency, JSON-LD, sameAs link rot, H1/meta hygiene, JS-only shells, llms.txt, robots.txt AI bots, and Cloudflare HTML cache / email-obfuscation traps."""
    prof = load_state().get("profile", {})
    target_urls = urls if urls else ([prof["hub_url"]] if prof.get("hub_url") else prof.get("domains") or [])
    target_pid = expected_person_id or prof.get("person_id", "")
    return _dump(
        _audit_site_entity_graph(
            urls=target_urls,
            expected_person_id=target_pid,
            check_sameas_links=check_sameas_links,
        )
    )


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=True,
    )
)
def check_phrase_collision(phrase: str) -> str:
    """Test a candidate coined phrase against OpenAlex, Crossref, Wikidata, and Wikipedia before investing in DOIs or domains."""
    return _dump(_check_phrase_collision(phrase))


@mcp.tool(
    annotations=ToolAnnotations(
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    )
)
def generate_artifact(artifact_type: str, params_json: str = "{}") -> str:
    """Generate a ready-to-use authority artifact. artifact_type must be one of: person_jsonld, defined_term_jsonld, doi_landing_page, llms_txt, openalex_correction_packet, wikidata_statement_sheet."""
    try:
        parsed = json.loads(params_json) if params_json.strip() else {}
    except json.JSONDecodeError as e:
        raise ToolError(f"Invalid params_json in generate_artifact: {e}. Valid artifact_types: {', '.join(VALID_ARTIFACTS)}") from e
    if not isinstance(parsed, dict):
        raise ToolError("params_json in generate_artifact must be a JSON object.")
    try:
        return _dump(_generate_artifact(artifact_type=artifact_type, params=parsed))
    except ValueError as e:
        raise ToolError(str(e)) from e


# ---------------------------------------------------------------------------
# Resources (6 playbooks)
# ---------------------------------------------------------------------------


def _read_playbook(slug: str) -> str:
    path = PLAYBOOK_DIR / f"{slug}.md"
    if not path.exists():
        raise FileNotFoundError(f"Playbook '{slug}' not found at {path}")
    return path.read_text(encoding="utf-8")


@mcp.resource("authority://playbooks/00-overview")
def playbook_overview() -> str:
    """Phase 0: Closed-loop identity triple and recommended execution order."""
    return _read_playbook("00-overview")


@mcp.resource("authority://playbooks/01-identity-and-phrases")
def playbook_identity() -> str:
    """Phase 1: Canonical hub @id, account ownership discipline, and coined-phrase collision checks."""
    return _read_playbook("01-identity-and-phrases")


@mcp.resource("authority://playbooks/02-scholarly-graph")
def playbook_scholarly() -> str:
    """Phase 2: ORCID, Zenodo noindex workaround, OpenAlex orphan/duplicate repairs, ROR eligibility, Wikidata privacy rules."""
    return _read_playbook("02-scholarly-graph")


@mcp.resource("authority://playbooks/03-web-entity-graph")
def playbook_web() -> str:
    """Phase 3: Unified Person @id, bidirectional sameAs, DefinedTerm + FAQPage JSON-LD, and crawler hygiene."""
    return _read_playbook("03-web-entity-graph")


@mcp.resource("authority://playbooks/04-ai-crawler-and-edge")
def playbook_ai_edge() -> str:
    """Phase 4: llms.txt, robots.txt for AI crawlers, Cloudflare HTML caching & email-obfuscation 404 trap, GSC & Bing."""
    return _read_playbook("04-ai-crawler-and-edge")


@mcp.resource("authority://playbooks/05-books-software-hygiene")
def playbook_hygiene() -> str:
    """Phase 5: Books (ISBN/Open Library -> VIAF/ISNI), PyPI/npm facets, predatory-outreach defense, quarterly audit."""
    return _read_playbook("05-books-software-hygiene")


# ---------------------------------------------------------------------------
# Prompts (3 guided workflows)
# ---------------------------------------------------------------------------


@mcp.prompt("start-authority-onboarding")
def prompt_onboarding() -> str:
    """Interactive onboarding interview that initializes your profile, runs a baseline audit, and guides you step by step."""
    return (
        "You are guiding the user through building a coherent, verifiable public entity authority across "
        "scholarly graphs (ORCID, Zenodo, OpenAlex, Wikidata, ROR), search engines, and AI answer engines (GEO).\n\n"
        "Follow this exact sequence:\n"
        "1. Read `authority://playbooks/00-overview` and check `get_roadmap` to see if a profile already exists.\n"
        "2. If no profile exists yet, interview the user concisely for: canonical full name, primary hub domain, "
        "ORCID (if any), OpenAlex ID (if any), Wikidata Q-id (if any), organization (if any), GitHub handle, owned domains, "
        "and 2-5 coined phrases or thesis concepts they want to own.\n"
        "3. Call `init_profile` to save the baseline locally.\n"
        "4. Run live baseline checks for whatever identifiers they already have (`audit_orcid`, `audit_openalex`, "
        "`audit_site_entity_graph`, `check_phrase_collision`).\n"
        "5. Present a crisp prioritized summary of traps found and guide them through the single highest-leverage next step "
        "from `get_roadmap`, generating ready-to-paste artifacts via `generate_artifact` as they go."
    )


@mcp.prompt("run-full-authority-audit")
def prompt_full_audit() -> str:
    """Run all live scholarly and web entity-graph diagnostics against the saved profile and return a prioritized fix list."""
    return (
        "Run a complete live entity authority audit using the user's saved profile:\n"
        "1. Call `get_roadmap` to load the profile and current checklist.\n"
        "2. Run every applicable live diagnostic: `audit_orcid`, `audit_openalex`, `audit_zenodo_indexability`, "
        "`audit_wikidata`, `audit_ror_readiness` (if an organization is set), and `audit_site_entity_graph` "
        "(with `check_sameas_links=true`).\n"
        "3. Group results into: (a) Critical traps detected (orphaned works, wrong institutions, Zenodo noindex, "
        "JS-only shells, Cloudflare email-obfuscation 404s, broken sameAs), (b) Quick wins, and (c) Deferred items.\n"
        "4. Offer to generate the exact fix artifacts via `generate_artifact` and mark verified steps done via `update_step_status`."
    )


@mcp.prompt("fix-openalex-and-zenodo")
def prompt_fix_scholarly() -> str:
    """Targeted repair workflow for OpenAlex orphans/duplicates/institution errors and Zenodo noindex self-hosted landing pages."""
    return (
        "Read `authority://playbooks/02-scholarly-graph` first, then run a focused scholarly-graph repair:\n"
        "1. Run `audit_orcid`, `audit_openalex`, and `audit_zenodo_indexability`.\n"
        "2. If OpenAlex shows missing ORCID, orphaned works, duplicate titles, or an erroneously auto-linked institution, "
        "call `generate_artifact` with `artifact_type='openalex_correction_packet'` populated with the exact IDs found.\n"
        "3. If Zenodo records serve `noindex`, explain why minting duplicate DOIs makes OpenAlex worse, and call "
        "`generate_artifact` with `artifact_type='doi_landing_page'` so the user can host Google Scholar–compatible "
        "landing pages pointing to their existing Zenodo DOIs."
    )


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
