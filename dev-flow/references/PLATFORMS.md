# 跨平台适配（PLATFORMS）

`dev-flow` 的核心流程不依赖特定平台，本表只记录不同 Agent 平台在子代理调用、计划确认与配置文件上的差异。

## 1. 主流平台能力对照

| 能力 | Claude Code | OpenCode | Codex | DeepSeek Harness (`dsh`) | Antigravity |
|---|---|---|---|---|---|
| 独立子代理 | Agent / Task 工具（`subagent_type`、`model`、`run_in_background`） | 原生 subagent（独立 child session，`@` 提及或 task 工具） | 原生 subagent（独立线程，默认 `max_threads=6`） | 原生 subagent 插件（`dsh-tool-subagent`） | `invoke_subagent`（`self` / `research` / 自定义类型） |
| 编写类续用 | 派发时命名，`SendMessage` 续用（同主会话有效） | 支持则续用，否则重派并附交接文件 | 支持则 resume，否则重派并附交接文件 | 支持则续用，否则重派并附交接文件 | 用返回 `conversationId` 调 `send_message` 续用 |
| 只读隔离 | `Explore` 类型（提示词禁令仍须附带） | 只读 subagent / `permission: deny` | `sandbox_mode = read-only` | 沙盒与审批模式配合提示词禁令 | `research` 只读子代理（或自定义关闭写工具的子代理） |
| 计划确认（卡点 1） | plan 模式用 `ExitPlanMode` 卡片；其他模式提醒看 `PLAN.md` | 受限 Plan 主 agent；或纯文字暂停提醒看 `PLAN.md` | 审批模式（approval modes）；或纯文字暂停提醒看 `PLAN.md` | `/plan` 模式下用 `exit_plan_mode` 供 `Approve` / `Keep planning`；其他模式纯文字暂停提醒看 `PLAN.md` | 写带 `UserFacing: true`、`RequestFeedback: true` 的计划 Artifact 卡片（多选用 `ask_question`）；或纯文字暂停附 `PLAN.md` 链接 |
| 强制入口提醒 | `settings.json` 配 `UserPromptSubmit` hook | 全局 `AGENTS.md`（兼容 `~/.claude/CLAUDE.md`） | `config.toml` / `hooks.json` 配命令型 `UserPromptSubmit` hook + `AGENTS.md` | 全局 `~/.dsh/AGENTS.md` 或 hook 插件 | 全局规则 / `GEMINI.md` |
| 技能目录 | `~/.claude/skills/` | 自有目录 + 兼容 `~/.claude/skills/`、`~/.agents/skills/` | `~/.codex/skills/`、`~/.agents/skills/` | `~/.dsh/skills/` 或配置目录 | `~/.gemini/config/plugins/` 或工作区技能目录 |
| 关键配置红线 | `settings.json` | `opencode.json` | `config.toml` | profile 配置与 `settings.yaml` | 插件与全局规则配置 |

说明：
- 计划卡片只是辅助展示方式，卡点的核心是暂停并等待用户明确确认；其他未列出的 Agent 优先使用内置计划审阅入口，无内置入口时直接文字暂停并提醒查看 `.devflow/PLAN.md`。
- 本机若已安装对应具名 agent（如 Claude Code 的 `code-reviewer`、`test-automator`），可直接复用，但隔离禁令、数据边界声明与预算块仍须照常写入 prompt。
- 三家以上共用一份源码时，可将技能放在 `~/.agents/skills/dev-flow`，其余目录通过软链接指向。
- 平台没有内置 `code-review` 或 `security-review` 时，新建 1 个只读审查代理审查本次 diff：代码部分查吞异常、丢数据、资源不释放、硬编码密钥；安全部分按 [release.md](release.md) 阶段 6 的清单核对与本次改动有关的条目。

## 2. 模型档位分配原则

流程文档不绑定具体版本号，仅按两档分配，各平台选用当前对应的可用模型：
- 高推理档：调研、方案、盲审、测试设计、核心代码编写、裁判、安全审计。标准档核心模块编码如平台提供多档高推理模型，可在开发开始前问用户一次并沿用。
- 常规档：接口同步、文档回写、代码地图更新等机械性任务（不含修改测试夹具，后者属于测试设计代理职责）。

## 3. 不支持独立子代理时的降级做法

- 方案一：同一会话内分角色顺序执行，切换角色前清空上下文，仅重读交接文件（`INTERFACE.md`、`PLAN.md`）。隔离最弱，仅作兜底。
- 方案二：请用户手动开新会话承担审查或裁判，仅粘贴交接文件。隔离彻底，需用户配合。
