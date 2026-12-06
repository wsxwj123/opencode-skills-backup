# 7 阶段主线工作流与执行细则 (workflow-writing)

> 统一承载全流程 7 阶段主线，执行前先 `Read` 对应小节。取消子代理次数硬顶，实行每节盲检与全稿跨节盲检。

## 盲检与子代理分工

| 阶段 | 执行方式 | 独立子代理规则 |
|---|---|---|
| Stage 1 至 4 | 主会话执行并跑确定性脚本 | 不派子代理 |
| Stage 5 | 备料与写作不强制派子代理；每节过 `section_gate.py` 后独立盲检 | 每节 1 次 `section-dod`（10 项），不通过修改后最多复查 1 次，仍不通过交用户裁决 |
| Stage 6 | 确定性脚本 + 三静态锚两层核查 + 全稿跨节盲检 | 第 2 层独立检测 + 第 3 层反向核实 + 全稿 1 次跨节盲检（`manuscript-dod` 8 项，最多复查 1 次） |
| Stage 7 | 投稿包产出后独立盲检 | 1 次 `submission-pack-dod` 盲检 |

- 环境无法派出独立子代理时，严禁主会话冒充盲检或检测，须明告用户人工复核。
- 严禁模型未经用户当轮明确指令擅自调用 `--manual-release` 或 `--allow-manual-review`，理由须引用用户原话。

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
1. 生命科学首选 PubMed CLI，CS/AI/预印本首选 paper-search MCP；禁 `tavily`/`websearch`/`openalex` 检索；串行间隔 ≥1s。检索工具不可用或无返回时（含 Windows 下 edirect CLI 或 paper-search MCP），必须停下并明确告知用户，禁止假装已检索或凭记忆编造文献标题、PMID 或 DOI。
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
   - `python scripts/prewrite_gate.py --section [section_id] --root .`（校验上一节完成、带指纹盲检通过标记、上一节承重引文核证、故事线、占位清零与缩略词一致，非 0 禁写）。
   - `python scripts/figure_analysis_gate.py --section [section_id] --root .`；有图节过门后显式 `Read figure_analysis/figure_{N}.md`。
2. **引文核证脚手架**：核对承重论点与账本原样 `abstract`，落盘 `claim_evidence.json` 并跑 `CITATION_CHECK_CMD`（利用 `ref_evidence_cache.json` 跨节复用，仅对新承重组合逐条向用户确认）。该核证已接入 `section_gate.py`、`state_manager.py write-cycle --finalize` 与 `prewrite_gate.py` 三处脚本级硬拦截，默认主会话直写路径无法绕过未确认或矛盾的承重引文。
3. **撰写方式（备料与写作不强制派子代理）**：
   - **默认主会话直写**至原子文件 `manuscripts/{Chapter}_{SectionID}_{Keyword}.md`，附 Vancouver 列表、Figure Legends 与 SI 闭环。
   - **复杂长节按需委派**：`delegate_write.py pack-prep` / `pack-write`（用 `PREP_PROMPT`/`WRITER_PROMPT`，输出 `[@key]`）→ `verify-write` → `new_refs` 过 `citation_guard --require-mcp` → `state_manager.py resolve-keys --file <节文件> --root . --in-place`。
4. **节末确认、检查点、两阶段节门禁与每节 1 次盲检**：
   - 展示字数、引用数、figure、新缩写、占位符待确认，禁连续自动写多节；确认落盘后先跑 `git_checkpoint.py commit [Project_Root] "[gsw] section <section_id> draft"`（无 git 则 `snapshot`）。
   - **第一阶段检查模式**：每节先跑 `python scripts/section_gate.py --root . --section <section_id> --file <节文件.md> --min-words 80 --json`（校验归属、字数、占位符、文风含禁词与非 Methods 列点、承重引文核证；通过写 `stage: "gate_passed"` 并清空本节 `.review_return/<section_id>/.review_return_section-dod.json`）。
   - **第二阶段独立盲检（每节 1 次 `section-dod`）**：派 1 个独立子代理跑 `delegate_review.py pack --checklist "[DOD_CHECKLIST]" --gate section-dod --workdir .review_return/<section_id> --files <本节文件> [上一节文件] storyline.json literature_index.json [claim_evidence.json] [figures_database.json] [figure_analysis/figure_{N}.md]`（禁传 `--section`）。子代理写回返回后跑 `python scripts/section_gate.py --root . --section <section_id> --file <节文件.md> --finalize --checklist "[DOD_CHECKLIST]"` 签发 `stage: "reviewed"`。不通过修改后最多复查 1 次，仍不通过交用户裁决。
   - **人工放行出口（含末节）**：仅用户当轮明示跳过盲检时，对已过检查模式且未改稿的节执行 `section_gate.py ... --manual-release "<用户原话>"`（或下节 `prewrite_gate.py --allow-manual-review "<用户原话>"`，仅 `review_pending` 可用）。严禁模型擅自调用。
5. **收口**：门禁与盲检签发通过后跑 `write-cycle --section [section_id] --finalize --refs-confirmed --sync-literature --sync-apply --strict-references --summary "<摘要>"`（同时复核承重引文核证）；若盲检阶段有修改，再补交一次检查点 `git_checkpoint.py commit [Project_Root] "[gsw] section <section_id> done"`。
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
8. `python scripts/cross_section_consistency.py --root . --reconcile-sections`（双向对账 storyline 与正文，差异处置至 exit 0）。步骤 1 至 8 全部通过后，将各确定性检查摘要写入 `.state/check/stage6_deterministic_summary.txt` 供步骤 10 全稿盲检核验。

### 6.2 步骤 9：三静态锚两层核查（第 2 层独立检测与第 3 层反向核实）
> 所有产物与回执统一落 `.state/check/`。全部疑点须由第 2 层独立检测子代理产出，禁止主会话自行阅读静态锚直接筛疑点或绕过独立检测。

1. **生成临时全文与 3 个静态锚**：
   ```bash
   python scripts/merge_manuscript.py --manuscript-dir manuscripts --output-md ".state/check/_numeric_fulltext.md" --skip-docx
   python scripts/numeric_candidates.py --manuscript ".state/check/_numeric_fulltext.md" --project-root ".state/check"
   python scripts/structure_outline.py --manuscript ".state/check/_numeric_fulltext.md" --project-root ".state/check"
   python scripts/methods_terms.py --manuscript ".state/check/_numeric_fulltext.md" --project-root ".state/check"
   ```
2. **第 2 层独立检测子代理（严禁主会话代跑）**：
   派出 1 个空白上下文且未参与撰写的独立检测子代理，仅传入 `.state/check/_numeric_fulltext.md` 与三个静态锚文件（`numeric_candidates.json`、`outline.json`、`methods_terms.json`），不传入写作对话记录。子代理按以下四条硬边界输出疑点清单：
   - 数值维度采用零容差二元判定，跨单位先换算再比。样本量 `n` 仅在明确指向同一实验与同一组时比对，不同组正常差异不报。
   - 交叉引用维度以 `outline.json` 为唯一权威真值，区分 `missing_target`、`semantic_mismatch` 与 `uncertain`。所有补充材料 `S` 前缀编号（如 `Figure S1`、`Table S3`、`Supplementary Fig. 5`）一律强制跳过，不得列入清单，不得标为 `uncertain`。
   - 方法学维度以 `methods_terms.json` 为弱锚参考，子代理须通读结果与讨论以识别词典外方法。若 `methods_terms.py` 退出码 2 或文件损坏，第 2 层降级为纯全文语义检测。只判本研究实际执行的方法，引用他人研究与讨论中的未来计划一律不报。方法学交代采用三选一从宽判据，满足方法学有描述、主文指向补充材料、方法学引用文献描述三者之一即视为已交代。
   - 只有独立检测子代理实际运行后产出 0 条疑点，才允许记录零疑点并跳过第 3 层。环境无法派出独立子代理时，严禁主会话冒充检测，须向用户明示三项核查未经独立检测并请人工核对。
3. **第 3 层反向核实与三份逐字极性模板**：
   将第 2 层疑点合成为 `.state/check/consistency_verify_checklist.json`（gate 为 `consistency-verify`），每条条目只放定位、原文切片与对应维度的逐字极性模板，严禁附带第 2 层子代理的推理与结论。多于 2 个数值的冲突组拆成两两配对条目，任一配对 `confirmed` 即整体保留交人工。三份极性模板须逐字填入：
   - **数值零容差模板（`num-*`，待检文件给临时全文）**：
     > 到原稿全文中独立核实 `{locA}` 处的数值 `{valA}` 与 `{locB}` 处的数值 `{valB}`，两者均指向指标 `{metric}`。请逐字回源确认两点。第一，两处是否确指同一指标、同一对象、同一分组、同一时间点与同一单位，跨单位时先换算到同一单位后再判。请核对各自邻近的分组、剂量、时间点、亚组与单位线索。第二，若确为同一测量，两值是否不完全相等。本项采用零容差，末位舍入差异如 58% 与 58.3% 均算不等。只有同一测量且不完全相等才判 pass，表示矛盾属实并保留交人工裁决。若两者属于不同分组、不同时间点、不同亚组、不同单位或换算后完全相等，一律判 fail，表示非矛盾并剔除。evidence 必须逐字引出两处原文句及各自的分组、时间点与单位线索。
   - **交叉引用双分支模板（定义处与语义错位，`xref-*`）**：
     `missing_target` 与 `uncertain` 分支喂原稿全文，原文如下：
     > 到原稿全文中查找编号 `{编号}` 的定义处。定义处专指以图号或表号开头并附说明文字的题注行，或独占一行的该编号小节标题行。正文里把该编号当作引用提及的指向句不算定义处。只有全文找不到任何定义处才判 pass，表示悬空引用属实。只要找到定义处一律判 fail，并在 evidence 中逐字引出该定义行或题注行。
     `semantic_mismatch` 分支喂引用处上下文切片与 `outline.json` 中该编号的标题或题注，原文如下：
     > 核对正文引用处的具体断言与目标 `{编号}` 的标题或题注是否明确无关。只有正文明确断言该目标讨论某项具体内容而目标根本不涉及该内容时才判 pass。若只是笼统指向或目标标题可合理概括该引用，一律判 fail，并在 evidence 中逐字引出引用句与目标标题或题注。
   - **方法学两条件与三类交代模板（`meth-*`，待检文件给临时全文）**：
     > 到原稿全文中独立核实两点。第一，结果或讨论是否确实报告了本研究执行的 `{method}`，并给出对应实验数据、图或统计结果。引用他人研究与讨论局限中的未来计划实验均不算本研究执行。请回源核对邻近的数据引用、图号、人称、时态与引文线索。第二，方法学章节是否完全没有交代 `{method}`，须同时满足三条才算未交代。其一，既无该方法的小节标题，也无描述其操作过程的句子。其二，没有任何指向补充材料或附录的表述，例如见补充材料、详见附录或 see Supplementary Methods。其三，没有任何带文献引用标记的方法参照表述，例如方法参照文献或 as previously described。出现其二或其三任一种即算已交代。只有第一点与第二点同时成立才判 pass，表示漏写属实并保留交人工裁决。若方法学已写、主文指向补充材料、方法学引用文献描述或结果仅引用他人研究，一律判 fail，表示非漏写并剔除。evidence 必须逐字引出结果处命中句及方法学处对应句，若未见则说明通读方法学未见。
   - **已知局限告知**：方法学核查仅读取主文，不读取补充材料文件。若方法完全下沉至补充材料且主文只字未提，本核查无法检出。
4. **第 3 层派单与校验（`pack` 与 `verify` 均须带 `--workdir .state/check`）**：
   ```bash
   python scripts/refute_verifier.py pack --checklist ".state/check/consistency_verify_checklist.json" --gate consistency-verify --files ".state/check/_numeric_fulltext.md" --workdir .state/check
   ```
   `pack` 会先清理同目录旧 `.review_return_consistency-verify.json` 再写出新任务包。交 1 个空白上下文独立子代理读 `.state/check/.review_pack_consistency-verify.md`，逐条裁 `pass|fail|na` 附逐字证据并写回 `.state/check/.review_return_consistency-verify.json`，随后跑：
   ```bash
   python scripts/refute_verifier.py verify --checklist ".state/check/consistency_verify_checklist.json" --gate consistency-verify --workdir .state/check --expect-refute
   ```
5. **极性映射与退出码铁律**：

| `verdict` | `refute_verifier` 分组 | 科学含义与下游动作 |
|---|---|---|
| **`pass`** | **`confirmed`** | 矛盾、悬空或方法漏写属实（同测量值不等；无定义处；本研究确用且方法未写、未指 SI、未引文献）→ 保留并停下交用户裁决 |
| **`fail` / `na`** | **`refuted`** | 成功反驳剔除（不同组或换算相等；有定义处；方法已写、指 SI、引文献或仅引他人）→ 自动剔除 |

- **退出码**：`exit 0` 表示结构与证据合规（stdout 输出分类 JSON）；`exit 1` 表示畸形裁决（漏裁、重复、多余、非法 verdict 或空证据，重跑子代理）；`exit 2` 表示参数、清单或返回文件错误。命中 `confirmed_count > 0` 则停下交用户逐条裁决并复检。

### 6.3 步骤 10：全稿跨节盲检（`manuscript-dod`，全稿 1 次跨节盲检）
派 1 个独立子代理按 `manuscript-dod`（8 项）核查全稿，禁传 `--section`，产物落 `.state/check/`：
```bash
python scripts/delegate_review.py pack --checklist "[DOD_CHECKLIST]" --gate manuscript-dod --workdir .state/check \
  --files .state/check/_numeric_fulltext.md manuscripts/01_Abstract.md storyline.json figures_database.json literature_index.json abbreviations.json citation_guard_report.json style_check_report.json proofread_report.json .state/check/stage6_deterministic_summary.txt
```
（缺 `01_Abstract.md` 或 `abbreviations.json` 时省略。）写回 `.state/check/.review_return_manuscript-dod.json` 后跑 `delegate_review.py verify --checklist "[DOD_CHECKLIST]" --gate manuscript-dod --return .state/check/.review_return_manuscript-dod.json --workdir .state/check`。不通过修改后最多复查 1 次，仍不通过交用户裁决。

### 6.4 步骤 11：合规门禁 (`/compliance-check`)
`Read references/submission-and-compliance.md` §1，核七项合规并产出 `submission/compliance_report.md`，全 ✅ 进 Stage 7。

---

## Stage 7：投稿包、终审与合并导出 (`/submission-pack` · `/merge` · `/export_bib`)

1. `Read references/submission-and-compliance.md` §2–4，交互采集并持久化 `submission/submission_state.json`，产出 `cover_letter.md`（含 Aims & Scope 契合段）、`statements.md`、`highlights.md`、`keywords.txt`、`submission_checklist.md` 与 `source_data.xlsx` 核对表。
2. 派 **1 次**独立子代理跑 `delegate_review.py pack/verify --checklist "[DOD_CHECKLIST]" --gate submission-pack-dod`，并提示终稿 soft 自检；Nature/Cell/Science 系可选产出 ≤1 页 `/presubmission-inquiry`。
3. 展示各节字数、引用数与门禁状态获确认后，必跑 `citation_guard.py --index literature_index.json --mcp-cache mcp_literature_cache.json --require-mcp --write-back --report citation_guard_report.json`。随后运行 `merge_manuscript.py` 与 `export_bibtex.py --index-file literature_index.json --output-file references.bib`。终稿模式（未带 `--skip-docx` 或输出基名含符号链接解析为 `Full_Manuscript.md`）要求 `--manuscript-dir` 指向 `<project_root>/manuscripts`，合并前逐节核对 `storyline.json` 与 `.review_pass/` 通过标记，任一未通过返回退出码 2 且不写盘。参数 `--skip-precheck`、`--allow-empty` 与 `--patterns` 均不能跳过核对，缺模板时运行 `make_reference_docx.py`。非终稿模式（带 `--skip-docx` 且输出 `manuscripts/Draft_Round{N}_Manuscript.md` 等中间稿）不阻断，写出后在 stderr 输出 `SECTION_GATE_WARN` 告警。

---

## 外部专业技能路由与辅助命令

| 诉求 | 路由/命令 |
|---|---|
| 正式模拟审稿 / 退稿改稿含修订 docx / 仅回复包 | `reviewer-simulator` / `revise-sci` / `reviewer-response-sci` |
| 整稿纯语言润色与目标刊风格对齐 | `polish-sci` |
| 文献综述 / SCI 转中文学位论文 | `review-writing` / `sci2doc` |
| 导师批注追踪 (`/mentor-review`) | 录入 `reviews/mentor_plan.json`，按 major 改原子稿并导 `Draft_Round{N}_Manuscript.md` |
| 快照与回滚 (`/snapshot` · `/rollback`) | `state_manager.py snapshot` / `rollback --target snapshot\|literature_sync` |
