# Phase 3: Section-by-Section Writing（主会话直写 + 确定性单文件硬检）

**Entry**：Read `outline.md` + `state.json` + `data/research_gap.json`（紧扣 `selected` 主线）+ `data/framing_guide.md`（Write Mode 必读）。`phase < 3` 时执行 `python3 scripts/state_manager.py set-phase --phase 3`。跳过 `completed_sections`。Polish Mode 按 `pending_sections` 路由：`missing` 就地补搜后写、`rewrite` 参考重写、`polish` 仅修 AI/引文、`keep` 跳过；清空后进 Phase 4。

**脚本版本自检**：`python3 scripts/section_gate.py --help` 不含 `--finalize` 即项目脚本副本过旧。经用户同意后从 `[SKILL_DIR]/scripts/` 覆盖以下 14 个 `.py`，不重跑 `init_project.py`：citation_remapper、section_gate、prewrite_gate、state_manager、validate_citations、style_checker、proofread、word_counter、delegate_review、abbreviation_consistency、citation_guard_core、citation_utils、ai_cliche_terms、ref_section。

## Per-Section Cycle

### Step 0: 开写前置闸门（硬拦）
```bash
python3 scripts/prewrite_gate.py --section X.X --root .
```
exit ≠ 0 禁开写（核上一节完成、大纲、矩阵地板、占位符、`section_search_done` 及上一节 `.review_pass/<上一节>.json`）。无检索节可用 `--allow-no-search "<理由>"`。上一节标记须经 Step 6 签发且指纹与稿件一致，未通过时看 `blind_review` 的 `reason`。`review_pending` 时补做 Step 6，`gate_missing`、`draft_changed`（签发后改过稿）、`legacy_marker`（旧版标记）时重跑 Step 5 与 Step 6。

### Step 1–2: 加载上下文与按需补搜
Zotero 跑 `zotero_manager.py --get-section "X.X" --root-key ROOT_KEY`；None/EndNote 跑 `matrix_manager.py focus --section X.X`。若 <10 篇或关键论点缺证，走增量补搜：`append-search-log` → 入库 → `citation_guard.py --write-back`（禁 `--offline`）。

### Step 3: 图表登记与引文核证
- 读/写 `figures/figure_index.md`（引用 `Figure 0` 不与 Node Mapping 冲突，按需追加本节新图定义）。
- 将本节承重论点与 `data/literature_index.json` 真实摘要写入 `claim_evidence.json`，运行 `CITATION_CHECK_CMD`（`citation_claim_check.py --root .`），被拦截承重句逐条请用户确认。
- **按需备料子代理（默认不派）**：备料与写作不强制派子代理。仅当单节文献 **≥40 篇** 时才跑 `delegate_write.py pack-prep --section X.X --root .` 派 1 次备料子代理（`references/prep_subagent_prompt.md`），再由主会话用 `--check-quote-substring` 核证并入。

### Step 4: 主会话直写正文
主会话直写 `drafts/section_XX_XX.md`（每段零填充 2 位；容器父节不落笔）：
- 遵循 `references/anti_ai_prose_rules.md` 与 `references/writing_guidelines.md`（禁词、零破折号/scare quotes/解释性冒号、斜体 `*...*`、上下标 `^...^`/`~...~`、缩写首展后复用）；
- 综合论证、仲裁矛盾、纯段落体无 bullet points，节末附自包含 `## References`。

### Step 5: `section_gate.py` 单文件硬检（检查模式）
写完即跑隔离工作区 $O(1)$ 四联硬检（`validate_citations` + `style_checker` + `proofread` + `word_counter` + 占位符全扫描）：
```bash
python3 scripts/section_gate.py --section X.X --file drafts/section_XX_XX.md --root . --language en  # 中文用 cn 或 zh；默认 --min-words 100；--section 不带前导零
```
- **exit 0**：原子写 `.review_pass/<section>.json`（`passed: false`, `stage: "gate_passed"`, `file_sha256`）并删本节旧盲检返回文件，下一节仍被拦，须做 Step 6；稿件未改时重跑不写文件；
- **exit 1**：fail-closed 并**强制原子删除**既有 `.review_pass/<section>.json`，据 `failures` 修复重跑至 exit 0；
- **exit 2**：参数/环境错，不触碰 `.review_pass/`。

### Step 6: 每节一次盲检与签发（禁调 `reviewer-simulator`）
> **🔴 硬约束：这是本技能内部的轻量质量 checklist，不是 reviewer-simulator 技能。禁止调用或进入 reviewer-simulator 技能，禁止逐节生成任何 HTML 审稿报告（report_*.html 或其他报告文件）。**

每节只派 1 个独立子代理按 `section-dod`（10 条内容项）盲检。不传 `--section`，首节不带上一节稿件：
```bash
python3 scripts/delegate_review.py pack --checklist "[DOD_CHECKLIST]" --gate section-dod --files drafts/section_XX_XX.md <上一节稿件> outline.md data/literature_index.json data/synthesis_matrix.json --workdir .review_return/X.X
python3 scripts/section_gate.py --section X.X --file drafts/section_XX_XX.md --root . --finalize --checklist "[DOD_CHECKLIST]"
```
子代理把裁决写进 `.review_return/X.X/.review_return_section-dod.json`，主会话不得代写。签发 exit 0 后标记才生效，此后改稿即失效。`review_failed` 时改稿并重跑 Step 5 与盲检，修改后最多复查 1 次，仍不通过交用户裁决。派不出子代理时经用户裁决，在下一节 Step 0 加 `--allow-manual-review "<理由>"`。

### Step 7: 更新状态、快照与 HALT
运行 `python3 scripts/state_manager.py complete-section --section X.X` + Checkpoint（`[review] Phase 3: section X.X draft complete`），展示 `section_gate.py` 原始输出、字数/引用数与本节摘要，**HALT** 等 `"Continue"`。

## Figure Prompt Generation（全节完成后执行一次）
按 `references/writing_guidelines.md` §5 为 `figures/figure_index.md` 生成 `figures/figure_prompts.md`。生信/统计绘图代码默认关，仅用户要求时提供可运行 matplotlib/seaborn 代码（300 DPI、色盲安全、禁 3D/饼图）。
