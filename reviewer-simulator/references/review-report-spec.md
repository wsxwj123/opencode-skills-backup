# 审稿报告结构、表达标准与反例黑名单

> 供 `SKILL.md` Stage 5 生成报告及给盲评子代理写 prompt 时按需读取。本文件统一中文 13 节输出格式、21 个模板占位符映射、语言与互动评论标准及 14 条反例黑名单。

---

## 一、语言、详细度与互动评论标准

### 1. 语言控制
- **全中文强制**：分析、批评、总结与建议一律使用简体中文，禁止中英夹杂句；仅引用原稿句子、数据、图表标签与专业术语时保留英文原文并用双引号包裹。
- **拒绝学术黑话与概括性废话**：直接、具体、可验证；除第一节"稿件概要"外，每条意见必须落地到具体现象与证据。
- **去 AI 硬红线**：严禁套话主干（如"综上所述""值得注意的是""革命性的"）以及装饰破折号（`—`/`——`）、正文 scare quotes、解释性冒号（`概念：解释`）；HTML 标签属性双引号属代码语法，豁免且不得改写。
- **中文短语引号写法**：给 2 至 8 字中文短语加引号时，仅以下六类写法可通过检查，不属于引用原文的引号直接去掉：
  1. 主语加动词：`原文写道“显著改善”，缺统计检验。`
  2. 裸动词：`引自“显著降低”一语，缺原始数据。`
  3. 图表标签：`图1标注为“对照组”，表2写为“模型组”。`
  4. 行首证据锚点：`证据锚点：“肿瘤体积显著缩小”`
  5. 并列回引：`作者写为“纳米粒”与“纳米颗粒”。`
  6. 首次定义：`该过程即“内涵体逃逸”，指脱离内涵体。`

### 2. 扫描覆盖与数量原则
- 覆盖摘要、引言、方法、结果、讨论、图表与参考文献；无重大问题的部分在优势分析中体现。
- **实事求是，禁凑数**：核心问题以决定录用与否的缺陷为准（通常 2–5 条，不设硬性条数）；同类次要小问题合并陈述，不逐条编号稀释致命伤。18 点框架作为内部防漏审清单，报告中聚焦要害点展开（现象描述 + 逻辑推演 + 潜在后果），无重大问题的点合并简述，不设硬性字数下限。

### 3. 互动式评论统一四要素与 4 人评审团归口标签
每条核心问题必须标注归口评审人（`R1 方法学与统计`、`R2 领域新颖性与科学事实`、`R3 法医级一致性与合规审计`、`R4 魔鬼代言人`）、缺陷抢救分级（`Type A`、`Type B`、`Type C`）与四要素：

```text
【问题X】简明标题
问题描述：直接指出缺陷及其对结论的破坏机制
证据锚点：优先逐字回引原文片段；无法确证页码/图号时写"（位置：作者请自查 X 节）"，严禁编造
根源质询：追问设计、统计或论证层面的深层原因
作者应对方案：给出具体可执行的修复动作，并归入 Type A / Type B / Type C 抢救修复矩阵
```

---

## 二、中文 13 节结构规范（不可增删改序）

1. **一、稿件概要（`{{SYNOPSIS}}`）**：150 字以内，客观复述研究问题、方法、核心发现，不夹主观评价。
2. **二、技术合规性审计结果（`{{TECHNICAL_AUDIT_HTML}}`）**：逐项报告目标标准核查、新颖性核查、文献全面性、AIGC 探测（摘录原句，**禁止估算百分比**）、文本重复、图表完整性（**未提供原图时必须声明"未获取原始图像，无法核验图像造假"**）、参考文献审计、合规与透明度 7 项、**SI 跨文件核验状态**（提供了 SI 则报告 `supplementary_index.json` 核验结果；未提供则明示局限）以及 **Stage 4 事实核查留痕**（确认/剔除条数，或"待核疑点为 0 条，免执行二次事实核查"）。
3. **三、目标期刊契合度评估（`{{TARGET_FIT_HTML}}`）**：对比目标期刊典型论文，评估收稿范围、创新高度、方法门槛与影响力差距。
4. **四、18 点深度分析（`{{DEEP_ANALYSIS_HTML}}`）**：基于内部 18 点清单择要展开要害点（非原创稿件须明示所用报告规范如 PRISMA/CARE/SPIRIT 及替换的原创专属点）。
5. **五、审稿总体评估（`{{OVERALL_ASSESSMENT}}`）**：3–5 句优缺点均衡总结，每条附证据锚点。
6. **六、优势分析（`{{STRENGTHS_HTML}}`）**：3–6 条具体优势，每条附证据锚点。
7. **七、必须解决的核心问题（`{{CRITICAL_ISSUES_HTML}}`）**：
   - 汇总 4 人评审团（含多审稿人共现提级）经 Stage 4 `fact_verify.py` 确认（`confirmed`）及经用户核对的核心缺陷，按四要素、`reviewer-badge`（含 `.reviewer-r4`）、`remedy-tag` 与 `rescue-roadmap`/`remedy-matrix`（Type A、Type B、Type C 抢救矩阵）呈现。
   - **`uncertain` 条目写入口径**：Stage 4 判为 `uncertain` 的条目不得默认写入本节。仅当用户在核心批评人工核对关卡明确确认写入时方可列入，且必须标注稿内证据不足且需作者澄清，严禁包装为硬批评结论。
   - **术语一致性归位与 `duplicate_definition` 确定性直报**：经事实核查确认的异名混用（`inconsistent_variant`）作为硬批评并入本节，与 R1、R2 术语正确性批评分轴且不去重。主会话直接读取 `$WORKROOT/abbreviation_index.json`，对 `orphan_type=="duplicate_definition"`（`defined_count>=2`）不走 LLM 也不走事实核查，按下表确定性直报为中性软提示（列于第八节或本节独立软提示栏，不阻断交付）：

     | 锚条件 | 软提示中性话术模板 | 严重度与异义升档 | 证据字段 |
     |---|---|---|---|
     | `orphan_type=="duplicate_definition"`（`defined_count>=2`） | 缩写 `{abbr}` 重复定义 `{defined_count}` 次（首个全称 `{full_name}` 位于 `{first_defined}`），若两处全称指不同概念请统一 | 默认 `MINOR`；两全称明显异义时人工升档为 `MAJOR` | `abbr`、`defined_count`、`full_name`、`first_defined` |

     - **不消费类别**：`undefined_use` 本轮不消费，不列任何条目；`title_abbreviation` 与 `defined_unused` 同样不列。
     - **三态处置**：`abbreviation_index.json` 为合法空数组 `[]` 时无重复定义且绝不告警；文件缺失或 JSON 损坏时跳过直报并告警缩写锚缺失；非空时按上表直报 `duplicate_definition`。
8. **八、其他改进建议（`{{OTHER_SUGGESTIONS_HTML}}`）**：次要但需修改的问题，同类项合并陈述。
9. **九、具体问题详细解剖（`{{FORENSIC_ANALYSIS_HTML}}`）**：选取足以动摇结论的最致命问题（含 R4 魔鬼代言人 CRITICAL 漏洞），按问题定性与影响评估、根源追溯、批判性追问、重建方向四步展开。
10. **十、推荐意见与判定依据（`{{FINAL_RECOMMENDATION}}`、`{{RECOMMENDATION_RATIONALE}}`）**：
    - 严禁数字评分，仅限四词定性：拒稿（致命统计或设计错误不可修复、缺关键对照、涉嫌造假或重度 AIGC、彻底无新意）、大修（存在可补做实验或重写逻辑挽救的重大缺陷）、小修（仅格式、图表规范与个别表述瑕疵）、接收（近乎无瑕且无任何 CRITICAL 级核心结论阻断）。
    - **CRITICAL 硬阻断**：只要 R4 魔鬼代言人或核心审计存在未化解的 CRITICAL 级漏洞或不可挽救的 Type C 硬伤，严禁判接收，须在判定依据中指名触发条目与证据锚点。
11. **十一、引用文献（`{{REFERENCES_HTML}}`）**：仅列出评审正文明确引用的稿件内参考文献或已过 `citation_guard.py`（`ok=true`）的外部文献；无则填 `<li>无</li>`。
12. **十二、给编辑的保密意见（`{{CONFIDENTIAL_EDITOR_HTML}}`）**：必须覆盖四项（无则明确写"无"）：①直接拒稿建议、②数据/图像造假怀疑、③私评新颖性与影响力、④利益冲突提示。
13. **十三、修回抢救指引与回复技能路由（`{{REBUTTAL_DRAFT_HTML}}`）**：
    - 代作者撰写逐条回复草案并非审稿人职责，默认不生成逐条回复，填入 Type A/B/C 优先修回顺序总结及以下指路句：
      `<p>本报告提供同行评审意见与 Type A / Type B / Type C 抢救修复路径，代作者撰写逐条回复并非审稿人职责。如需生成原子化双栏 HTML 回复包、正式 Word 回复信与主稿修改计划，请调用 <strong>reviewer-response-sci</strong> 技能。</p>`
    - 仅当用户明确索要时，方可作为附加便利生成参考回复草案并注明非审稿意见本体。

---

## 三、21 个模板占位符完整映射表（`assets/report_template.html`）

全部 21 个占位符必须完全替换，残留任意 `{{...}}` 即被 `validate_report_html.py` 拦截：

| 占位符 | 取值与生成规则 |
|---|---|
| `{{MANUSCRIPT_TITLE}}` | 稿件原标题 |
| `{{TARGET_JOURNAL}}` | 目标期刊或会议名称 |
| `{{MANUSCRIPT_ID}}` | 用户提供原值；未提供则生成 `RS-YYYYMMDD-NNN` |
| `{{DATE}}` | 报告与核查日期 `YYYY-MM-DD` |
| `{{VERDICT_TEXT}}` | 仅限 `拒稿` / `大修` / `小修` / `接收` 之一，须与 `{{FINAL_RECOMMENDATION}}` 完全一致 |
| `{{VERDICT_CLASS}}` | 一一对应：`verdict-reject` / `verdict-major` / `verdict-minor` / `verdict-accept` |
| `{{FINAL_RECOMMENDATION}}` | 同 `{{VERDICT_TEXT}}` |
| `{{SYNOPSIS}}` | 第一节稿件概要正文 |
| `{{TECHNICAL_AUDIT_HTML}}` | 第二节技术合规审计 HTML（建议 `<div class="tech-report-item"><span class="tech-report-label">…</span>…</div>`） |
| `{{TARGET_FIT_HTML}}` | 第三节目标期刊契合度 HTML |
| `{{DEEP_ANALYSIS_HTML}}` | 第四节 18 点要害分析 HTML（建议 `<div class="analysis-point"><strong>…</strong><p>…</p></div>`） |
| `{{OVERALL_ASSESSMENT}}` | 第五节审稿总体评估正文 |
| `{{STRENGTHS_HTML}}` | 第六节优势分析 `<li>` 序列 |
| `{{CRITICAL_ISSUES_HTML}}` | 第七节核心问题 `<li>` 序列（含 `.reviewer-badge`、`.remedy-tag` 与 `.rescue-roadmap`/`.remedy-matrix`） |
| `{{OTHER_SUGGESTIONS_HTML}}` | 第八节其他建议 `<li>` 序列 |
| `{{FORENSIC_ANALYSIS_HTML}}` | 第九节法医式解剖 HTML |
| `{{RECOMMENDATION_RATIONALE}}` | 第十节推荐判定依据正文（含 CRITICAL 阻断说明） |
| `{{REFERENCES_HTML}}` | 第十一节引用文献 `<li>` 序列（无则 `<li>无</li>`） |
| `{{CONFIDENTIAL_EDITOR_HTML}}` | 第十二节给编辑保密意见四项 HTML |
| `{{REBUTTAL_DRAFT_HTML}}` | 第十三节抢救优先级与 `reviewer-response-sci` 路由说明 HTML |
| `{{GENERATION_TIMESTAMP}}` | 生成时间戳 `YYYY-MM-DD HH:MM`（用 `python -c "import datetime; print(datetime.datetime.now().strftime('%Y-%m-%d %H:%M'))"` 跨平台获取） |

---

## 四、14 条反例黑名单（命中任一即返工）

1. 主 agent 带着通读与检索上下文自评写意见，跳过 4 人专业评审团（含独立 R4 魔鬼代言人）并发盲评。
2. 盲评子代理之间共享上下文、互相告知结论，或向 `fact_verify.py` 注入 `severity`/`reasoning`/`finding` 带节奏。
3. 给出批评却无逐字原文证据锚点，或凭空编造不存在的页码、图号、表号。
4. 输出概括性废话与空泛赞美，不展开具体可验证的缺陷。
5. `VERDICT_TEXT` 与 `FINAL_RECOMMENDATION` 不一致，或使用四词枚举外的措辞。
6. `VERDICT_CLASS` 与结论不一一对应。
7. 存在 CRITICAL 级核心结论漏洞或不可挽救的 Type C 硬伤仍判"接收"，或未在判定依据中说明阻断原因。
8. 交付 HTML 残留未替换的 `{{...}}` 占位符。
9. 校验脚本失败后静默修改并直接交付，或绕过 `finalize_report.py` 交付封口直接占用正式报告路径。
10. 对综述、Meta 分析、病例报告或研究协议套用原创研究专属批评（缺对照组/样本量），且未声明所用报告规范。
11. 使用 `tavily`、`websearch` 或 `openalex` 检索文献，或并行检索、间隔小于 1 秒。
12. 外部文献未写入 `literature_index.json` 并通过 `citation_guard.py` 就当证据引用，或把空 index（`status=="empty"`）误作核验失败阻断交付，或对三类新颖性/矛盾批评无检索举证。
13. 审稿正文出现套话主干或装饰破折号、正文 scare quotes、解释性冒号仍交付（或误删 HTML 属性结构双引号破坏页面渲染）。
14. 必填三项输入缺失即猜测推进、跳过"核心批评核对·必停"或 DoD 盲检未 exit 0 及未经"DoD 停"确认即声明完成。
