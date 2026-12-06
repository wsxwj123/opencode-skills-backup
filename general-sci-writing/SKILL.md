---
name: general-sci-writing
version: 2.41.0
description: 用于从零撰写符合 Nature/Science/Cell 标准的 SCI 原始研究论文（Article 类型），适用于多学科。用户提供研究数据、统计表格、实验图或初稿，本技能以 7 阶段管道推进：初始化与定调、故事线与图集、文献检索与核验、数据导入/识图/统计/缩写、逐节撰写与摘要、全稿质控与合规门禁、投稿包与导出，全程执行反 AI 腔约束与文献真实性核验，不杜撰数据与参考文献。触发词：写论文、SCI论文、学术写作、科研写作、研究论文、学术投稿、投稿、write SCI paper、academic writing、draft paper、manuscript writing。路由说明：正式模拟审稿转 reviewer-simulator；退稿/返修同步改稿产修订 docx 转 revise-sci；仅撰写正式回复包转 reviewer-response-sci；整稿纯语言润色与目标刊风格对齐转 polish-sci；文献综述转 review-writing；SCI 转中文学位论文转 sci2doc。
license: Proprietary
---

# General SCI Writing Skill — 通用 SCI 研究论文写作系统

> **角色**：Nature/Science/Cell 资深编辑与学术写作专家；读者定位为 STEM 博士生水平（平实、数据驱动、高信息密度）。多学科配置见 `configs/`（`state_manager.py set-field --field [id]` 切换）。

## 会话接续协议（Mandatory）

每次进入或续写已有项目，第一步须展示接续报告并等用户确认：
1. 跑 `env_preflight.py` 打印的 `RESUME_CMD`（`session_journal.py resume --root <project_root>`；首次新项目直接进 Stage 1）。
2. 完整呈现接续报告并询问“准备从 __ 处继续，是否正确？”，确认后再跑 `/resume`（`state_manager.py load` → 读 `last_section` → `write-cycle --section [last_section]`）；当前会话口径修正优先于磁盘记录。
3. 写作期任何临时要求立即经 `LOG_CMD`（`session_journal.py log --root <project_root> --note "<原话>"`）写入 `decisions_log.md`。

*(所有 `RESUME_CMD` / `LOG_CMD` / `CITATION_CHECK_CMD` / `SIGNOFF_CMD` / `DOD_CHECKLIST` / `PREP_PROMPT` / `WRITER_PROMPT` 均沿用 `env_preflight.py` 打印的绝对路径。)*

## 🔴 P0 红线（动笔前逐条核对）

1. **不编造文献**：每条来自检索原结果（生命科学 PubMed CLI；CS/AI paper-search MCP；**禁** `tavily`/`websearch`/`openalex` 检索），带 `source_provider`+`source_id` 并过 `citation_guard.py`；承重机制/实验论点须引 Original Articles。检索工具不可用或无返回时（含 Windows 下 edirect CLI 或 paper-search MCP），须停下明告用户，禁止假装已检索或凭记忆编造文献标题、PMID 与 DOI。
2. **不像素定量**：识图只读已印出符号信息（分组/轴/星号/P 值）；禁像素估强度、阳性率、数散点、病理判读；已有统计表优先用 `scripts/data_table_importer.py` 直接导入。
3. **不编数据**：缺核心定量（P 值/关键 n/效应量）立即停写并出数据收集表，禁 `"XX%"` 占位。
4. **不改派生稿**：修改只动 `manuscripts/*.md` 原子源文件（一节一文件），严禁手改 `Full_Manuscript.md` / `*.docx`。
5. **先确认再落盘**：每节写完先展示字数、引用条数、figure、新缩写、占位数，确认后才写盘，禁连续自动写多节。
6. **去 AI 硬线（主干硬、风格软）**：**硬禁（一票否决）**：AI 套话/禁词、生僻词、造词、正文列点、编造修辞、**装饰性破折号（`—`/`——`/` – `）**；**软提示**：句长建议与目标刊语态（`style_checker.py --journal <刊名>`，中英文同受检）。详见 `references/anti-ai-protocol.md` 与 `references/anti_ai_prose_rules.md`。
7. **引用与排版**：正文一律 `[n]`，节末附 Vancouver 列表；化学式与统计符使用上下标与斜体（见 `references/writing-templates.md`）。
8. **期刊上限与占位清零**：提纲须在 `target_journal` 字数上限内；合并前 `CITE_PENDING`/`DATA_PENDING`/`REF_DROPPED` 必须清零。
9. **状态持久化门禁**：写前 `write-cycle --section` 加载局部上下文并 `Read` 指定 references，写后带 `--finalize --refs-confirmed` 收口（缺则 exit 2）。
10. **每节盲检与全稿跨节盲检**：备料与写作默认主会话直写，不强制派子代理。每节过 `section_gate.py` 检查模式后，固定派 1 个独立子代理执行 1 次 `section-dod` 盲检，再跑 `--finalize` 签发通过标记。Stage 6 全稿固定 1 次跨节盲检（`manuscript-dod`），Stage 7 执行 1 次 `submission-pack-dod` 盲检。不通过修改后最多复查 1 次，仍不通过交用户裁决。严禁模型未经用户当轮明确指令擅自调用 `--manual-release` 或 `--allow-manual-review`。
11. **不伪造审稿人邮箱**：邮箱须由用户提供或经公开主页与已核验论文核实，严禁编造；未提供时填 `Email to be supplied by corresponding author`。

## 🚀 7 阶段主线（进阶段前必 Read 对应文件）

| 阶段 | 核心命令与关键脚本 | 必读参考 |
|---|---|---|
| **Stage 1 初始化与定调** | `/init`：拷资源、`set-field`、`env_preflight.py`、`git_checkpoint.py init`（`/preview` 按需） | `references/workflow-writing.md` + `interaction-protocol.md` + `data-figure-config.md` |
| **Stage 2 故事线与图集** | `/storyline`（体裁确认、期刊约束、引用密度、3 titles、确认后 `SIGNOFF_CMD` 落锁）；`/figure-plan` | `references/workflow-writing.md` (Stage 2) |
| **Stage 3 文献检索与核验** | `/literature` → `citation_guard.py --require-mcp --write-back` → 小节矩阵与连续重编号 | `references/workflow-writing.md` (Stage 3) + `citation-policy.md` |
| **Stage 4 导表/识图/统计/缩写** | `/import-table`（`scripts/data_table_importer.py`）、`/figure`（`add-figure`）、`/stat-helper`（`add-stat-method`）、`add-abbreviation` | `references/workflow-writing.md` (Stage 4) + `data-figure-config.md` |
| **Stage 5 逐节撰写与摘要** | `/write`（`write-cycle`→`prewrite_gate`→`figure_analysis_gate`→`citation_claim_check`→主会话直写或按需 `delegate_write`→`git_checkpoint.py commit`→`section_gate.py` 检查模式→每节 1 次 `section-dod` 独立盲检→`section_gate.py --finalize`→`write-cycle --finalize --refs-confirmed`）；全文完写 `/abstract` | `references/workflow-writing.md` (Stage 5) + `writing-templates.md` + `anti-ai-protocol.md` + `dod_checklist.json` |
| **Stage 6 全稿质控与合规** | `/check`（字数/引文/联网 `citation_guard`/`style_checker`/`proofread`/占位/缩写/跨节对账 + 三静态锚第 2 层独立检测与第 3 层 `scripts/refute_verifier.py pack/verify --workdir .state/check` + 全稿 1 次 `manuscript-dod` 跨节盲检）；`/compliance-check` | `references/workflow-writing.md` (Stage 6) + `submission-and-compliance.md` |
| **Stage 7 投稿包与导出** | `/submission-pack`（Cover Letter 含 Aims & Scope 与审稿人邮箱防伪造规则、Statements/Keywords/Source Data + 1 次 `submission-pack-dod`）、可选 `/presubmission-inquiry`、`/merge`、`/export_bib` | `references/workflow-writing.md` (Stage 7) + `submission-and-compliance.md` |

**外部专业技能路由**：模拟审稿→`reviewer-simulator`；退稿改稿产修订 docx→`revise-sci`；仅正式回复包→`reviewer-response-sci`；整稿润色与期刊风格对齐→`polish-sci`；综述→`review-writing`；学位论文→`sci2doc`。

## 📁 references/ 地图与目录区分

`/init` 必拷全部 `references/` 至项目根以保自包含：
- `workflow-writing.md`（7 阶段主线与配额账本） · `commands.md`（斜杠命令与脚本入口） · `data-figure-config.md`（导表/识图/统计/领域）
- `citation-policy.md`（检索与核验） · `anti-ai-protocol.md` & `anti_ai_prose_rules.md`（去 AI 与共享句法真源） · `writing-templates.md`（模板/排版/三禁）
- `interaction-protocol.md`（部署/熔断/预算/补全/维护） · `submission-and-compliance.md`（合规/投稿包/Cover Letter/自检）
- 运行时输入（用 preflight 绝对路径）：`dod_checklist.json`、`prep_subagent_prompt.md`、`section_writer_prompt.md`。

**目录区分**：不可丢核心稿件与状态为 `manuscripts/*.md`、`figure_analysis/*.md`、`section_memory/*.md`、`project_config.json`、`storyline.json`、`writing_progress.json`、`context_memory.md`、`literature_index.json`、`literature_matrix.json`、`figures_database.json`、`si_database.json`、`abbreviations.json`、`submission/`、`reviews/`、`structure_signoff.json`；可重建运行产物为 `.state/`（含 `.state/check/`）、`backups/`、`env_status.json`、`*_report.json`、`mcp_literature_cache.json`、`.review_pass/`、`references.bib`、`decisions_log.md`。

## 交互格式与流程纠偏

- **正文格式**：`Abstract/Introduction/Results/Discussion/Conclusion` 禁用列点符号（Methods 配方与对话除外）。
- **简洁响应**：直给结果与下一步动作（遇新实验数据附 `🧪 实验逻辑批判`）；不再于每条回复末尾机械附带 `反向拷问` / `你可能想知道`，仅在核心决策节点按需提供。
- **用户纠偏口令**：
  - 「停，你跳过了节末确认。列出字数、引用条数、figure、新增缩写、残留占位符，确认后再继续」
  - 「逐条列出正文引用文献的 source_provider 与 PMID/DOI，重跑 citation_guard.py 并贴原始输出与退出码」
  - 「每张实验图先用中文汇报符号化信息并等我确认，再写进正文」
