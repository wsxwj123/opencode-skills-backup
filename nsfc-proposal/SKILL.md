---
name: nsfc-proposal
version: 2.44.0
description: 用于国家自然科学基金申请书（2026 版模板）的撰写、结构重组与润色。提供两种工作模式：写作模式从零分阶段构建，润色模式导入既有稿件后先行诊断再逐节修订。技能执行逐节签字门禁，强制维持科学假说、研究目标、研究内容与关键科学问题四者的 1:N 拓扑一致性，通过 PubMed CLI 与 paper-search MCP 核验文献真实性，并施加反 AI 腔的中文学术写作约束。字数与页数上限以脚本核算结果为准。触发词：国自然、国家自然科学基金、基金申请书、科研申请、NSFC、标书、本子、面上项目、青年基金。
---

# NSFC 基金申请书技能（2026 版）

本技能覆盖国家自然科学基金申请书（兼顾省基金/自定义模板）的全流程撰写（Write Mode）与诊断式润色（Polish Mode）。规则按需外置至 `references/` 单一真源，正文仅保留启动必读门禁与全链路调度骨架。

## 一、启动前置：解释器探测、跨会话接续与模式握手

1. **Python 解释器探测（会话启动测一次，全程沿用）**：先执行 `python3 --version`；若正常输出版本号则全程用 `python3`；若报未找到、无输出或弹出商店（Windows 0 字节 `python3.exe` 占位），改测 `python --version` 并全程用 `python`；两者均不可用时停下提示用户先安装 Python。
2. **跨会话接续（Mandatory）**：每次进入或续写已有项目时，先执行 `python3 scripts/session_journal.py resume --root <project_root>` 并将接续报告完整呈现给用户，对齐进度确认后再继续；中途新增临时要求立即运行 `session_journal.py log --root <R> --note "<原话>"` 落盘。
3. **模式握手门禁（Mode Handshake Gate，Mandatory）**：在执行任何撰写、诊断、检索或合并命令前，须先确认 `Write Mode`（从零撰写）或 `Polish Mode`（导入既有草稿先诊后改）；若用户首条消息已明说模式则不重复追问，确认后写入项目状态。

## 二、开场监工卡（每次启动必打印，Mandatory；国自然 / 其他基金通用）

确认模式后、生成章节结构前，须将下方监工卡原样输出给用户：

> **【开场监工卡 · 国自然标书 / 其他基金】以下各项为 AI 最易出错的环节：**
> 1. **立意、创新与可行性是中标核心，也是 AI 最易空泛填充的部分**。脚本仅核查字数与条目数，无法判断实质质量，这三部分须由用户逐句审阅把关。
> 2. **诊断引擎的字数、条目数与通过项仅代表格式与内部一致性合规，不代表能中标**。
> 3. **文献须用户亲自抽验**：随机抽选数条文献核对 PMID / DOI，防范杜撰或已撤稿文献。
> 4. **每完成一章须暂停等待用户确认**；若 AI 未停顿连续推进多章，应立即中断。
> 5. **「科学假说（P1 末段）→ 研究目标 → 研究内容 → 关键科学问题」须保持 1:N 拓扑对齐**，AI 将列表呈核，用户须核查是否脱节。
> 6. **科学问题与章节结构须经用户确认并落结构签字后方可开写正文**（硬门禁强制执行）。
> 7. **默认按国自然 2026 模板执行**。若撰写省基金、校基金、企业课题或其他基金/自定义模板，**请现在就说明**；AI 将先读取模板走结构提取，逐条呈核章节顺序与字数上限，未说明则按国自然结构及「科学问题属性四选一」执行。

### 基金归属确认（仅全新项目问一次）

仅当项目根**同时不存在** `project_state.json` 且**不存在** `structure_profile.json`（且用户首条消息未明说基金类型、本会话未问过）时询问一次二选一：**A. 国自然 2026（默认）** 不建任何结构真源，行为全按国自然默认；**B. 其他基金 / 自定义模板** 请用户提供模板路径，按 `references/workflow-write.md` Phase 0 走 `structure_profile.py` 五步结构提取链，确认后落盘 `structure_profile.json`（`funding_scheme: "other"`）。

## 三、核心术语、输入与硬约束

1. **核心符号与 1:N 拓扑一致性**：SQ（科学问题，P1 凝练，无下行字段，由 H/KSQ 的 `mapped_from_sq` 反向链接）为源头；单中心假说 H（写在 `P1_立项依据` 末段）→ O（研究目标，做什么）→ RC（研究内容）→ KSQ（关键科学问题，疑问句，如"XXX能否通过YYY调控ZZZ，其调控规律是什么？"）支持 **1:N 拓扑覆盖**（V-02，无孤立/悬空节点）。概念细则与字段契约见 `references/core-rules.md`。
2. **引用占位符与编号权**：P1 写作阶段只写 `[@key]` 占位符，绝不手写裸数字 `[N]`；合并前跑 `citation_renumber.py renumber --root . --check` 通过后再 `--in-place` 按 P1 首现序统一翻号。P2–P7 禁用编号引文。
3. **2026 模板硬约束（单一真源为 `scripts/word_counter.py`）**：正文 ≤30 页（合并前须同步跑 `word_counter.py page-estimate --detailed` 核验图文表参综合版面预警）、中文摘要 ≤400 汉字、英文摘要 ≤300 词、P3_4 总结 ≤500 字、P4 ≤500 字；研究属性（自由探索类/目标导向类）必选；**科学问题属性**（仅国自然必填：鼓励探索·突出原创 / 聚焦前沿·独辟蹊径 / 需求牵引·突破瓶颈 / 共性导向·交叉融通，非国自然 `funding_scheme: "other"` 豁免）；涉人/动物/生物安全/人类遗传资源须在 P3_1 说明伦理审批或送审计划。
4. **文献检索工具路由（Mandatory）**：生医/临床/药学首选 PubMed CLI（`~/edirect/esearch` / `efetch`，须带 `< /dev/null`）；CS/AI/工程/跨学科及预印本用 paper-search MCP（`search_pubmed` / `search_semantic` / `search_google_scholar` / `search_arxiv` / `search_biorxiv` / `search_medrxiv`）。**严禁**使用 `tavily`、`websearch`、`openalex`/`pyalex`、`webfetch`（脚本触发 `source_provider_forbidden` 硬失败）。所有检索必须串行发起，间隔 ≥1 秒。
5. **非冲突法典**：正文仅在允许场景使用列表（报告可用列表）；P2 禁用编号引用；合并固定将参考文献置于文末。

## 四、执行工作流

### 4.1 独立盲检总则与三步模板（全稿收敛为 3 次：P1 / P2 / P7）

仅 **P1（立项依据）、P2（研究内容）、P7（全文终稿）** 执行独立子代理盲检（不传入主会话写作上下文，严禁主代理自评；若环境无法派生独立子代理，须明告用户交回人工复核）。**P3 改用确定性脚本 `scripts/p3_gate.py`**，P4/P5/P6 走确定性脚本直呈与人工确认。

0. 选清单（条件分支，每个 Phase 盲检前先做这一步）：项目根存在 `data/dod_selection.json` 或 `structure_profile.json` 任一时，先跑 `python3 scripts/dod_project.py project --root . --gate <gate> --out tmp/dod_active_<gate>.json` 产出投影清单，且第 1、3 步的 `--checklist` 改用 `tmp/dod_active_<gate>.json`（pack 与 verify 必须同用一份清单，否则被减免/关闭的项会触发缺漏硬拦）。两份文件都不存在时跳过本步，第 1、3 步直接用全量 `references/dod_checklist.json`。
1. pack：`python3 scripts/delegate_review.py pack --checklist references/dod_checklist.json --gate <gate> --files <files>`
2. 派独立 subagent（Claude Code 用 `academic-blind-reviewer`，其他平台用通用 subagent），仅投递任务包，要求返回结构化 JSON 数组。
3. verify：`python3 scripts/delegate_review.py verify --checklist references/dod_checklist.json --gate <gate> --return <返回.json> [--section <section> --root .]`（P1/P2 传 `--section`/`--root` 写 `.review_pass/<section>.json`；P7 终审省略）。exit≠0 按证据修复，连修 3 次未过提示回滚；exit 0 后须呈核结论并 **HALT 等用户确认**。

### 4.2 Write Mode（完整细则按需 Read `references/workflow-write.md`）

1. **Phase 0**：`env_preflight.py` → `state_manager.py init` + `git_checkpoint.py init` → 确认项目参数与国自然「科学问题属性」（非国自然走 `structure_profile.py` 五步提取链，禁代签）。
2. **Phase 0.5**：逐 RC 五字段问询落 `data/experimental_design.json`（信息已足亦须回放 ✓ 列表确认）→ 国自然项目先将初步凝练的 `SQ-1` 与中心假说 `H-1` 登记入 `data/consistency_map.json`（满足 P1 前置门禁，Phase 1 正文落盘后再修订完善精确表述）→ 用户确认后运行 `SIGNOFF_CMD`（`structure_signoff_gate.py confirm`）落结构签字解锁 `sections/*.md`。
3. **Phase 1（P1 立项依据 · 盲检 1/3）**：串行检索并核验文献 → AI 起草段落级大纲 `tmp/outline_draft.json`（末段写科学假说）→ 用户确认后授意运行 `outline_manager.py confirm` 落盘唯一真源 `data/outline.json`（AI 禁代跑）→ **confirm 落盘之后**运行 `delegate_write.py pack-prep --section P1 --root .` 派备料子代理做大纲级论点核证 → 确认 `data/consistency_map.json` 已预登记初步 `SQ-1`/`H-1` 后跑 `prewrite_gate.py --section P1 --root .` + `write-cycle --section P1` → 主会话以真实摘要核证承重句写入项目根 `claim_evidence.json`（顶层格式 `{"outline_claim_set_hash": "<取自 .prep_task_P1.json>", "rows": [{"section": "P1", "claim_sentence": "...", "is_load_bearing": true, "ref_id": "...", "verdict": "...", "user_confirmed": true}]}`，键必为 `rows`、行内 `section` 必为 `"P1"`）并跑 `citation_claim_check.py --root .` + 逐条确认 → `pack-write` → 撰写子代理（`references/section_writer_prompt.md`）盲写 `[@key]` → `verify-write` → `new_refs` 核验并表 `merge-refs` → 落盘 `sections/P1_立项依据.md` 并 `citation_renumber.py renumber --check` / `--in-place` → 同步修订 `data/consistency_map.json` 中 SQ/H 精确表述 → **`p1-dod` 独立盲检**。
4. **Phase 2（P2 研究内容 · 盲检 2/3）**：`prewrite_gate.py --section P2 --root .` → 非国自然项目先确认 P2 段落计划落 `data/outline.json` → `write-cycle --section P2` → 先 `Read data/experimental_design.json` 再主会话就地写（研究目标段 + 2.1 研究内容 / 2.2 研究方案 / 2.3 技术路线 / 2.4 本项目的特色与创新之处 / 2.5 拟解决的关键科学问题 / 2.6 年度研究计划 / 2.7 预期成果，细则以 `references/workflow-write.md` 为唯一真源）→ `consistency_mapper.py validate --phase 2` → 生成 `sections/figure_prompts.md` → **`p2-dod` 独立盲检**（传 `P2` + `P1` + `proposal_profile.json` + 可选 `structure_profile.json`）。
5. **Phase 3（P3_1–P3_4 · 确定性收口，无盲检子代理）**：`prewrite_gate.py` + `write-cycle` → 写完 `P3_1_研究基础与可行性分析.md`（每个 M 至少一条 F、核心/高风险 M 具 V-12 备选路线，常规技术经 `is_routine=true` 或内置关键词自动豁免）、**动笔 `P3_2` 之前**立即执行 `python3 scripts/p3_gate.py --root . --scope P3_1`（4 项全通自动签发 `.review_pass/P3_1.json` 解除 F10 拦截；失败 exit 1 原子删除既有脏标记）→ 写完 `P3_2`–`P3_4` 后复跑 `python3 scripts/p3_gate.py --root . --scope all`（含全量扫描与 `P3_4` 字数上限）→ 同步状态并停等用户确认。
6. **Phase 4 / 5 / 6（确定性脚本收口，无盲检子代理）**：P4 校验 `word_counter.py check`（≤500 字）与 `humanizer_zh.py scan`；Phase 5 写 B1–B3 与 `data/budget_table.json` 并必跑 `budget_check.py --root .`（exit 1 禁完成）；Phase 6 `load --global` 后写中英文摘要（≤400 字 / ≤300 词）并跑 `word_counter.py check` 与 `humanizer_zh.py scan`。
7. **Phase 7（全文自审与合并 · 盲检 3/3）**：`diagnosis_engine.py full-review` + `consistency_mapper.py validate` + `gate-check --require-mcp` + `humanizer_zh.py scan-all sections` + `word_counter.py check --root . --pages sections` + **综合图文表参页数估算**：
   ```bash
   python3 scripts/word_counter.py page-estimate <total_words> --figures <N> --tables <N> --refs <N> --detailed
   mkdir -p tmp && python3 scripts/section_merger.py merge --sections-dir sections --output tmp/xref_corpus.md --root .
   python3 scripts/structure_outline.py --manuscript tmp/xref_corpus.md --project-root .
   ```
   将图表交叉引用候选呈交用户裁决 → **`p7-dod` 独立盲检** → 通过并经用户确认后执行 `section_merger.py merge`（按需 `merge-docx`）产出 `output/申请书_合并.md` / `.docx`。

### 4.3 Polish Mode（完整细则按需 Read `references/workflow-polish.md`）

0. 导入（旧 `.doc` 先经 `soffice` 转 `.docx`）→ `extract_headings.py` 抽标题真值 → 有标题路 `split_headings.py` / 无标题路 `heading_locate.py` + `headless_heading_prompt.md` 后切分 → Layer 1 `split_audit.py` + `split_concat_check.py` → Layer 2 `split_boundary` 盲检 → 展示拆分表并由用户在本人终端跑 `section_parts.py confirm` 确认归属（终检据此放行 P2 或 P3 小文件）→ 用户授意跑 `structure_signoff_gate.py confirm` 解锁修订；
1. 生成严格评审报告（`diagnosis_engine.py polish-review`）；
2. 与用户议定逐节优先级（`rewrite`/`polish`/`keep`，硬阻断）；
3. 按「学术设计 → 一致性 → 写作风格 → 格式篇幅」逐节修改；
4. 全局一致性修复、综合页数估算与终稿盲检（`p7-dod`）；
5. 合并输出。

## 五、状态同步、按需参考与交付规范

- **必同步状态文件**：每节编辑后同步 `data/consistency_map.json`、`data/literature_index.json`、`data/mcp_literature_cache.json`、`data/manual_review_queue.json`、`context_memory.md`、`project_state.json`、`history_log.json`；若缺失或损坏运行 `python3 scripts/state_manager.py --root . sync-all --auto-fix`。
- **按需加载参考清单（共 10 份单一真源）**：
  - `references/core-rules.md`（目录配置、1:N/V-12 核心机制、文献管理、字段契约、质量门禁、反例与排障手册、Figure Prompt）
  - `references/workflow-write.md`（Write Mode Phase 0–7 完整门禁与 P2 子结构真源）
  - `references/workflow-polish.md`（Polish Mode 六步拆分/归属确认与十维评审体系）
  - `references/scripts-reference.md`（全部脚本 CLI 速查与合并顺序规则）
  - `references/03_写作规范与反AI.md`（段落叙事、反 AI 规则与字符级排版契约）
  - `references/anti_ai_prose_rules.md`（共享句法与节奏规则真源）
  - `references/dod_checklist.json`（DoD 机器可读真源，含 N69 综合页数估算）
  - `references/prep_subagent_prompt.md` / `references/section_writer_prompt.md` / `references/headless_heading_prompt.md`（子代理角色提示词）
- **交付汇报要求**：每次向用户汇报明确说明改动内容、通过/未通过的门禁及阻塞解封动作。若发现跳步或盲检失真，用户可要求重跑 `delegate_review.py verify` 贴原始 JSON、重跑 `citation_validator.py verify-all` 核查 PMID/DOI，或以表格核对 H/O/RC/KSQ 对齐关系。
