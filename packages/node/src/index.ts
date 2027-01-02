#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { z } from "zod";

import { generateArtifact, VALID_ARTIFACTS } from "./generators.js";
import {
  auditOpenAlex,
  auditOrcid,
  auditRorReadiness,
  auditWikidata,
  auditZenodoIndexability,
} from "./scholarly.js";
import { buildRoadmapView, loadState, setStepStatus, upsertProfile } from "./state.js";
import { auditSiteEntityGraph, checkPhraseCollision } from "./web.js";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PLAYBOOK_DIR = path.resolve(__dirname, "..", "playbooks");

const PLAYBOOKS: Array<{ slug: string; title: string; description: string }> = [
  { slug: "00-overview", title: "Phase 0: Overview", description: "Closed-loop identity triple and recommended execution order." },
  { slug: "01-identity-and-phrases", title: "Phase 1: Identity & Phrases", description: "Canonical hub @id, account ownership discipline, and coined-phrase collision checks." },
  { slug: "02-scholarly-graph", title: "Phase 2: Scholarly Graph", description: "ORCID, Zenodo noindex workaround, OpenAlex orphan/duplicate repairs, ROR eligibility, Wikidata privacy rules." },
  { slug: "03-web-entity-graph", title: "Phase 3: Web Entity Graph", description: "Unified Person @id, bidirectional sameAs, DefinedTerm + FAQPage JSON-LD, and crawler hygiene." },
  { slug: "04-ai-crawler-and-edge", title: "Phase 4: AI & Edge", description: "llms.txt, robots.txt for AI crawlers, Cloudflare HTML caching & email-obfuscation 404 trap, GSC & Bing." },
  { slug: "05-books-software-hygiene", title: "Phase 5: Books, Software & Hygiene", description: "Books (ISBN/Open Library -> VIAF/ISNI), PyPI/npm facets, predatory-outreach defense, quarterly audit." },
];

const server = new McpServer({
  name: "authority-mcp",
  version: "0.1.1",
});

function textResult(obj: any) {
  return { content: [{ type: "text" as const, text: JSON.stringify(obj, null, 2) }] };
}

function errorResult(msg: string) {
  return { isError: true, content: [{ type: "text" as const, text: msg }] };
}

// ---------------------------------------------------------------------------
// Tools (11 — exact parity with Python server, explicit 4-hint annotations)
// ---------------------------------------------------------------------------

server.registerTool(
  "init_profile",
  {
    description: "Create or update the user's local entity authority profile (~/.authority-mcp/profile.json) and return the 5-phase roadmap.",
    inputSchema: {
      name: z.string(),
      hub_url: z.string(),
      orcid: z.string().optional(),
      openalex_id: z.string().optional(),
      wikidata_id: z.string().optional(),
      organization: z.string().optional(),
      github_handle: z.string().optional(),
      domains: z.array(z.string()).optional(),
      key_phrases: z.array(z.string()).optional(),
      same_as: z.array(z.string()).optional(),
    },
    annotations: {
      readOnlyHint: false,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: false,
    },
  },
  async (args) => {
    const updates: Record<string, any> = {
      name: args.name.trim(),
      hub_url: args.hub_url.trim(),
    };
    if (args.orcid) updates.orcid = args.orcid;
    if (args.openalex_id) updates.openalex_id = args.openalex_id.trim();
    if (args.wikidata_id) updates.wikidata_id = args.wikidata_id.trim();
    if (args.organization) updates.organization = args.organization.trim();
    if (args.github_handle) updates.github_handle = args.github_handle.trim();
    if (args.domains !== undefined) updates.domains = args.domains;
    if (args.key_phrases !== undefined) updates.key_phrases = args.key_phrases;
    if (args.same_as !== undefined) updates.same_as = args.same_as;
    return textResult(upsertProfile(updates));
  }
);

server.registerTool(
  "get_roadmap",
  {
    description: "Return the user's saved profile, 5-phase progress summary, and single highest-leverage next step.",
    inputSchema: {},
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: false,
    },
  },
  async () => textResult(buildRoadmapView(loadState()))
);

server.registerTool(
  "update_step_status",
  {
    description: "Update a roadmap step status (pending, in_progress, done, blocked, skipped) with optional notes and evidence URL.",
    inputSchema: {
      step_id: z.string(),
      status: z.string(),
      notes: z.string().optional(),
      evidence_url: z.string().optional(),
    },
    annotations: {
      readOnlyHint: false,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: false,
    },
  },
  async (args) => {
    try {
      return textResult(setStepStatus(args.step_id, args.status, args.notes || "", args.evidence_url || ""));
    } catch (e: any) {
      return errorResult(e?.message || String(e));
    }
  }
);

server.registerTool(
  "audit_orcid",
  {
    description: "Audit a live ORCID public record for biography, owned domain links, duplicate work titles, and mis-typed OSF registrations.",
    inputSchema: {
      orcid: z.string().optional(),
      expected_domains: z.array(z.string()).optional(),
    },
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: true,
    },
  },
  async (args) => {
    const prof = loadState().profile || {};
    return textResult(await auditOrcid(args.orcid || prof.orcid || "", args.expected_domains ?? prof.domains));
  }
);

server.registerTool(
  "audit_openalex",
  {
    description: "Audit OpenAlex for missing ORCID attachment, orphaned works stranding citations, duplicate titles, split author IDs, and wrong auto-linked institutions.",
    inputSchema: {
      orcid: z.string().optional(),
      openalex_id: z.string().optional(),
      expected_institution: z.string().optional(),
    },
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: true,
    },
  },
  async (args) => {
    const prof = loadState().profile || {};
    return textResult(
      await auditOpenAlex(
        args.orcid || prof.orcid || "",
        args.openalex_id || prof.openalex_id || "",
        args.expected_institution || prof.organization || ""
      )
    );
  }
);

server.registerTool(
  "audit_zenodo_indexability",
  {
    description: "Check Zenodo records for the undocumented unverified-account noindex trap and verify self-hosted DOI landing pages for Google Scholar readiness.",
    inputSchema: {
      orcid: z.string().optional(),
      record_ids: z.array(z.string()).optional(),
      landing_page_urls: z.array(z.string()).optional(),
      max_records: z.number().int().optional(),
    },
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: true,
    },
  },
  async (args) => {
    const prof = loadState().profile || {};
    return textResult(
      await auditZenodoIndexability(
        args.orcid || prof.orcid || "",
        args.record_ids,
        args.landing_page_urls,
        args.max_records ?? 5
      )
    );
  }
);

server.registerTool(
  "audit_wikidata",
  {
    description: "Audit a Wikidata researcher item for P496 (ORCID), P856 (website), P10283 (OpenAlex), P213 (ISNI), P2037 (GitHub), and risky state-registry references.",
    inputSchema: {
      wikidata_id: z.string().optional(),
      query_name: z.string().optional(),
      orcid: z.string().optional(),
    },
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: true,
    },
  },
  async (args) => {
    const prof = loadState().profile || {};
    return textResult(
      await auditWikidata(
        args.wikidata_id || prof.wikidata_id || "",
        args.query_name || prof.name || "",
        args.orcid || prof.orcid || ""
      )
    );
  }
);

server.registerTool(
  "audit_ror_readiness",
  {
    description: "Check DataCite and OpenAlex before filing a ROR request to verify the multi-author, non-self-published inclusion bar.",
    inputSchema: {
      organization_name: z.string().optional(),
    },
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: true,
    },
  },
  async (args) => {
    const prof = loadState().profile || {};
    return textResult(await auditRorReadiness(args.organization_name || prof.organization || ""));
  }
);

server.registerTool(
  "audit_site_entity_graph",
  {
    description: "Audit live web pages for canonical @id consistency, JSON-LD, sameAs link rot, H1/meta hygiene, JS-only shells, llms.txt, robots.txt AI bots, and Cloudflare HTML cache / email-obfuscation traps.",
    inputSchema: {
      urls: z.array(z.string()).optional(),
      expected_person_id: z.string().optional(),
      check_sameas_links: z.boolean().optional(),
    },
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: true,
    },
  },
  async (args) => {
    const prof = loadState().profile || {};
    const targetUrls = args.urls && args.urls.length ? args.urls : prof.hub_url ? [prof.hub_url] : prof.domains || [];
    return textResult(
      await auditSiteEntityGraph(
        targetUrls,
        args.expected_person_id || prof.person_id || "",
        Boolean(args.check_sameas_links)
      )
    );
  }
);

server.registerTool(
  "check_phrase_collision",
  {
    description: "Test a candidate coined phrase against OpenAlex, Crossref, Wikidata, and Wikipedia before investing in DOIs or domains.",
    inputSchema: {
      phrase: z.string(),
    },
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: true,
    },
  },
  async (args) => textResult(await checkPhraseCollision(args.phrase))
);

server.registerTool(
  "generate_artifact",
  {
    description: `Generate a ready-to-use authority artifact. artifact_type must be one of: ${VALID_ARTIFACTS.join(", ")}.`,
    inputSchema: {
      artifact_type: z.string(),
      params_json: z.string().optional(),
    },
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: false,
    },
  },
  async (args) => {
    let parsed: Record<string, any> = {};
    if (args.params_json && args.params_json.trim()) {
      try {
        const tmp = JSON.parse(args.params_json);
        if (!tmp || typeof tmp !== "object" || Array.isArray(tmp)) {
          return errorResult("params_json in generate_artifact must be a JSON object.");
        }
        parsed = tmp;
      } catch (e: any) {
        return errorResult(`Invalid params_json in generate_artifact: ${e?.message || e}. Valid artifact_types: ${VALID_ARTIFACTS.join(", ")}`);
      }
    }
    try {
      return textResult(generateArtifact(args.artifact_type, parsed));
    } catch (e: any) {
      return errorResult(e?.message || String(e));
    }
  }
);

// ---------------------------------------------------------------------------
// Resources (6 playbooks)
// ---------------------------------------------------------------------------

for (const pb of PLAYBOOKS) {
  const uri = `authority://playbooks/${pb.slug}`;
  server.resource(pb.title, uri, { description: pb.description, mimeType: "text/markdown" }, async () => {
    const filePath = path.join(PLAYBOOK_DIR, `${pb.slug}.md`);
    const text = fs.readFileSync(filePath, "utf-8");
    return { contents: [{ uri, mimeType: "text/markdown", text }] };
  });
}

// ---------------------------------------------------------------------------
// Prompts (3 guided workflows)
// ---------------------------------------------------------------------------

server.prompt(
  "start-authority-onboarding",
  "Interactive onboarding interview that initializes your profile, runs a baseline audit, and guides you step by step.",
  () => ({
    messages: [
      {
        role: "user",
        content: {
          type: "text",
          text:
            "You are guiding the user through building a coherent, verifiable public entity authority across " +
            "scholarly graphs (ORCID, Zenodo, OpenAlex, Wikidata, ROR), search engines, and AI answer engines (GEO).\n\n" +
            "Follow this exact sequence:\n" +
            "1. Read `authority://playbooks/00-overview` and check `get_roadmap` to see if a profile already exists.\n" +
            "2. If no profile exists yet, interview the user concisely for: canonical full name, primary hub domain, " +
            "ORCID (if any), OpenAlex ID (if any), Wikidata Q-id (if any), organization (if any), GitHub handle, owned domains, " +
            "and 2-5 coined phrases or thesis concepts they want to own.\n" +
            "3. Call `init_profile` to save the baseline locally.\n" +
            "4. Run live baseline checks for whatever identifiers they already have (`audit_orcid`, `audit_openalex`, " +
            "`audit_site_entity_graph`, `check_phrase_collision`).\n" +
            "5. Present a crisp prioritized summary of traps found and guide them through the single highest-leverage next step " +
            "from `get_roadmap`, generating ready-to-paste artifacts via `generate_artifact` as they go.",
        },
      },
    ],
  })
);

server.prompt(
  "run-full-authority-audit",
  "Run all live scholarly and web entity-graph diagnostics against the saved profile and return a prioritized fix list.",
  () => ({
    messages: [
      {
        role: "user",
        content: {
          type: "text",
          text:
            "Run a complete live entity authority audit using the user's saved profile:\n" +
            "1. Call `get_roadmap` to load the profile and current checklist.\n" +
            "2. Run every applicable live diagnostic: `audit_orcid`, `audit_openalex`, `audit_zenodo_indexability`, " +
            "`audit_wikidata`, `audit_ror_readiness` (if an organization is set), and `audit_site_entity_graph` " +
            "(with `check_sameas_links=true`).\n" +
            "3. Group results into: (a) Critical traps detected (orphaned works, wrong institutions, Zenodo noindex, " +
            "JS-only shells, Cloudflare email-obfuscation 404s, broken sameAs), (b) Quick wins, and (c) Deferred items.\n" +
            "4. Offer to generate the exact fix artifacts via `generate_artifact` and mark verified steps done via `update_step_status`.",
        },
      },
    ],
  })
);

server.prompt(
  "fix-openalex-and-zenodo",
  "Targeted repair workflow for OpenAlex orphans/duplicates/institution errors and Zenodo noindex self-hosted landing pages.",
  () => ({
    messages: [
      {
        role: "user",
        content: {
          type: "text",
          text:
            "Read `authority://playbooks/02-scholarly-graph` first, then run a focused scholarly-graph repair:\n" +
            "1. Run `audit_orcid`, `audit_openalex`, and `audit_zenodo_indexability`.\n" +
            "2. If OpenAlex shows missing ORCID, orphaned works, duplicate titles, or an erroneously auto-linked institution, " +
            "call `generate_artifact` with `artifact_type='openalex_correction_packet'` populated with the exact IDs found.\n" +
            "3. If Zenodo records serve `noindex`, explain why minting duplicate DOIs makes OpenAlex worse, and call " +
            "`generate_artifact` with `artifact_type='doi_landing_page'` so the user can host Google Scholar–compatible " +
            "landing pages pointing to their existing Zenodo DOIs.",
        },
      },
    ],
  })
);

const transport = new StdioServerTransport();
await server.connect(transport);
