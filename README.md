# skill-verifier

本地开发者个人使用的 AI 代理技能验收工具：对新增/修改的技能做静态体检、沙箱干跑、四维排坑、存量基线比对、用例回流，并生成一份可读的本地审计报告。运行时零第三方依赖，不做企业合规门禁。

## 快速开始

```bash
VERIFIER=/data/skill-verifier/skill-verifier
TARGET=<目标技能目录>
ROOT=<同级技能根目录>

python3 -m py_compile $VERIFIER/scripts/*.py
python3 $VERIFIER/scripts/static_scanner.py --target $TARGET --skills-root $ROOT
PYTHONPATH=$VERIFIER/scripts python3 $VERIFIER/scripts/sandbox_runner.py \
  --target $TARGET --script scripts/<name>.py \
  --args-json '[]' --mock-json '{"dry_run":true,"external_calls":{"api":{"status":200}}}'
python3 $VERIFIER/scripts/audit_report.py --target $TARGET --input-json <payload.json>
```

## 目录

```text
/data/skill-verifier/
├── AGENTS.md                    权威开发指令
├── README.md                    本文件
├── 维护方案.md                   维护索引与规则
├── opencode.json                opencode 注入文档与权限
├── convention/00-编码规约.md      编码与验证规约
├── docs/                        架构、数据契约、原始需求对话
├── skill-verifier/              元技能 SKILL.md + 4 个脚本 + 基线模板
└── .opencode/                   项目技能与 /bootstrap-docs 命令
```

## 文档指引

- `AGENTS.md`：开发指令的唯一权威入口（命令、不变量、联动更新、验证与完成标准、提交规则）。
- `convention/00-编码规约.md`：编码与验证规约原文。
- `opencode.json`：opencode 自动注入的文档与权限配置。
- `docs/ARCHITECTURE.md`：模块、数据流、不变量与扩展点。
- `docs/DATA_CONTRACTS.md`：`baseline.json`、payload、mock、findings 的字段契约。
- `维护方案.md`：文件职责、标准流程、维护规则与已知边界。
- `skill-verifier/SKILL.md`：元技能 5 阶段工作流，验收目标技能时由 agent 按它执行。

## 产物与约定

- 报告输出：`<target_skill_dir>/evals/audit_runs/<run_id>/audit_report.md`，`run_id` 带随机后缀，不覆盖历史。
- 存量基线：`<target_skill_dir>/evals/baseline.json`，首次验收可从 `skill-verifier/evals/baseline.template.json` 冷启动。
- 挡板接入：技能脚本可复制 `skill-verifier/scripts/verifier_guard.py` 到自身 `scripts/`，或设置 `PYTHONPATH`。
- 临时沙箱在系统临时目录，运行结束自动删除；`__pycache__/` 与 `evals/audit_runs/` 不提交。
- 原始需求 `docs/discussion.pdf` 只读，不注入 opencode 上下文。
