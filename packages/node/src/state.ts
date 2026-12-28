import fs from "node:fs";
import os from "node:os";
import path from "node:path";

export const VALID_STATUSES = ["pending", "in_progress", "done", "blocked", "skipped"] as const;
export type StepStatus = (typeof VALID_STATUSES)[number];

export interface RoadmapStepMeta {
  id: string;
  phase: string;
  phase_name: string;
  title: string;
  playbook: string;
  recommended_tool: string;
  why: string;
}

export const ROADMAP_STEPS: RoadmapStepMeta[] = [
  {
    id: "p1_identity_triple",
    phase: "1",
    phase_name: "Identity Baseline & Phrases",
    title: "Lock canonical name, hub URL, and JSON-LD @id",
    playbook: "authority://playbooks/01-identity-and-phrases",
    recommended_tool: "init_profile",
    why: "Every external registry and website must agree on one exact name, ORCID, and canonical @id.",
  },
  {
    id: "p1_phrase_collisions",
    phase: "1",
    phase_name: "Identity Baseline & Phrases",
    title: "Test coined concepts and thesis phrases for collisions",
    playbook: "authority://playbooks/01-identity-and-phrases",
    recommended_tool: "check_phrase_collision",
    why: "Renaming a colliding term is free before minting DOIs or domains and expensive afterward.",
  },
  {
    id: "p2_orcid_buildout",
    phase: "2",
    phase_name: "Scholarly Graph Anchors",
    title: "Build out ORCID (bio, all owned domains, clean work types & grouped DOIs)",
    playbook: "authority://playbooks/02-scholarly-graph",
    recommended_tool: "audit_orcid",
    why: "ORCID is the free, central join key consumed by OpenAlex, DataCite, Crossref, and Wikidata.",
  },
  {
    id: "p2_zenodo_landing_pages",
    phase: "2",
    phase_name: "Scholarly Graph Anchors",
    title: "Check Zenodo deposits for noindex and publish self-hosted DOI landing pages",
    playbook: "authority://playbooks/02-scholarly-graph",
    recommended_tool: "audit_zenodo_indexability",
    why: "Unverified Zenodo accounts serve noindex and Google Scholar never indexes Zenodo; self-hosted landing pages restore indexability without minting duplicate DOIs.",
  },
  {
    id: "p2_openalex_repair",
    phase: "2",
    phase_name: "Scholarly Graph Anchors",
    title: "Audit OpenAlex for missing ORCID, orphaned works, duplicates, and wrong institutions",
    playbook: "authority://playbooks/02-scholarly-graph",
    recommended_tool: "audit_openalex",
    why: "Orphaned works strand citations invisibly and wrong institution links propagate into AI research tools.",
  },
  {
    id: "p2_google_scholar",
    phase: "2",
    phase_name: "Scholarly Graph Anchors",
    title: "Create or verify Google Scholar profile under a permanently owned personal account",
    playbook: "authority://playbooks/02-scholarly-graph",
    recommended_tool: "update_step_status",
    why: "Avoid employer-controlled accounts and link co-authors plus indexed versions of your works.",
  },
  {
    id: "p2_wikidata_item",
    phase: "2",
    phase_name: "Scholarly Graph Anchors",
    title: "Create or audit Wikidata Q-item with privacy-safe references",
    playbook: "authority://playbooks/02-scholarly-graph",
    recommended_tool: "audit_wikidata",
    why: "Wikidata anchors Google Knowledge Graph and LLM entity resolution; never cite state registry pages showing a home address.",
  },
  {
    id: "p2_ror_check",
    phase: "2",
    phase_name: "Scholarly Graph Anchors",
    title: "Verify ROR eligibility (if representing a research organization)",
    playbook: "authority://playbooks/02-scholarly-graph",
    recommended_tool: "audit_ror_readiness",
    why: "ROR requires multiple distinct authors on non-self-published outputs (Zenodo/OSF do not count).",
  },
  {
    id: "p3_unified_person_id",
    phase: "3",
    phase_name: "Web Entity Graph",
    title: "Wire unified canonical Person @id and bidirectional sameAs across all owned sites",
    playbook: "authority://playbooks/03-web-entity-graph",
    recommended_tool: "audit_site_entity_graph",
    why: "Prevents search and AI engines from fragmenting your sites into disconnected Person nodes.",
  },
  {
    id: "p3_defined_term_pages",
    phase: "3",
    phase_name: "Web Entity Graph",
    title: "Publish canonical DefinedTerm + FAQPage pages for core thesis phrases",
    playbook: "authority://playbooks/03-web-entity-graph",
    recommended_tool: "generate_artifact",
    why: "A repository README gives GitHub the citation; a canonical page with exact H1 and visible FAQ gives answer engines a quotable source on your domain.",
  },
  {
    id: "p4_llms_and_robots",
    phase: "4",
    phase_name: "AI & Search Readiness",
    title: "Publish /llms.txt and verify /robots.txt permits AI crawlers",
    playbook: "authority://playbooks/04-ai-crawler-and-edge",
    recommended_tool: "audit_site_entity_graph",
    why: "Makes canonical links and identifiers machine-discoverable and ensures answer engines can fetch every page.",
  },
  {
    id: "p4_edge_and_cloudflare",
    phase: "4",
    phase_name: "AI & Search Readiness",
    title: "Verify HTML edge caching (not DYNAMIC) and disable Cloudflare Email Obfuscation 404 trap",
    playbook: "authority://playbooks/04-ai-crawler-and-edge",
    recommended_tool: "audit_site_entity_graph",
    why: "Eliminates slow-response crawler warnings and /cdn-cgi/l/email-protection 404 errors in Search Console.",
  },
  {
    id: "p4_gsc_and_bing",
    phase: "4",
    phase_name: "AI & Search Readiness",
    title: "Submit sitemaps and canonical URLs to Google Search Console and Bing Webmaster Tools",
    playbook: "authority://playbooks/04-ai-crawler-and-edge",
    recommended_tool: "update_step_status",
    why: "Accelerates indexing across Google and the Bing-backed AI search ecosystem.",
  },
  {
    id: "p5_books_and_packages",
    phase: "5",
    phase_name: "Books, Software & Hygiene",
    title: "Anchor books (ISBN + Open Library -> VIAF/ISNI) and software packages (PyPI/npm)",
    playbook: "authority://playbooks/05-books-software-hygiene",
    recommended_tool: "update_step_status",
    why: "Creates authoritative cross-domain corroboration and a free path to ISNI via Open Library and VIAF.",
  },
  {
    id: "p5_quarterly_hygiene",
    phase: "5",
    phase_name: "Books, Software & Hygiene",
    title: "Run quarterly full audit (sameAs link rot, OpenAlex integrity, predatory-mail hygiene)",
    playbook: "authority://playbooks/05-books-software-hygiene",
    recommended_tool: "audit_site_entity_graph",
    why: "Catches silent regressions like OpenAlex unlinking works, expired domains, or broken sameAs targets.",
  },
];

const STEP_IDS = new Set(ROADMAP_STEPS.map((s) => s.id));

export interface StepState {
  status: StepStatus;
  notes: string;
  evidence_url: string;
  updated_at: string;
}

export interface StoredState {
  version: number;
  profile: Record<string, any>;
  steps: Record<string, StepState>;
  updated_at: string;
}

export function profilePath(): string {
  const base = process.env.AUTHORITY_MCP_HOME || path.join(os.homedir(), ".authority-mcp");
  return path.join(base, "profile.json");
}

function nowIso(): string {
  return new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
}

export function normalizeOrcid(raw?: string | null): string {
  if (!raw) return "";
  return raw
    .trim()
    .replace(/^https?:\/\/orcid\.org\//i, "")
    .replace(/\/+$/, "");
}

export function loadState(): StoredState {
  const p = profilePath();
  let data: StoredState;
  if (!fs.existsSync(p)) {
    data = { version: 1, profile: {}, steps: {}, updated_at: "" };
  } else {
    data = JSON.parse(fs.readFileSync(p, "utf-8"));
    data.profile = data.profile || {};
    data.steps = data.steps || {};
  }
  for (const s of ROADMAP_STEPS) {
    if (!data.steps[s.id]) {
      data.steps[s.id] = { status: "pending", notes: "", evidence_url: "", updated_at: "" };
    }
  }
  return data;
}

export function saveState(state: StoredState): string {
  const p = profilePath();
  fs.mkdirSync(path.dirname(p), { recursive: true });
  state.updated_at = nowIso();
  fs.writeFileSync(p, JSON.stringify(state, null, 2) + "\n", "utf-8");
  return p;
}

export function buildRoadmapView(state: StoredState, savedTo?: string) {
  const counts: Record<StepStatus, number> = {
    pending: 0,
    in_progress: 0,
    done: 0,
    blocked: 0,
    skipped: 0,
  };
  let nextStep: any = null;
  const roadmap = ROADMAP_STEPS.map((meta) => {
    const stObj = state.steps[meta.id] || { status: "pending" as StepStatus, notes: "", evidence_url: "", updated_at: "" };
    const st = VALID_STATUSES.includes(stObj.status) ? stObj.status : "pending";
    counts[st] += 1;
    const entry = {
      ...meta,
      status: st,
      notes: stObj.notes || "",
      evidence_url: stObj.evidence_url || "",
      updated_at: stObj.updated_at || "",
    };
    if (!nextStep && (st === "in_progress" || st === "pending")) {
      nextStep = entry;
    }
    return entry;
  });

  const completed = counts.done + counts.skipped;
  const total = ROADMAP_STEPS.length;
  const result: Record<string, any> = {
    profile: state.profile,
    progress: {
      completed,
      total,
      percent: total ? Math.round((completed / total) * 1000) / 10 : 0,
      counts,
    },
    next_recommended_step: nextStep,
    roadmap,
  };
  if (savedTo) result.profile_path = savedTo;
  return result;
}

export function upsertProfile(updates: Record<string, any>) {
  const state = loadState();
  for (const [key, val] of Object.entries(updates)) {
    if (val !== undefined && val !== null) {
      if (key === "orcid") {
        state.profile[key] = normalizeOrcid(String(val));
      } else if (key === "hub_url") {
        state.profile[key] = String(val).trim().replace(/\/+$/, "");
      } else {
        state.profile[key] = val;
      }
    }
  }
  if (state.profile.hub_url && !state.profile.person_id) {
    state.profile.person_id = `${state.profile.hub_url}/#person`;
  }
  if (state.profile.name && state.profile.hub_url && state.steps.p1_identity_triple.status === "pending") {
    state.steps.p1_identity_triple = {
      status: "done",
      notes: "Canonical name and hub_url initialized via init_profile.",
      evidence_url: state.profile.hub_url,
      updated_at: nowIso(),
    };
  }
  const saved = saveState(state);
  return buildRoadmapView(state, saved);
}

export function setStepStatus(stepId: string, status: string, notes = "", evidenceUrl = "") {
  if (!STEP_IDS.has(stepId)) {
    throw new Error(`Unknown step_id '${stepId}' in update_step_status. Expected one of: ${Array.from(STEP_IDS).join(", ")}`);
  }
  if (!VALID_STATUSES.includes(status as StepStatus)) {
    throw new Error(`Invalid status '${status}' in update_step_status. Expected one of: ${VALID_STATUSES.join(", ")}`);
  }
  const state = loadState();
  state.steps[stepId] = {
    status: status as StepStatus,
    notes: notes.trim(),
    evidence_url: evidenceUrl.trim(),
    updated_at: nowIso(),
  };
  const saved = saveState(state);
  return buildRoadmapView(state, saved);
}
