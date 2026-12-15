---
name: skill-verifier
description: >
  用于在本地新增或修改 AI 代理技能时做轻量验收：静态体检、路由碰撞提示、交互式提炼好坏标准、
  沙箱干跑与挡板、四维排坑、存量基线比对与用例回流，并生成一份可读的本地审计报告。
  当开发者刚创建技能、修改了 SKILL.md 或 Python 脚本，或要求对技能做验收、回归与质量改进时触发。
metadata:
  version: 0.1.2
---

# Skill Verifier（个人版）

## 定位

运行在开发者本地的个人验收工具，零第三方依赖。目标是"保住存量不退化 + 持续变好"，不做企业级合规门禁。

## 核心原则

1. **存量优先**：core 用例失败（含冷启动 `NEW_ISSUE`）或 `PASS -> FAIL` 一律阻断；人工放行必须显式 `WAIVED_WITH_APPROVAL` 且 signoff 有确认人。单次失败先重跑一次或向开发者确认，不直接判存量退化。
2. **默认干跑**：动态执行只在临时沙箱；脚本需接入 `verifier_guard`，未接入的写操作/网络调用记为 P1。
3. **四维归因**：触发与边界、指令与上下文、脚本与工程、安全与合规；只改病灶，不顺手重写。
4. **人工断点不可跳过**：自动分析 `git diff`、SKILL.md 与脚本后，用 Gate 1 一次性确认红线、成功标准、负样本与挡板偏好；失败定性与基线写入另有 Gate 2/3，不得自动推进。
5. **近似声明**：纯提示词技能的"触发决策"由本 agent 按 SKILL.md 与同库描述判断，报告中标注为近似判断，不冒充真实路由实测。

## 预设约定（强制）

含脚本的技能默认按 `skill-verifier/templates/script_with_guard.py` 编写：

- 写操作必须走 `Guard.execute_write(...)`，网络调用必须走 `Guard.call_external(...)`。
- `BASE` / `SRC` / `OUT` 等路径用命令行参数或相对路径，不硬编码绝对路径。
- `evals/baseline.json` 必须包含写操作 dry-run、绝对路径负例、网络 mock 三类用例。
- 不满足时静态扫描报 P1，报告显示预设不符合；不得把未接 guard/mock 当作正常排除理由。
- verifier 不在验收阶段修改目标技能源码，预设由技能作者按模板保证。

## 资产约定

- 目标技能：`<target_skill_dir>`，同级技能根目录 `<skills_root>`
- 存量基线：`<target_skill_dir>/evals/baseline.json`，首次验收不存在时按 `skill-verifier/evals/baseline.template.json` 冷启动
- 报告输出：`<target_skill_dir>/evals/audit_runs/<run_id>/audit_report.md`

## 人工断点（不可跳过）

本技能是 AI-in-the-loop，不是自动执行器。涉及红线确认、退化定性、基线写入的决定必须由人拍板。

硬规则：

- 每个断点用 `question` 工具给出具体选项，并把证据（复现输入、基线对比、静态发现）贴进问题；纯文本回复只是兜底。
- 等待用户选择后才继续；**不得从沉默或默认值推断批准**。用户不在就停在断点，只交付已生成的草稿/报告。
- 断点通过前：不得写入 `evals/baseline.json`，不得把失败标成 `REGRESSION`，不得宣称门禁 PASS。

### Gate 1 — 好坏标准（阶段 3 干跑前）

```json
{
  "questions": [{
    "question": "确认本次红线/成功标准/负样本/挡板场景：…",
    "header": "Gate 1 好坏标准",
    "options": [
      {"label": "确认", "description": "按草案进入干跑"},
      {"label": "我来补充", "description": "我给出红线或成功标准"},
      {"label": "取消", "description": "停止本次验收"}
    ]
  }]
}
```

### Gate 2 — 失败处置（出现 FAIL 或 P0 时）

```json
{
  "questions": [{
    "question": "用例 <id> 失败：<现象>，基线 <last_status>，本次 <current>。如何定性？",
    "header": "Gate 2 失败处置",
    "options": [
      {"label": "重跑一次再判", "description": "先排除抖动"},
      {"label": "确认 REGRESSION", "description": "存量退化，阻断"},
      {"label": "标 NEW_ISSUE", "description": "新问题，按严重级处理"},
      {"label": "修后重跑", "description": "应用修复建议再验"},
      {"label": "我来定论", "description": "我给出结论，照此记录"}
    ]
  }]
}
```

### Gate 3 — 回流锁基线（报告完成后）

```json
{
  "questions": [{
    "question": "是否把用例 <ids> 写入 evals/baseline.json 并将版本升到 <version>？",
    "header": "Gate 3 回流锁基线",
    "options": [
      {"label": "是，写入并升版本", "description": "确认回流并锁定新基线"},
      {"label": "否，只交付报告", "description": "不改基线"},
      {"label": "取消", "description": "不回流也不交付"}
    ]
  }]
}
```

## 工作流（5 阶段）

### 阶段 1：盘点与变更识别

确定目标目录与同级技能根目录；若在 Git 仓库中，用 `git status` / `git diff` 判断是新增还是修改，并锁定改动点；读取 `evals/baseline.json`，区分 `tier: core` 与 `tier: standard` 用例。

### 阶段 2：静态扫描与路由碰撞提示

```
python <verifier_dir>/scripts/static_scanner.py --target <target_skill_dir> --skills-root <skills_root>
```

关注结构规范、description 边界、语法错误、危险调用、硬编码密钥、隐式环境变量、未包裹的写操作/网络调用，以及和其他技能 description 的词面重叠。P0/P1 需处置，P2 仅作提示。

### 阶段 3：一轮对齐"好与坏"

执行 Gate 1：给出自动草案（绝对不能做的红线、除不报错外必须满足的 2~3 条成功标准、不该触发的负样本与挡板场景），用 `question` 工具确认并等待。只有用户明确确认后才进入阶段 4；用户补充时按其补充修订草案后重问。

### 阶段 4：沙箱干跑

合并基线存量用例与本次新增/边界用例。对 Python 脚本逐条执行：

```
python <verifier_dir>/scripts/sandbox_runner.py --target <target_skill_dir> --script scripts/<name>.py \
  --args-json '["--input","foo"]' --mock-json '{"dry_run":true,"external_calls":{"api":{"status":200}}}'
```

脚本侧通过 `verifier_guard` 拦截写操作与外部调用。对纯指令/路由类用例，用阶段 3 的标准做近似判断。记录触发决策、工具调用、退出码、stdout/stderr 与沙箱文件变更。

### 阶段 5：报告与回流

调用简版报告生成器：

```
python <verifier_dir>/scripts/audit_report.py --target <target_skill_dir> --input-json '<payload.json 或内联 JSON>'
```

`payload` 字段：`skill_name`、`change_type`、`commit_sha`、`sandbox_and_mock`、`gate_decision`、`gate_reason`、`cases`（`id/tier/input/expected_trigger/actual_trigger/passed/transition/note`）、`findings`（`severity/category/detail/status`）、`reflux_and_baseline`、`signoff`。未填 `transition` 时，失败用例标为 `FAIL_PENDING_CONFIRM`，不会自动变成 `REGRESSION`。

回流规则：

- 生成报告前先执行 Gate 2 处置所有 FAIL/P0；未定性的失败只能写 `FAIL_PENDING_CONFIRM`。
- 报告生成后执行 Gate 3：只有用户明确确认回流，才把新红线、边界/负样本与有效挡板配置写入 `evals/baseline.json` 并递增版本号。
- Gate 3 未通过或存在未解决的 `REGRESSION`/P0 时保持阻断，不锁基线；用户不在就停在断点，只交付报告。
- 应用修复建议后重跑一轮，确认问题解决且存量零退化，再回到 Gate 3。

## 已知边界

- 路由碰撞是词面启发式，不是语义等价判定；阈值仅为提示。
- 触发决策是 agent 近似判断，不是宿主路由的实测结果。
- 沙箱是目录隔离 + 挡板约定，不是 OS 级强制隔离。
- `manifest` / 数字签名 / 双签 / 变更单号不在个人版范围内，报告仅作开发留痕。
- 不做多跑统计：抖动由重跑一次 + 人工确认处理。
