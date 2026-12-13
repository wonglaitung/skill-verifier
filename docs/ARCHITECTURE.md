# 架构说明 — skill-verifier

## 职责与边界

本工具是**本地开发者个人使用的技能验收器**，在新增或修改 AI 代理技能时介入：静态体检、沙箱干跑、四维排坑、存量退化门禁、用例回流、可读报告。

不做：企业合规门禁、签名/哈希链/双签/变更单号、OS 级强制隔离、多跑统计、语义相似度模型、CI 平台。运行时零第三方依赖，仅用 Python 3.10 标准库。

## 模块结构

```text
skill-verifier/
├── SKILL.md                       元技能主指令：5 阶段流程、反问、门禁、回流
├── scripts/
│   ├── static_scanner.py          静态体检 + 路由词面碰撞提示
│   ├── sandbox_runner.py          临时目录沙箱、挡板环境变量、限时执行、文件快照
│   ├── verifier_guard.py          技能脚本侧：dry-run 拦截写/外部调用、故障模拟、事件脱敏
│   ├── audit_report.py            payload → 单份 audit_report.md（含版本指纹）
│   ├── skill_versions.py          校验/递增 metadata.version
│   └── selfcheck.py               语法/静态/沙箱/报告自检
└── evals/
    ├── baseline.template.json     目标技能存量基线模板
    └── smoke-fixture/             自检夹具
```

`.opencode/` 下的 `project-docs-bootstrap` 技能与 `/bootstrap-docs` 命令只负责新项目文档初始化，与验收运行时无关。

## 版本与同步边界

本仓库是 source of truth。`SKILL.md` 的 `metadata.version` 是人工版本标记；安装包快照由 `/data/opencode` 的刷新脚本按本仓库干净 Git commit 生成，manifest 记录 commit、branch、dirty、逐文件 sha256 与入口技能 hash。本仓库不直接修改安装包生成物，也不依赖安装包路径运行。

## 数据流

```text
SKILL.md / git diff / 同级技能
        ↓ 阶段 1-2：资产盘点 + static_scanner
findings（P0/P1/P2）
        ↓ 阶段 3：最多 1 轮人工确认
红线 / 成功标准 / 负样本 / 挡板配置
        ↓ 阶段 4：sandbox_runner + verifier_guard
用例轨迹（触发决策 / 退出码 / stdout / 文件变更 / Guard 事件）
        ↓ agent 四维归因 + 近似触发判断
payload{cases, findings, ...}
        ↓ 阶段 5：audit_report.py
evals/audit_runs/<run_id>/audit_report.md
        ↓ 人工确认后
evals/baseline.json 追加用例 + 版本递增
```

字段细节见 `docs/DATA_CONTRACTS.md`。

## 关键数据模型

- **baseline.json**：目标技能的存量用例集，`cases[].tier` 区分 core/standard，`mock_defaults` 给出默认挡板，`last_status` 是上次通过状态。
- **mock 配置**：`dry_run` 与 `external_calls[channel]`，支持 `status/body/response/delay_ms/timeout/raise_error/result`。
- **findings**：`severity`（P0/P1/P2） + `category`（四维） + `detail`，由静态扫描或人工归因产生。
- **payload**：`audit_report.py` 的输入，承载 cases、findings、门禁结论、回流与签核信息。
- **audit_report.md**：单份可读报告，含运行信息、隔离声明、门禁统计、用例表、问题表、回流与确认。

## 不变量

1. `verifier_guard.call_external` 在 dry-run 且无挡板时**不得调用 real_fn**，必须返回安全模拟响应。
2. 未显式给 `transition` 的失败用例只能标 `FAIL_PENDING_CONFIRM`，不得自动写 `REGRESSION`。
3. 门禁阻断条件：任一 `core` 用例失败（含冷启动 `NEW_ISSUE`）、确认的存量退化（`PASS->FAIL`）或 P0 问题；人工放行必须显式 `WAIVED_WITH_APPROVAL` 且有签核，否则保持 `BLOCKED`。
4. 报告输出只写目标技能的 `evals/audit_runs/<run_id>/`，`run_id` 带随机后缀；不覆盖历史。
5. 沙箱使用系统临时目录，不写真实业务目录；静态扫描对未接入 Guard 的写/网络调用报 P1。
6. 安装包快照必须来自本仓库干净 commit；`metadata.version` 只是标记，内容一致性由 manifest 的 commit 与逐文件 hash 保证。

## 扩展点

| 想改什么 | 改哪里 |
| :--- | :--- |
| 新增静态检查项 | `static_scanner.py` 顶部常量表 + `scan_python_file` / `parse_skill_md` |
| 调整路由碰撞提示阈值 | `static_scanner.py:scan_routing_collisions` |
| 改挡板行为 | `verifier_guard.py`，但必须保持不变量 1 |
| 改报告字段 | `audit_report.py:build_report` + `docs/DATA_CONTRACTS.md` |
| 改 5 阶段流程 | `skill-verifier/SKILL.md` + `维护方案.md` + `README.md` |

## 失败模式与处理

| 失败模式 | 处理 |
| :--- | :--- |
| 目标技能无 `SKILL.md` | 静态扫描报 P0；报告门禁 BLOCKED |
| Python 脚本语法错误 | AST 解析失败报 P0，不继续该脚本的 AST 检查 |
| 脚本未接入 Guard 且有写/网络调用 | 静态扫描报 P1；报告提示真实副作用风险 |
| dry-run 找不到脚本 | 沙箱返回 `ok:false` 与 error，清理临时目录 |
| 执行超时 | 杀进程组，记录 `timed_out:true` 与累计 stderr |
| 单次用例失败 | 标 `FAIL_PENDING_CONFIRM`；重跑一次或人工确认后才写 `REGRESSION` |
| 报告 payload 字段缺失 | 模板默认值兜底；`gate_decision` 未给时按 core 失败、退化数与 P0 自动计算 |
