# Phase 3: Section-by-Section Writing（主会话直写 + 确定性单文件硬检）

**Entry**：Read `outline.md` + `state.json` + `data/research_gap.json`（紧扣 `selected` 主线）+ `data/framing_guide.md`（Write Mode 必读）。`phase < 3` 时执行 `python3 scripts/state_manager.py set-phase --phase 3`。跳过 `completed_sections`。Polish Mode 按 `pending_sections` 路由：`missing` 就地补搜后写、`rewrite` 参考重写、`polish` 仅修 AI/引文、`keep` 跳过；清空后进 Phase 4。

## Per-Section Cycle

### Step 0: 开写前置闸门（硬拦）
```bash
python3 scripts/prewrite_gate.py --section X.X --root .
```
exit ≠ 0 禁开写（核上一节完成、大纲、矩阵地板、占位符、`section_search_done` 及上一节 `.review_pass/<上一节>.json`）。无检索节可用 `--allow-no-search "<理由>"`。

### Step 1–2: 加载上下文与按需补搜
Zotero 跑 `zotero_manager.py --get-section "X.X" --root-key ROOT_KEY`；None/EndNote 跑 `matrix_manager.py focus --section X.X`。若 <10 篇或关键论点缺证，走增量补搜：`append-search-log` → 入库 → `citation_guard.py --write-back`（禁 `--offline`）。

### Step 3: 图表登记与引文核证
- 读/写 `figures/figure_index.md`（引用 `Figure 0` 不与 Node Mapping 冲突，按需追加本节新图定义）。
- 将本节承重论点与 `data/literature_index.json` 真实摘要写入 `claim_evidence.json`，运行 `CITATION_CHECK_CMD`（`citation_claim_check.py --root .`），被拦截承重句逐条请用户确认。
- **按需备料子代理（默认不派）**：仅当单节文献 **≥40 篇** 时才跑 `delegate_write.py pack-prep --section X.X --root .` 派 1 次备料子代理（`references/prep_subagent_prompt.md`），再由主会话用 `--check-quote-substring` 核证并入。

### Step 4: 主会话直写正文
主会话直写 `drafts/section_XX_XX.md`（每段零填充 2 位；容器父节不落笔）：
- 遵循 `references/anti_ai_prose_rules.md` 与 `references/writing_guidelines.md`（禁词、零破折号/scare quotes/解释性冒号、斜体 `*...*`、上下标 `^...^`/`~...~`、缩写首展后复用）；
- 综合论证、仲裁矛盾、纯段落体无 bullet points，节末附自包含 `## References`。

### Step 5: `section_gate.py` 单文件硬检与 `.review_pass/` 签发
写完即跑隔离工作区 $O(1)$ 四联硬检（`validate_citations` + `style_checker` + `proofread` + `word_counter` + 占位符全扫描）：
```bash
python3 scripts/section_gate.py --section X.X --file drafts/section_XX_XX.md --root . --language en  # 中文用 cn 或 zh；默认 --min-words 100
```
- **exit 0**：原子写 `.review_pass/<section>.json`（`passed: true`, `file_sha256`）直接解锁下一节 `prewrite_gate.py`；
- **exit 1**：fail-closed 并**强制原子删除**既有 `.review_pass/<section>.json`，据 `failures` 修复重跑至 exit 0；
- **exit 2**：参数/环境错，不触碰 `.review_pass/`。

### Step 6: 内部轻量语义自查（禁调 `reviewer-simulator`）
> **🔴 硬约束：这是本技能内部的轻量质量 checklist，不是 reviewer-simulator 技能。禁止调用或进入 reviewer-simulator 技能，禁止逐节生成任何 HTML 审稿报告（report_*.html 或其他报告文件）。**

对照 `references/submission_and_review.md` §1（D1–D5）自查并就地修补（改后复跑 `section_gate.py`）；全稿深度盲检统一在 Phase 4 执行 1 次。

### Step 7: 更新状态、快照与 HALT
运行 `python3 scripts/state_manager.py complete-section --section X.X` + Checkpoint（`[review] Phase 3: section X.X draft complete`），展示 `section_gate.py` 原始输出、字数/引用数与本节摘要，**HALT** 等 `"Continue"`。

## Figure Prompt Generation（全节完成后执行一次）
按 `references/writing_guidelines.md` §5 为 `figures/figure_index.md` 生成 `figures/figure_prompts.md`。生信/统计绘图代码默认关，仅用户要求时提供可运行 matplotlib/seaborn 代码（300 DPI、色盲安全、禁 3D/饼图）。
