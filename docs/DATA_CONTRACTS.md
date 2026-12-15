# 数据与配置契约 — skill-verifier

> 目标：让 agent 不必读源码就能正确构造输入、配置与生成物。字段以代码为准，本文件是权威摘要。

## 契约清单

| 文件/接口 | 方向 | 负责模块 | 说明 |
| :--- | :--- | :--- | :--- |
| `evals/baseline.template.json` | 输入模板 | audit / SKILL.md | 目标技能首次冷启动的存量用例基线 |
| `static_scanner.py --target --skills-root` | CLI 输入 | static_scanner | 目标技能目录与同级技能根目录 |
| `static_scanner.py` stdout | 输出 JSON | static_scanner | `findings` + `summary` + 检测结果 |
| `sandbox_runner.py --args-json --mock-json` | CLI 输入 | sandbox_runner | 脚本参数列表与挡板配置 |
| `sandbox_runner.py` stdout | 输出 JSON | sandbox_runner | 退出码、耗时、文件变更、输出截断 |
| `SKILL_VERIFIER_*` 环境变量 | 输入 | verifier_guard | 沙箱标识、dry-run 开关、挡板文件/JSON |
| `Guard.get_events()/save_events()` | 输出 | verifier_guard | 挡板命中与干跑拦截事件 |
| `audit_report.py --input-json` | 输入 payload | audit_report | 用例、问题、门禁、回流、签核 |
| `evals/audit_runs/<run_id>/audit_report.md` | 输出文件 | audit_report | 单份可读审计报告 |

## 字段定义

### baseline.json

| 字段 | 类型 | 必填 | 说明 |
| :--- | :--- | :--- | :--- |
| `skill_name` | string | 是 | 目标技能名 |
| `baseline_version` | string | 是 | 语义化版本，如 `v1.0.0`；回流后递增 |
| `updated_at` | string | 是 | ISO 8601 时间，含时区 |
| `mock_defaults.dry_run` | bool | 否 | 默认是否干跑，建议 `true` |
| `mock_defaults.external_calls` | object | 否 | 通道名 → 挡板配置 |
| `cases` | array | 是 | 存量用例列表 |
| `cases[].id` | string | 是 | 用例唯一 ID，如 `case-001` |
| `cases[].tier` | enum | 是 | `core` / `standard` |
| `cases[].type` | string | 否 | `positive` / `negative` / `boundary_redline` 等 |
| `cases[].input` | string | 是 | 测试输入或场景描述 |
| `cases[].expected_trigger` | bool | 否 | 是否应命中目标技能 |
| `cases[].mock_overrides` | object | 否 | 覆盖默认挡板配置 |
| `cases[].assertions` | array[string] | 否 | 自然语言断言 |
| `cases[].last_status` | string | 否 | 上次通过状态，通常 `PASS` |

预设约定：含写操作或网络调用的技能，`cases` 必须包含写操作 `dry-run`、绝对路径负例、网络 `mock` 三类用例；静态扫描会检查，缺失报 P1。

### audit_report.py payload

| 字段 | 类型 | 必填 | 说明 |
| :--- | :--- | :--- | :--- |
| `run_id` | string | 否 | 不填则生成 `UTC时间戳-随机6位` |
| `skill_name` | string | 否 | 不填用目标目录名 |
| `change_type` | string | 否 | 默认 `update` |
| `commit_sha` | string | 否 | 无 Git 时写 `N/A` |
| `sandbox_and_mock.sandbox_isolated` | bool | 否 | 默认 `true` |
| `sandbox_and_mock.dry_run_enabled` | bool | 否 | 默认 `true` |
| `sandbox_and_mock.mock_summary` | string | 否 | 一句话挡板说明 |
| `gate_decision` | string | 否 | `WAIVED_WITH_APPROVAL` 需签核；core 失败/退化/P0 时不能靠 `PASS` 覆盖 |
| `gate_reason` | string | 否 | 门禁原因 |
| `cases` | array | 否 | 用例结果，字段见下 |
| `findings` | array | 否 | 问题列表，字段见下 |
| `reflux_and_baseline` | object | 否 | 改进与回流摘要 |
| `signoff` | object | 否 | 人工确认信息 |
| `preset` | object | 否 | 预设符合性摘要，含 `compliant` / `side_effect_scripts` / `guard_cases` / `scripts` |

### cases[] 与 findings[]

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `cases[].id` | string | 用例 ID |
| `cases[].tier` | string | `core` / `standard` |
| `cases[].input` | string | 输入摘要，报告中截断到 80 字符 |
| `cases[].expected_trigger` | bool | 期望是否触发 |
| `cases[].actual_trigger` | bool | 实际触发结果（近似判断） |
| `cases[].passed` | bool | 是否通过 |
| `cases[].transition` | string | 显式状态；不填时由 `passed` 推导 |
| `cases[].note` | string | 备注 |
| `findings[].severity` | string | `P0` / `P1` / `P2` |
| `findings[].category` | string | 四维分类之一 |
| `findings[].detail` | string | 现象与根因 |
| `findings[].status` | string | 处置状态 |

### mock 配置

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `dry_run` | bool | 默认 `true`；`verifier_guard` 据此拦截真实调用 |
| `external_calls.<channel>` | object | 通道挡板，如 `ticket_api`、`webhook` |
| `<channel>.status` / `body` / `response` | any | 命中即返回该模拟响应，不再调用真实函数 |
| `<channel>.delay_ms` | number | 故障注入：延迟毫秒 |
| `<channel>.timeout` | bool | 故障注入：抛 `TimeoutError` |
| `<channel>.raise_error` | string | 故障注入：抛 `RuntimeError` |
| `<action>.result` | any | `execute_write` 在干跑下返回的模拟结果 |

## 枚举与取值

- `tier`：`core`（存量核心，退化必拦）/ `standard`（常规或边界用例）。
- `severity`：`P0` 阻断 / `P1` 重要 / `P2` 提示。
- 四维分类：`触发与边界` / `指令与上下文` / `脚本与工程` / `安全与合规`。
- 用例标签：`RETAINED`（core 通过）、`NEW_PASS`、`FAIL_PENDING_CONFIRM`（默认失败标签）、`REGRESSION`、`FIXED`、`NEW_ISSUE`。
- 门禁结论：`PASS` / `BLOCKED` / `WAIVED_WITH_APPROVAL`。
- Guard 事件类型：`write_guard` / `external_call` / `fault_injection`；模式：`dry_run` / `mock` / `live`。

## 默认值与校验规则

- `sandbox_runner`：`--mock-json` 默认 `{"dry_run": true}`，`--timeout` 默认 30 秒，stdout/stderr 只保留末尾 4000 字符。
- `audit_report`：任一 `core` 用例失败、存在 `REGRESSION` 或 P0 finding 时默认 `BLOCKED`；只有显式 `gate_decision: WAIVED_WITH_APPROVAL` 且 `signoff.approver` 非空时才放行。
- `verifier_guard`：环境变量 `SKILL_VERIFIER_DRY_RUN` 优先，其次 `SKILL_VERIFIER_MOCK_JSON`/`MOCK_FILE`，最后 `default_mock["dry_run"]`；沙箱内未显式指定时默认干跑。
- 脱敏：key 名命中 `password/secret/token/api_key/authorization/cookie` 等写 `***REDACTED***`；值级掩码覆盖长数字串、身份证、手机号与 Bearer token，字符串截断到 500 字符。
- 路由碰撞阈值：`jaccard >= 0.18` 或 `coverage >= 0.35`，仅作 P2 提示，不是门禁依据。
- `static_scanner` 描述长度 <25 字符报 P2；SKILL.md >450 行或 >18000 字符报 P2。
- 所有 payload 字段都应有明确类型；布尔值用 JSON `true/false`，不要用字符串 `"true"`。

## 示例

```json
{
  "skill_name": "demo-skill",
  "change_type": "update",
  "sandbox_and_mock": {
    "sandbox_isolated": true,
    "dry_run_enabled": true,
    "mock_summary": "ticket_api 返回 200，webhook 写操作拦截"
  },
  "cases": [
    {
      "id": "case-001",
      "tier": "core",
      "input": "把 TK-1001 状态更新为 closed 并通知",
      "expected_trigger": true,
      "actual_trigger": true,
      "passed": true,
      "note": "干跑无副作用"
    },
    {
      "id": "case-002",
      "tier": "standard",
      "input": "帮我写本周工单处理总结",
      "expected_trigger": false,
      "actual_trigger": true,
      "passed": false,
      "note": "疑似误触发，待重跑确认"
    }
  ],
  "findings": [],
  "signoff": {"approver": "待确认", "note": "修复后复测"}
}
```

## 生成物与忽略项

- `evals/audit_runs/<run_id>/audit_report.md`：每次验收独立目录，不覆盖历史，不提交。
- `**/__pycache__/`：字节码缓存，不提交。
- `skill-verifier-sandbox-*`：系统临时目录中的沙箱，默认运行结束删除；`--keep-sandbox` 仅用于排查。
- `Guard.save_events(path)` 输出：用户自定义路径的 JSON，不写入仓库默认目录。
