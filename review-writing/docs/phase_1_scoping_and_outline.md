# Phase 1: Research Scoping, Benchmark Framing & Outline Sign-off（Write Mode only）

> **核心顺序：调研先于提纲。** Polish Mode 跳过本阶段直入 Phase 3。
> **阶段门禁**：`state.json` 不存在 → HALT 返回 Phase 0；`phase ≥ 2` → 已完成，跳过本阶段。

---

## 1.1 Research Gap Identification（对应 `state.json` `phase: 1.5`）

**断点续跑保护**：先 Read `data/research_gap.json`，若已有条目带 `"selected": true` → 跳过探索检索，直接补 `set-phase --phase 1.6` 进 §1.2。

1. **锚定研究问题**：与用户确认 RQ/PICO（scoping 用 PCC），写入 `outline.md` `## Research Question`。
2. **探索性检索与取证**：先运行 `python3 scripts/state_manager.py init-index`（幂等），围绕 RQ/PICO 串行检索（≥1s 间隔，禁并行与 websearch/tavily），每篇过 `citation_guard.py` 核验后入 `data/literature_index.json`。**红线：每个 gap 必须由 ≥1 篇 verified 文献推出，禁止脑补。**
3. **落盘 `data/research_gap.json`**：记录 `candidate_topics`、`hotspots`、`controversies`（`side_a_refs`/`side_b_refs`）、`gaps`（`id`/`description`/`support_refs`/`why_gap`）及 `novelty_risk`（与既有综述重叠度 high/medium/low）。
4. **自检与状态落盘**：核对 G1–G5（每 gap 有 verified 支撑、无孤儿 `[n]`、证据可溯源、含 `novelty_risk`、零占位符；重要课题可按需调 `delegate_review.py` `research-gap-dod`），然后：
   ```bash
   python3 scripts/state_manager.py set-phase --phase 1.5
   ```
   执行 Git Checkpoint（`[review] Phase 1.5: research gap identified`）。
5. **HALT（用户选定主线）**：展示 `candidate_topics` / `gaps` / `novelty_risk`，待用户明确选定方向后，在 `data/research_gap.json` 选中项标 `"selected": true`，并在 `outline.md` 顶部写入 `## 综述主线（锚点）`，补一次 Checkpoint。

---

## 1.2 Benchmark Review Library & Framing Guide（对应 `state.json` `phase: 1.6`）

**断点续跑保护**：若 `data/benchmark_reviews.json` 与 `data/framing_guide.md` 均已存在且非空 → 跳过检索，补 `set-phase --phase 1.7` 进 §1.3。

1. **检索对标综述**：串行检索 5–10 篇近年同领域高水平综述（Nature Reviews / Cell / Lancet / 顶会综述等），每篇经 `citation_guard.py` 核验，写入 `data/benchmark_reviews.json`（含 `title`, `journal`, `year`, `framework_outline`, `highlights`, `verified: true`）。
2. **提炼 `data/framing_guide.md`**：总结可复用的漏斗引言—主题主体—展望骨架、论证弧（setup→evidence→synthesis→implication）、图文协同分工及针对本综述 gap 的可操作写作建议。
3. **核对与状态落盘**：确认 B1–B4（≥5 篇 verified、含 `framework_outline`、`framing_guide.md` 非空可操作、零占位符），执行：
   ```bash
   python3 scripts/state_manager.py set-phase --phase 1.6
   ```
   执行 Git Checkpoint（`[review] Phase 1.6: benchmark reviews + framing guide`），展示要点待用户确认后进 §1.3。

---

## 1.3 Outline Design, Structure Sign-off & `Figure 0` Conceptual Framework（对应 `state.json` `phase: 1.7`）

**Entry**：Read `outline.md` + `state.json` + `data/research_gap.json`（selected 主线）+ `data/framing_guide.md`。

1. **据调研建提纲**：以选定 gap 为主线、对齐 `framing_guide.md` 骨架，设计漏斗式引言 + 主题式主体（≤2 层级，明确与对标综述的差异点），提交用户审阅并更新 `outline.md`。
   - **迭代闸**：Phase 2 检索若发现遗漏重大分支，允许回修 `outline.md` 并记录理由，但不得删除既有文献记录，且改动节号/标题/顺序后须重签结构签字。
2. **结构签字硬门禁落锁（HALT）**：**仅在用户明确确认提纲后**，运行 Phase 0.5 打印的 `SIGNOFF_CMD`：
   ```bash
   python3 "<review-writing>/scripts/structure_signoff_gate.py" confirm \
     --root "<项目根>" --note "<用户确认原话摘录>"
   ```
   - 未落签字时，PreToolUse hook 会在工具层拦截一切 `drafts/section_*.md` 写入；签字绑定大纲指纹，节号/标题/层级/顺序变动须用户重新确认并重签。**严禁未经用户确认自行 confirm。**
3. **规划多学科参数化的 `Figure 0` 概念框架图（吸收原 Phase 2.8，统一为全篇主图）**：
   在 `figures/figure_index.md` 注册 `Figure 0`（并视需要把详细布局蓝图与英文构图 Prompt 记入 `figures/schematic_concept.md`），按学科参数化设计三面板（Panel A/B/C）逻辑架构：
   - **生物医学 / 临床**：Panel A 病理微环境/起始失衡 → Panel B 核心信号轴与分子/细胞机制 → Panel C 干预靶点、临床转化阶段与瓶颈；
   - **CS / AI / 工程**：Panel A 任务边界与痛点场景 → Panel B 核心方法范式/架构分类与关键权衡 → Panel C 基准评估、部署挑战与开放方向；
   - **交叉学科 / 社科**：Panel A 研究背景与系统输入 → Panel B 理论框架/因果路径与争议分歧 → Panel C 政策/实践干预与未来议程。
   - **视觉与登记规范**：明确画布比例、视觉动线、色盲安全配色、箭头语义图例与字体规范，在 `figures/figure_index.md` 写入标准登记块（供 Phase 3 各节引用及 Phase 4 Step 4d 交叉引用核查）：
     ```markdown
     ## Figure 0: [Conceptual Framework — Review Title]
     - Type: Conceptual overview
     - Section: ALL (全文贯穿)
     - Key Message: [一句话概括综述核心框架]
     - Caption: [出版级图注草案，≤150 词]
     - Node mapping: [Panel A→Section 1.X; Panel B→Section 2.X; Panel C→Section 3.X]
     ```
   - 向用户展示 `Figure 0` 题名、三面板与章节映射，确认后再进入 Phase 2。
4. **初始化文献库容器与更新状态**：
   ```bash
   # [Zotero mode] 幂等检测或创建集合树（exit 4 多同名根时停下请用户选）
   ROOT_KEY=$(python3 scripts/zotero_manager.py --status --find-root-title "[TITLE]" 2>/dev/null) \
     || python3 scripts/zotero_manager.py --init --title "[TITLE]" --outline outline.md
   python3 scripts/state_manager.py set-root-key --key "$ROOT_KEY"

   # [None/EndNote mode] 幂等初始化索引与矩阵
   python3 scripts/state_manager.py init-index

   # 全部模式更新 phase
   python3 scripts/state_manager.py set-phase --phase 1.7
   ```
   执行 Git Checkpoint（`[review] Phase 1.7: outline confirmed (post-research)`），**HALT** 等用户确认后进入 `docs/phase_2_search.md`。
