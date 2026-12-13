#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "SKILL.md"
VERSION_RE = re.compile(r"(?m)^(  version:\s*)(\d+\.\d+\.\d+)\s*$")


def read_version(path: Path) -> str:
    match = VERSION_RE.search(path.read_text(encoding="utf-8"))
    if not match:
        raise SystemExit(f"[FAIL] missing metadata.version in {path}")
    return match.group(2)


def write_version(path: Path, value: str) -> None:
    text = path.read_text(encoding="utf-8")
    updated, count = VERSION_RE.subn(lambda match: match.group(1) + value, text, count=1)
    if count != 1:
        raise SystemExit(f"[FAIL] cannot update metadata.version in {path}")
    path.write_text(updated, encoding="utf-8")


def bump(value: str) -> str:
    major, minor, patch = (int(part) for part in value.split("."))
    return f"{major}.{minor}.{patch + 1}"


def main() -> int:
    parser = argparse.ArgumentParser(description="校验或递增元技能版本")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="校验 metadata.version 存在且格式正确")
    group.add_argument("--bump", action="store_true", help="metadata.version patch +1")
    args = parser.parse_args()

    version = read_version(SKILL)
    if args.check:
        print(f"[OK] skill-verifier version {version}")
        return 0
    updated = bump(version)
    write_version(SKILL, updated)
    print(f"[OK] skill-verifier version {version} -> {updated}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
