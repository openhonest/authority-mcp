#!/usr/bin/env python3
"""Cross-runtime MCP stdio JSON-RPC contract & live verification test for Python and Node servers."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent.parent

EXPECTED_TOOLS = sorted(
    [
        "init_profile",
        "get_roadmap",
        "update_step_status",
        "audit_orcid",
        "audit_openalex",
        "audit_zenodo_indexability",
        "audit_wikidata",
        "audit_ror_readiness",
        "audit_site_entity_graph",
        "check_phrase_collision",
        "generate_artifact",
    ]
)

EXPECTED_RESOURCES = sorted(
    [
        "authority://playbooks/00-overview",
        "authority://playbooks/01-identity-and-phrases",
        "authority://playbooks/02-scholarly-graph",
        "authority://playbooks/03-web-entity-graph",
        "authority://playbooks/04-ai-crawler-and-edge",
        "authority://playbooks/05-books-software-hygiene",
    ]
)

EXPECTED_PROMPTS = sorted(
    [
        "start-authority-onboarding",
        "run-full-authority-audit",
        "fix-openalex-and-zenodo",
    ]
)

ARTIFACT_TYPES = [
    "person_jsonld",
    "defined_term_jsonld",
    "doi_landing_page",
    "llms_txt",
    "openalex_correction_packet",
    "wikidata_statement_sheet",
]


class StdioMcpClient:
    def __init__(self, cmd: list[str], env: dict[str, str]):
        self.proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=env,
        )
        self._next_id = 1

    def request(self, method: str, params: dict | None = None) -> dict:
        rid = self._next_id
        self._next_id += 1
        msg = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            msg["params"] = params
        assert self.proc.stdin is not None and self.proc.stdout is not None
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()
        while True:
            line = self.proc.stdout.readline()
            if not line:
                err = self.proc.stderr.read() if self.proc.stderr else ""
                raise RuntimeError(f"Server closed stdout early on {method}. stderr:\n{err}")
            line = line.strip()
            if not line:
                continue
            resp = json.loads(line)
            if resp.get("id") == rid:
                return resp

    def notify(self, method: str, params: dict | None = None) -> None:
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(msg) + "\n")
        self.proc.stdin.flush()

    def call_tool(self, name: str, arguments: dict | None = None) -> tuple[bool, str]:
        resp = self.request("tools/call", {"name": name, "arguments": arguments or {}})
        if "error" in resp:
            return True, json.dumps(resp["error"])
        res = resp["result"]
        text = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        return bool(res.get("isError")), text

    def close(self) -> None:
        if self.proc.stdin:
            self.proc.stdin.close()
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()


def test_runtime(label: str, cmd: list[str], run_live: bool) -> dict:
    print(f"\n=== Testing {label}: {' '.join(cmd)} ===")
    with tempfile.TemporaryDirectory(prefix=f"authority-mcp-{label}-") as tmpdir:
        env = {**os.environ, "AUTHORITY_MCP_HOME": tmpdir}
        client = StdioMcpClient(cmd, env)
        try:
            init = client.request(
                "initialize",
                {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "contract-test", "version": "1.0.0"},
                },
            )
            assert "result" in init, f"{label}: initialize failed: {init}"
            client.notify("notifications/initialized")

            tools_resp = client.request("tools/list")
            tools_list = tools_resp["result"]["tools"]
            tool_names = sorted(t["name"] for t in tools_list)
            assert tool_names == EXPECTED_TOOLS, f"{label}: tool mismatch {tool_names} != {EXPECTED_TOOLS}"
            required_hints = ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint")
            annotations_map = {}
            for t in tools_list:
                ann = t.get("annotations") or {}
                for h in required_hints:
                    assert isinstance(ann.get(h), bool), f"{label}: tool {t['name']} missing boolean annotation {h}: {ann}"
                annotations_map[t["name"]] = {h: ann[h] for h in required_hints}
            print(f"  [PASS] 11 tools + all 4 explicit boolean annotations match contract")

            res_resp = client.request("resources/list")
            res_uris = sorted(r["uri"] for r in res_resp["result"]["resources"])
            assert res_uris == EXPECTED_RESOURCES, f"{label}: resource mismatch {res_uris} != {EXPECTED_RESOURCES}"
            playbooks = {}
            for uri in res_uris:
                rd = client.request("resources/read", {"uri": uri})
                txt = rd["result"]["contents"][0]["text"]
                assert len(txt) > 500, f"{label}: playbook {uri} unexpectedly short"
                playbooks[uri] = txt
            print(f"  [PASS] 6 playbook resources readable")

            pr_resp = client.request("prompts/list")
            pr_names = sorted(p["name"] for p in pr_resp["result"]["prompts"])
            assert pr_names == EXPECTED_PROMPTS, f"{label}: prompt mismatch {pr_names} != {EXPECTED_PROMPTS}"
            for pn in pr_names:
                pg = client.request("prompts/get", {"name": pn, "arguments": {}})
                assert pg["result"]["messages"], f"{label}: prompt {pn} empty"
            print(f"  [PASS] 3 guided prompts match contract")

            # Stateful profile + roadmap + step update
            is_err, raw = client.call_tool(
                "init_profile",
                {
                    "name": "Jane Doe",
                    "hub_url": "https://example.org",
                    "orcid": "https://orcid.org/0009-0002-8865-6583",
                    "openalex_id": "A5120961559",
                    "wikidata_id": "Q140256458",
                    "organization": "Open Honest Foundation",
                    "github_handle": "openhonest",
                    "domains": ["example.org", "openhonest.org"],
                    "key_phrases": ["Discredence bias", "Finite Testability"],
                },
            )
            assert not is_err, f"{label}: init_profile error: {raw}"
            prof_view = json.loads(raw)
            assert prof_view["profile"]["person_id"] == "https://example.org/#person"
            assert prof_view["profile"]["orcid"] == "0009-0002-8865-6583"
            assert prof_view["progress"]["completed"] == 1
            assert prof_view["next_recommended_step"]["id"] == "p1_phrase_collisions"

            is_err, raw = client.call_tool(
                "update_step_status",
                {"step_id": "p1_phrase_collisions", "status": "done", "notes": "Checked collisions"},
            )
            assert not is_err, f"{label}: update_step_status error: {raw}"
            upd = json.loads(raw)
            assert upd["progress"]["completed"] == 2
            assert upd["next_recommended_step"]["id"] == "p2_orcid_buildout"

            # Verbose failure on unknown step_id (no silent fallback)
            is_err, raw = client.call_tool("update_step_status", {"step_id": "nonexistent_step", "status": "done"})
            assert is_err and "nonexistent_step" in raw, f"{label}: expected verbose error for invalid step_id, got {is_err} / {raw}"
            print(f"  [PASS] Stateful profile, roadmap progression, and invalid-step refusal")

            # All 6 artifact generators + invalid artifact refusal
            for atype in ARTIFACT_TYPES:
                is_err, raw = client.call_tool("generate_artifact", {"artifact_type": atype, "params_json": "{}"})
                assert not is_err, f"{label}: generate_artifact({atype}) failed: {raw}"
                art = json.loads(raw)
                assert art["ok"] is True and len(art["content"]) > 80
            is_err, raw = client.call_tool("generate_artifact", {"artifact_type": "bogus_type", "params_json": "{}"})
            assert is_err and "bogus_type" in raw, f"{label}: expected verbose error for bogus artifact_type"
            print(f"  [PASS] All 6 artifact generators + verbose error on unknown type")

            live_summary = {}
            if run_live:
                # Live ORCID
                is_err, raw = client.call_tool("audit_orcid", {"orcid": "0009-0002-8865-6583", "expected_domains": ["openhonest.org"]})
                assert not is_err
                orcid_res = json.loads(raw)
                assert orcid_res["ok"] is True and orcid_res["work_groups_count"] >= 10

                # Live OpenAlex
                is_err, raw = client.call_tool("audit_openalex", {"orcid": "0009-0002-8865-6583", "openalex_id": "A5120961559"})
                assert not is_err
                oa_res = json.loads(raw)
                assert oa_res["ok"] is True and oa_res["author"]["id"] == "A5120961559"

                # Live Wikidata
                is_err, raw = client.call_tool("audit_wikidata", {"wikidata_id": "Q140256458", "orcid": "0009-0002-8865-6583"})
                assert not is_err
                wd_res = json.loads(raw)
                assert wd_res["ok"] is True and wd_res["found"] is True and "0009-0002-8865-6583" in wd_res["properties"]["P496_orcid"]

                # Live ROR readiness
                is_err, raw = client.call_tool("audit_ror_readiness", {"organization_name": "Open Honest Foundation"})
                assert not is_err
                ror_res = json.loads(raw)
                assert ror_res["ok"] is True and ror_res["eligible_now"] is False

                # Live site entity graph
                is_err, raw = client.call_tool(
                    "audit_site_entity_graph",
                    {"urls": ["https://openhonest.org/"], "expected_person_id": "https://adamzacharywasserman.com/#person"},
                )
                assert not is_err
                site_res = json.loads(raw)
                assert site_res["ok"] is True and site_res["pages"][0]["http_status"] == 200
                assert site_res["pages"][0]["has_expected_person_id"] is True

                # Live phrase collision: high ("discount bias") vs low ("discredence bias")
                _, raw_hi = client.call_tool("check_phrase_collision", {"phrase": "discount bias"})
                _, raw_lo = client.call_tool("check_phrase_collision", {"phrase": "discredence bias"})
                hi = json.loads(raw_hi)
                lo = json.loads(raw_lo)
                assert hi["ok"] and lo["ok"]
                assert lo["collision_risk"] == "low"
                assert hi["openalex_exact_works"] > lo["openalex_exact_works"]

                live_summary = {
                    "orcid_works": orcid_res["work_groups_count"],
                    "openalex_orphans": len(oa_res["orphaned_works"]),
                    "wikidata_found": wd_res["found"],
                    "ror_eligible": ror_res["eligible_now"],
                    "site_has_person_id": site_res["pages"][0]["has_expected_person_id"],
                    "phrase_high_risk": hi["collision_risk"],
                    "phrase_low_risk": lo["collision_risk"],
                }
                print(f"  [PASS] Live public API checks: {live_summary}")

            return {"playbooks": playbooks, "annotations": annotations_map, "live": live_summary}
        finally:
            client.close()


def main() -> int:
    run_live = "--offline" not in sys.argv
    subprocess.run([sys.executable, str(ROOT / "scripts" / "sync_playbooks.py"), "--check"], check=True)

    py_out = test_runtime("python", ["uv", "run", "--project", str(ROOT / "packages" / "python"), "authority-mcp"], run_live)
    node_out = test_runtime("node", ["node", str(ROOT / "packages" / "node" / "dist" / "index.js")], run_live)

    assert py_out["playbooks"] == node_out["playbooks"], "Playbook content diverged between Python and Node!"
    assert py_out["annotations"] == node_out["annotations"], (
        f"Tool annotations diverged between Python and Node: py={py_out['annotations']} vs node={node_out['annotations']}"
    )
    if run_live:
        assert py_out["live"] == node_out["live"], f"Live verdict parity mismatch: py={py_out['live']} vs node={node_out['live']}"

    print("\nALL CROSS-RUNTIME CONTRACT & LIVE PARITY TESTS PASSED!")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
