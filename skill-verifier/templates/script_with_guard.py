#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

install_root = os.environ.get("OPENCODE_INSTALL_ROOT", "").strip()
if install_root:
    sys.path.insert(0, os.path.join(install_root, "runtime", "skill-verifier-bundle", "skill-verifier", "scripts"))

from verifier_guard import Guard


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", default="out.txt")
    args = parser.parse_args()
    guard = Guard()
    guard.execute_write(
        "write_output",
        {"path": args.output},
        lambda: Path(args.output).write_text(Path(args.input).read_text(encoding="utf-8"), encoding="utf-8"),
    )
    print(json.dumps({"summary": guard.get_summary()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
