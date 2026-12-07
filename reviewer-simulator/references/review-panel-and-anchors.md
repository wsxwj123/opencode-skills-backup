# 评审团分工、静态锚与外部初判规程

> 供 `SKILL.md` Stage 2 与 Stage 3 按需读取。本文件整合全文通读初判、外部基准检索要点、4+1 静态锚脚本协议、4 人专业评审团盲评分工与 Type A、Type B、Type C 抢救修复矩阵。

---

## 一、Stage 2：全文通读初判与外部基准核查

### 1. 全文通读三点内部初判（不对外输出）
启动外部检索前先通读全文，形成以下基调判断：
1. **核心主张**：一句话提炼论文试图证明什么及其逻辑基点。
2. **新颖性初印象**：是否"此前未见"，还是已知工作的参数微调，留待外部检索证伪或证实。
3. **重要性初判**：若主张属实，对学科的影响层次（改变范式 / 填补数据空白 / 工具性改进 / 边际增量）。

### 2. 外部基准核查三件事（遵循 `references/review-verification.md` 检索工具与串行规程）
1. **目标标准核查**：检索目标期刊/会议的收稿范围与近期代表作，锚定评审门槛。
2. **新颖性核查**：检索近 3–5 年同主题工作，核实是否存在高度相似或先发研究。
3. **文献全面性评估**：核对稿件是否遗漏领域奠基性文献或关键矛盾证据。

---

## 二、Stage 3：4+1 确定性静态锚提取

执行盲评前，从 `$SKILL_DIR/scripts/` 调用以下 4 条主文静态锚脚本，输出全部锚定 `$WORKROOT`：

```bash
python "$SKILL_DIR/scripts/manuscript_index.py" --manuscript <稿件> --project-root "$WORKROOT"
python "$SKILL_DIR/scripts/structure_outline.py" --manuscript <稿件> --project-root "$WORKROOT"
python "$SKILL_DIR/scripts/numeric_candidates.py" --manuscript <稿件> --project-root "$WORKROOT"
python "$SKILL_DIR/scripts/methods_terms.py" --manuscript <稿件> --project-root "$WORKROOT"
```

若用户在 Stage 1 提供了补充材料（SI，`.md`/`.markdown`/`.txt`/`.docx`），**必须追加执行第 5 静态锚 `si_index.py`**：

```bash
python "$SKILL_DIR/scripts/si_index.py" --supplementary <SI文件> --manuscript <主文> --project-root "$WORKROOT"
```

`si_index.py` 开始处理前先移除目录下已有的 `supplementary_index.json`，退出码 2 时不生成新索引且标准输出为空。触发退出码 2 的情形包括文本非 UTF-8、补充材料或主文为空，以及单类零识别交人工核对。当主文引用补充图而补充材料识别出 0 张附图，或主文引用补充表而补充材料识别出 0 张附表时，脚本均返回退出码 2 并点明未识别类别。此时把 stderr 原文转告用户并停下。用户答复之前，不得按未提供补充材料的从宽口径继续，不得自行认定主文引用的补充图表缺失。同时不得使用目录里先前留下的索引文件。收到用户答复须用 `session_journal.py log` 留痕，按三类处置：
1. 题注写法问题。请用户改可识别写法后重跑。
2. 确无对应图表。写入缺失并注明经用户人工核对确认。
3. 位于另一文件。第一步请用户提供并与现有补充材料合并为单个 `.md`、`.txt` 或 `.docx` 后重跑 `si_index.py`，后续 `fact_verify.py pack --supplementary` 与 `finalize_report.py pack-dod --supplementary` 均用合并文件。第二步仅在用户明确不提供时不带 `--manuscript` 重跑 `si_index.py`，生成仅含自身图表与小节的索引。三点约束如下：`missing_in_si` 为空与 `si_methods_missing` 为 `false` 不作无缺失依据，补充方法改看 `has_methods_section`；已识别类由 R3 拿 `figures` 或 `tables` 清单对照主文引用；未提供类不判缺失，并在报告注明该类补充材料未提供、相关引用未经核对。

| 锚脚本 | 产物与核心字段（位于 `$WORKROOT`） | 权威度与消费方 | 三态与降级规则 |
|---|---|---|---|
| `manuscript_index.py` | `figure_index.json`（含 `orphan_type`）、`reference_index.json`（含 `entry_not_cited` 与 `cited_no_entry`）、`abbreviation_index.json`（含 `duplicate_definition` 与 `defined_count`）、`manuscript_index.md` | 启发式索引，喂给 **R3**。`duplicate_definition` 走主会话确定性软直报；`defined_count>=1` 供 R3 核异名混用；`undefined_use` 本轮不消费。 | 合法空数组 `[]` 为有效结果且不告警。文件缺失或损坏时 R3 降级为纯全文语义核查，并告警缩写或索引锚缺失。 |
| `structure_outline.py` | `outline.json`（`sections`、`figures`、`tables`、`items`、`summary`） | 权威目录真值，喂给 **R3** 核查正文交叉引用。正文图 3 对应 `Figure 3`，跨语言等价不判缺失。 | 仅作目录参考，在 Stage 4 核查 `xref` 时严禁仅凭 `outline.json` 判目标不存在。 |
| `numeric_candidates.py` | `numeric_candidates.json`（`raw`、`value`、`norm`、`unit`、`sentence`、`metric_clue`、`group_clue`、`location`） | 权威数值候选锚（只列数值，不判矛盾与容差），喂给 **R1** 核查同测量数值一致性与样本量 `n`。 | 覆盖正文与 `.docx` 表格单元格；不同分组、时间点或子实验的正常数值差异不报矛盾。 |
| `methods_terms.py` | `methods_terms.json`（`authority:"weak_focus_map"`、`method_hits`、`methods_sections`、`has_figure_adjacent`） | 弱锚焦点图（非穷尽，只报字面命中与区域位置），喂给 **R1** 核查方法学交代完整性。必须结合全文语义识别词典外及隐含方法。 | 弱锚降级规则。脚本退出码 2 或文件缺失损坏时，R1 降级为纯全文语义排查并留痕，不得静默跳过。 |
| `si_index.py`（第 5 锚） | `supplementary_index.json`（`sections`、`has_methods_section`、`figures`、`tables`、`missing_in_si`、`si_methods_missing`） | 跨文件补充材料权威真值，同时喂给 **R1** 与 **R3**。 | 未提供补充材料时不运行，按未提供补充材料从宽口径并在报告注明局限；单类零识别返回退出码 2 交人工核对。 |

---

## 三、4 人专业评审团并发盲评协议（不设总次数硬顶，复查上限 1 次）

禁止主 agent 带着全量上下文自评。主 agent 根据稿件类型并发派出 **4 名独立上下文盲评子代理（R1、R2、R3、R4）**，彼此不共享上下文、不告知其他审稿人结论、均不得给出最终总结论。本流程不设子代理总次数硬顶，Stage 4 事实核查或 Stage 5 DoD 盲检任一未通过时修改后复查上限 1 次，仍未通过则停下交由用户裁决。若环境无法派出独立子代理，按 `SKILL.md` 盲评降级告警停下交回用户，禁止自问自答。

### R1：方法学与统计审稿人
- **输入**：稿件全文、`references/review_rubric.md`（第一、二、四、六节）、`$WORKROOT/numeric_candidates.json`、`$WORKROOT/methods_terms.json` 及可选 `$WORKROOT/supplementary_index.json`。
- **职责范围**：
  1. **研究设计与方法学质量**：对照组（阴性、阳性、溶剂、同型）、样本量与效能、随机化与盲法、可复现性与统计 7 项子清单（非原创按类型路由替换）。
  2. **数值一致性（零容差）**：基于 `numeric_candidates.json` 先判多处数值是否确指同一指标、同一测量对象、同一分组、同一时间点、同一单位。样本量 `n` 跨方法、图注与正文核对时须防假阳，明确区分总队列人数、单组样本量与技术重复次数，不同分组、亚组或子实验的正常差异不报。确为同一测量且非完全相等即记入待核疑点（`category: "numeric"`）。
  3. **方法学交代完整性**：独立于方法质量，只判本研究实际开展的实验是否在方法学章节完全未交代（`category: "methods"` 或 `"si"`）。
     - **四类排除范围**：① 引言或讨论中引用他人研究提及的方法；② 讨论或局限中计划开展的未来工作；③ 仅作背景概念泛提而无本研究结果数据支撑的方法；④ 已满足下述三选一交代的方法。
     - **已交代三选一**：① 方法学出现描述句或小节；② 方法学引用文献描述该方法；③ 主文指向补充材料。提供补充材料时必须查 `supplementary_index.json`，仅当 `has_methods_section==true` 且 `si_methods_missing==false` 放行，若 `si_methods_missing==true` 必须报漏写或虚引；未提供补充材料时从宽放行并在报告声明局限。
     - **已知局限**：同一方法既被判写得差又被判未写时以未写为准；词典外隐含方法须靠 R1 通读全文补全。

### R2：领域新颖性与科学事实审稿人
- **输入**：稿件全文、目标期刊与研究领域、Stage 2 已核验外部文献摘要及 `references/review_rubric.md`（第一、二节创新与讨论项）。
- **职责范围**：
  1. **期刊契合度与科学增量**：对照目标期刊门槛评估原创性、理论贡献、横向竞品优劣与纵向转化价值。凡不新颖、已有相似研究或与已有文献矛盾三类批评，须严守检索证据门，无具名检索文献时改为要求作者举证。
  2. **科学事实硬错排查**：核查稿件中定律、公式、单位换算与常规剂量等客观硬错，涉及待复核硬错列入待核事实清单（`category: "science"`）。

### R3：法医级一致性与合规审计审稿人
- **输入**：稿件全文、`references/review_rubric.md`（第三、五、七节）、`$WORKROOT/outline.json`、`$WORKROOT/figure_index.json`、`$WORKROOT/reference_index.json`、`$WORKROOT/abbreviation_index.json` 及可选 `$WORKROOT/supplementary_index.json`。
- **职责范围**：
  1. **交叉引用与补充图表核查**（`category: "xref"` 与 `"si"`）：正文编号对照 `outline.json` 判 `missing_target`（跨语言对应如主文图 3 对应 `Figure 3`）与 `semantic_mismatch`（仅具体断言与目标标题明确无关才报，笼统指向放行）。提供补充材料时以 `supplementary_index.json` 为准，对 `missing_in_si` 逐项产出 `category: "si"` 待核疑点；未提供补充材料时跳过补充图表悬空报错并在局限性注明。
  2. **术语与缩写一致性**（`category: "term"`）：以 `abbreviation_index.json` 中 `defined_count>=1` 为焦点并通读全文，仅报同一精确实体且非合规交替的异名混用及基因、质粒、细胞系纯排版变体（如 `p53`/`P53`、`pBV220`/`pBV-220`）。硬排除范围包括缩写与全称交替、中英对照、HGNC `gene`/`protein` 约定（`TP53`/`p53`、`MYC`/`c-Myc`）、普通同义词（肿瘤与癌）及不同分子（`p53`/`p63`、`CD4`/`CD8`）。与 R1、R2 术语正确性批评分轴且不去重。
  3. **技术合规与表述规范审计**：逐项核查合规与透明度 7 项、图文与参考文献完整性（消费 `orphan_type`、`entry_not_cited`、`cited_no_entry`）、文本重复、AIGC 痕迹（禁估百分比，无原图须声明无法核验像素造假）与叙事清晰度。

### R4：独立魔鬼代言人（Devil's Advocate）
- **输入**：仅接收稿件全文、目标期刊与研究领域、Stage 2 已核验外部文献摘要及 `references/review_rubric.md` 第八节。与 R1、R2、R3 上下文完全隔离。
- **职责范围**：站在否定核心结论立场执行五类对抗审查，包括核心论点漏洞、选择性报告（Cherry-picking）、确认偏误、过度解读及与已有确凿文献矛盾。凡足以动摇核心结论的致命漏洞必须标记 `CRITICAL` 与逐字原文锚点，直接触发最终推荐不得为接收的硬阻断。

### 汇总规则与多审稿人共现提级
- **多审稿人共现提级**：主会话汇总四名审稿人返回的 `findings` 时，若同一实质缺陷被两名及以上独立审稿人分别独立发现，自动将其严重度上调一档（如 `MINOR` 升 `MAJOR`，`MAJOR` 升 `CRITICAL`），并在汇总记录中标明共现来源。
- **统一返回格式**：每名子代理返回 JSON 对象，包含两部分：
  1. `findings`：`[{"reviewer":"R1|R2|R3|R4","dimension":"条目名","severity":"CRITICAL|MAJOR|MINOR|INFO","remedy_type":"Type A|Type B|Type C","evidence_quote":"逐字原文片段与定位","finding":"问题与推演","recommendation":"可执行修复方案"}]`
  2. `fact_claims`：`[{"id":"fv-001","category":"xref|numeric|methods|si|term|science","claim":"中性待核事实陈述","source_location":"位置","evidence_needed":"需核对的原文或补充材料位置"}]`

---

## 四、Type A / Type B / Type C 缺陷抢救修复矩阵

报告第七部分所有 `CRITICAL` / `MAJOR` 核心缺陷，必须按证据缺口性质与修复成本归入下表三类之一，并写入 `remedy-matrix`：

| 缺陷类型 | 定义与适用情形 | 标准修复路径 | 成本与诚实红线 |
|---|---|---|---|
| **Type A（表述与框架修正）** | 无需新实验、无需重跑分析即可闭环：过度外推（相关写因果）、缺局限性讨论、方法文字交代省略但原始记录齐备、图表标签/交叉引用/术语不一致。 | 收紧结论边界、补全局限性与方法参数、修正交叉引用与术语。 | 低成本（数小时–数日）；严禁用文字修饰掩盖真实数据或设计缺口。 |
| **Type B（数据重跑与统计重析）** | 原始数据已存在，但统计或建模方法有误：非正态误用参数检验、缺多重比较校正、缺混杂/敏感性分析、模型信息泄漏、未报效应量与 CI、主文与图表数值口径不一。 | 基于原始数据合规重算、补多重校正与敏感性检验、重绘含原始分布统计图并附脚本。 | 中成本（数日–2 周）；若重算后不再显著必须实事求是回调结论，严禁 p-hacking 或选择性删点。 |
| **Type C（硬实验缺口）** | 现有数据无法支撑核心主张，须新增实验/队列：缺关键对照（阴性/阳性/同型/溶剂）、样本量塌陷、缺功能获得/缺失或挽救实验、缺独立队列/正交验证、细胞系未鉴定。 | 列出最小必要补做实验清单；若确实无法补做，须同步给出降级兜底方案（降为探索性发现或改投匹配门槛期刊）。 | 高成本（数周–数月），是划分大修与拒稿的分水岭；严禁诱导杜撰实验或伪造对照。存在不可挽救的 Type C 致命伤时，推荐意见不得为小修或接收。 |
