# Phase 3: Section-by-Section Writing（主会话直写 + 确定性单文件硬检）

**Entry**：Read `outline.md` + `state.json` + `data/research_gap.json`（紧扣 `selected` 主线）+ `data/framing_guide.md`（Write Mode 必读，Polish Mode 无则跳过）。若 `phase < 3` 执行：
```bash
python3 scripts/state_manager.py set-phase --phase 3
```
跳过 `completed_sections`。Polish Mode 按 `pending_sections` 路由：`missing` 就地补检索后撰写；`rewrite` 参考原稿重写；`polish` 仅修 AI 腔与引文密度；`keep` 跳过；全部清空即进入 Phase 4。

---

## Per-Section Cycle（每节按序执行）

### Step 0: 开写前置闸门（硬拦截）
```bash
python3 scripts/prewrite_gate.py --section X.X --root .
```
exit ≠ 0 禁止开写（校验：上一节完成、大纲就位、矩阵密度地板、占位符清零、`section_search_done`、上一节 `.review_pass/<上一节>.json` 标记）。无检索节可用 `--allow-no-search "<理由>"`；缩写一致性告警在 Phase 4 Step 4c 统一清零。

### Step 1–2: 加载上下文与按需增量补搜
```bash
# [Zotero]
python3 scripts/zotero_manager.py --get-section "X.X" --root-key ROOT_KEY
# [None/EndNote]
python3 scripts/matrix_manager.py focus --section X.X
```
若本节文献 <10 篇或关键机制/仲裁缺证，执行即时增量补搜：`append-search-log` → 筛选入库（更新 `related_sections`）→ `citation_guard.py --index data/literature_index.json --log data/citation_guard_report.json --write-back`（禁 `--offline`）。

### Step 3: 图表登记与引文核证
1. **读/写 `figures/figure_index.md`**：引用全篇 `Figure 0` 概念框架图（不与 Node Mapping 冲突），如本节有专属配图则追加定义（`## Figure N: Title` + Type/Section/Key Message/Caption）。
2. **承重论点核证**：对齐本节关键机制/疗效/定量断言与 `data/literature_index.json` 真实摘要，写入 `claim_evidence.json` 后运行 Phase 0.5 打印的 `CITATION_CHECK_CMD`（`citation_claim_check.py --root .`），对被拦截的承重句逐条请用户确认。
   - **按需备料子代理（默认不派）**：仅当单节文献 **≥40 篇**导致上下文过重时，才调用 `python3 scripts/delegate_write.py pack-prep --section X.X --root .` 并派 1 次备料子代理（`references/prep_subagent_prompt.md`）起草 `.claim_evidence_draft_X.X.json`，再由主会话用 `citation_claim_check.py --root . --check-quote-substring` 核证并入。

### Step 4: 主会话直写正文
主会话直接撰写 `drafts/section_XX_XX.md`（每段零填充 2 位，如 `section_01_01.md`；容器父节不落笔），同步遵循：
- 写作前 Read `references/anti_ai_prose_rules.md` 与 `references/writing_guidelines.md`（反 AI 禁词、零装饰性破折号/scare quotes/解释性冒号、字符级斜体 `*...*` 与上下标 `^...^`/`~...~`、缩写首展后统一用缩写）；
- 综合论证而非逐篇罗列、仲裁矛盾、交替 claim/evidence 顺序、全段落无 bullet points；
- 行内使用已入库 `[N]`，并在节末附自包含 `## References`（Phase 4 合并时由 `consolidate_references.py` 统一收拢）。

### Step 5: 确定性单文件硬检与 `.review_pass/` 签发（替代每节三子代理）
写完本节后立即运行 `scripts/section_gate.py`（隔离临时工作区 $O(1)$ 单文件执行 `validate_citations.py --fail-on-orphan` + `style_checker.py` + `proofread.py --fail-on misspelling,chinese_punct,subsup_bare` + `word_counter.py` + 占位符全扫描）：
```bash
python3 scripts/section_gate.py \
  --section X.X \
  --file drafts/section_XX_XX.md \
  --root . \
  --language en   # 中文综述改为 --language cn（支持 zh 自动映射 cn）；默认 --min-words 100
```
- **exit 0（全通）**：原子写入 `.review_pass/<section>.json`（`passed: true`, `file_sha256`, 4 项检查证据），直接解锁下一节 `prewrite_gate.py`；
- **exit 1（业务失败）**：fail-closed 且**强制原子删除**既有 `.review_pass/<section>.json`（防止脏状态绕过），根据输出 JSON `failures` 修复后重跑至 exit 0；
- **exit 2（参数/环境错）**：不触碰 `.review_pass/`，先修复路径或 `data/literature_index.json`。
- 若用户自定短篇字数，按需传 `--min-words <N>`（≥1）与 `--max-words <M>`。

### Step 6: 内部轻量语义自查（禁调用 `reviewer-simulator`）
> **🔴 硬约束：这是本技能内部的轻量质量 checklist，不是 reviewer-simulator 技能。禁止调用或进入 reviewer-simulator 技能，禁止逐节生成任何 HTML 审稿报告（report_*.html 或其他报告文件）。**

对照 `references/submission_and_review.md` §1（D1–D5：新颖贡献 / 矛盾仲裁 / 证据类型 / 段落连贯 / 去 AI）快速复读本节，明显缺口就地修订并复跑 `section_gate.py`；全稿深度盲检统一在 Phase 4 执行 1 次。

### Step 7: 更新状态、快照与节末 HALT
```bash
python3 scripts/state_manager.py complete-section --section X.X
```
执行 Git Checkpoint（`[review] Phase 3: section X.X draft complete`）。向用户展示 `section_gate.py` 原始输出、本节字数、引用数与核心论证摘要，**HALT** 等待用户回复 `"Continue"` 后再写下一节。

---

## Figure Prompt Generation（全部章节完成后执行一次）

全部章节进入 `completed_sections` 后，按 `references/writing_guidelines.md` §5 为 `figures/figure_index.md` 中每张图一次性生成 `figures/figure_prompts.md`。生信/统计绘图代码默认关闭，仅用户明确要求时生成可运行 matplotlib/seaborn 代码（色盲安全配色、300 DPI、禁 3D/饼图）。
