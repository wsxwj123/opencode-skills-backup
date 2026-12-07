# Submission Pack & Internal Review Reference（综述版）

## 1. 内部逐节轻量自查清单（D1–D5）

> **硬约束**：本清单为 `review-writing` 内部自查参考，**不是 `reviewer-simulator` 技能**。禁止据此调用或进入 `reviewer-simulator` 技能，禁止逐节生成任何 HTML 审稿报告。

每节通过 `scripts/section_gate.py` 后对照 D1–D5 快速自读并就地修补：
- **D1 新颖与贡献**：提出新框架/分类/视角，明确写出 `gap → contribution`，非纯摘要罗列。
- **D2 矛盾仲裁**：识别 ≥1 处文献冲突，分析原因并给出立场或调和，不骑墙。
- **D3 证据密度与类型**：关键断言 ≥2 篇独立文献；机制/实验必引原著（禁综述顶替），疗效引临床试验/Meta，预印本标 `[Preprint]`。
- **D4 逻辑与连贯**：段首衔接上段结论，遵循 `setup → evidence → synthesis → implication`，无孤立段。
- **D5 去 AI 风格**：零禁用词/套话、零装饰性破折号/scare quotes/解释性冒号、无连续 ≥3 句同长、被动 ≤30%。

每节过检查模式后由 `section-dod` 盲检把关；不通过最多复查 1 次，仍败 → HALT 输出 `【问题】+ 证据锚点 + 根源分析 + 修复方向` 交用户裁决。全稿合并后由 Phase 4 `manuscript-dod` 查跨节项。

## 2. 综述投稿包清单与分级（Phase 4 §7）

| 产出路径 | 级别 | 综述适配要点 |
|---|---|---|
| `exports/cover_letter.md` | **强制** | 四段结构 + 目标刊 Aims & Scope 原文契合段（见 §3） |
| `exports/title_page.md` | **强制** | 题名（禁缩写）、作者/单位、通讯作者含邮箱（共同一作 `†`、通讯 `*`） |
| `exports/author_contributions.md` | **强制** | 完整 14 类 CRediT 逐条认领，未覆盖类标 `N/A` 并说明原因 |
| `exports/coi_statement.md` | **强制** | 无则写 `"The authors declare no competing interests."` |
| `exports/funding.md` | **强制** | 无则写 `"This work received no specific external funding."` |
| `exports/data_availability.md` | **强制** | 无原始数据写 `"Data sharing not applicable, because no new datasets were generated or analysed in this review."`；systematic 写提取表获取方式 |
| `exports/keywords.md` | **强制** | 3–6 个，不照抄标题词，医学刊优先 MeSH |
| `exports/acknowledgements.md` / ORCID | **询问** | 向用户索取；未提供显式标 `N/A` / `ORCID: not provided`，不留空 |
| `exports/highlights.md` / `suggested_reviewers.md` | **按目标刊** | Highlights 3–5 条（≤85 字符）；推荐审稿人逐一核 COI 回避（近 3 年无共著/共基金/非同单位/非师生关系），**严禁伪造邮箱** |

**CRediT 14 类适用性**：综述主力为 `Conceptualization`/`Writing – original draft`/`Writing – review & editing`/`Visualization`/`Supervision`/`Project administration`/`Funding acquisition`；`Methodology`/`Investigation`/`Data curation`/`Validation` 主要用于 systematic/scoping；`Formal analysis`/`Software` 仅在含 meta 或自编脚本时适用；`Resources` 通常 `N/A`。

**红线**：署名符 ICMJE 四准则；narrative 伦理/注册号标 `Not applicable (review article)`；systematic/scoping 附 PRISMA 2020；禁 `{{VAR}}`/`TODO` 残留；通讯作者在 Title Page 与 Cover Letter 须一致。

## 3. Cover Letter 规范（综述版，1 页内）

1. **段 1（开场 + 卖点句）**：直给核心框架贡献（synthesis/framing/gap→展望）。
2. **段 2（核心总结，禁抄摘要）**：用 Phase 1 选定 gap 与对标 framing 说明为何此刻需要本综述。
3. **段 3（3 条框架级贡献）**：编号列出 3 项 Innovation（新框架/分类）与 Contribution（厘清争议/研究议程），不罗列目录。
4. **段 4（Scope 契合，强制）**：向用户索取目标刊 **Aims & Scope 原文**（未提供即 HALT 索取），用原文关键词论证契合度，严禁 `"will interest the broad readership"` 类通用套话。
5. **结尾三声明**：无一稿多投、全体作者同意、无利益冲突（或见附 COI）；遵守去 AI 三禁。

## 4. 投稿前作者自检（Soft 提醒，不阻断）

核对摘要与正文数字一致、英美拼写统一、摘要缩写独立首展、无不当图像处理（重复条带/拼接/克隆，≥300 DPI）、iThenticate 查重（<15–20%）、AIGC 使用声明（禁列 AI 为作者）及目标刊字数/图数/SI 编号限额。
