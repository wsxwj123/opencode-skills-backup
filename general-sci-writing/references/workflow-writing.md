# 7 阶段主线工作流与执行细则 (workflow-writing)

> 统一承载全流程 7 阶段主线，执行任意阶段前先 `Read` 对应小节。全稿严格执行 **≤6 次子代理硬顶配额账本**。

## 全稿子代理配额账本（硬顶 ≤6 次）

| 阶段 | 默认执行方式 | 子代理配额 |
|---|---|---|
| Stage 1–4（初始化/故事线/检索/导表识图统计缩写） | 主会话直接执行 + 确定性脚本 | `0` 次 |
| Stage 5（逐节撰写与摘要） | 默认主会话直写 + 确定性门禁；仅复杂 Results/Discussion 长节按需启用备料/盲写 + 关键节盲检 | `0–4` 次（写/备料 `0–2` + `section-dod` 盲检 `1–2`） |
| Stage 6（全稿质控 `/check`） | 主会话读三静态锚合成单份清单 → 派 **1 次**独立核实（`refute_verifier.py --workdir .state/check`） | `1` 次 |
| Stage 7（投稿包终审） | 派 **1 次**独立盲检（`submission-pack-dod`） | `1` 次 |
| **全稿合计** | — | **`2–6` 次（硬顶 `≤6` 次）** |

*(若环境无法派出独立子代理，严禁自问自答冒充盲检，须提示用户亲自复核对应项。)*

---

## Stage 1：初始化与定调 (`/init`)

1. 按 `references/interaction-protocol.md` §1 探测 Python、确认项目根路径、拷贝 `scripts/`、`configs/`、`references/`、`templates/*.json` 与 `templates/reference.docx`。
2. 依 `project_init.json` 生成核心状态文件，跑 `python scripts/state_manager.py set-field --field [field_id]` 生成 `project_config.json` 与 `reviewer_concerns.json`。
3. 跑 `python scripts/env_preflight.py [Project_Root] --cli esearch`（`BLOCKED` 停；`ASK` 逐项问用户）。**全程沿用其打印的绝对路径变量**（`DOD_CHECKLIST`、`PREP_PROMPT`、`WRITER_PROMPT`、`SIGNOFF_CMD`、`RESUME_CMD`、`LOG_CMD`、`CITATION_CHECK_CMD`）。
4. 跑 `state_manager.py load` 与 `git_checkpoint.py init [Project_Root]`。
5. **`/preview`（按需可选）**：仅用户明确需要可行性报告时产出 ~3000 词预审；已有完整数据/表格直通 Stage 2。

---

## Stage 2：故事线与图集 (`/storyline` + `/figure-plan`)

1. **体裁前置确认（Mandatory）**：研究论文留本技能；综述转 `review-writing`；SCI 转学位论文转 `sci2doc`。
2. **目标期刊硬约束**：读 `project_config.target_journal`，在上限内编排融合提纲（禁先写超 30% 再砍）：

| 期刊家族 | Abstract | 正文上限（不含 Methods/Refs） | 主图 | Methods 位置 |
|---|---|---|---|---|
| Nature 系 | ≤200 词非结构化 | 4500–5000 词 | 4–6 | 文末 Online Methods |
| Cell 系 | ~150 词 | 5000–7500 词 | 7（含 GA） | STAR Methods |
| Science | ≤125 词 | 2500 词 | 4 | 文末 |
| NEJM/Lancet/JAMA | 250 词结构化 | 3000–3500 词 | 5 图+5 表 | Results 前 |
| BMC/PLOS ONE/Sci Rep | 350 词结构化 | 不限 | 不限 | 文中 |

3. **引用密度与两阶段 Title**：逐节标预估引用数（Intro 6–10、Key Results 3–5、Supporting 1–2、Methods 0–5）；先拟 3 个 working titles（≤期刊词限、禁缩写/Novel/First/`A study of`），Discussion 完再精修。
4. **结构签字门禁（Mandatory）**：展示提纲获用户明确确认后（禁自签），执行 `SIGNOFF_CMD`（`structure_signoff_gate.py confirm --root <project_root> --note "<用户原话>"`）。未签字前门禁 hook 拦截 `manuscripts/*.md` 写入；后续调纲须重签。
5. **主图集规划 (`/figure-plan`)**：规划 Figure 1–N 信息载荷、对应 `section_id` 与 Main/SI 分配，可回修 storyline；用 `add-figure` 写草版条目（`data_status="pending"`），SI 记入 `si_database.json`，确认后进 Stage 3。

---

## Stage 3：文献检索与核验 (`/literature`)

先 `Read references/citation-policy.md`：
1. 生命科学首选 PubMed CLI，CS/AI/预印本首选 paper-search MCP；禁 `tavily`/`websearch`/`openalex` 检索；串行间隔 ≥1s。
2. 必跑 `python scripts/citation_guard.py --index literature_index.json --mcp-cache mcp_literature_cache.json --require-mcp --write-back --report citation_guard_report.json --manual-review manual_review_queue.json`，须 `ok=true` 且人工队列清空；最多 2 轮仍无法核实则置 `status=dropped` 并正文留 `<!-- [REF_DROPPED: 原标题] -->`。
3. 按小节级 `section_id` 写入 `literature_matrix.json` 并全局重编号 `1..N`；展示矩阵待确认并提醒用户随机抽验 2–3 篇 PMID/DOI。

---

## Stage 4：数据导入、识图、统计与缩写 (`/import-table` · `/figure` · `/stat-helper`)

先 `Read references/data-figure-config.md`，按节与 Stage 5 交替执行：
1. **结构化表格直通导入（首选）**：
   ```bash
   python scripts/data_table_importer.py --table <path.(csv|tsv|json)> --figure-id "Figure {N}" --section <section_id> --title "<主题>" --stat-test "<方法>" --root <project_root>
   ```
   自动生成 `figure_analysis/figure_{N}.md` 并调 `add-figure` 登记入库。
2. **实验图识图 (`/figure`)**：无表格时逐张符号化读图（禁像素定量/数散点/病理判读；中文确认 → 英文落盘 `figure_analysis/figure_{N}.md`），收口跑 `add-figure`、记 `section_memory`、补缩略词并 `snapshot`（勿调 `postwrite`）。
3. **统计与缩写**：不确定检验走 `/stat-helper` 并用 `add-stat-method` 入库；每节写前 `Read abbreviations.json`（Title 禁缩写，Abstract 独立展开），新缩写跑 `add-abbreviation`。

---

## Stage 5：逐节撰写与摘要 (`/write` + `/abstract`)

> **区分写作顺序与成稿合并顺序**：写作顺序上，Methods 须在全部 Results 完成后、`/abstract` 前撰写，以便汇总各 panel `stat_test`（`storyline.json` 建议按写作序将 `methods` 放全部 `results` 后；若按 IMRaD 顺排将 `methods` 放 `results` 前，`prewrite_gate.py` 会自动跳过未写的 `methods` 先写 `results`）。成稿合并顺序由文件名前缀与 `merge_manuscript.py` 按目标刊规范控制（如 IMRaD 刊用 `03_Methods` 排在文中，Nature/Cell/Science 用文末 Methods）。写前 `Read references/writing-templates.md` 与 `references/anti-ai-protocol.md`。

1. **加载与硬门禁**：
   - `python scripts/state_manager.py write-cycle --section [section_id] --token-budget 6000 --tail-lines 80`（续写加 `--include-draft`）。
   - `python scripts/prewrite_gate.py --section [section_id] --root .`（非 0 禁写）。
   - `python scripts/figure_analysis_gate.py --section [section_id] --root .`；有图节过门后显式 `Read figure_analysis/figure_{N}.md`。
2. **引文核证脚手架**：核对承重论点与账本原样 `abstract`，落盘 `claim_evidence.json` 并跑 `CITATION_CHECK_CMD`（利用 `ref_evidence_cache.json` 跨节复用，仅对新承重组合逐条向用户确认）。
3. **撰写方式（守配额）**：
   - **默认主会话直写**至原子文件 `manuscripts/{Chapter}_{SectionID}_{Keyword}.md`，附 Vancouver 列表、Figure Legends 与 SI 闭环。
   - **复杂长节按需委派（配额 0–2 次）**：`delegate_write.py pack-prep` / `pack-write`（用 `PREP_PROMPT`/`WRITER_PROMPT`，输出 `[@key]`）→ `verify-write` → `new_refs` 过 `citation_guard --require-mcp` → `state_manager.py resolve-keys --file <节文件> --root . --in-place`。
4. **节末确认、落盘草稿检查点与逐节收口门禁（关键节盲检配额 1–2 次 + 非关键节确定性签发）**：
   - 展示字数、引用数、figure、新缩写、占位符待确认，禁连续自动写多节；确认初稿落盘后**先打草稿检查点** `git_checkpoint.py commit [Project_Root] "[gsw] section <section_id> draft"`（满足盲检项 `G16` 要求的 commit 递增前置；无 git 环境则先 `snapshot`）。
   - **关键节**（核心 Results / Discussion）：委托独立子代理跑 `delegate_review.py pack/verify --checklist "[DOD_CHECKLIST]" --gate section-dod --return <返回.json> --section <section_id> --root <project_root>`（通过落 `.review_pass/<section_id>.json`；修 3 次仍败则回滚）。
   - **非关键节**（Methods / 辅助 Results / Intro 等，不占子代理配额）：跑确定性单节收口脚本 `python scripts/section_gate.py --root . --section <section_id> --file <节文件.md> --min-words 80 --json`（校验非空/字数/占位符/AI 禁用三标点；exit 0 原子签发 `.review_pass/<section_id>.json` 供下节 `prewrite_gate.py` 与 F10 放行，exit 1 失败并强制清除旧标记）。
5. **收口**：门禁通过后跑 `write-cycle --section [section_id] --finalize --refs-confirmed --sync-literature --sync-apply --strict-references --summary "<摘要>"`；若盲检或门禁阶段有修改，再补交一次检查点 `git_checkpoint.py commit [Project_Root] "[gsw] section <section_id> done"`。
6. **摘要 (`/abstract`)**：全正文完成后写 `manuscripts/01_Abstract.md`（≤250 词，含定量结果，禁引 `[n]`，缩写独立首展）。

---

## Stage 6：全稿质控与合规门禁 (`/check` + `/compliance-check`)

### 6.1 确定性检查（步骤 1–8，按序阻断）
1. `python scripts/state_manager.py stats`：核正文字数对比 `word_limits`（超 10% 必砍，超 5% 警告）。
2. `python scripts/state_manager.py sync-literature --dry-run --strict-references`（冲突则 `--apply` 后重检）。
3. `python scripts/citation_guard.py --index literature_index.json --report citation_guard_report.json`（**联网，禁 `--offline`**）。
4. `python scripts/style_checker.py --manuscript-dir manuscripts --report style_check_report.json --threshold 70 --journal <target_journal>` 与 `--manuscript-dir figure_analysis --report figure_analysis_style.json --threshold 70`。
5. `python scripts/proofread.py --manuscript-dir manuscripts --report proofread_report.json --threshold 70`。
6. 占位与派生稿门禁：`manuscripts/` 与 `figure_analysis/` 中 `CITE_PENDING|DATA_PENDING|REF_DROPPED` 清零；若存在 `Full_Manuscript.md` 须含 `AUTO-GENERATED`。
7. `python scripts/abbreviation_consistency.py --root .`（非 0 阻断）。
8. `python scripts/cross_section_consistency.py --root . --reconcile-sections`（双向对账 storyline 与正文，差异处置至 exit 0）。

### 6.2 步骤 9：三静态锚单次聚合核查（`consistency-verify`，固定 **1 次**独立子代理）
> 所有产物与回执统一落 `.state/check/`。**已取消冗余聚合判异子代理**——主会话直接读三静态锚合成单份清单，仅派 1 次独立子代理经 `refute_verifier.py` 核实。

1. **生成临时全文与 3 个静态锚**：
   ```bash
   python scripts/merge_manuscript.py --manuscript-dir manuscripts --output-md ".state/check/_numeric_fulltext.md" --skip-docx
   python scripts/numeric_candidates.py --manuscript ".state/check/_numeric_fulltext.md" --project-root ".state/check"
   python scripts/structure_outline.py --manuscript ".state/check/_numeric_fulltext.md" --project-root ".state/check"
   python scripts/methods_terms.py --manuscript ".state/check/_numeric_fulltext.md" --project-root ".state/check"
   ```
2. **主会话直读三锚合成 `.state/check/consistency_verify_checklist.json`**（gate 名 `consistency-verify`）：汇总数值冲突（零容差，不同组正常差异不列）、交叉引用疑似悬空/错指（**`Figure S*`/`Table S*` 补充材料引用强制跳过**）、本研究用而方法学疑漏项（引用他人不列）。每条 item 仅放原文切片与核查问题，**绝不带预判结论**；若疑点为 0 条则直接记录零疑点跳过派单。
3. **单次派单与校验（`pack` 与 `verify` 均显式携带 `--workdir .state/check`）**：
   ```bash
   python scripts/refute_verifier.py pack --checklist ".state/check/consistency_verify_checklist.json" --gate consistency-verify --files ".state/check/_numeric_fulltext.md" --workdir .state/check
   ```
   交 **1 个** fresh-context 独立子代理读 `.state/check/.review_pack_consistency-verify.md`，逐条裁 `pass|fail|na` 附逐字证据并写回 `.state/check/.review_return_consistency-verify.json`，随后跑：
   ```bash
   python scripts/refute_verifier.py verify --checklist ".state/check/consistency_verify_checklist.json" --gate consistency-verify --workdir .state/check --expect-refute
   ```
4. **极性映射与退出码铁律**：

| `verdict` | `refute_verifier` 分组 | 科学含义与下游动作 |
|---|---|---|
| **`pass`** | **`confirmed`** | **矛盾/悬空/方法漏写属实**（同测量值不等；无定义处；本研究确用且方法未写/未指 SI/未引文献）→ **保留并 HALT 交用户裁决** |
| **`fail` / `na`** | **`refuted`** | **成功反驳剔除**（不同组或换算相等；有定义处；方法已写/指 SI/引文献或仅引他人）→ **自动剔除** |

- **退出码**：**`exit 0`** = 结构与证据合规（无论 confirmed/refuted 分布，stdout 输出分类 JSON）；**`exit 1`** = 畸形裁决 fail-closed（漏裁/重复/多余/非法 verdict/空证据，重跑子代理）；**`exit 2`** = 清单或返回文件缺失/坏 JSON。命中 `confirmed_count > 0` 则 HALT 交用户逐条裁决并复检。

### 6.3 步骤 10：合规门禁 (`/compliance-check`)
`Read references/submission-and-compliance.md` §1，核七项合规并产出 `submission/compliance_report.md`，全 ✅ 进 Stage 7。

---

## Stage 7：投稿包、终审与合并导出 (`/submission-pack` · `/merge` · `/export_bib`)

1. `Read references/submission-and-compliance.md` §2–4，交互采集并持久化 `submission/submission_state.json`，产出 `cover_letter.md`（含 Aims & Scope 契合段）、`statements.md`、`highlights.md`、`keywords.txt`、`submission_checklist.md` 与 `source_data.xlsx` 核对表。
2. 派 **1 次**独立子代理跑 `delegate_review.py pack/verify --checklist "[DOD_CHECKLIST]" --gate submission-pack-dod`，并提示终稿 soft 自检；Nature/Cell/Science 系可选产出 ≤1 页 `/presubmission-inquiry`。
3. 展示各节字数、引用数与门禁状态获确认 → 必跑 `citation_guard.py --index literature_index.json --mcp-cache mcp_literature_cache.json --require-mcp --write-back --report citation_guard_report.json` → 跑 `merge_manuscript.py`（中间稿 `--output-md manuscripts/Draft_Round{N}_Manuscript.md --skip-docx`；终稿输出 `Full_Manuscript.md` + `.docx`，缺模板跑 `make_reference_docx.py` 自愈）与 `export_bibtex.py --index-file literature_index.json --output-file references.bib`。

---

## 外部专业技能路由与辅助命令

| 诉求 | 路由/命令 |
|---|---|
| 正式模拟审稿 / 退稿改稿含修订 docx / 仅回复包 | `reviewer-simulator` / `revise-sci` / `reviewer-response-sci` |
| 整稿纯语言润色与目标刊风格对齐 | `polish-sci` |
| 文献综述 / SCI 转中文学位论文 | `review-writing` / `sci2doc` |
| 导师批注追踪 (`/mentor-review`) | 录入 `reviews/mentor_plan.json`，按 major 改原子稿并导 `Draft_Round{N}_Manuscript.md` |
| 快照与回滚 (`/snapshot` · `/rollback`) | `state_manager.py snapshot` / `rollback --target snapshot\|literature_sync` |
