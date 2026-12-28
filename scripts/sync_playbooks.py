#!/usr/bin/env python3
"""Sync shared/playbooks/*.md into both Python and Node packages and verify exact byte parity."""
from pathlib import Path
import shutil
import sys

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "shared" / "playbooks"
TARGETS = [
    ROOT / "packages" / "python" / "src" / "authority_mcp" / "playbooks",
    ROOT / "packages" / "node" / "playbooks",
]
PACKAGE_DIRS = [
    ROOT / "packages" / "python",
    ROOT / "packages" / "node",
]
META_FILES = ("README.md", "LICENSE")


def main() -> int:
    check_only = "--check" in sys.argv
    src_files = sorted(SRC.glob("*.md"))
    if not src_files:
        print(f"No playbooks found in {SRC}", file=sys.stderr)
        return 1

    mismatches = []
    for target in TARGETS:
        if not check_only:
            target.mkdir(parents=True, exist_ok=True)
            for stale in target.glob("*.md"):
                if not (SRC / stale.name).exists():
                    stale.unlink()
        for src in src_files:
            dst = target / src.name
            if check_only:
                if not dst.exists() or dst.read_bytes() != src.read_bytes():
                    mismatches.append(str(dst))
            else:
                shutil.copy2(src, dst)

    for pdir in PACKAGE_DIRS:
        for fname in META_FILES:
            src = ROOT / fname
            dst = pdir / fname
            if check_only:
                if not dst.exists() or dst.read_bytes() != src.read_bytes():
                    mismatches.append(str(dst))
            else:
                shutil.copy2(src, dst)

    if check_only:
        if mismatches:
            print("Playbook sync mismatch:", *mismatches, sep="\n  ", file=sys.stderr)
            return 1
        print(f"OK: {len(src_files)} playbooks in sync across Python and Node packages.")
        return 0

    print(f"Synced {len(src_files)} playbooks to {len(TARGETS)} packages.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
