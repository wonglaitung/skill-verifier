# skill-verifier

> 一句话：把"改了提示词怕弄坏老用例"变成可复现的本地验收闭环——能由代码判定的交给脚本，语义判断由 agent 近似并标注，人只对红线与放行拍板。

## 1. 定位

- **是什么**：本地开发者个人使用的 AI 代理技能验收工具。输入一个新增/修改的技能目录，输出一份可读的本地审计报告，并把确认过的新用例回流成存量基线。
- **怎么工作**：人/AI 在环里维护基线、红线与负样本；代码确定性地做静态体检、沙箱干跑、挡板拦截、文件快照、门禁判定与报告生成。
- **不是什么**：企业合规门禁、运行时 LLM 评测平台、宿主路由实测器、OS 级沙箱、Web UI。
- **边界**：所有数据留在本地；零第三方依赖（Python 3.10 标准库）；不做签名/哈希链/双签/变更单号、多跑统计、CI 平台集成。

## 2. 快速开始

无需安装依赖：

```bash
cd <仓库根目录>
VERIFIER=./skill-verifier
TARGET=<目标技能目录>
ROOT=<同级技能根目录>

# 语法检查
python3 -m py_compile $VERIFIER/scripts/*.py

# 版本与自检
python3 $VERIFIER/scripts/skill_versions.py --check
python3 $VERIFIER/scripts/selfcheck.py

# 阶段 2：静态体检 + 路由碰撞提示
python3 $VERIFIER/scripts/static_scanner.py --target $TARGET --skills-root $ROOT

# 阶段 4：隔离沙箱干跑（dry-run 默认开启）
PYTHONPATH=$VERIFIER/scripts python3 $VERIFIER/scripts/sandbox_runner.py \
  --target $TARGET --script scripts/<name>.py \
  --args-json '[]' --mock-json '{"dry_run":true,"external_calls":{"api":{"status":200}}}'

# 阶段 5：生成报告
python3 $VERIFIER/scripts/audit_report.py --target $TARGET --input-json <payload.json>
```

- `--skills-root` 省略时用目标目录的父目录；路由碰撞只是 P2 提示，不是门禁。
- 技能脚本预设接入挡板：直接复制 `skill-verifier/templates/script_with_guard.py`，它已从 `OPENCODE_INSTALL_ROOT` 解析 `verifier_guard.py`；写操作走 `execute_write`，网络调用走 `call_external`。
- 报告写到 `<target>/evals/audit_runs/<run_id>/audit_report.md`，`run_id` 带随机后缀，不覆盖历史。
- 在 opencode 里也可以说"用 skill-verifier 验收 `<目标技能目录>`"，由 [SKILL.md](skill-verifier/SKILL.md) 编排 5 阶段流程。技能与命令**不是热加载**，改完 `.opencode/` 要重启 opencode。

## 3. 运行时链路

```mermaid
flowchart TD
    A["新增 / 修改技能"] --> B{"有 evals/baseline.json?"}
    B -- 否 --> C["冷启动：从零生成正/负/边界用例"]
    B -- 是 --> D["加载基线：先跑 core/standard 存量用例"]
    C --> S["static_scanner.py<br/>静态体检 + 路由提示"]
    D --> S
    S --> Q["Gate 1 好坏标准<br/>冷启动从零确认；重跑只确认变更"]
    Q --> X["sandbox_runner.py + verifier_guard.py<br/>临时沙箱 · dry-run · 挡板"]
    X --> F{"出现 FAIL / P0?"}
    F -- 是 --> G2["Gate 2 失败处置<br/>重跑 / REGRESSION / NEW_ISSUE"]
    F -- 否 --> J["四维归因 + 近似触发判断"]
    G2 --> J
    J --> R["audit_report.py → audit_report.md"]
    R --> G3["Gate 3 回流锁基线"]
    G3 -- 冷启动 --> N["创建 baseline v1.0.0"]
    G3 -- 重跑 --> U["更新 baseline，版本递增"]
```

### 首次验收 vs 后续重跑

| 维度 | 第一次跑（冷启动） | 之后的重跑（有基线） |
| :--- | :--- | :--- |
| 前置条件 | 目标下没有 `evals/baseline.json` | 已有 baseline，含 core/standard 用例与 `last_status` |
| Gate 1 | 从零确认红线、成功标准、负样本、挡板 | 复用基线标准，只确认本次改动或模糊点 |
| 测试集 | 从零生成正/负/边界用例 | 先跑存量用例，再补本次新增用例 |
| 判定标签 | `NEW_PASS` / `NEW_ISSUE` / `FAIL_PENDING_CONFIRM` | 可算出 `RETAINED` / `REGRESSION` / `FIXED` / `NEW_ISSUE` |
| 门禁重点 | core 失败或 P0 阻断；没有"退化"概念 | 重点抓 `PASS -> FAIL` 的存量退化；core 退化直接阻断 |
| Gate 3 | 决定是否**创建**第一版基线 | 决定是否**更新**基线并递增 `baseline_version` |
| 用户感受 | 慢、要定义标准、要决定基线 | 快、主要看"老用例有没有掉"、只决定是否回流 |

关键点：第一次跑如果没有在 Gate 3 锁定基线，下一次仍然是冷启动；只有 `baseline.json` 落盘后，重跑才会出现 `REGRESSION`。

语法、危险模式、文件变更、退出码由代码裁决；"这个输入会不会触发该技能"由 agent 按 SKILL.md 与同库描述近似判断，报告里必须标注，不冒充宿主路由实测。

## 4. 判断权分层

技能 = **AI-in-the-loop 的 SOP**，不是自动执行器。两条旅程：**首次验收 / 修改后验收 → 失败处置与回流**。

| 判断权 | 负责什么 |
| :--- | :--- |
| AI | 静态结果解读、好坏标准草案、四维归因、触发近似判断、修复/瘦身建议 |
| 人 | 红线与成功标准、是否接受默认值、单次失败是否确认退化、是否放行、是否锁基线、是否提交 |
| 代码 | 语法/AST/危险模式、沙箱执行与文件快照、dry-run 拦截、门禁计算、报告生成 |

原则：**AI 的判断是否决；凡涉及存量基线、退化确认与放行，必须人拍板。** 失败用例先标 `FAIL_PENDING_CONFIRM`，重跑一次或人工确认后才写 `REGRESSION`。三个不可跳过的断点（Gate 1 好坏标准 / Gate 2 失败处置 / Gate 3 回流锁基线）及提问模板见 [SKILL.md](skill-verifier/SKILL.md)。

## 5. 报告内容

`audit_report.md` 固定 7 节：

1. 运行信息（run_id、时间、目标技能、变更类型、Git、关键文件 SHA-256 指纹）
2. 隔离与挡板声明（沙箱、dry-run、挡板摘要）
3. 门禁结论（PASS / BLOCKED / 人工放行，附统计）
4. 用例结果表（tier、输入摘要、期望/实际触发、标签、备注）
5. 问题与归因（四维分类、严重级、根因、处置）
6. 改进与回流（修复摘要、回流用例、基线版本）
7. 人工确认（确认人、时间、备注）

它是**开发留痕**，不是合规审计凭证：没有 manifest、数字签名、双签或变更单号。

## 6. 资产层

| 层 | 回答什么 | 当前内容 | 怎么改 |
| :--- | :--- | :--- | :--- |
| [skill-verifier/SKILL.md](skill-verifier/SKILL.md) | 验收怎么走 | 5 阶段流程、1 轮反问、门禁与回流规则 | 改流程时同步 `维护方案.md` 与本文命令 |
| [static_scanner.py](skill-verifier/scripts/static_scanner.py) | 静态有什么坑 | 结构、危险模式、AST 风险、环境变量、路由词面提示 | 顶部常量 + 扫描函数 + `DATA_CONTRACTS.md` findings 段 |
| [sandbox_runner.py](skill-verifier/scripts/sandbox_runner.py) / [verifier_guard.py](skill-verifier/scripts/verifier_guard.py) | 怎么安全跑 | 临时沙箱、挡板环境变量、写/外部调用拦截、事件脱敏 | 改 Guard 时必须保持 dry-run 不调用真实函数 |
| [evals/baseline.template.json](skill-verifier/evals/baseline.template.json) + 目标技能 `evals/baseline.json` | 怎么算对 | core/standard 用例、断言、挡板默认配置、版本 | 回流递增版本；core 只增不删 |
| [skill_versions.py](skill-verifier/scripts/skill_versions.py) / [selfcheck.py](skill-verifier/scripts/selfcheck.py) | 版本与自检 | `metadata.version` 校验/递增；语法、静态、预设符合性、沙箱、报告自检 | 改脚本或流程时同步 `AGENTS.md` 与本文 |
| [docs/DATA_CONTRACTS.md](docs/DATA_CONTRACTS.md) | 字段怎么填 | baseline / payload / mock / findings schema | 改 schema 时同步 SKILL.md 与脚本 |

架构与不变量见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)，维护规则见 [维护方案.md](维护方案.md)，字段以 `DATA_CONTRACTS.md` 为权威摘要。

## 7. 门禁与验证

只有改动代码、脚本或资产层时才需要完整验证：

```bash
python3 skill-verifier/scripts/skill_versions.py --check
python3 skill-verifier/scripts/selfcheck.py
```

- `selfcheck.py` 固定覆盖：语法、静态扫描、沙箱挡板，以及 `PASS` / `BLOCKED` / `WAIVED_WITH_APPROVAL` / `FAIL_PENDING_CONFIRM` 四条报告门禁。
- 不建完整测试套件；自检之外，新增/修改脚本时仍用样例技能人工跑静态扫描、dry-run 沙箱、报告生成三条命令。
- 失败路径必须验证：单次 FAIL 标 `FAIL_PENDING_CONFIRM`；core 失败（含 `NEW_ISSUE`）、显式 `REGRESSION` 或 P0 阻断；人工放行需 `WAIVED_WITH_APPROVAL` + 签核。
- 提交前确认：无占位符残留、`opencode.json` 可解析、`instructions` 路径均存在、无 `__pycache__/` 或 `audit_runs/` 被提交。
- 自检夹具在 `evals/smoke-fixture/`；真实验收仍使用目标技能目录。

## 8. 版本与安装包同步

- 版本源：`skill-verifier/SKILL.md` 的 `metadata.version`。流程或脚本语义变化时执行 `python3 skill-verifier/scripts/skill_versions.py --bump`。
- 安装包快照：`<opencode-installer-dir>/portable-installer/runtime/skill-verifier-bundle` 由外部刷新脚本按本仓库 Git commit 生成，并写 `manifest.json`，记录 commit、branch、dirty、逐文件 sha256 与入口技能版本/hash。
- 本仓库不手改安装包快照，也不在打包时隐式读取本仓库。源仓库必须干净后刷新；manifest 对不上就拒绝打包。
- 版本号是人工标记，内容一致性由 manifest 的 commit + 文件 hash 保证。

## 9. 示例与命令入口

| 入口 | 作用 |
| :--- | :--- |
| [AGENTS.md](AGENTS.md) | AI 必须遵守的项目规则、不变量、联动更新表与完成标准 |
| [skill-verifier/SKILL.md](skill-verifier/SKILL.md) | 元技能：验收目标技能时由 agent 按它执行 5 阶段 |
| [.opencode/skills/project-docs-bootstrap](.opencode/skills/project-docs-bootstrap/SKILL.md) | 新项目一键生成最小必要文档集 |
| `/bootstrap-docs` | 上面的技能对应的斜杠命令 |
| [.opencode/commands/](.opencode/commands/) | 项目命令目录 |
| [opencode.json](opencode.json) | 自动注入的文档与命令权限 |

低层命令按需使用，参数结构见 [DATA_CONTRACTS.md](docs/DATA_CONTRACTS.md)：

```bash
python3 skill-verifier/scripts/static_scanner.py --target <技能目录> --skills-root <技能根目录>
python3 skill-verifier/scripts/audit_report.py --target <技能目录> --input-json '<payload.json>'
```

## 10. 闭环与边界

改技能 → 静态扫描 + 沙箱挡板干跑 → 抓退化与四维坑 → 精准修复 → 用例回流 + 锁基线 → 下次改动自动成为存量防线。是**人/AI 在改资产，不是系统自己学会**。

「稳」的边界：

- **会越来越稳**：见过的红线、边界、负样本与挡板配置进入基线；同类问题不再犯第二次。
- **不会自动变稳**：同义/跨语言的路由碰撞、宿主真实路由决策、OS 级副作用、模型抖动仍需人工介入。
- 沙箱是目录隔离 + 挡板约定；脚本不接入 Guard 时仍可能有真实副作用，静态扫描报 P1。
- 报告只作开发留痕；不做多跑统计，抖动靠重跑一次 + 人工确认处理。

原始需求对话在 [docs/discussion.pdf](docs/discussion.pdf)，只读，不注入 opencode 上下文。
