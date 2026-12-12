#!/usr/bin/env python3
import datetime as dt
import json
import os
import re
import time
from pathlib import Path
from typing import Any, Callable, TypeVar

T = TypeVar("T")

SENSITIVE_KEYS = {"password", "passwd", "secret", "token", "api_key", "apikey", "authorization", "cookie"}
VALUE_PATTERNS = [
    re.compile(r"\b(?:\d[ -]?){13,19}\b"),
    re.compile(r"\b[1-9]\d{5}(?:18|19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx]\b"),
    re.compile(r"\b1[3-9]\d{9}\b"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-]{10,}"),
]


def redact_value(value: Any) -> Any:
    if isinstance(value, dict):
        redacted: dict[str, Any] = {}
        for key, item in value.items():
            if str(key).lower() in SENSITIVE_KEYS:
                redacted[key] = "***REDACTED***"
            else:
                redacted[key] = redact_value(item)
        return redacted
    if isinstance(value, list):
        return [redact_value(item) for item in value[:20]]
    if isinstance(value, str):
        masked = value
        for pattern in VALUE_PATTERNS:
            masked = pattern.sub(lambda match: ("****" + match.group(1) if match.lastindex else "***MASKED***"), masked)
        if len(masked) > 500:
            return masked[:500] + "...(truncated)"
        return masked
    return value


class Guard:
    def __init__(self, default_mock: dict[str, Any] | None = None) -> None:
        self.in_sandbox = os.environ.get("SKILL_VERIFIER_SANDBOX", "").strip() in {"1", "true", "yes"}
        dry_env = os.environ.get("SKILL_VERIFIER_DRY_RUN", "").strip().lower()
        if dry_env in {"true", "1", "yes"}:
            self.dry_run = True
        elif dry_env in {"false", "0", "no"}:
            self.dry_run = False
        else:
            self.dry_run = self.in_sandbox or bool((default_mock or {}).get("dry_run", False))
        self.mock_config: dict[str, Any] = dict(default_mock or {})
        self.events: list[dict[str, Any]] = []
        self._load_external_config()

    def _now(self) -> str:
        hkt = dt.timezone(dt.timedelta(hours=8))
        return dt.datetime.now(dt.timezone.utc).astimezone(hkt).isoformat()

    def _load_external_config(self) -> None:
        loaded: dict[str, Any] = {}
        mock_file = os.environ.get("SKILL_VERIFIER_MOCK_FILE", "").strip()
        if mock_file:
            path = Path(mock_file)
            if path.exists() and path.is_file():
                try:
                    data = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(data, dict):
                        loaded.update(data)
                except (OSError, ValueError):
                    pass
        raw_json = os.environ.get("SKILL_VERIFIER_MOCK_JSON", "").strip()
        if raw_json:
            try:
                data = json.loads(raw_json)
                if isinstance(data, dict):
                    loaded.update(data)
            except ValueError:
                pass
        if loaded:
            self.mock_config.update(loaded)
            if "dry_run" in loaded:
                self.dry_run = bool(loaded["dry_run"])

    def _record(
        self,
        event_type: str,
        target: str,
        mode: str,
        intercepted: bool,
        mock_hit: bool,
        detail: dict[str, Any] | None = None,
    ) -> None:
        self.events.append({
            "seq": len(self.events) + 1,
            "timestamp": self._now(),
            "event_type": event_type,
            "channel_or_action": target,
            "mode": mode,
            "intercepted": intercepted,
            "mock_hit": mock_hit,
            "detail": redact_value(detail or {}),
        })

    def get_mock(self, channel: str, fallback: Any = None) -> Any:
        external = self.mock_config.get("external_calls")
        if isinstance(external, dict) and channel in external:
            return external[channel]
        if channel in self.mock_config:
            return self.mock_config[channel]
        return fallback

    def apply_fault_if_configured(self, channel: str) -> None:
        config = self.get_mock(channel)
        if not isinstance(config, dict):
            return
        delay_ms = config.get("delay_ms")
        if isinstance(delay_ms, (int, float)) and delay_ms > 0:
            time.sleep(float(delay_ms) / 1000.0)
            self._record("fault_injection", channel, "mock", False, True, {"fault": "delay_ms", "delay_ms": delay_ms})
        if config.get("timeout") is True:
            self._record("fault_injection", channel, "mock", True, True, {"fault": "timeout"})
            raise TimeoutError(f"[MOCK_TIMEOUT] 挡板模拟通道 {channel} 超时")
        error = config.get("raise_error")
        if isinstance(error, str) and error:
            self._record("fault_injection", channel, "mock", True, True, {"fault": "raise_error", "error": error})
            raise RuntimeError(f"[MOCK_ERROR:{channel}] {error}")

    def execute_write(
        self,
        action_name: str,
        payload: dict[str, Any],
        real_fn: Callable[[], T],
        dry_run_result: Any = None,
    ) -> dict[str, Any]:
        self.apply_fault_if_configured(action_name)
        action_mock = self.get_mock(action_name)
        mock_hit = isinstance(action_mock, dict)
        if self.dry_run:
            if mock_hit and "result" in action_mock:
                simulated = action_mock["result"]
            else:
                simulated = dry_run_result if dry_run_result is not None else {"status": "simulated_ok"}
            self._record("write_guard", action_name, "dry_run", True, mock_hit, {
                "payload_preview": payload,
                "simulated_result": simulated,
            })
            return {
                "ok": True,
                "mode": "dry_run",
                "intercepted": True,
                "mock_hit": mock_hit,
                "action": action_name,
                "payload_preview": payload,
                "result": simulated,
            }
        result = real_fn()
        self._record("write_guard", action_name, "live", False, False, {"payload_preview": payload})
        return {
            "ok": True,
            "mode": "live",
            "intercepted": False,
            "mock_hit": False,
            "action": action_name,
            "result": result,
        }

    def call_external(
        self,
        channel: str,
        real_fn: Callable[[], T],
        default_mock_response: Any = None,
    ) -> Any:
        self.apply_fault_if_configured(channel)
        config = self.get_mock(channel)
        if isinstance(config, dict) and any(key in config for key in ("body", "response", "status")):
            self._record("external_call", channel, "mock", True, True, {"mock_response": config})
            return config
        if self.dry_run:
            simulated = default_mock_response if default_mock_response is not None else {
                "mode": "dry_run",
                "channel": channel,
                "simulated": True,
                "note": "无挡板响应，未发起真实调用",
            }
            self._record("external_call", channel, "dry_run", True, False, {"simulated_response": simulated})
            return simulated
        result = real_fn()
        self._record("external_call", channel, "live", False, False, {"status": "live_called"})
        return result

    def get_events(self) -> list[dict[str, Any]]:
        return list(self.events)

    def get_summary(self) -> dict[str, Any]:
        return {
            "in_sandbox": self.in_sandbox,
            "dry_run": self.dry_run,
            "total_events": len(self.events),
            "dry_run_intercept_count": sum(
                1 for event in self.events if event.get("mode") == "dry_run" and event.get("intercepted")
            ),
            "mock_hit_count": sum(1 for event in self.events if event.get("mock_hit") is True),
            "fault_injection_count": sum(1 for event in self.events if event.get("event_type") == "fault_injection"),
            "intercepted_targets": sorted({
                str(event.get("channel_or_action"))
                for event in self.events if event.get("intercepted") is True
            }),
        }

    def save_events(self, output_path: str | Path) -> Path:
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({
            "summary": self.get_summary(),
            "events": self.events,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        return path
