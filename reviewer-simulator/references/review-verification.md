# 统一事实核查、检索证据门与产前硬门禁规范

> 供 `SKILL.md` Stage 2、Stage 4 与 Stage 5 按需读取。本文件定义检索工具路由、`SEARCH_EVIDENCE_GATE`、`CITATION_GUARD_RULE`、正向语义 `fact_verify.py` 核查流（含修正后的 `(2b)` SI 跨文件核验与零疑点旁路）以及产前三大校验脚本门禁。

---

## 一、外部文献检索与引文门禁（Stage 2）

### 1. TOOL_USAGE_RULES（学科路由与串行强制）
1. **学科路由**：
   - 生命科学 / 医学 / 临床 / 生化 / 药学 → **首选 PubMed CLI**（`~/edirect/esearch`、`efetch`、`einfo`，须追加 `< /dev/null`，必要时设置 `http_proxy=http://127.0.0.1:<PROXY_PORT>`；Windows 原生 cmd/PowerShell 请在 WSL 运行或改用 paper-search MCP）。
   - CS / AI / 工程 / 物理 / 跨学科 / 预印本 / PubMed 无结果回退 → **使用 paper-search MCP**（arXiv、PubMed、Crossref、Semantic Scholar 等工具）。
2. **严禁工具**：任何情况下**禁止使用 `tavily`、`websearch`、`openalex`（pyalex）**做学术文献检索。
3. **串行执行**：全部检索调用必须串行执行，禁止并行，每次间隔 ≥1 秒。
4. **引文溯源与门禁衔接**：命中的每篇外部文献必须完整记录 `source_provider`、`source_id`、`title` 与 `doi` 或 `pmid`，先写入 `$WORKROOT/data/literature_index.json` 再运行 `citation_guard.py`。缺 `source_provider` 或 `source_id` 的文献不得作为已溯源依据写入报告。

### 2. SEARCH_EVIDENCE_GATE（检索证据门）
凡属**"不新颖 / 已有高度相似研究 / 与已发表文献矛盾"**三类批评，必须先执行真实检索并在报告中留痕：写明检索工具、检索式、核查日期（`YYYY-MM-DD`）及具名文献（标题 + DOI/PMID，已过 `citation_guard.py`）。
- **空 index 不豁免三类批评**：`literature_index.json` 为空（`status=="empty"`）仅豁免"报告不写外部文献结论时的引文核验步骤"，绝不豁免上述三类批评的举证义务。无检索实据时，只能改写为"请作者补充与近三年同类研究的对比以自证新颖性"等中性举证要求。

### 3. CITATION_GUARD_RULE（外部引文核验脚本）
报告正文主动引据外部文献结论前，必须执行：

```bash
python "$SKILL_DIR/scripts/citation_guard.py" \
  --index "$WORKROOT/data/literature_index.json" \
  --mcp-cache "$WORKROOT/data/mcp_literature_cache.json" \
  --mcp-ttl-days 30 \
  --manual-review "$WORKROOT/data/manual_review_queue.json" \
  --log "$WORKROOT/data/verification_run_log.json" \
  --report "$WORKROOT/data/citation_guard_report.json"
```

- 仅 `citation_guard_report.json` 中 `ok == true` 才允许将该外部文献作为证据写入报告；`ok == false` 或失败时改写为"待核验"并禁止下结论。
- 空 index 豁免：`literature_index.json` 为 `[]` 时脚本会返回 exit 2 且报告写 `status == "empty"`，此为"无外部引文可核"而非核验失败，应以报告 `status` 字段为准、不阻断交付。

---

## 二、Stage 4：正向语义统一事实核查（`scripts/fact_verify.py`）

4 人评审团（R1、R2、R3、R4）产出的全部待核事实疑点（覆盖 `xref`、`numeric`、`methods`、`si`、`term`、`science` 六类），统一合并为单份 `$WORKROOT/fact_verify_claims.json`，通过 `scripts/fact_verify.py` 委托独立盲检子代理完成事实核实。校验未通过时修改后复查上限 1 次，仍未通过则停下交由用户裁决。

### 1. 零疑点工作流旁路
若 4 人评审团经汇总后待核事实疑点为 0 条：
- 合法跳过 `fact_verify.py`（不得向 `pack` 传入空数组 `items: []`，空数组返回退出码 2）。
- 在审稿报告第二节技术合规性审计中注明 4 人评审团待核事实疑点为 0 条且按零疑点旁路规程免执行二次事实核查。

### 2. 清单合成、旧返回清理与会话绑定（`pack`）
当疑点 ≥1 条时，主会话生成 `$WORKROOT/fact_verify_claims.json`（`schema_version: "1.0"`，`items` 每项含 `id`、`category`、`claim`、`source_location`、`evidence_needed`）。多值数值矛盾（≥3 处数值）拆为两两配对条目分别核查。

执行 `pack`（提供补充材料时必须传入 `--supplementary` 与 `--anchors "$WORKROOT/supplementary_index.json"`）：

```bash
python "$SKILL_DIR/scripts/fact_verify.py" pack \
  --claims "$WORKROOT/fact_verify_claims.json" \
  --manuscript <稿件路径> \
  --workdir "$WORKROOT" \
  [--supplementary <SI路径>] \
  [--anchors "$WORKROOT/outline.json" "$WORKROOT/numeric_candidates.json" "$WORKROOT/supplementary_index.json"]
```

- **盲检隔离与自动内联判据**：`fact_verify.py pack` 按白名单剥离 `severity`、`reasoning`、`finding`、`recommendation`，按本次出现的 `category` 自动内联全部对应逐字判据，并对 `xref` 显式写入防同源漏抽隔离指令。
- **旧返回清理与指纹绑定**：`pack` 先验证全部输入格式（`.md`、`.markdown`、`.txt`、`.docx` 与 `.json` 静态锚）与路径冲突，随后删除同工作目录旧 `.fact_verify_return.json`，再原子写出 `$WORKROOT/.fact_verify_pack.md` 与 `$WORKROOT/.fact_verify_meta.json`（记录全部绑定输入路径与 SHA-256 指纹）。
- 派 **1 名独立盲检子代理**（零审稿上下文），仅依据任务包列出的原稿、补充材料与允许静态锚逐条裁决并写出 JSON 数组至 `$WORKROOT/.fact_verify_return.json`。

### 3. 六类疑点逐字核查准则与 `uncertain` 归位策略
独立盲检子代理对每条陈述直接给出严格小写三态裁决：
- **`confirmed`**：原文、补充材料或允许静态锚证据确凿，疑点属实，归入 `disposition.report_eligible_ids` 并保留进入核心批评核对。
- **`refuted`**：原文、补充材料或允许静态锚证据推翻该疑点，归入 `disposition.excluded_ids` 并从报告剔除。
- **`uncertain`**：现有材料无法独立证实或证伪，归入 `disposition.manual_review_required_ids`（策略固定为 `hold_for_manual_confirmation`）。**不得默认写入审稿报告**，须在核心批评人工核对关卡单独列出，仅经用户明确确认后才写入报告。即使经确认写入，也须标注稿内证据不足且需作者澄清，不得作为硬批评下结论。

严禁使用大写变体或旧反极性值（`pass`、`fail`、`na`）。每条裁决的 `evidence` 必须可回溯到当前类别允许的源语料。否定性结论（如 `xref` 未见定义处或 `methods` 未交代）必须先逐字摘录原稿中发起引用或报告结果的完整原句，再说明全文或方法学未见对应定义或交代。六类防误判底线如下：
1. **交叉引用（`xref`）**：执行防同源漏抽隔离，**严禁仅凭 `outline.json` 判定目标不存在**，必须直接检索原稿全文排查脚本漏抽。区分定义处（图注、表注或独占小节标题行）与引用句自身，仅连定义处都找不到才判 `confirmed`，找到定义处判 `refuted`。`semantic_mismatch` 仅当正文具体断言与目标主题明确无关时判 `confirmed`，笼统指向或合理概括判 `refuted`。
2. **数值一致性（`numeric`）**：必须先独立回源确认两处属同一指标、同一测量对象、同一分组、同一时间点、同一单位（跨单位先换算）。确为同一测量且存在**零容差**差异（含末位舍入差异如 `58%` 与 `58.3%`）判 `confirmed`，不同分组、时间点、亚组或换算后相等判 `refuted`。
3. **方法学交代完整性（`methods`）与修正后的 `(2b)` 跨文件核验规则（`si`）**：
   - **(1)** 确认结果或讨论确属本研究实际开展的实验，排除引言或讨论中**引用他人**研究提及的方法，以及讨论或局限中计划开展的未来工作。
   - **(2a)** 检查方法学章节是否完全未出现该方法小节或描述句。
   - **(2b) 修正后的补充材料跨文件核验规则**：提供补充材料时必须核对 `supplementary_index.json` 与补充材料原文。若 `si_methods_missing == true` 或主文引用项位于 `missing_in_si`，必须判 `confirmed`，严禁仅凭主文出现见补充材料字样就判 `refuted`。仅当补充材料确有对应方法小节或图表定义时才判 `refuted`。未提供补充材料时不得臆断缺失，按从宽口径并在局限性声明。
   - **(2c)** 若方法学章节通过引用文献描述该方法，视为已交代并判 `refuted`。
4. **术语异名混用（`term`）**：仅同一精确实体且超出合规交替范围时判 `confirmed`。缩写与全称交替、中英对照、**HGNC** `gene`/`protein` 命名约定（如 `TP53` 与 `p53`）、**普通同义词**（如肿瘤与癌）及语义不同实体（如 `p53` 与 `p63`、`CD4` 与 `CD8`）一律判 `refuted`。
5. **科学事实硬错（`science`）**：聚焦公认定律、公式、单位与剂量等客观硬错，表述不精确或学术争议不判硬错。

### 4. 校验落盘、类别隔离原文回查与退出码语义（`verify`）

```bash
python "$SKILL_DIR/scripts/fact_verify.py" verify \
  --claims "$WORKROOT/fact_verify_claims.json" \
  --workdir "$WORKROOT" \
  --out "$WORKROOT/fact_verify_report.json"
```

- **前置校验与指纹绑定**：`verify` 按序校验 `--claims`、返回 JSON 数组、`.fact_verify_meta.json` 及全部绑定源材料 SHA-256。旧工作目录缺元数据或文件自 `pack` 后被修改时返回退出码 2，标准输出为空，标准错误给出可照做的 `fact_verify.py pack` 恢复命令。
- **类别隔离原文证据回查**：支持 `.md`、`.markdown`、`.txt`、`.docx`（正文与表格段内 `<w:t>` 无缝拼接）及白名单静态锚正文叶节点（排除路径与键名，`xref` 额外排除 `outline.json`）。双轨核验引号片段与达标权重滑窗，伪造证据、纯否定无原稿摘录或短标签记为 `unverified_evidence`。
- **退出码语义**：退出码 0 表示结构与证据回查全通过，报告含 `disposition` 字段；退出码 1（`FACT_VERIFY_FAILED`）表示存在结构或证据违规，修改后复查上限 1 次，仍未通过须停下向用户说明失败项并等待指令；退出码 2 表示输入、元数据或环境异常且不写出报告。
- **降级**：派不出独立子代理时，按盲评降级告警交用户人工核对，并在报告注明未经独立事实核查。

---

## 三、Stage 5：产前三大脚本门禁与交付封口规程

生成审稿报告时须先写入独立草稿路径（如 `$WORKROOT/.report_draft.html`），不得直接写入正式交付路径 `$WORKROOT/report_YYYYMMDD_[关键词].html`。

### 1. 产前三大脚本门禁（针对草稿 HTML 依次执行）

```bash
python "$SKILL_DIR/scripts/validate_report_html.py" "$WORKROOT/.report_draft.html"
python "$SKILL_DIR/scripts/scan_report_humanize.py" "$WORKROOT/.report_draft.html"
python "$SKILL_DIR/scripts/proofread_report.py" "$WORKROOT/.report_draft.html"
```

1. **`validate_report_html.py`**（硬门禁）：校验 21 个 `{{...}}` 占位符零残留，`#decisionVerdict` 与 `#finalRecommendationText` 一致且属于四档枚举，`VERDICT_CLASS` 一一对应。
2. **`scan_report_humanize.py`**（硬门禁）：阻断套话主干与去 AI 三禁（装饰破折号、半角双引号与中文弯引号强调、解释性冒号），仅放行紧邻原文回引前缀与并列回引链，HTML 标签属性结构双引号豁免且不得改写。中文单句超 50 字与节奏为软提示。中文短语引号写法与例句见 `references/review-report-spec.md` 第一节。
3. **`proofread_report.py`**（软门禁，对应 DoD `B10`）：对可见正文做拼写、中英标点混用与上下标裸写体检，恒退出码 0。
4. **校验失败停等用户指令**：前两条硬门禁任一未通过时，**不得静默修改后直接交付**，必须停下向用户说明具体失败项与位置，等待用户指令后再修并复跑。若脚本缺失或环境报错，须在报告头部注明自动校验不可用并逐项人工确认。

### 2. 交付封口脚本规程（`scripts/finalize_report.py`）

草稿通过产前检查后，必须使用独立交付封口脚本完成 DoD 打包、盲检与正式落盘，严禁跳过封口直接交付草稿：

```bash
# 第一步：清理旧返回，绑定草稿与清单指纹，输出 report-dod 盲检任务包
python "$SKILL_DIR/scripts/finalize_report.py" pack-dod \
  --draft "$WORKROOT/.report_draft.html" \
  --manuscript <原稿路径> \
  --workdir "$WORKROOT" \
  [--supplementary <SI路径>] \
  [--literature-index "$WORKROOT/data/literature_index.json"]

# 第二步：派独立盲检子代理写出 $WORKROOT/.review_return_report-dod.json
# 第三步：复核草稿指纹、返回绑定与全部三道硬门禁，全通过后二进制原子写出正式 HTML
python "$SKILL_DIR/scripts/finalize_report.py" deliver \
  --draft "$WORKROOT/.report_draft.html" \
  --output "$WORKROOT/report_YYYYMMDD_[关键词].html" \
  --workdir "$WORKROOT"
```

- `deliver` 退出码 0（`DELIVERY_OK`）才产出与草稿逐字节一致的正式报告 HTML。退出码 1（`DELIVERY_BLOCKED`）表示草稿被篡改或任一硬门禁业务失败，零落盘且不改动已有旧正式文件，修改草稿后最多复查 1 次，仍未通过停下交用户裁决。退出码 2 表示路径冲突、缺 `.report_dod_meta.json`、返回偏离绑定路径或早于 `pack-dod` 或门禁异常，标准输出为空，按标准错误中的 `finalize_report.py pack-dod` 恢复命令重跑。
