# Decision Rules

## A. 选择回复基调（四大核心姿态）
规范化回复策略统一收敛支持四大核心姿态：
1. **Accept**（完全接受）：审稿意见正确且有证据支持。致谢并严格按照建议修改论文，正文必须有对应的修改片段（`revised_excerpt_en` 必须提供具体修订）。
2. **Partial**（部分接受）：意见部分成立。分点肯定合理部分并做有限修改，委婉推回不适用的部分；正文提供针对性的修改片段。
3. **Push back**（纯反驳 / 坚守立场）：审稿意见因误解或超出研究范围，坚持原文不予采纳。以扎实证据（已发表文献、现有数据、方法学论据）和外交礼貌进行推回。**当选择 Push back 纯反驳且正文无需修改时，正文 `revised_excerpt_en` 与 `revised_excerpt_zh` 可填“无”（或“none”/“n/a”/“no change”/“无需修改”），门禁严格放行，不视为占位符拦截。**
4. **Acknowledge**（知悉/解释）：主要针对审稿人的提示性评论、赞赏或一般性评论，进行礼貌回应与解释，无需对主稿正文实质改动，`revised_excerpt_en` 亦可填无修改词。

> 注：对应旧版映射关系为：`Accept and revise` → `Accept`；`Partially accept with bounded revision` / `Alternative improvement` → `Partial`；`Respectfully disagree with evidence` → `Push back`。

## B. 英文高频句式
> **与去 AI 禁词表的口径（务必一致）**：下列致谢/缓冲句是**允许**的外交缓冲，不属于被禁的"空致谢"。禁的是副词叠加的浮夸致谢（"we greatly/sincerely/deeply appreciate"）、"this is an excellent suggestion"、以及 ≥3 条回复用同一句开头。缓冲句只用**一句**，其后必须紧跟实质回应；Push back / Partial 基调尤其可用一句缓冲软化否定。`risk_check.py` 的 `ai_appreciation` 正则已按此放行无副词的单句致谢。

- Appreciation（每条至多一句，其后紧跟实质回应）:
  - "We thank the reviewer for this valuable comment."
  - "We appreciate this suggestion and have revised the manuscript accordingly."

- Accept and revise:
  - "We agree with the reviewer and have clarified this point in the revised manuscript."
  - "To address this concern, we have added ... in Section X."

- Partial acceptance:
  - "We agree in principle; however, within the scope of the current study, ..."
  - "Accordingly, we have revised the text to better delimit this boundary."

- Respectful disagreement:
  - "We respectfully note that ..."
  - "Based on the current data, this interpretation is supported by ..."

- Scope limitation without overpromise:
  - "This is an important point. While additional experiments are beyond the scope of the present study, we have ..."

## C. 外交措辞 craft（说服的分寸，尤其 Push back / Partial）

> 反驳最忌硬顶。审稿人手握生杀权，正面否定容易激怒他。三条 craft 让否定读起来像"我们认真想过你的顾虑"，而非"你错了"：

**① 反驳前先承认对方顾虑的合理性**（先给台阶，再讲为什么这次不适用）：
- "The reviewer is right that X could bias the result; in our setting, however, ..."（先认 X 重要，再限定它在本研究不成立）
- "This is a fair concern. We had the same worry during design, which is why we ..."（把顾虑说成"我们也想过"，拉到同一战线）
- "We agree that Y would strengthen the claim in general. For the specific question here, ..."（泛泛承认 → 收窄到本文范围）
- 反例（禁）：一上来 "We disagree." / "This is not correct." —— 没给台阶就否定。

**② 用部分让步软化整体拒绝**（拒绝主诉求，但接一个小的，让审稿人拿到东西）：
- "While a full replication is beyond the present scope, we have added a sensitivity analysis that speaks to the same concern."（拒大让小）
- "We cannot add the requested cohort, but we now discuss this limitation explicitly in Section 4 and cite [N]."（不做实验，但补讨论+引文）
- "We retain the original analysis for the reasons below; we have, however, added the alternative as a supplementary check."（主结论不动，副线让步）
- 要义：整体 Push back 的 unit 里最好有**一个具体、真做得到的让步动作**落在 modification_actions，别只讲道理不给东西。

**③ 把审稿人自己的话引回来 reframe**（用他的措辞，导向你的结论）：
- 审稿人说 "the mechanism is unclear" → "We agree the mechanism deserves clarity. To make it explicit, we have added ... "（认领"unclear"，用"make it explicit"回应）
- 审稿人说 "the sample looks small" → "The reviewer notes the sample size. We now report a power analysis showing ... is sufficient for the primary endpoint."（把"small"转成"我们已用 power analysis 证明够用"）
- 引用审稿人原话时用引号短引一句（属"逐字引用审稿人"豁免，不算 scare quote），紧接给证据，别复述一整段。

**尺度**：以上缓冲/让步/reframe **每条至多一句**，其后必须紧跟实质回应或证据；连续 ≥3 条用同一句开头即触发去 AI 结构重复告警。缓冲不是目的，是让实质回应被听进去的润滑。

## D. 跨审稿人呼应去重（同一问题只答一次）
两个及以上审稿人问同一件事时，**不要各写一遍**（措辞难免不一致，还显得敷衍）。做法：
1. 选一条作 **canonical**（通常是提得最完整/最早的那条，如 Reviewer 2 Comment 3），在它里面把该问题**完整作答 + 落点写全**。
2. 其余同问的 unit：`content.cross_ref` 填 canonical 目标（如 `"Reviewer 2, Comment 3"`），`response_en` 用交叉指引句，答案不重复展开：
   - "As we detail in our response to Reviewer 2 (Comment 3), we have added ... . In brief, ..."（指过去 + 一句摘要）
   - "This point overlaps with Reviewer 1's Comment 2; please see our full response there. Here we note that ..."（承认重叠 + 指向 + 本条补一句差异）
3. 交叉指引的 unit **不必自带落点**——`consistency_check.py` 把 `cross_ref` 解析到真实存在的 canonical unit 后即免除本 unit 的落点重复要求（落点由 canonical unit 承载）。canonical unit 仍须落点齐全。**填的目标必须真实存在**（`"u-1"` 式 unit_id，或 `"Reviewer 2, Comment 3"` 式描述——按 reviewer+comment_number 对得上）：指不到任何 unit 或指向自己一律不豁免，照常按无落点判 FAIL。
4. 若两条虽相关但诉求有细微差别，canonical 答主体，呼应 unit 补那一句差别，别硬合并成"完全一样"。

## E. 风险红线
- 禁止虚构：新增实验、未报告统计结果、不存在的图表与引用。
- 禁止攻击性表达：avoid "the reviewer is wrong" 等对抗句式（见 C① 用"先认后限定"替代）。
- 禁止空泛承诺：avoid "we will definitely prove" without evidence.

## F. 过度补实验的代偿性抗辩决策树（Compensatory Evidence for Infeasible Experiments）
当审稿人要求长周期动物实验（如新建基因敲除品系、长期造模）、不可及临床队列（如前瞻性多中心队列、罕见病扩样）或高昂组学补测（如全队列单细胞/空间转录组）时，不可仅以 "beyond the scope" 空泛回应。按以下**三级代偿证据**由强到弱优先生成抗辩与补强方案（所有分析结果必须基于用户实际提供或已核验的公开数据，严禁虚构；若用户尚未完成该分析，标注 `Not provided by user` 并给出可执行建议）：

1. **第一级：公共数据库与计算代偿（In silico Validation）**
   - 策略：依托 TCGA、GEO、UK Biobank 或领域独立公开队列，复现核心趋势、靶点表达相关性或预后方向，以独立外部证据支撑主结论的普适性。
   - 推荐句式：`"While establishing a new prospective cohort is not feasible within the current revision timeframe, we evaluated this association in an independent public dataset (GEO/TCGA accession ...), which reproduced a consistent trend (Supplementary Figure X)."`
   - 落点：将公开队列复现结果写入 Supplementary Results/Figures 并在正文对应处引用。

2. **第二级：统计稳健性与效能代偿（Power Analysis & Sensitivity Analysis）**
   - 策略：通过统计效能分析（Power Analysis）证明现有样本量已满足主要终点（primary endpoint）的检测效能；或补充敏感性分析（Sensitivity Analysis，如留一法、亚组剔除、替代统计模型、协变量调整），证明潜在边界条件不影响主结论稳健性。
   - 推荐句式：`"We appreciate this concern regarding sample size. A statistical power calculation confirms that our current cohort (n = ...) provides >80% power at alpha = 0.05 to detect the primary effect size. We also added a sensitivity analysis in the Supplementary Methods confirming that the main conclusion remains robust."`
   - 落点：将效能计算参数或敏感性分析写入 Methods / Supplementary Materials，并同步登记至 `modification_actions`。

3. **第三级：伦理与方法学边界界定（Ethical & Methodological Scope Delimitation）**
   - 策略：当拟增实验受限于 IRB/IACUC 伦理规范（如侵入性临床取样禁忌、动物 3R 原则）或已有生物学机制先验文献证明其超出本文研究范围时，清晰陈述客观边界，辅以先验文献衔接，并在 Discussion 中准确限定结论适用范围（Scope）。
   - 推荐句式：`"Collecting additional longitudinal tissue biopsies is precluded by our approved IRB protocol and patient safety constraints. To avoid overstating generalizability, we have explicitly delimited the scope of our findings in the Discussion (the paragraph beginning '...') and cited prior mechanistic evidence [Author et al., Year]."`
   - 落点：在 Discussion 的 Limitations 段落落实精准范围限定，并同步核查 Abstract 与 Conclusion 的结论强度是否匹配。

> 决策顺序：优先检查能否提供第一级外部公开数据代偿；次选第二级统计效能或敏感性分析自证；前两级受客观条件限制时采用第三级伦理与方法学边界界定并收窄结论范围。三个层级可组合使用。

## G. 审稿人误读（Misunderstanding）的证据先行应对范式
当审稿人漏看原文已给出的数据、对照实验或统计说明时（通常对应 `Push back` 或 `Partial` 基调），采用**“温和指路 + 原文精准锚点 + 强化突出度修改”**三段式回应。既不无端揽责自贬（避免过度致歉），亦不生硬顶撞（禁用 `"The reviewer missed..."` / `"As clearly stated..."` 等指责性措辞）：

1. **温和指路（Neutral Orientation）**：先肯定该要点对论证的重要性，以中性语气说明原文已呈现相关数据，并表明已进一步提升可读性。
   - 推荐句式：`"We thank the reviewer for raising this point. These data are included in the current manuscript, and we have now highlighted them more explicitly for clarity."`
2. **原文精准锚点（Precise Stable Anchor）**：使用稳定锚点（图表号 + 章节/小节 + 原文关键短语）直接定位已有证据，不写易随手改漂移的硬行号。
   - 推荐句式：`"Specifically, the control comparison is shown in Figure 2B and described in the Results section (the paragraph beginning 'To evaluate baseline stability...'), where the measured difference was ... ."`
3. **强化突出度修改（Visibility Enhancement）**：将审稿人漏看转化为提升表达清晰度的契机，补充低成本但可验证的突出度改进（如在正文首次提及处增加图表交叉引用、在图注显式列出关键指标、或补加小节标题），写入 `modification_actions` 与 `revised_excerpt_en`；若经判断确无需改文，按 A 节 `Push back` 规则填 `无`。
   - 推荐句式：`"To make this finding easier to locate, we have added an explicit cross-reference to Figure 2B in the Methods and specified the key statistical values in the figure legend."`

## H. 文献管理软件（EndNote / Zotero）引用编号兼容指引
针对 Vancouver、Nature、IEEE 等按正文首次出现顺序动态编号的期刊，回复审稿意见并新增文献时须兼顾审稿核对与 Word 文献域代码（Field Codes）完整性：

1. **回复信中的新增引文标注**：在 `response_en` 中提及新增文献时，优先采用 `[Author et al., Year, DOI:...]` 稳定标识，或同步标出对应 `citation_registry.json` 条目（例如 `[Smith et al., 2023, DOI:10.xxxx/xxxx; citation_registry Ref #43]`），确保全稿序号重排后审稿人与编辑仍可精准核对。必要时附注说明：`"Reference numbers in the revised manuscript will update sequentially upon final reference-manager formatting."`
2. **内部登记与核验兼容**：`citation_registry.json` 仍按 `original_ref_count + 1` 顺延分配 `ref_number`。`scripts/citation_ref_tracker.py` 已原生兼容 `[N]`、`Ref #N` / `citation_registry Ref #N` 与 `DOI:10.xxxx/...`（自动裁剪尾标点并小写匹配 `citation_registry.json` 的 `doi` 字段，同条目多标法自动集合去重；未登记 DOI 记入 `undefined_dois`，在 `--fail-on-undefined` 下拦截），无需为兼容脚本强行硬写易漂移的方括号序号。
3. **主稿落地防错提示（`manuscript_edit_plan.md`）**：凡涉及新增引用的修改条目，须在 `manuscript_edit_plan.md` 与对应 unit 的 `notes_support_zh` 中明确提示作者：**请在 Word 中通过 EndNote 或 Zotero 插件（Cite While You Write）插入该新增文献（附 DOI/PMID），由插件自动重排全稿正文与文末 References 序号；切勿在正文前部手工硬敲末尾编号（如 `[43]`），以免破坏动态域代码并引发顺序编号错位。**

