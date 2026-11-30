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
4. **检索→门禁衔接**：命中的每篇外部文献必须将 `source_provider`、`source_id`、`title`、`doi`/`pmid` 写入 `$WORKROOT/data/literature_index.json`，再跑 `citation_guard.py`。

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

3 人评审团（R1/R2/R3）产出的全部待核事实疑点（覆盖 `xref`、`numeric`、`methods`、`si`、`term`、`science` 六类），统一合并为单份 `$WORKROOT/fact_verify_claims.json`，**仅派 1 次独立盲检子代理**通过 `scripts/fact_verify.py` 完成事实核实，彻底消除旧版四次反极性核查的上下文浪费与退出码语义冲突。

### 1. 零疑点工作流旁路
若 3 人评审团经汇总后**待核事实疑点为 0 条**（无需二次查证的悬空引用、数值矛盾、方法漏写、SI 虚引、术语混写或硬科学错误）：
- **合法跳过 `fact_verify.py`**（不要向 `fact_verify.py pack` 传入空 `items: []`，空数组属于非法输入会返回 exit 2）；
- 在审稿报告第二节技术合规性审计中显式注明：**"3 人评审团待核事实疑点为 0 条，已按零疑点旁路规程免执行二次事实核查。"**

### 2. 清单合成与盲检字段隔离（`pack`）
当疑点 ≥1 条时，主会话生成 `$WORKROOT/fact_verify_claims.json`（`schema_version: "1.0"`，`items` 每项含 `id`、`category`、`claim`、`source_location`、`evidence_needed`）。多值数值矛盾（≥3 处数值）拆为两两配对条目分别核查。

执行 `pack`（提供 SI 时必须传入 `--supplementary` 与 `--anchors "$WORKROOT/supplementary_index.json"`）：

```bash
python "$SKILL_DIR/scripts/fact_verify.py" pack \
  --claims "$WORKROOT/fact_verify_claims.json" \
  --manuscript <稿件路径> \
  --workdir "$WORKROOT" \
  [--supplementary <SI路径>] \
  [--anchors "$WORKROOT/outline.json" "$WORKROOT/numeric_candidates.json" "$WORKROOT/supplementary_index.json"]
```

- **盲检隔离保证**：`fact_verify.py pack` 仅按白名单输出中性字段，强制剥离 `severity`、`reasoning`、`finding`、`recommendation` 等带节奏字段，产出 `$WORKROOT/.fact_verify_pack.md`。
- 派 **1 名独立盲检子代理**（零审稿上下文），仅依据任务包列出的原稿、SI 与静态锚，逐条裁决并写出 JSON 数组到 `$WORKROOT/.fact_verify_return.json`。

### 3. 各类疑点核查准则与修正后的 `(2b)` SI 跨文件规则
独立盲检子代理对每条陈述直接给出**正向小写三态裁决**：
- **`confirmed`**：原文/SI/静态锚证据确凿，疑点属实 → **保留进入审稿报告**。
- **`refuted`**：原文/SI/静态锚证据推翻该疑点 → **从报告剔除**（主会话内部留痕备查）。
- **`uncertain`**：现有材料无法独立证实或证伪 → **不作为硬批评下结论**，改写为"稿内证据不足/需作者澄清"或交用户人肉裁决。

严禁使用大写变体（如 `CONFIRMED`）或旧反极性值（`pass`/`fail`/`na`），且 `evidence` 必填逐字原文或 SI 证据。各维度防假阳底线：
1. **交叉引用（`xref`）**：区分"定义处（图注/表注/独占小节标题行）"与"引用句自身"；连定义处都找不到才判 `confirmed`，找到定义处判 `refuted`。语义错位仅在明确主题无关时判 `confirmed`。
2. **数值一致性（`numeric`）**：必须先独立回源确认两处属**同一指标、同一测量对象、同一分组、同一时间点、同一单位**（含样本量 `n`）；同一测量且零容差不等判 `confirmed`，不同组/时间点/实验或换算后相等判 `refuted`。
3. **方法学交代完整性（`methods`）与修正后的 `(2b)` SI 跨文件核验规则（`si`）**：
   - **(1)** 须确认结果/讨论确属本研究实际完成的工作（非引用他人研究、非未来工作/计划实验）。
   - **(2a)** 检查方法学章节是否完全未出现该方法小节或描述句。
   - **(2b) 修正后的 SI 跨文件核验规则**：
     - **当用户提供了 SI 文件（存在 `$WORKROOT/supplementary_index.json`）时**：必须同步核对 `supplementary_index.json` 与 SI 原文。若主文宣称"详见补充方法/Supplementary Methods"但 `si_methods_missing == true`，或主文引用某 `Figure S*`/`Table S*` 但该项位于 `missing_in_si` 中，**必须判 `confirmed`（漏写/虚引属实），严禁仅凭主文出现"见补充材料"字样就无条件剔除（判 `refuted`）**；仅当 SI 中确实存在对应方法小节或图表定义时才判 `refuted`。
     - **仅当用户未提供 SI 文件时**：主文明确指向补充材料处不得臆断缺失，判 `refuted`（或 `uncertain` 标待核实）并在报告局限性明确说明"未提供 SI，未作跨文件核验"。
   - **(2c)** 若方法学章节带文献引用交代该方法（如"按文献[12]操作"），视为已交代判 `refuted`。
4. **术语异名混用（`term`）**：仅"同一精确实体且超出合规交替"判 `confirmed`；缩写↔全称、中英对照、HGNC `gene↔protein` 约定（`TP53`/`p53`）、普通同义词及不同分子一律判 `refuted`。

### 4. 校验落盘与退出码语义（`verify`）

```bash
python "$SKILL_DIR/scripts/fact_verify.py" verify \
  --claims "$WORKROOT/fact_verify_claims.json" \
  --workdir "$WORKROOT" \
  --out "$WORKROOT/fact_verify_report.json"
```

- **exit 0**：全部条目恰好裁决一次、verdict 严格属于 `{"confirmed", "refuted", "uncertain"}`、证据均非空（无论 `confirmed`/`refuted`/`uncertain` 分布如何，结构合规即恒返回 exit 0）。
- **exit 1（`FACT_VERIFY_FAILED`）**：存在漏裁、重复 id、多余 id、非对象条目、非法 verdict 或空证据；报告仍写出 `--out` 供排障，须修复或重跑子代理，禁止放行未核验条目。
- **exit 2**：清单或返回文件缺失、JSON 损坏或结构非法。
- **降级**：派不出独立子代理时，按盲评降级告警交用户人肉核对，并在报告注明"未经独立事实核查"。

---

## 三、Stage 5：产前三大脚本门禁（交付前必跑）

生成最终 HTML 报告后、DoD 盲检前，依次执行三条 `$SKILL_DIR/scripts/` 脚本：

```bash
python "$SKILL_DIR/scripts/validate_report_html.py" <报告HTML路径>
python "$SKILL_DIR/scripts/scan_report_humanize.py" <报告HTML路径>
python "$SKILL_DIR/scripts/proofread_report.py" <报告HTML路径>
```

### 硬门禁规则（前两条任一非 0 即返工）
1. **`validate_report_html.py`**：校验 21 个 `{{...}}` 占位符零残留；`#decisionVerdict` 与 `#finalRecommendationText` 完全一致且严格属于 `{拒稿, 大修, 小修, 接收}`；`VERDICT_CLASS` 与结论一一对应。
2. **`scan_report_humanize.py`**：硬阻断（exit 1、`HUMANIZE_FAILED`）四类违规——套话主干（BANNED 模板句/套话/修辞）+ **去 AI 必禁三项（装饰破折号 `—`/`——`、scare quotes、解释性冒号）**。
   - **HTML 结构引号豁免**：标签/属性/内联样式/代码中的结构性双引号（`id="sec-1"`、`class="panel"`）是代码语法、非 scare quotes，严禁删除或改为中文弯引号。
   - 中文超 50 字长句与连续等长句为软提示（WARNING），不阻断退出码，酌情修润。
3. **脚本异常与失败处置**：校验未通过时，**不得静默改完直接交付**，须向用户说明失败项与位置；若脚本缺失或环境报错，必须在报告头部注明`[自动校验不可用，已人工核查占位符、VERDICT 一致性与去 AI 三禁]`并逐项人工核对。

### 软门禁（第三条不阻断）
- **`proofread_report.py`**（对应 DoD `B10`）：对报告可见正文做拼写、中英标点混用与上下标裸写体检，恒 exit 0，供人工酌情修润。
