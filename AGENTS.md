# AGENTS.md — skill-verifier

本地开发者个人使用的 AI 代理技能验收工具：对新增/修改的技能做静态体检、沙箱干跑、四维排坑、存量基线比对、用例回流，并生成一份可读的本地审计报告。运行时零第三方依赖，不做企业合规门禁。

## 第一原则

- **确定性归代码，语义归 agent**：能由代码判定的（语法、危险模式、文件变更、退出码）不用模型猜；提示词触发决策由 agent 近似判断并明确标注。
- **dry-run 绝不调用真实函数**：`verifier_guard` 在干跑下必须拦截写操作与外部调用；未接入 Guard 的写/网络调用记为 P1。
- **单次失败不等于退化**：失败用例先重跑一次或人工确认，确认后才写 `REGRESSION`；这是个人版替代多跑统计的机制。
- **够用即可不做过度工程**：不加签名/哈希链/双签/变更单号/OS 级隔离/CI/完整测试套件。

## 目录

```text
/data/skill-verifier/
├── AGENTS.md                    权威开发指令（本文件）
├── README.md                    快速入口
├── 维护方案.md                   维护索引与规则
├── opencode.json                opencode 自动注入文档与权限
├── convention/00-编码规约.md      编码与验证规约原文
├── docs/
│   ├── ARCHITECTURE.md          模块、数据流、不变量、扩展点
│   ├── DATA_CONTRACTS.md        baseline/payload/mock/findings schema
│   └── discussion.pdf           原始需求对话（只读，不注入上下文）
├── skill-verifier/
│   ├── SKILL.md                 元技能主指令：5 阶段流程与回流规则；metadata.version 为同步版本
│   ├── scripts/
│   │   ├── audit_report.py      报告生成
│   │   ├── sandbox_runner.py    沙箱执行
│   │   ├── selfcheck.py         单文件自检：语法/静态/沙箱/报告
│   │   ├── skill_versions.py    校验/递增 SKILL.md metadata.version
│   │   ├── static_scanner.py    静态体检
│   │   └── verifier_guard.py    挡板与事件记录
│   ├── evals/
│   │   ├── baseline.template.json
│   │   └── smoke-fixture/       自检夹具，不作为真实技能
└── .opencode/
    ├── skills/project-docs-bootstrap/  新项目文档一键生成技能
    └── commands/bootstrap-docs.md      /bootstrap-docs 命令
```

## 命令

```bash
VERIFIER=/data/skill-verifier/skill-verifier

python3 -m py_compile $VERIFIER/scripts/*.py
python3 $VERIFIER/scripts/skill_versions.py --check
python3 $VERIFIER/scripts/selfcheck.py
python3 $VERIFIER/scripts/static_scanner.py --target <目标技能目录> --skills-root <同级技能根目录>
PYTHONPATH=$VERIFIER/scripts python3 $VERIFIER/scripts/sandbox_runner.py \
  --target <目标技能目录> --script scripts/<name>.py \
  --args-json '[]' --mock-json '{"dry_run":true,"external_calls":{"api":{"status":200}}}'
python3 $VERIFIER/scripts/audit_report.py --target <目标技能目录> --input-json <payload.json>
```

项目无 `Makefile`、无依赖清单、无 linter；以上原始命令为准。

## 数据流

```text
SKILL.md / git diff / 同级技能
        ↓ 阶段 1-2
static_scanner 结果（findings）
        ↓ 阶段 3（最多 1 轮人工确认）
红线 / 成功标准 / 负样本 / 挡板配置
        ↓ 阶段 4
sandbox_runner 轨迹 + agent 近似触发判断
        ↓ 阶段 5
payload{cases, findings, ...} → audit_report.py → audit_report.md
        ↓ 人工确认后
evals/baseline.json 追加用例 + 版本递增
```

架构细节见 `docs/ARCHITECTURE.md`，字段 schema 见 `docs/DATA_CONTRACTS.md`。

## 变更流程

- 改代码或设计前先读 `docs/ARCHITECTURE.md`、`docs/DATA_CONTRACTS.md` 和相关脚本；规约以 `convention/00-编码规约.md` 原文为准。
- 涉及基线、门禁放行、共享资产写入与对外提交必须走人工断点，见 `convention/00-编码规约.md` 第 8 条与 `skill-verifier/SKILL.md` 的 Gate 1/2/3。
- 可用技能/命令：元技能 `skill-verifier`（`skill-verifier/SKILL.md`）、`/bootstrap-docs`（新项目文档初始化）。
- 技能与命令不是热加载；新增或修改 `.opencode/` 后需重启 opencode。

### 必须同时更新的地方

| 改动 | 同步更新 |
| :--- | :--- |
| 新增/修改静态检查项 | `static_scanner.py` 顶部常量 + 扫描函数；`docs/DATA_CONTRACTS.md` findings 段；`维护方案.md` 维护规则 2 |
| 调整路由碰撞阈值 | `static_scanner.py:scan_routing_collisions`；`维护方案.md` 维护规则 3 |
| 改挡板行为 | `verifier_guard.py`；保持"dry-run 不调 real_fn"底线；`docs/DATA_CONTRACTS.md` mock 段 |
| 改报告字段 | `audit_report.py:build_report`；`skill-verifier/SKILL.md` payload 字段；`docs/DATA_CONTRACTS.md` payload 段 |
| 改 baseline schema | `evals/baseline.template.json`；`docs/DATA_CONTRACTS.md`；`skill-verifier/SKILL.md` 资产约定 |
| 改 5 阶段流程 | `skill-verifier/SKILL.md`；`维护方案.md`；`README.md` 命令 |
| 改版本或准备同步安装包 | `SKILL.md` 的 `metadata.version`；`README.md` 同步说明；安装包快照由外部刷新脚本按 Git commit 生成，不手改 |

## 测试与验证要求

- 不建完整测试套件；日常回归运行 `python3 skill-verifier/scripts/selfcheck.py`，覆盖语法、静态扫描、沙箱挡板与报告门禁。
- 新增/修改脚本后仍用样例技能人工跑一遍三条命令，检查输出 JSON 与 `audit_report.md` 内容。
- 验证三层：`py_compile`（语法）→ dry-run 沙箱（功能）→ 报告判定（回归）。
- 临时文件用系统临时目录；报告写入目标技能的 `evals/audit_runs/<run_id>/`，不写真实业务目录。
- 失败路径必须验证：单次 FAIL 标 `FAIL_PENDING_CONFIRM`；core 失败（含 `NEW_ISSUE`）、显式 `REGRESSION` 或 P0 阻断，人工放行需 `WAIVED_WITH_APPROVAL` + 签核。
- 提交前至少确认：无占位符残留、`opencode.json` 可解析、`instructions` 路径均存在。

## 代码风格

- Python 3.10，仅标准库，完整类型标注；清晰命名代替注释，代码中不添加注释。
- 异常不要吞；错误信息带文件、用例、通道等上下文。
- 优先小函数、纯函数、显式数据类；避免隐式全局状态。
- 不硬编码凭证；本项目默认不需要任何凭证。

## 常见坑

- **路由碰撞是词面启发式**：中文按二元组切分，同义/跨语言会漏；阈值 `jaccard>=0.18 / coverage>=0.35` 只是提示，调低会更吵。
- **触发决策是近似判断**：不是宿主路由实测；报告中必须标注，不冒充真实结果。
- **沙箱不是 OS 隔离**：脚本不接入 Guard 时仍可能产生真实副作用，静态扫描会报 P1。
- **报告不是合规凭证**：不引入 manifest、数字签名、双签、变更单号。
- **不要依赖抖动统计**：靠重跑一次 + 人工确认处理大模型不确定性。

## 完成标准

一次改动完成需同时满足：

1. `python3 skill-verifier/scripts/selfcheck.py` 与 `python3 skill-verifier/scripts/skill_versions.py --check` 通过。
2. 新增/修改脚本时，样例三条命令仍跑通。
3. 新行为与失败路径均有验证。
4. 文档、配置、基线模板状态一致。
5. 明确报告：改了哪一层、行为或报告变化、是否可提交。

## 提交

- 仅当用户明确要求时提交。
- 若使用 Conventional Commits，AI 编写/修改的提交标题末尾加 `[AI]`。
- 不提交 `__pycache__/`、`evals/audit_runs/`、临时沙箱目录或任何凭证。
