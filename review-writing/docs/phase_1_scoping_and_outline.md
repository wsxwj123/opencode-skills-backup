# Phase 1: Research Scoping, Benchmark Framing & Outline Sign-off（Write Mode）

> **调研先于提纲。** Polish Mode 跳过本阶段直入 Phase 3。`state.json` 缺失 → HALT 回 Phase 0；`phase ≥ 2` → 跳过。

## 1.1 Research Gap Identification（`phase: 1.5`）
**断点保护**：若 `data/research_gap.json` 已有条目带 `"selected": true`，跳过检索直接 `set-phase --phase 1.6` 进 §1.2。

1. 与用户确认 RQ/PICO（scoping 用 PCC），写入 `outline.md` `## Research Question`。
2. 运行 `python3 scripts/state_manager.py init-index`，围绕 RQ 串行探索检索（≥1s），逐篇经 `citation_guard.py` 核验入 `data/literature_index.json`。**每条 gap 须由 ≥1 篇 verified 文献推出，禁止脑补。**
3. 写入 `data/research_gap.json`（`candidate_topics`, `hotspots`, `controversies`, `gaps`, `novelty_risk`），核对 G1–G5（每 gap 有 verified 支撑、无孤儿 `[n]`、可溯源、含 `novelty_risk`、零占位符）。
4. 更新状态并存档：`python3 scripts/state_manager.py set-phase --phase 1.5` + Git Checkpoint（`[review] Phase 1.5: research gap identified`）。
5. **HALT**：展示候选选题/gaps/novelty_risk，用户选定后标 `"selected": true`，并在 `outline.md` 顶部写入 `## 综述主线（锚点）`，补 Checkpoint。

## 1.2 Benchmark Review Library & Framing Guide（`phase: 1.6`）
**断点保护**：`data/benchmark_reviews.json` 与 `data/framing_guide.md` 均非空时跳过检索，直接 `set-phase --phase 1.7` 进 §1.3。

1. 串行检索 5–10 篇近年同领域顶刊综述，经 `citation_guard.py` 核验写入 `data/benchmark_reviews.json`（`title`/`journal`/`year`/`framework_outline`/`highlights`/`verified:true`）。
2. 提炼 `data/framing_guide.md`（可复用章节骨架、论证弧、图文分工及针对本综述 gap 的可操作建议），确认 B1–B4。
3. 运行 `python3 scripts/state_manager.py set-phase --phase 1.6` + Checkpoint（`[review] Phase 1.6: benchmark reviews + framing guide`），向用户确认要点后进 §1.3。

## 1.3 Outline Sign-off & 多学科 `Figure 0` 概念框架图（`phase: 1.7`）
1. **据调研建提纲**：以选定 gap 为骨架、对齐 `framing_guide.md` 设计漏斗引言 + 主题主体（≤2 层），更新 `outline.md`。（Phase 2 后允许按迭代闸回修并留痕，不删既有文献，节号/标题变动须重签。）
2. **结构签字硬门禁（HALT）**：**仅在用户明确确认提纲后**运行 Phase 0.5 打印的 `SIGNOFF_CMD`：
   ```bash
   python3 "<review-writing>/scripts/structure_signoff_gate.py" confirm --root "<项目根>" --note "<用户确认原话>"
   ```
   未签字时 PreToolUse hook 会拦截一切 `drafts/section_*.md` 写入；严禁未经确认自行 confirm。
3. **规划多学科参数化 `Figure 0` 概念框架图（吸收原 Phase 2.8）**：按学科参数化三面板（Panel A/B/C）逻辑并在 `figures/figure_index.md` 注册 `Figure 0`（详细视觉布局与英文构图 Prompt 可附记 `figures/schematic_concept.md`）：
   - **生物医学/临床**：Panel A 病理微环境/起始失衡 → Panel B 核心信号轴与机制 → Panel C 干预靶点与临床转化瓶颈；
   - **CS/AI/工程**：Panel A 任务边界与痛点 → Panel B 方法范式/架构分类与权衡 → Panel C 基准评测、部署挑战与未来方向；
   - **交叉/社科**：Panel A 系统背景 → Panel B 理论框架与争议因果 → Panel C 干预路径与研究议程。
   ```markdown
   ## Figure 0: [Conceptual Framework — Review Title]
   - Type: Conceptual overview
   - Section: ALL (全文贯穿)
   - Key Message: [一句话概括综述核心框架]
   - Caption: [出版级图注草案，≤150 词]
   - Node mapping: [Panel A→Section 1.X; Panel B→Section 2.X; Panel C→Section 3.X]
   ```
   向用户确认 `Figure 0` 映射后再进 Phase 2。
4. **建文献容器并推进阶段**。Zotero 模式分查找、处置、写键三步，不要串成一条命令：
   ```bash
   # [Zotero] 查找根集合，记下退出码与输出的根键
   python3 scripts/zotero_manager.py --status --find-root-title "[TITLE]"
   ```
   - 退出码 0 时输出即根键。退出码 3 表示没有同名根集合，运行 `python3 scripts/zotero_manager.py --init --title "[TITLE]" --outline outline.md` 新建后再查找一次取根键。
   - 退出码 4 表示有多个同名根集合，停下请用户指定根键，不要运行 `--init`。其他非 0 退出码停下并把报错交给用户。
   ```bash
   # [Zotero] 写键，根键为空时退出码 1
   python3 scripts/state_manager.py set-root-key --key "<根键>"
   # [None/EndNote]
   python3 scripts/state_manager.py init-index
   # 全部模式
   python3 scripts/state_manager.py set-phase --phase 1.7
   ```
   Checkpoint（`[review] Phase 1.7: outline confirmed (post-research)`），**HALT** 确认后进 `docs/phase_2_search.md`。
