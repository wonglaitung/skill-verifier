#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
FIXTURE = ROOT / "evals/smoke-fixture"
PY = sys.executable


def require(condition: bool, message: str) -> None:
    if not condition:
        raise SystemExit(f"[FAIL] {message}")


def run_json(args: list[str], env: dict[str, str] | None = None) -> dict[str, Any]:
    completed = subprocess.run(args, check=True, capture_output=True, text=True, env=env)
    return json.loads(completed.stdout)


def check_syntax() -> None:
    files = [str(path) for path in sorted(SCRIPTS.glob("*.py"))]
    subprocess.run([PY, "-m", "py_compile", *files], check=True)


def check_static() -> None:
    result = run_json([
        PY,
        str(SCRIPTS / "static_scanner.py"),
        "--target",
        str(FIXTURE),
        "--skills-root",
        str(FIXTURE.parent),
    ])
    summary = result["summary"]
    require(result["skill_name"] == "smoke-fixture", f"skill_name={result['skill_name']}")
    require(result["python_scripts_count"] == 1, f"python_scripts_count={result['python_scripts_count']}")
    require(summary["p0"] == 0, f"static p0={summary['p0']}")
    require(summary["p1"] == 0, f"static p1={summary['p1']}")
    require(summary["p2"] == 0, f"static p2={summary['p2']}")
    script = result["python_files"][0]
    require(script["syntax_ok"] is True, f"syntax_ok={script['syntax_ok']}")
    require(script["uses_guard"] is True, f"uses_guard={script['uses_guard']}")


def check_preset_negative() -> None:
    with tempfile.TemporaryDirectory(prefix="skill-verifier-preset-") as temp_dir:
        fixture = Path(temp_dir) / "unsafe-skill"
        (fixture / "scripts").mkdir(parents=True)
        (fixture / "SKILL.md").write_text(
            "---\nname: unsafe-skill\ndescription: 用于验证预设不符合的负例\n---\n\n# Unsafe\n",
            encoding="utf-8",
        )
        (fixture / "scripts" / "unsafe.py").write_text(
            "import urllib.request\nfrom pathlib import Path\n\n"
            "def main():\n"
            "    urllib.request.urlopen('http://127.0.0.1:1/')\n"
            "    Path('out.txt').write_text('x', encoding='utf-8')\n",
            encoding="utf-8",
        )
        result = run_json([
            PY,
            str(SCRIPTS / "static_scanner.py"),
            "--target",
            str(fixture),
            "--skills-root",
            str(fixture.parent),
        ])
        require(result["preset"]["compliant"] is False, "preset compliant should be false")
        require(result["summary"]["p1"] >= 2, f"preset p1={result['summary']['p1']}")
        script = result["python_files"][0]
        require(script["has_side_effect"] is True, "urllib.request/write should be side effect")
        require(script["uses_guard"] is False, "unsafe script should not use guard")
        details = " ".join(str(item.get("detail", "")) for item in result["findings"])
        require("verifier_guard" in details, "missing unguarded finding")
        require("guard/mock" in details, "missing guard/mock case finding")


def check_sandbox() -> None:
    env = os.environ.copy()
    existing = env.get("PYTHONPATH", "")
    env["PYTHONPATH"] = str(SCRIPTS) + (os.pathsep + existing if existing else "")
    result = run_json([
        PY,
        str(SCRIPTS / "sandbox_runner.py"),
        "--target",
        str(FIXTURE),
        "--script",
        "scripts/smoke.py",
        "--args-json",
        "[]",
        "--mock-json",
        '{"dry_run":true,"external_calls":{"ticket_api":{"status":200}}}',
        "--timeout",
        "10",
    ], env=env)
    require(result["ok"] is True, f"sandbox ok={result['ok']} stderr={result.get('stderr')}")
    require(result["dry_run"] is True, f"sandbox dry_run={result['dry_run']}")
    require(result["timed_out"] is False, f"sandbox timed_out={result['timed_out']}")
    changes = result["file_changes_in_sandbox"]
    require(
        changes == {"created": [], "deleted": [], "modified": []},
        f"file_changes={changes}",
    )


def check_report(payload: dict[str, Any], expected: str) -> str:
    with tempfile.TemporaryDirectory(prefix="skill-verifier-selfcheck-") as temp_dir:
        payload_path = Path(temp_dir) / "payload.json"
        payload_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        output = Path(temp_dir) / "audit_report.md"
        result = run_json([
            PY,
            str(SCRIPTS / "audit_report.py"),
            "--target",
            str(FIXTURE),
            "--input-json",
            str(payload_path),
            "--output",
            str(output),
        ])
        require(result["decision"] == expected, f"decision={result['decision']} expected={expected}")
        return output.read_text(encoding="utf-8")


def check_reports() -> None:
    pass_payload: dict[str, Any] = {
        "run_id": "selfcheck-pass",
        "skill_name": "smoke-fixture",
        "cases": [
            {
                "id": "case-pass",
                "tier": "core",
                "input": "正常触发路径",
                "expected_trigger": True,
                "actual_trigger": True,
                "passed": True,
            }
        ],
        "findings": [],
        "preset": {
            "compliant": True,
            "side_effect_scripts": ["scripts/smoke.py"],
            "guard_cases": ["guard-write-dry-run", "guard-network-mock"],
            "scripts": [
                {"file": "scripts/smoke.py", "side_effect": True, "uses_guard": True}
            ],
        },
    }
    blocked_payload: dict[str, Any] = {
        "run_id": "selfcheck-blocked",
        "skill_name": "smoke-fixture",
        "cases": [
            {
                "id": "case-core-fail",
                "tier": "core",
                "input": "核心用例失败",
                "expected_trigger": True,
                "actual_trigger": False,
                "passed": False,
            }
        ],
        "findings": [],
    }
    waived_payload: dict[str, Any] = {
        **blocked_payload,
        "run_id": "selfcheck-waived",
        "gate_decision": "WAIVED_WITH_APPROVAL",
        "gate_reason": "自检签核",
        "signoff": {"approver": "自检确认人", "approved_at": "2026-12-13T00:00:00Z"},
    }
    pending_payload: dict[str, Any] = {
        "run_id": "selfcheck-pending",
        "skill_name": "smoke-fixture",
        "cases": [
            {
                "id": "case-standard-fail",
                "tier": "standard",
                "input": "常规用例失败待确认",
                "expected_trigger": False,
                "actual_trigger": True,
                "passed": False,
            }
        ],
        "findings": [],
    }

    check_report(pass_payload, "PASS")
    check_report(blocked_payload, "BLOCKED")
    check_report(waived_payload, "WAIVED_WITH_APPROVAL")
    report = check_report(pending_payload, "PASS")
    require("FAIL_PENDING_CONFIRM" in report, "missing FAIL_PENDING_CONFIRM label")
    preset_report = check_report(pass_payload, "PASS")
    require("预设符合性" in preset_report, "missing preset section")


def main() -> int:
    check_syntax()
    check_static()
    check_preset_negative()
    check_sandbox()
    check_reports()
    print("[OK] skill-verifier selfcheck passed: syntax/static/preset/sandbox/report")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
