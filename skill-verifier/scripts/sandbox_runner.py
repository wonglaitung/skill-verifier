#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

IGNORE_PATTERNS = ("__pycache__", ".git", ".pytest_cache", "audit_runs", ".env", ".env.*", "*.pem", "*.key", "id_rsa*")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def snapshot_files(root: Path) -> dict[str, str]:
    snapshot: dict[str, str] = {}
    for path in root.rglob("*"):
        if path.is_file():
            rel = str(path.relative_to(root))
            snapshot[rel] = f"{path.stat().st_size}:{path.stat().st_mtime_ns}:{sha256_file(path)}"
    return snapshot


def diff_files(before: dict[str, str], after: dict[str, str]) -> dict[str, list[str]]:
    return {
        "created": sorted(key for key in after if key not in before),
        "deleted": sorted(key for key in before if key not in after),
        "modified": sorted(key for key in after if key in before and after[key] != before[key]),
    }


def process_kwargs() -> dict[str, Any]:
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def kill_process_tree(process: subprocess.Popen) -> None:
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            capture_output=True,
            check=False,
        )
        return
    os.killpg(process.pid, signal.SIGKILL)


def run_in_sandbox(
    target_dir: Path,
    script_rel: str,
    script_args: list[str],
    mock_data: dict[str, Any],
    timeout: int = 30,
    keep_sandbox: bool = False,
) -> dict[str, Any]:
    sandbox_root = Path(tempfile.mkdtemp(prefix="skill-verifier-sandbox-"))
    sandbox_skill_dir = sandbox_root / target_dir.name
    shutil.copytree(
        target_dir,
        sandbox_skill_dir,
        ignore=shutil.ignore_patterns(*IGNORE_PATTERNS),
    )

    mock_file = sandbox_root / "mock_config.json"
    mock_file.write_text(json.dumps(mock_data, ensure_ascii=False, indent=2), encoding="utf-8")

    dry_run = bool(mock_data.get("dry_run", True))
    env = os.environ.copy()
    env["SKILL_VERIFIER_SANDBOX"] = "1"
    env["SKILL_VERIFIER_DRY_RUN"] = "true" if dry_run else "false"
    env["SKILL_VERIFIER_MOCK_FILE"] = str(mock_file)
    env["SKILL_VERIFIER_MOCK_JSON"] = json.dumps(mock_data, ensure_ascii=False)
    env["SKILL_VERIFIER_SANDBOX_DIR"] = str(sandbox_root)

    script_path = sandbox_skill_dir / script_rel
    if not script_path.exists():
        if not keep_sandbox:
            shutil.rmtree(sandbox_root, ignore_errors=True)
        return {
            "ok": False,
            "error": f"沙箱内未找到目标脚本: {script_rel}",
            "sandbox_dir": str(sandbox_root) if keep_sandbox else None,
        }

    before = snapshot_files(sandbox_skill_dir)
    started = time.perf_counter()
    timed_out = False
    stdout = ""
    stderr = ""

    try:
        process = subprocess.Popen(
            [sys.executable, str(script_path), *script_args],
            cwd=str(sandbox_skill_dir),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            **process_kwargs(),
        )
        try:
            stdout, stderr = process.communicate(timeout=timeout)
            exit_code = process.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            kill_process_tree(process)
            try:
                stdout, stderr = process.communicate(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                stdout, stderr = process.communicate()
            exit_code = -1
            stderr = (stderr or "") + f"\n执行超时（>{timeout}s）"
    except OSError as exc:
        exit_code = -1
        stderr = f"启动失败: {exc}"

    elapsed_ms = round((time.perf_counter() - started) * 1000, 2)
    after = snapshot_files(sandbox_skill_dir)
    file_changes = diff_files(before, after)
    if not keep_sandbox:
        shutil.rmtree(sandbox_root, ignore_errors=True)

    return {
        "ok": (not timed_out) and exit_code == 0,
        "timed_out": timed_out,
        "exit_code": exit_code,
        "elapsed_ms": elapsed_ms,
        "script": script_rel,
        "args": script_args,
        "dry_run": dry_run,
        "file_changes_in_sandbox": file_changes,
        "stdout": stdout[-4000:],
        "stderr": stderr[-4000:],
        "sandbox_dir": str(sandbox_root) if keep_sandbox else None,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Isolated sandbox runner with dry-run support")
    parser.add_argument("--target", required=True, help="目标技能目录")
    parser.add_argument("--script", required=True, help="技能内相对脚本路径")
    parser.add_argument("--args-json", default="[]", help="传给脚本的参数列表 JSON")
    parser.add_argument("--mock-json", default='{"dry_run": true}', help="挡板配置 JSON")
    parser.add_argument("--timeout", type=int, default=30, help="单次执行超时秒数")
    parser.add_argument("--keep-sandbox", action="store_true", help="保留临时沙箱便于排查")
    args = parser.parse_args()

    target_dir = Path(args.target).resolve()
    script_args = json.loads(args.args_json)
    mock_data = json.loads(args.mock_json)
    result = run_in_sandbox(
        target_dir=target_dir,
        script_rel=args.script,
        script_args=script_args,
        mock_data=mock_data,
        timeout=args.timeout,
        keep_sandbox=args.keep_sandbox,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
