---
name: review-writing
version: 2.40.0
description: "用于撰写对标 Nature/Cell/Lancet 水平的学术文献综述，支持叙述性综述、系统综述/Meta（PRISMA 2020/PICO/RoB/GRADE）、scoping review（PCC）及 WHY-HOW-WHAT 模式。提供 Zotero 实时集成、大纲持久化与多模式文献管理，全程执行引用真实性核验、单文件逐节确定性硬检与反 AI 腔约束。触发词：写综述、文献综述、综述写作、literature review、review article、改综述、完善综述、继续写综述、improve review。不适用于原始研究论文、单篇润色、三千词以下短评及非学术写作。"
triggers:
  - "写综述"
  - "literature review"
  - "review article"
  - "综述写作"
  - "改综述"
  - "继续写综述"
  - "improve review"
not_for:
  - 原始研究论文（Original Research Article）
  - 单篇论文修改/润色（非综述）
  - 短篇评论/Commentary/Letter（<3000 words）
  - 非学术写作（科普、博客）
---

# General Literature Review Writing Specialist

**【Python 一次性探测】** 启动前执行 `python3 --version`：输出正常版本号即全程用 `python3`；报错/无输出/弹出商店（Windows 占位符）则改测 `python --version` 并全程用 `python`；均不可用则停下请用户先装 Python。

---

## Quick Reference Card

### Phase 路由（读 `state.json` 后立即判断，兼容既有全部 `phase` 值）

> `state.json` 不存在时，先过 Mode Handshake Gate（问 Write / Polish Mode）并等用户明确回答，再进 Phase 0。

| `state.json` 状态 | 跳转到 |
|---|---|
| 不存在 | Mode Handshake Gate → `docs/phase_0_setup_and_polish.md`（Part A） |
| `phase=0`，无 `mode` | `docs/phase_0_setup_and_polish.md`（0.5 初始化）→ Phase 1 |
| `phase=0`，`mode="polish"` | `docs/phase_0_setup_and_polish.md`（Part B Polish 导入） |
| `phase=1.5` | `docs/phase_1_scoping_and_outline.md`（§1.1 研究空白） |
| `phase=1.6` | `docs/phase_1_scoping_and_outline.md`（§1.2 对标框架） |
| `phase=1.7` | `docs/phase_1_scoping_and_outline.md`（§1.3 提纲签字 + `Figure 0`） |
| `phase=2` | `docs/phase_2_search.md`（系统主检索，跳过 `searched_sections`） |
| `phase=3` 或 `pending_sections` 非空 | `docs/phase_3_writing.md`（逐节直写 + `section_gate.py` + 每节一次 `section-dod` 盲检，跳过 `completed_sections`） |
| `phase=4`, `completed=true` | `docs/phase_4_export.md`（§7 投稿包收尾） |
| `phase=5`, `completed=true` | 全部完成，交付清单 |

### 5 阶段主线与详细文档

| 阶段 | 执行文档 | 核心动作与硬检查点 |
|---|---|---|
| **Phase 0** | `docs/phase_0_setup_and_polish.md` | 收参数、10 步环境检测、`init_project.py`；Polish 拆分诊断（HALT） |
| **Phase 1** | `docs/phase_1_scoping_and_outline.md` | 空白调研（1.5）→ 对标框架（1.6）→ 提纲确认 + `SIGNOFF_CMD` + 多学科 `Figure 0`（1.7，HALT） |
| **Phase 2** | `docs/phase_2_search.md` | 逐节串行检索（≥1s）+ `citation_guard.py --write-back` + Phase 2.5 去重（HALT） |
| **Phase 3** | `docs/phase_3_writing.md` | `prewrite_gate.py` → 主会话直写 → `section_gate.py`（通过原子写 `.review_pass/`，失败原子删旧标记）→ 每节一次 `section-dod` 盲检 → `section_gate.py --finalize` 签发 → HALT |
| **Phase 4** | `docs/phase_4_export.md` | `citation_remapper.py --remap` → 编译/4a/4b/4c 缩写/4d xref 候选表直呈 → 全稿统一 `manuscript-dod` 盲检（禁 `--section`）→ `.docx` 与投稿包 |

### 绝对禁止
- 并行搜索；用 `websearch`/`tavily` 查学术文献；编造引文或跳过 `citation_guard.py --write-back`；
- 跳过 `section_gate.py`、每节盲检、`state.json` 更新或 Git Checkpoint；未经用户确认擅跑 `structure_signoff_gate.py confirm`。

---

## Mode Handshake Gate & 跨会话接续

任何写文件、检索、导入或 Zotero 写操作前，只问一个问题并等待答复：
- `Write Mode`：从零构建综述（Phase 0 → 1 → 2 → 3 → 4）
- `Polish Mode`：导入草稿拆分诊断并逐节修订（Phase 0 → 0-P → 3 → 4）

> **只读巡检例外**：用户要求"看看进度"时仅只读巡检 `outline.md`/`state.json`/`drafts/`/`data/` 后回报，随后回到 Mode Handshake Gate。
> **跨会话续写**：定位项目 `state.json` 并 `cd` 进入项目根，第一步执行 `RESUME_CMD`（`session_journal.py resume --root <根>`）向用户确认后继续；中途临时要求立即用 `session_journal.py log --root <根> --note "<原话>"` 记入 `decisions_log.md`。

---

## 开场监工卡（每次启动本技能须原样输出给用户）

> **[必做] 选定 Write/Polish 模式后、生成提纲前，原样呈现给用户。**

```
📋 综述写作监工卡（写综述容易踩的坑，请盯这几条）
1. 流程中设有多个暂停确认点：提纲确认 → 选题方向 → 对标框架 → 每节写完验收。
   AI 从头写到尾而不停顿属于异常行为，上述关卡处必须暂停等待用户确认。
2. 文献真伪须用户亲自抽验：随机选取数条引用的 PMID / DOI，自行前往 PubMed / 期刊页面核对。
   （Windows 上文献检索工具 edirect 常出现静默失效，AI 可能凭记忆生成外观逼真的虚假文献。）
3. 每节写完须暂停等待用户验收：不得允许 AI 连续撰写多节，应逐节审阅后再放行下一节。
4. 门禁通过须提供原始证据：要求 AI 将门禁脚本的原始输出完整呈现，
   仅声明"通过"而无原始输出的，一律视为未通过。
```

---

## Core Standards, Search Priority & Anti-AI Rules

1. **写作铁律**：综合论证而非逐篇罗列、仲裁矛盾、构建叙事弧、以概念图驱动全文、正文纯段落体无 bullet points、每节附自包含 `## References`。
2. **字数与引用（软目标）**：EN 7,000–10,000 words / CN 15,000–20,000 chars（以 `outline.md` 为准）；引用按学科浮动（生医 ~120–200 / CS ~60–120），以覆盖主线为准不凑数。机制/实验断言必引原著（禁综述顶替），疗效引临床试验/Meta，新兴论点无正式发表时才引预印本并标 `[Preprint]`。全局连续编号 `[1..N]`。
3. **目标刊与类型**：Nature Reviews 重概念图/Box；Cell 重机制与多面板图；Lancet Digital Health 重临床循证（以 Author Guidelines 为准）。`systematic` 读 `references/systematic_review_methodology.md`；`why-how-what` 读 `references/why_how_what_mode.md`。
4. **检索优先级（串行 ≥1s）**：生医首选 PubMed CLI（`esearch`/`efetch`，原生 Windows 走 WSL 或回退 paper-search MCP）；CS/AI 首选 paper-search MCP（`search_arxiv`/`search_pubmed`）；不足补 `search_google_scholar` 并经 `validate_citations.py --live` 核验。禁 `websearch`/`tavily`。
5. **反 AI 约束**：落笔前必读 `references/anti_ai_prose_rules.md` 与 `references/writing_guidelines.md`（禁词表、零装饰性破折号/scare quotes/解释性冒号、斜体 `*...*` 与上下标 `^...^`/`~...~`、缩写首展规则）。

---

## Phase 0: Setup & Polish Mode

> 📖 **完整步骤见 `docs/phase_0_setup_and_polish.md`。**

**Principle:** Complete ALL checks once before any other work. Prevent mid-task failures.

- **0.1 Collect Parameters**：标题、目录、目标刊、语言、学科、Review type、字数/引用软目标、文献管理器、子代理模型。
- **0.2 Full Environment Check**：10 步环境检测（`references/ops_and_scripts.md` §1）；PubMed CLI 与 paper-search MCP 双缺即 HALT。
- **0.3 Zotero First-Time Setup**：Zotero 模式下运行 `zotero_manager.py save-credentials` 与 `--status`。
- **0.4 Subagent Model Detection**：列模型 → 用户确认 → 写入 `outline.md`。
- **0.5 Initialize Project Files**：运行 `init_project.py` 建目录、镜像全部脚本（含 `citation_remapper.py`、`section_gate.py`）、写 `state.json`/`outline.md`、`git init` 并自装门禁 hook，记录 `DOD_CHECKLIST`/`SIGNOFF_CMD`/`RESUME_CMD`/`CITATION_CHECK_CMD`。
- **Polish Mode（Phase 0-P）**：完成 0.1–0.5 后按 `docs/phase_0_setup_and_polish.md` Part B 执行抽取、双层核验拆分、诊断分级、引文导入并路由至 Phase 3。

## Phase 1: Scoping, Benchmark Framing & Outline Sign-off

> 📖 **完整步骤见 `docs/phase_1_scoping_and_outline.md`（Write Mode only）。**

调研先于提纲：`1.5` 空白调研（`data/research_gap.json`，HALT 选主线）→ `1.6` 5–10 篇对标综述（`data/benchmark_reviews.json` + `data/framing_guide.md`）→ `1.7` 提纲确认 + `SIGNOFF_CMD` 结构签字落锁 + 多学科参数化 **`Figure 0` 概念框架图** + Zotero/本地索引初始化（HALT）。

## Phase 2: Systematic Main Search & Dedup

> 📖 **完整步骤见 `docs/phase_2_search.md`。**

逐节串行检索（≥1s）→ `append-search-log` → 相关性筛选 → Zotero `--add-batch` 或 None `append-literature` + `matrix_manager.py bootstrap` → **`citation_guard.py --write-back`（禁 `--offline`）** → `complete-search` → Checkpoint；Phase 2.5 去重前 HALT，None 跑 `reindex`，`set-phase 2`。

## Phase 3: Section-by-Section Writing

> 📖 **完整步骤见 `docs/phase_3_writing.md`。**

主会话直写 + 确定性单文件硬检 + 每节一次盲检：
1. `prewrite_gate.py --section X.X --root .` → 加载文献与 `figures/figure_index.md` → `citation_claim_check.py` 核证承重论点（仅单节 ≥40 篇文献时按需派备料子代理）；
2. 主会话直写 `drafts/section_XX_XX.md` → 立即执行 `scripts/section_gate.py --section X.X --file drafts/section_XX_XX.md --root . --language en|cn`（通过原子落盘 `.review_pass/<section>.json`，失败 fail-closed 且原子删除旧标记）；
3. 每节一次 `section-dod` 盲检，只派 1 个子代理，裁决写回后跑 `section_gate.py … --finalize` 签发，标记才生效并与稿件指纹绑定；不通过最多复查 1 次，仍不通过交用户裁决。**🔴 硬约束：这是本技能内部的轻量质量 checklist，不是 reviewer-simulator 技能。禁止调用或进入 reviewer-simulator 技能，禁止逐节生成任何 HTML 审稿报告（report_*.html 或其他报告文件）。**
4. `state_manager.py complete-section` + Git Checkpoint + 展示原始门禁输出并 **HALT** 等 `"Continue"`；全节完成后生成 `figures/figure_prompts.md`。

## Phase 4: Export, Global Audit & Submission Pack

> 📖 **完整步骤见 `docs/phase_4_export.md`（原子重排、编译、4a–4d 缩写与 xref 交叉引用核查、全稿统一盲检、DOCX 导出与投稿包）。**

`check-pending` → Round 3 HALT → 逐节核对标记 `stage` 为 `reviewed` 或 `manual` → 编译前运行 `citation_remapper.py --drafts-dir drafts --index data/literature_index.json --matrix data/synthesis_matrix.json --remap` + `check_global_citation_sequence.py` + `validate_citations.py --live` + `citation_guard.py --write-back` → `export_bibtex` → `compile_manuscript.py merge` → **4a** `consolidate_references.py` → **4b** 跨节连贯性 → **4c** `abbreviation_consistency.py --drafts-dir drafts` → **4d** 交叉引用（xref）候选表直呈（`xref-corpus` + `structure_outline.py --manuscript tmp/xref_corpus.md`，跳过 `Figure S*`/`Table S*`，无悬空删 `tmp/xref_corpus.md`）→ **4e** 未来方向 + Metadata/COI → **1 次全稿统一 `manuscript-dod` 独立盲检（严禁传 `--section`，只查跨节与全稿级项）** → `export_docx.py` → `set-phase 4 --completed true` → 投稿包收尾（`references/submission_and_review.md` + `submission-pack-dod`）→ `set-phase 5 --completed true`。

---

## Scripts Reference & Interaction Rules

> 📖 完整 CLI、环境检测、Zotero、Git 回滚与异常处置见 `references/ops_and_scripts.md`；投稿包与 D1–D5 自查见 `references/submission_and_review.md`。

核心脚本（`init_project.py` 全量镜像至 `[project]/scripts/`）：`zotero_manager.py` | `state_manager.py` | `matrix_manager.py` | `prewrite_gate.py` | `section_gate.py` | `citation_remapper.py` | `citation_guard.py` | `validate_citations.py` | `check_global_citation_sequence.py` | `check_online_verified.py` | `citation_claim_check.py` | `style_checker.py` | `proofread.py` | `word_counter.py` | `abbreviation_consistency.py` | `compile_manuscript.py` | `consolidate_references.py` | `structure_outline.py` | `delegate_review.py` | `delegate_write.py` | `export_bibtex.py` | `export_docx.py` | `extract_headings.py` | `split_headings.py` | `split_audit.py` | `structure_signoff_gate.py` | `session_journal.py`。

**交互与跳步干预**：每阶段/每节开头读 `outline.md` + `state.json`；变更状态即 Checkpoint；每节完 HALT。发现跳步可发：「把 `state.json`、`drafts/` 已完成节和 `research_gap.json` 原样报我」或「贴出 `section_gate.py` / `validate_citations.py --live` 原始输出」。
