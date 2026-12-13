---
name: project-docs-bootstrap
description: Use when starting a new project or when a project lacks agent guidance docs; one-command bootstrap generates AGENTS.md, opencode.json, README.md, convention/00-编码规约.md and conditional docs/ARCHITECTURE.md + docs/DATA_CONTRACTS.md. Triggers on “建项目文档”“一键配置”“bootstrap docs”“新项目配置”“AGENTS.md”.
---

# Project Docs Bootstrap

为项目一次性生成"让 opencode 能正确编码"的最小必要文档集。原则：**够用、权威、不过度工程化**。

## 适用范围

- 新项目，或已有代码但没有 `AGENTS.md` / `opencode.json` 的项目。
- 不用于只改一两行代码的日常任务。
- 不用于给已有成熟文档体系做大改；此时只补充缺失项。

## 执行步骤

### 1. 盘点（先读，不写）

- 列出项目根目录与主要子目录；识别语言/框架：读 `pyproject.toml`、`package.json`、`go.mod`、`Cargo.toml`、`Makefile`、`requirements*.txt`、`uv.lock` 等存在的文件。
- 读已有 `README.md`、`AGENTS.md`、`opencode.json`、`.opencode/` 结构、CI 配置。
- 判断是否有真实的数据契约：JSON/YAML schema、配置模型、API 请求/响应、DB 模型、生成物。
- 判断项目复杂度：模块数、是否有多阶段流水线或外部依赖。

### 2. 最多一轮确认

若信息已足够，直接按推断推进并在结束时写明默认假设。仅在以下情况提问一次：项目定位不明、测试/构建命令无法推断、是否存在数据契约不确定。

### 3. 生成文件

按模板目录 `templates/` 中的文件生成。**已存在的文件不得覆盖**；如需补充，先向用户展示差异并征得同意。`opencode.json` 必须合并而非替换，保留所有未涉及的原有字段与 `$schema`。

| 文件 | 生成条件 | 模板 |
| :--- | :--- | :--- |
| `AGENTS.md` | 总是（缺失时） | `templates/AGENTS.md.tmpl` |
| `opencode.json` | 缺失时生成；存在时只补 `instructions` 等缺字段 | `templates/opencode.json.tmpl` |
| `README.md` | 缺失时 | `templates/README.md.tmpl` |
| `convention/00-编码规约.md` | 总是（缺失时） | `templates/CONVENTIONS.md.tmpl` |
| `docs/ARCHITECTURE.md` | 模块 ≥3 或有多阶段流水线/外部系统时 | `templates/ARCHITECTURE.md.tmpl` |
| `docs/DATA_CONTRACTS.md` | 存在 JSON/YAML/API/DB 契约时 | `templates/DATA_CONTRACTS.md.tmpl` |

明确不要生成：`lessons.md`、`progress.txt`、`CONTRIBUTING.md`、CI、Makefile、完整测试套件。它们是长期演进产物，不是初始配置；等同类坑出现两次或项目分阶段扩张时再补。

### 4. 填写规则

- 所有 `{{PLACEHOLDER}}` 必须被真实内容替换，生成后不得残留占位符。
- 命令必须来自盘点结果，**不要发明**不存在的命令、路径或依赖；无法确定的写"待补充"并列入第 2 步提问。
- `opencode.json.instructions` 只放短小权威文档：`AGENTS.md`、存在的 `docs/ARCHITECTURE.md`、存在的 `维护方案.md`。不要把长日志或整份 PDF 放进去。
- 按检测到的栈把 install/test/lint/typecheck/build/run 命令加入 `opencode.json.permission.bash` 允许规则；破坏性命令（`rm *`、`git commit*`、`git push*`）保持 `ask`。权限规则按**最后匹配生效**，因此宽泛的 `"*": "ask"` 必须放在最前，具体允许规则放在其后。
- 仅当项目已有 linter 时添加 `formatter` 段；没有就省略。
- 文档语言跟随已有 README；没有 README 时用中文。

### 5. 验证与收尾

- 校验生成的 `opencode.json` 可被解析为 JSON，且 `instructions` 中每个路径都存在。
- 跑一次项目已有的最低成本验证命令（如 `python -m pytest -q`、`npm test -- --run`、语法检查）；不存在就至少检查生成文件非空。
- 输出清单：新建了哪些文件、跳过了哪些、做了哪些默认假设、需要用户确认的待补充项。
- 明确提醒：**opencode 配置不是热加载，需退出并重启后才生效。**
- 不要自动执行 `git commit`。

## 质量底线

- `AGENTS.md` 是唯一权威入口：目录图、命令、不变量、联动更新表、验证与完成标准、提交规则。
- 规约放 `convention/00-编码规约.md`，`AGENTS.md` 指向它，不复制全文；规约必须包含"高影响动作必须人工拍板"一条（用 `question` 给选项与证据、等待明确确认，不得从沉默推断批准）、"设计与验证自检"一条（入口/分支、不变量、验收与未覆盖项、代码/文档/报告一致性、最小闭环），以及"不硬编码绝对路径"一条（用相对路径或占位符）。
- 数据契约写清字段、类型、枚举、默认值、示例和校验方式，避免让 agent 去读源码猜 schema。
- 宁可少写，不要写错；错误文档比没有文档更有害。
