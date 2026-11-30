# Submission Pack & Internal Review Reference（综述版）

本文件合并本技能内部轻量自查清单（D1–D5）、综述投稿包清单、Cover Letter 写作规范与投稿前作者自检清单。

## 1. 内部逐节轻量自查清单（D1–D5）

> **硬约束**：本清单为 `review-writing` 内部自查参考，**不是 `reviewer-simulator` 技能**。禁止据此调用或进入 `reviewer-simulator` 技能，禁止逐节生成任何 HTML 审稿报告。

主会话完成每节正文并通过 `scripts/section_gate.py` 后，对照 D1–D5 快速自读并就地修补：
- **D1 新颖与贡献**：是否提出新框架/分类/视角，明确写出 `gap → contribution`，而非纯摘要罗列。
- **D2 矛盾仲裁**：识别 ≥1 处文献冲突，分析原因（样本/方法/人群）并给出立场或调和。
- **D3 证据密度与类型**：关键断言 ≥2 篇独立文献支撑；机制/实验结论必引原著（禁以综述顶替），疗效结论引临床试验/Meta，新兴论点预印本标 `[Preprint]`。
- **D4 逻辑与连贯**：段首自然衔接上段结论；遵循 `setup → evidence → synthesis → implication` 论证弧；无孤立段。
- **D5 去 AI 风格**：零禁用词/套话、零装饰性破折号/scare quotes/解释性冒号、无连续 ≥3 句同长、主动语态为主（被动 ≤30%）。

全稿合并后由 Phase 4 的 1 次统一 `manuscript-dod` 盲检兜底；若修复 2 轮仍失败 → HALT 输出 `【问题】+ 证据锚点 + 根源分析 + 修复方向` 交用户裁决。

## 2. 综述投稿包清单与分级（Phase 4 终稿交付）

| 产出路径 | 级别 | 综述适配要求 |
|---|---|---|
| `exports/cover_letter.md` | **强制** | 四段结构 + 目标刊 Aims & Scope 原文契合段（见 §3） |
| `exports/title_page.md` | **强制** | 题名（禁缩写）、作者与单位、通讯作者含邮箱、共同一作 `†` / 通讯 `*` |
| `exports/author_contributions.md` | **强制** | 完整 14 类 CRediT 逐条认领，未覆盖类标 `N/A` 并一句话说明原因 |
| `exports/coi_statement.md` | **强制** | 无则写 `"The authors declare no competing interests."`，不留空 |
| `exports/funding.md` | **强制** | 无则写 `"This work received no specific external funding."`，不留空 |
| `exports/data_availability.md` | **强制** | 无原始数据写 `"Data sharing not applicable — no new datasets were generated or analysed."`；systematic 说明提取表获取方式 |
| `exports/keywords.md` | **强制** | 3–6 个，不照抄标题词，医学刊优先 MeSH |
| `exports/acknowledgements.md` | **询问** | 非作者贡献/技术支持/讨论反馈；未提供则逐类标 `N/A` |
| ORCID | **询问** | 向用户索取；未提供显式标 `ORCID: not provided` |
| `exports/highlights.md` | **按目标刊** | Cell 系等要求时给 3–5 条（每条 ≤85 字符），聚焦框架贡献 |
| `exports/suggested_reviewers.md` | **按目标刊** | 向用户索取并核 COI 回避：近 3 年无共著、无共基金、非同单位、非师生/博后关系；**严禁伪造邮箱** |

**CRediT 14 类综述适用性**：常用 `Conceptualization`、`Writing – original draft`、`Writing – review & editing`、`Visualization`、`Supervision`、`Project administration`、`Funding acquisition`；`Methodology`/`Investigation`/`Data curation`/`Validation` 主要用于 systematic/scoping；`Formal analysis`/`Software` 仅在含 meta 分析或自编脚本时适用；`Resources` 综述通常 `N/A`。

**合规红线**：署名符合 ICMJE 四准则；narrative 综述伦理批号/临床注册号标 `Not applicable (review article)`；systematic/scoping 附 PRISMA 2020 流程图与清单；严禁 `{{VAR}}`/`TODO`/待填残留；通讯作者在 Title Page 与 Cover Letter 必须一致。

## 3. Cover Letter 撰写规范（综述版）

1. **段 1（开场 + 卖点句）**：直给核心框架贡献（synthesis / framing / gap→展望），不堆客套。
2. **段 2（核心总结，禁抄摘要）**：用 Phase 1 选定的 gap 与对标 framing 说明为何此刻需要本综述。
3. **段 3（3 条框架级贡献）**：编号列出 3 项 Innovation（新框架/分类/视角）与 Contribution（厘清争议/指明研究议程），不罗列章节目录。
4. **段 4（期刊 Scope 契合，强制）**：**主动向用户索取目标刊 Aims & Scope 原文**（技能不自动抓取），用原文关键词勾连本综述的 framing、读者群与综述取向；未拿到原文则停下索取，严禁使用 `"will interest the broad readership"` 类换刊仍成立的套话。
5. **结尾三声明**：无一稿多投、全体作者同意投稿、无利益冲突（或见附 COI）。全文控制在 1 页内，遵守去 AI 三禁（禁破折号、scare quotes、解释性冒号）。

## 4. 投稿前作者自检清单（Soft 提醒，不阻断）

- **数字与一致性**：摘要中 p 值、n、效应量与正文逐一对应；关键词不与标题简单重复。
- **语言与格式**：英美拼写全文统一；摘要内缩写独立首展；Title 禁用非公知缩写。
- **图表与原始数据**：自查无不当图像处理（重复条带/拼接/克隆），误差线定义与 n 值完整，印刷图 ≥300 DPI；systematic 备齐 PRISMA 2020 与提取数据表。
- **学术诚信与声明**：用 iThenticate/期刊工具查重（通常 <15–20%）；说明与预印本关系；按目标刊要求声明 AIGC 辅助使用（禁将 AI 列为作者）。
- **期刊限额**：核对正文字数、主图数量与补充材料（SI）图表编号格式均符合目标刊 Author Guidelines。
