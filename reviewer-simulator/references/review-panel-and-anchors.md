# 评审团分工、静态锚与外部初判规程

> 供 `SKILL.md` Stage 2 与 Stage 3 按需读取。本文件整合全文通读初判、外部基准检索要点、4+1 静态锚脚本协议、3 人专业评审团盲评分工与 Type A/B/C 抢救修复矩阵。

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

`si_index.py` 开始处理前先移除目录下已有的 `supplementary_index.json`，退出码 2 时不生成新索引（文本非 UTF-8、SI 或主文为空、或 SI 有内容但未识别出任何题注而主文引用了补充图表）。此时把 stderr 原文转告用户并停下，不得按未提供 SI 的从宽口径继续，不得自行认定主文引用的补充图表缺失（无论全部还是部分），不得使用目录里先前留下的索引文件。用户人工核对后若答复是题注写法问题，请用户把题注改成可识别写法后重跑；若答复补充材料里确实没有某些图表，把这些项作为缺失写入报告并注明 `经用户人工核对确认`。

| 锚脚本 | 产物（位于 `$WORKROOT`） | 权威度与消费方 | 降级规则 |
|---|---|---|---|
| `manuscript_index.py` | `figure_index.json`、`reference_index.json`、`abbreviation_index.json`、`manuscript_index.md` | 启发式索引；喂给 **R3**。`abbreviation_index.json` 的 `duplicate_definition` 走确定性软直报；`defined_count>=1` 供 R3 核异名混用；`undefined_use` 不消费。合法 `[]` 为有效结果、不告警。 | 缺失/损坏时 R3 降级纯全文语义跑并告警"缩写/索引锚缺失"。 |
| `structure_outline.py` | `outline.json`（`sections`/`figures`/`tables`/`items`） | **权威目录真值**；喂给 **R3** 核查正文交叉引用。正文"图3"对应 `Figure 3`，跨语言等价不判缺失。 | — |
| `numeric_candidates.py` | `numeric_candidates.json`（数字+单位+上下文+指标/分组线索） | **权威数值真值**；喂给 **R1** 核查同测量数值一致性（含样本量 `n` 跨方法/图注/正文核对）。 | — |
| `methods_terms.py` | `methods_terms.json`（`authority:"weak_focus_map"`） | **弱锚焦点图（非穷尽）**；喂给 **R1** 核查方法学交代完整性。必须结合全文语义识别词典外及隐含方法。 | exit 2 或缺失时 R1 降级纯全文语义跑，不得静默跳过。 |
| `si_index.py`（第 5 锚） | `supplementary_index.json`（`sections`/`has_methods_section`/`figures`/`tables`/`missing_in_si`/`si_methods_missing`） | **跨文件 SI 权威真值**；同时喂给 **R1**（方法下沉 SI 核验）与 **R3**（`Figure S*`/`Table S*` 虚引核验）。 | 未提供 SI 文件时不运行，按"未提供 SI 从宽口径"并在报告注明局限。 |

---

## 三、3 人专业评审团并发盲评协议（3 次子代理）

禁止主 agent 带着全量上下文自评。主 agent 根据稿件类型并发派出 **3 名独立上下文盲评子代理（R1 / R2 / R3）**，彼此不共享上下文、不告知其他审稿人结论、均不得给出最终总 verdict。若环境无法派出独立子代理，按 `SKILL.md` 盲评降级告警停下交回用户，禁止自问自答。

### R1：方法学与统计审稿人（Methodological & Statistical Rigor）
- **输入**：稿件全文 + `references/review_rubric.md`（第一/二节设计方法项、第四节稿件类型表、第六节统计 7 项）+ `$WORKROOT/numeric_candidates.json` + `$WORKROOT/methods_terms.json` +（若有 SI）`$WORKROOT/supplementary_index.json`。
- **职责范围**：
  1. **研究设计与方法学质量**：对照组（阴性/阳性/溶剂/同型）、样本量与效能、随机化与盲法、可复现性、统计 7 项子清单（非原创按类型路由替换）。
  2. **数值一致性（零容差）**：基于 `numeric_candidates.json` 先判多处数值是否指**同一指标、同一测量对象、同一分组、同一时间点、同一单位**（含跨方法/图注/正文核对同一实验的 `n`；跨单位换算后比对；不同组/时间点/实验的正常差异不报）。确为同一测量且非完全相等即记入待核疑点（`category: "numeric"`）。
  3. **方法学交代完整性**：独立于方法质量，只判"本研究实际做的实验，方法学章节是否完全未交代"（`category: "methods"` / `"si"`）。
     - **排除非本研究方法**：引用他人研究、讨论中计划/未来实验、引言泛提一律不报。
     - **已交代三选一**：① 方法学出现描述句或小节；② 方法学引用文献描述该方法（如"按文献[12]进行"）；③ 主文指向补充材料——**有 SI 文件时**必须查 `supplementary_index.json`，仅当 `has_methods_section==true` 且 `si_methods_missing==false` 放行，若 `si_methods_missing==true` 必须报漏写/虚引；**无 SI 文件时**标待核实并从宽放行，在报告局限性声明。
     - 同一方法既被判"写得差"又被判"根本没写"时，以"根本没写"为准。

### R2：领域新颖性与魔鬼代言人（Domain Novelty & Devil's Advocate）
- **输入**：稿件全文 + 目标期刊与研究领域 + Stage 2 检索命中的已核验文献摘要 + `references/review_rubric.md`（第一/二节创新与讨论项、第八节魔鬼代言人五类对抗审查）。
- **职责范围**：
  1. **期刊契合度与科学增量**：对照目标期刊门槛评估原创性、理论贡献、横向竞品优劣与纵向转化价值；凡"不新颖/已有相似/与文献矛盾"批评须严守检索证据门（无具名检索文献须写为要求作者举证）。
  2. **魔鬼代言人五类对抗审查**：站在否定核心结论立场，系统检索①核心论点漏洞（因果倒置/更简单替代解释）、②Cherry-picking（选择性报告指标、时间点或 post-hoc 剔除）、③确认偏误（不可证伪/缺阴性对照）、④过度解读（体外或小样本直接外推临床、小 p 值包装为突破）、⑤与已有确凿文献矛盾。
  3. **CRITICAL 阻断标注**：凡足以动摇核心结论的致命漏洞必须标记 `CRITICAL` 及逐字原文锚点；涉及科学事实、定律、公式、剂量/浓度硬错误的疑点同时列入待核事实清单（`category: "science"`）。

### R3：法医级一致性与合规审计（Forensic Consistency, Presentation & Compliance）
- **输入**：稿件全文 + `references/review_rubric.md`（第三/五/七节）+ `$WORKROOT/outline.json` + `$WORKROOT/figure_index.json` + `$WORKROOT/reference_index.json` + `$WORKROOT/abbreviation_index.json` +（若有 SI）`$WORKROOT/supplementary_index.json`。
- **职责范围**：
  1. **交叉引用与 SI 附图/附表核查**（`category: "xref"` / `"si"`）：
     - 正文编号对照 `outline.json` 判 `missing_target`（跨语言对应如"图3"= `Figure 3`）与 `semantic_mismatch`（仅"具体断言与目标标题明确无关"才报，笼统指向放行）。
     - **SI 附图/附表分级处理**：**若用户提供了 SI 文件**，必须以 `supplementary_index.json` 为准，对 `missing_in_si` 中的每项虚引（如 `Figure S9`、`Table S5`）产出 `category: "si"` 待核疑点，**禁止跳过**；**仅当用户未提供 SI 文件时**，对主文中的 `Figure S*`/`Table S*` 引用跳过不报悬空，并在报告局限性注明未核验 SI。
  2. **术语与缩写一致性**（`category: "term"`）：以 `abbreviation_index.json` 中 `defined_count>=1` 为焦点并通读全文，仅报**同一精确实体且非合规交替**的异名混用及基因/质粒/细胞系纯排版变体（大小写/连字符/空格，如 `p53`/`P53`、`pBV220`/`pBV-220`）。硬排除：缩写↔全称交替、中英对照、HGNC `gene↔protein` 约定（`TP53`/`p53`、`MYC`/`c-Myc`）、普通同义词（肿瘤/癌）、不同分子（`p53`/`p63`、`CD4`/`CD8`）。与 R1/R2 的术语正确性批评分轴、不去重。
  3. **技术合规与表述规范审计**：逐项核查合规与透明度 7 项（伦理/知情同意/临床注册/COI/基金/数据/代码）、图文与参考文献完整性、文本重复、AIGC 痕迹（中文重点，严禁估算百分比；无原始图像时必须声明无法核验像素级图像造假）以及叙事结构清晰度。

### 统一返回格式（每名评审团成员）
每名子代理返回 JSON 对象，包含两部分：
1. `findings`：`[{"reviewer":"R1|R2|R3","dimension":"条目名","severity":"CRITICAL|MAJOR|MINOR|INFO","remedy_type":"Type A|Type B|Type C","evidence_quote":"逐字原文片段与定位","finding":"问题与推演","recommendation":"可执行修复方案"}]`
2. `fact_claims`（供 Stage 4 `fact_verify.py` 核实的事实疑点列表）：`[{"id":"fv-001","category":"xref|numeric|methods|si|term|science","claim":"中性待核事实陈述","source_location":"位置","evidence_needed":"需核对的原文/SI 位置"}]`

---

## 四、Type A / Type B / Type C 缺陷抢救修复矩阵

报告第七部分所有 `CRITICAL` / `MAJOR` 核心缺陷，必须按证据缺口性质与修复成本归入下表三类之一，并写入 `remedy-matrix`：

| 缺陷类型 | 定义与适用情形 | 标准修复路径 | 成本与诚实红线 |
|---|---|---|---|
| **Type A（表述与框架修正）** | 无需新实验、无需重跑分析即可闭环：过度外推（相关写因果）、缺局限性讨论、方法文字交代省略但原始记录齐备、图表标签/交叉引用/术语不一致。 | 收紧结论边界、补全局限性与方法参数、修正交叉引用与术语。 | 低成本（数小时–数日）；严禁用文字修饰掩盖真实数据或设计缺口。 |
| **Type B（数据重跑与统计重析）** | 原始数据已存在，但统计或建模方法有误：非正态误用参数检验、缺多重比较校正、缺混杂/敏感性分析、模型信息泄漏、未报效应量与 CI、主文与图表数值口径不一。 | 基于原始数据合规重算、补多重校正与敏感性检验、重绘含原始分布统计图并附脚本。 | 中成本（数日–2 周）；若重算后不再显著必须实事求是回调结论，严禁 p-hacking 或选择性删点。 |
| **Type C（硬实验缺口）** | 现有数据无法支撑核心主张，须新增实验/队列：缺关键对照（阴性/阳性/同型/溶剂）、样本量塌陷、缺功能获得/缺失或挽救实验、缺独立队列/正交验证、细胞系未鉴定。 | 列出最小必要补做实验清单；若确实无法补做，须同步给出降级兜底方案（降为探索性发现或改投匹配门槛期刊）。 | 高成本（数周–数月），是划分大修与拒稿的分水岭；严禁诱导杜撰实验或伪造对照。存在不可挽救的 Type C 致命伤时，推荐意见不得为小修或接收。 |
