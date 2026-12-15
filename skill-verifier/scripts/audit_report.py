#!/usr/bin/env python3
import argparse
import datetime as dt
import hashlib
import json
import uuid
from pathlib import Path
from typing import Any


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect_hashes(target_dir: Path) -> dict[str, str]:
    hashes: dict[str, str] = {}
    for rel in ("SKILL.md", "evals/baseline.json"):
        path = target_dir / rel
        if path.exists() and path.is_file():
            hashes[rel] = sha256_file(path)
    for path in sorted(target_dir.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        hashes[str(path.relative_to(target_dir))] = sha256_file(path)
    return hashes


def display_target(target_dir: Path) -> str:
    try:
        return target_dir.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return target_dir.name


def cell(value: Any, limit: int = 80) -> str:
    text = str(value if value is not None else "-").replace("|", "\\|").replace("\n", " ")
    if len(text) > limit:
        return text[:limit] + "..."
    return text


def case_label(case: dict[str, Any]) -> str:
    provided = case.get("transition")
    if provided:
        return str(provided)
    if case.get("passed") is True:
        return "RETAINED" if case.get("tier") == "core" else "NEW_PASS"
    return "FAIL_PENDING_CONFIRM"


def decide_gate(payload: dict[str, Any], cases: list[dict[str, Any]], findings: list[dict[str, Any]]) -> tuple[str, str]:
    explicit = payload.get("gate_decision")
    reason = str(payload.get("gate_reason") or "")
    signoff = payload.get("signoff") or {}
    approver = str(signoff.get("approver") or "").strip()
    has_signoff = bool(approver) and approver not in {"待确认", "待确认放行"}
    regressions = sum(1 for case in cases if case_label(case) == "REGRESSION")
    core_failures = sum(1 for case in cases if case.get("tier") == "core" and case.get("passed") is not True)
    p0 = sum(1 for item in findings if str(item.get("severity", "")).upper() == "P0")
    blocking = regressions or core_failures or p0
    if blocking:
        if explicit == "WAIVED_WITH_APPROVAL" and has_signoff:
            return "WAIVED_WITH_APPROVAL", reason or (
                f"人工放行：core 失败 {core_failures} 条 / 存量退化 {regressions} 条 / P0 问题 {p0} 条"
            )
        return "BLOCKED", f"core 用例失败 {core_failures} 条 / 存量退化 {regressions} 条 / P0 问题 {p0} 条"
    if explicit:
        return str(explicit), reason or "调用方显式指定"
    return "PASS", reason or "未发现 core 失败、存量退化与 P0 问题"


def build_report(target_dir: Path, payload: dict[str, Any]) -> tuple[str, str, str]:
    now = dt.datetime.now(dt.timezone.utc)
    run_id = str(payload.get("run_id") or (now.strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]))
    cases = list(payload.get("cases") or [])
    findings = list(payload.get("findings") or [])
    decision, reason = decide_gate(payload, cases, findings)
    reflux = payload.get("reflux_and_baseline") or {}
    signoff = payload.get("signoff") or {}
    sandbox = payload.get("sandbox_and_mock") or {}

    passed_count = sum(1 for case in cases if case.get("passed") is True)
    regression_count = sum(1 for case in cases if case_label(case) == "REGRESSION")
    core_failures = sum(1 for case in cases if case.get("tier") == "core" and case.get("passed") is not True)
    p0_count = sum(1 for item in findings if str(item.get("severity", "")).upper() == "P0")

    lines = [
        "# AI 代理技能验收审计报告",
        "",
        "## 1. 运行信息",
        f"- 运行编号：`{run_id}`",
        f"- 生成时间（UTC）：`{now.isoformat()}`",
        f"- 目标技能：`{payload.get('skill_name') or target_dir.name}`（目录：`{display_target(target_dir)}`）",
        f"- 变更类型：`{payload.get('change_type') or 'update'}`",
        f"- Git 提交：`{payload.get('commit_sha') or 'N/A'}`",
        "- 版本指纹（SHA-256）：",
    ]
    for rel, digest in collect_hashes(target_dir).items():
        lines.append(f"  - `{rel}`：`{digest}`")

    preset = payload.get("preset") or {}
    lines.extend([
        "",
        "## 2. 隔离与挡板声明",
        f"- 沙箱隔离：`{str(sandbox.get('sandbox_isolated', True)).lower()}`",
        f"- 干跑模式：`{str(sandbox.get('dry_run_enabled', True)).lower()}`",
        f"- 挡板说明：{cell(sandbox.get('mock_summary') or payload.get('mock_summary') or '未声明，按默认干跑处理', 300)}",
    ])
    if preset:
        lines.extend([
            "",
            "## 2.1 预设符合性",
            f"- 结论：{'符合' if preset.get('compliant') else '不符合'}",
            f"- 需接入 guard 的脚本：{', '.join(str(item) for item in preset.get('side_effect_scripts') or []) or '无'}",
            f"- guard/mock 用例：{', '.join(str(item) for item in preset.get('guard_cases') or []) or '无'}",
        ])
        preset_scripts = preset.get("scripts") or []
        if preset_scripts:
            lines.append("| 脚本 | 有副作用 | 已接 guard |")
            lines.append("| :--- | :--- | :--- |")
            for item in preset_scripts:
                lines.append(
                    f"| `{cell(item.get('file'), 60)}` | "
                    f"{'是' if item.get('side_effect') else '否'} | "
                    f"{'是' if item.get('uses_guard') else '否'} |"
                )
    lines.extend([
        "",
        "## 3. 门禁结论",
        f"- 结论：**`{decision}`**",
        f"- 原因：{cell(reason, 300)}",
        f"- 统计：用例 {passed_count}/{len(cases)} 通过，core 失败 {core_failures} 条，存量退化 {regression_count} 条，P0 问题 {p0_count} 条",
        "",
        "## 4. 用例结果",
    ])
    if cases:
        lines.append("| 用例 | 层级 | 输入摘要 | 期望触发 | 实际触发 | 结果 | 说明 |")
        lines.append("| :--- | :--- | :--- | :--- | :--- | :--- | :--- |")
        for case in cases:
            lines.append(
                f"| `{cell(case.get('id'), 20)}` | `{cell(case.get('tier'), 12)}` | {cell(case.get('input'))} "
                f"| `{cell(case.get('expected_trigger'), 12)}` | `{cell(case.get('actual_trigger'), 12)}` "
                f"| `{case_label(case)}` | {cell(case.get('note'), 60)} |"
            )
    else:
        lines.append("- 本轮无用例记录")

    lines.extend(["", "## 5. 问题与归因"])
    if findings:
        lines.append("| 编号 | 级别 | 维度 | 现象与根因 | 处置 |")
        lines.append("| :--- | :--- | :--- | :--- | :--- |")
        for index, item in enumerate(findings, start=1):
            lines.append(
                f"| F-{index:02d} | `{cell(item.get('severity'), 8)}` | {cell(item.get('category'), 20)} "
                f"| {cell(item.get('detail'), 200)} | {cell(item.get('status'), 40)} |"
            )
    else:
        lines.append("- 本轮未发现阻断性问题")

    lines.extend([
        "",
        "## 6. 改进与回流",
        f"- 改进摘要：{cell(reflux.get('improvement_summary') or '无', 300)}",
        f"- 回流用例：`{', '.join(str(item) for item in reflux.get('refluxed_case_ids') or []) or '无'}`",
        f"- 基线状态：`{reflux.get('baseline_status') or '未更新'}`（版本：`{reflux.get('baseline_version') or 'N/A'}`）",
        "",
        "## 7. 人工确认",
        f"- 确认人：`{signoff.get('approver') or '待确认'}`",
        f"- 确认时间：`{signoff.get('approved_at') or 'N/A'}`",
        f"- 备注：{cell(signoff.get('note') or '无', 200)}",
        "",
        "> 本报告由 skill-verifier 在本地生成，用于开发者自验与迭代留痕，不作为合规审计凭证。",
        "",
    ])
    return run_id, decision, "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate a readable local audit report")
    parser.add_argument("--target", required=True, help="目标技能目录")
    parser.add_argument("--input-json", required=True, help="验收结果 JSON 文件路径或内联 JSON")
    parser.add_argument("--output", default="", help="自定义报告输出路径")
    args = parser.parse_args()

    target_dir = Path(args.target).resolve()
    raw = args.input_json
    source = Path(raw)
    if source.exists() and source.is_file():
        payload = json.loads(source.read_text(encoding="utf-8"))
    else:
        payload = json.loads(raw)

    run_id, decision, report = build_report(target_dir, payload)
    output_path = Path(args.output).resolve() if args.output else (
        target_dir / "evals" / "audit_runs" / run_id / "audit_report.md"
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(report, encoding="utf-8")
    print(json.dumps({
        "ok": True,
        "run_id": run_id,
        "decision": decision,
        "report_path": str(output_path),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
