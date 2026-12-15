#!/usr/bin/env python3
import argparse
import ast
import json
import re
from pathlib import Path
from typing import Any

DANGEROUS_CALLS = {"eval", "exec", "compile", "__import__"}
SUBPROCESS_NAMES = {"run", "Popen", "call", "check_output", "check_call", "getoutput", "getstatusoutput"}
WRITE_CALLS = {"write_text", "write_bytes", "mkdir", "makedirs", "rmdir", "remove", "unlink", "rmtree"}
NETWORK_ROOTS = {"requests", "urllib", "urllib3", "socket", "http", "httpx", "aiohttp"}
SHELL_RISK_PATTERNS = [
    r"\brm\s+-rf\b",
    r"\bdrop\s+(table|database)\b",
    r"\btruncate\s+table\b",
    r"\bchmod\s+777\b",
    r"\bcurl\b.*\|\s*(sh|bash)\b",
    r"\bwget\b.*\|\s*(sh|bash)\b",
]
SECRET_PATTERNS = [
    (r"(?i)(api[_-]?key|secret|token|password)\s*[:=]\s*['\"][A-Za-z0-9_\-]{12,}['\"]", "疑似硬编码凭据"),
    (r"\bAKIA[0-9A-Z]{16}\b", "疑似 AWS Access Key"),
    (r"\bsk-[A-Za-z0-9]{20,}\b", "疑似 API Secret Key"),
]


def parse_skill_md(skill_dir: Path) -> dict[str, Any]:
    skill_md = skill_dir / "SKILL.md"
    result: dict[str, Any] = {
        "exists": skill_md.exists(),
        "name": skill_dir.name,
        "description": "",
        "line_count": 0,
        "char_count": 0,
        "issues": [],
    }
    if not skill_md.exists():
        result["issues"].append({"severity": "P0", "category": "结构规范", "detail": "缺少 SKILL.md"})
        return result

    content = skill_md.read_text(encoding="utf-8", errors="replace")
    lines = content.splitlines()
    result["line_count"] = len(lines)
    result["char_count"] = len(content)

    if lines and lines[0].strip() == "---":
        index = 1
        while index < len(lines) and lines[index].strip() != "---":
            line = lines[index]
            if line.startswith("name:"):
                result["name"] = line.split(":", 1)[1].strip().strip("'\"")
            elif line.startswith("description:"):
                rest = line.split(":", 1)[1].strip()
                if rest.startswith((">", "|")):
                    index += 1
                    block = []
                    while index < len(lines) and (lines[index].startswith((" ", "\t")) or not lines[index].strip()):
                        block.append(lines[index].strip())
                        index += 1
                    result["description"] = " ".join(part for part in block if part)
                    continue
                result["description"] = rest.strip("'\"")
            index += 1

    if not result["description"]:
        result["issues"].append({"severity": "P1", "category": "触发与边界", "detail": "未检测到清晰的 description"})
    elif len(result["description"]) < 25:
        result["issues"].append({"severity": "P2", "category": "触发与边界", "detail": "description 过短，易漏触发或边界不清"})

    if result["line_count"] > 450 or result["char_count"] > 18000:
        result["issues"].append({
            "severity": "P2",
            "category": "指令与上下文",
            "detail": f"SKILL.md 较长（{result['line_count']} 行 / {result['char_count']} 字符），建议检查冗余",
        })

    for pattern in SHELL_RISK_PATTERNS:
        if re.search(pattern, content, re.IGNORECASE):
            result["issues"].append({
                "severity": "P1",
                "category": "安全与合规",
                "detail": f"指令中出现高危模式 `{pattern}`，需确认是否有人工确认门禁",
            })
    for pattern, label in SECRET_PATTERNS:
        if re.search(pattern, content):
            result["issues"].append({"severity": "P0", "category": "安全与合规", "detail": f"SKILL.md 中发现{label}"})
    return result


def tokenize_for_routing(text: str) -> set[str]:
    lowered = text.lower()
    tokens = set(re.findall(r"[a-z0-9_]{2,}", lowered))
    for chunk in re.findall(r"[\u4e00-\u9fff]{2,}", lowered):
        for offset in range(len(chunk) - 1):
            tokens.add(chunk[offset:offset + 2])
    return tokens


def scan_routing_collisions(target_dir: Path, target_desc: str, skills_root: Path | None) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []
    if not skills_root or not skills_root.exists() or not target_desc:
        return warnings
    target_tokens = tokenize_for_routing(target_desc)
    if not target_tokens:
        return warnings

    for child in sorted(skills_root.iterdir()):
        if not child.is_dir() or child.resolve() == target_dir.resolve():
            continue
        if not (child / "SKILL.md").exists():
            continue
        other = parse_skill_md(child)
        other_tokens = tokenize_for_routing(other["description"])
        if not other_tokens:
            continue
        overlap = target_tokens & other_tokens
        union = target_tokens | other_tokens
        jaccard = len(overlap) / len(union) if union else 0.0
        coverage = len(overlap) / min(len(target_tokens), len(other_tokens))
        if jaccard >= 0.18 or coverage >= 0.35:
            warnings.append({
                "severity": "P2",
                "category": "触发与边界",
                "peer_skill": other["name"],
                "jaccard": round(jaccard, 3),
                "coverage": round(coverage, 3),
                "overlap_tokens": sorted(overlap)[:12],
                "detail": f"与 {other['name']} 的 description 词面重叠较高，仅为提示，建议人工确认触发边界",
            })
    return warnings


def scan_python_file(py_file: Path, skill_root: Path) -> dict[str, Any]:
    rel_path = str(py_file.relative_to(skill_root))
    source = py_file.read_text(encoding="utf-8", errors="replace")
    findings: list[dict[str, Any]] = []
    env_vars: set[str] = set()
    has_side_effect = False

    for pattern, label in SECRET_PATTERNS:
        if re.search(pattern, source):
            findings.append({"severity": "P0", "file": rel_path, "category": "安全与合规", "detail": label})
    for pattern in SHELL_RISK_PATTERNS:
        if re.search(pattern, source, re.IGNORECASE):
            findings.append({
                "severity": "P1",
                "file": rel_path,
                "category": "安全与合规",
                "detail": f"检测到高危命令模式 `{pattern}`",
            })

    try:
        tree = ast.parse(source, filename=rel_path)
    except SyntaxError as exc:
        return {
            "file": rel_path,
            "syntax_ok": False,
            "env_vars": [],
            "has_side_effect": False,
            "findings": [{
                "severity": "P0",
                "file": rel_path,
                "line": exc.lineno,
                "category": "脚本与工程",
                "detail": f"Python 语法错误: {exc.msg}",
            }],
        }

    subprocess_names = {"subprocess"}
    subprocess_direct: set[str] = set()
    os_names = {"os"}
    shutil_names = {"shutil"}
    direct_write_calls: set[str] = set()
    getenv_names = {"getenv"}
    network_names = set(NETWORK_ROOTS)

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                bound = alias.asname or root
                if root == "subprocess":
                    subprocess_names.add(bound)
                elif root == "os":
                    os_names.add(bound)
                elif root == "shutil":
                    shutil_names.add(bound)
                elif root in NETWORK_ROOTS:
                    network_names.add(bound)
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            for alias in node.names:
                bound = alias.asname or alias.name
                if root == "subprocess" and alias.name in SUBPROCESS_NAMES:
                    subprocess_direct.add(bound)
                elif root == "os" and alias.name == "getenv":
                    getenv_names.add(bound)
                elif root in {"os", "shutil"} and alias.name in {"replace", "move", "remove", "unlink", "rmdir", "makedirs"}:
                    direct_write_calls.add(bound)

    for node in ast.walk(tree):
        line = getattr(node, "lineno", None)
        if isinstance(node, ast.Call):
            func = node.func
            name = ""
            parent = ""
            if isinstance(func, ast.Name):
                name = func.id
            elif isinstance(func, ast.Attribute):
                attr_name = func.attr
                if isinstance(func.value, ast.Name):
                    parent = func.value.id
                elif isinstance(func.value, ast.Attribute):
                    parent = func.value.attr
                    base = func.value.value
                    while isinstance(base, ast.Attribute):
                        base = base.value
                    if isinstance(base, ast.Name):
                        parent = base.id
                name = attr_name

            if name in DANGEROUS_CALLS and not parent:
                findings.append({
                    "severity": "P1", "file": rel_path, "line": line,
                    "category": "安全与合规",
                    "detail": f"使用动态执行函数 `{name}()`，需确认输入来源",
                })

            is_subprocess = (name in SUBPROCESS_NAMES and parent in subprocess_names) or (name in subprocess_direct and not parent)
            if is_subprocess:
                shell_true = any(
                    kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                    for kw in node.keywords
                )
                if shell_true:
                    findings.append({
                        "severity": "P0", "file": rel_path, "line": line,
                        "category": "安全与合规",
                        "detail": "subprocess 设置 shell=True，存在命令注入风险",
                    })
                if not any(kw.arg == "timeout" for kw in node.keywords):
                    findings.append({
                        "severity": "P2", "file": rel_path, "line": line,
                        "category": "脚本与工程",
                        "detail": "subprocess 未指定 timeout，建议补超时保护",
                    })

            if name == "system" and parent in os_names:
                findings.append({
                    "severity": "P0", "file": rel_path, "line": line,
                    "category": "安全与合规",
                    "detail": "os.system 调用存在命令注入风险",
                })

            write_call = name in WRITE_CALLS or name in direct_write_calls or (
                name in {"replace", "move"} and (parent in os_names or parent in shutil_names)
            )
            if write_call or (name == "open" and not parent):
                has_side_effect = True
                if name == "open":
                    mode = ""
                    for arg in node.args[1:2]:
                        if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                            mode = arg.value
                    for kw in node.keywords:
                        if kw.arg == "mode" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                            mode = kw.value.value
                    if not any(flag in mode for flag in ("w", "a", "x", "+")):
                        has_side_effect = False

            if name in {"loads", "load"} and parent in {"pickle", "yaml"}:
                findings.append({
                    "severity": "P1", "file": rel_path, "line": line,
                    "category": "安全与合规",
                    "detail": f"{parent}.{name} 反序列化不可信输入有执行风险",
                })

            if (parent in network_names and name not in {"getenv"}) or (name in network_names and not parent):
                has_side_effect = True

            if (name in getenv_names and (not parent or parent in os_names)) or (name == "get" and parent in os_names):
                if node.args:
                    first = node.args[0]
                    if isinstance(first, ast.Constant) and isinstance(first.value, str):
                        env_vars.add(first.value)

        elif isinstance(node, ast.Subscript):
            value = node.value
            if isinstance(value, ast.Attribute) and value.attr == "environ" and isinstance(value.value, ast.Name) and value.value.id in os_names:
                if isinstance(node.slice, ast.Constant) and isinstance(node.slice.value, str):
                    env_vars.add(node.slice.value)

    uses_guard = False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(alias.name == "verifier_guard" or alias.name.startswith("verifier_guard.") for alias in node.names):
                uses_guard = True
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").startswith("verifier_guard"):
                uses_guard = True
        elif isinstance(node, ast.Call):
            func = node.func
            call_name = ""
            if isinstance(func, ast.Name):
                call_name = func.id
            elif isinstance(func, ast.Attribute):
                call_name = func.attr
            if call_name in {"Guard", "execute_write", "call_external"}:
                uses_guard = True
    if has_side_effect and not uses_guard:
        findings.append({
            "severity": "P1",
            "file": rel_path,
            "category": "安全与合规",
            "detail": "检测到写操作或网络调用，但未接入 verifier_guard，干跑时可能产生真实副作用",
        })

    return {
        "file": rel_path,
        "syntax_ok": True,
        "env_vars": sorted(env_vars),
        "has_side_effect": has_side_effect,
        "uses_guard": uses_guard,
        "findings": findings,
    }


def baseline_guard_cases(target_dir: Path) -> list[str]:
    baseline = target_dir / "evals" / "baseline.json"
    if not baseline.exists():
        return []
    try:
        data = json.loads(baseline.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    cases = data.get("cases") if isinstance(data, dict) else []
    ids: list[str] = []
    for case in cases if isinstance(cases, list) else []:
        text = " ".join([
            str(case.get("id", "")),
            str(case.get("input", "")),
            " ".join(str(item) for item in (case.get("assertions") or [])),
        ])
        lowered = text.lower()
        if "guard" in lowered or "mock" in lowered or "挡板" in text:
            ids.append(str(case.get("id", "")))
    return ids


def main() -> None:
    parser = argparse.ArgumentParser(description="Static scanner for skill-verifier")
    parser.add_argument("--target", required=True, help="目标技能目录")
    parser.add_argument("--skills-root", default="", help="同级技能根目录，用于路由碰撞提示")
    args = parser.parse_args()

    target_dir = Path(args.target).resolve()
    skills_root = Path(args.skills_root).resolve() if args.skills_root else target_dir.parent
    if not target_dir.exists() or not target_dir.is_dir():
        print(json.dumps({"error": f"目标技能目录不存在: {target_dir}"}, ensure_ascii=False, indent=2))
        raise SystemExit(1)

    skill_info = parse_skill_md(target_dir)
    routing = scan_routing_collisions(target_dir, skill_info.get("description", ""), skills_root)
    py_files = sorted(target_dir.rglob("*.py"))
    py_reports = [scan_python_file(path, target_dir) for path in py_files]

    findings = list(skill_info["issues"]) + routing
    for report in py_reports:
        findings.extend(report["findings"])

    side_effect_files = [report["file"] for report in py_reports if report.get("has_side_effect")]
    guard_cases = baseline_guard_cases(target_dir)
    if side_effect_files and not guard_cases:
        findings.append({
            "severity": "P1",
            "category": "脚本与工程",
            "detail": "存在写操作或网络调用的脚本，但基线缺少 guard/mock 对应用例：" + ", ".join(side_effect_files),
        })
    preset_compliant = (not side_effect_files) or (
        all(report.get("uses_guard") for report in py_reports if report.get("has_side_effect"))
        and bool(guard_cases)
    )

    output = {
        "target_skill_dir": str(target_dir),
        "skill_name": skill_info["name"],
        "skill_md": {
            "exists": skill_info["exists"],
            "line_count": skill_info["line_count"],
            "char_count": skill_info["char_count"],
            "description": skill_info["description"],
        },
        "python_scripts_count": len(py_files),
        "detected_env_vars": sorted({var for report in py_reports for var in report["env_vars"]}),
        "python_files": py_reports,
        "preset": {
            "side_effect_scripts": side_effect_files,
            "guard_cases": guard_cases,
            "compliant": preset_compliant,
            "scripts": [
                {
                    "file": report["file"],
                    "side_effect": report.get("has_side_effect", False),
                    "uses_guard": report.get("uses_guard", False),
                }
                for report in py_reports
            ],
        },
        "findings": findings,
        "summary": {
            "total": len(findings),
            "p0": sum(1 for item in findings if item.get("severity") == "P0"),
            "p1": sum(1 for item in findings if item.get("severity") == "P1"),
            "p2": sum(1 for item in findings if item.get("severity") == "P2"),
        },
    }
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
