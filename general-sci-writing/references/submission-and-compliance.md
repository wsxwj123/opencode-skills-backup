# 合规门禁、投稿包、Cover Letter 与终稿自检 (submission-and-compliance)

> 合并原 `compliance-gate.md`、`submission-guide.md`、`cover-letter-guide.md`、`presubmission_checklist.md`。Stage 6 `/compliance-check` 与 Stage 7 `/submission-pack` 前必 `Read`。

## 1. 投稿前七项合规门禁 (`/compliance-check`，缺一阻断)

`/check` 全过后执行，产出 `submission/compliance_report.md`（全 ✅ 才进 `/submission-pack`）：
1. **伦理批号**：动物须 IACUC+3Rs，人体须 IRB+知情同意，体外/计算写免除声明；涉动物/人体缺批号或 Methods 无伦理段 → 阻断。
2. **临床试验注册号**：前瞻性临床研究须首例入组前 NCT/ChiCTR/ISRCTN 号（ICMJE 强制）；缺则阻断。
3. **报告规范**：`Read templates/reporting_checklists.json`（内置 ARRIVE 2.0/CONSORT/MIQE/PRISMA 2020/ML reproducibility；STROBE/TRIPOD 人工补查）并叠加期刊要求；缺关键项或流程图 → 阻断并补进 Methods。
4. **统计报告完整性**：精确 P 值（`<0.0001` 例外）、效应量+95% CI、多重比较校正、正态性/方差齐性说明；推断统计缺 CI 或校正 → 阻断。
5. **署名合规（ICMJE 四准则）**：实质贡献 + 起草/关键修订 + 批准定稿 + 全面问责，缺则归 Acknowledgments；挂名作者 → 阻断。
6. **推荐审稿人 COI**：近 3 年无合著/同基金、非同单位（含同校不同系）、非师生/博后关系；明显 COI → 阻断替换。
7. **Keywords**：`submission/keywords.txt` 须含 3–6 词（按目标刊），不重复标题词，生命科学优先 MeSH；缺失或越界 → 阻断。

## 2. 投稿包准备 (`/submission-pack`)

- **持久化**：问答结果经 `state_manager.py update` 存 `submission/submission_state.json`（转投重跑仅问变化项）；模板骨架见 `templates/submission_package.json`。
- **目录 `submission/`**：`cover_letter.md`、`statements.md`（DAS+Code+CRediT+COI+Funding）、`highlights.md`、`keywords.txt`、`submission_checklist.md`、`graphical_abstract/`。
- **逐项采集（禁留空与 `{{VAR}}`）**：
  - **DAS/Code**：存储库名、accession、Supp Data 号；代码 GitHub URL、license、Zenodo DOI。
  - **CRediT 14 类**（全覆盖，无人写 N/A，用首字母缩写）：Conceptualization / Methodology / Software / Investigation / Data curation / Formal analysis / Validation / Resources / Writing–original draft / Writing–review & editing / Visualization / Supervision / Project administration / Funding acquisition。
  - **COI / Funding / Acks**：COI 主动声明；无经费写 `"This work received no specific external funding"`；Acks 覆非作者贡献/技术平台/资源来源/讨论致谢（无则写 N/A，不放 Funding）。
  - **期刊适配**：Cell 系 3–5 条 Highlights（≤85 字符，`wc -L` 核）+ GA；Nature 系 One-sentence summary（~150 字符）+ DAS。
  - **Source Data `.xlsx`**（Nature/Cell 强制）：每主图分图一 sheet（`Figure 1A`），含全部重复原始数据点且与图数值严格一致。
  - **推荐审稿人邮箱红线**：严禁凭记忆或猜测伪造推荐审稿人邮箱，邮箱须由用户提供或经公开主页与已核验论文通讯信息核实。用户暂未提供某位审稿人邮箱时，在 Cover Letter 对应位置填入 `Email to be supplied by corresponding author`，并在投稿包交付说明中列出待补邮箱清单。
- **终审 DoD**：委托 1 次独立子代理核 `dod_checklist.json` 的 `submission-pack-dod`（SP1–SP4）。

## 3. Cover Letter 规范（首投信，≤1 页）

1. **开场 + 创新强调句**：常规投稿句后紧跟一句核心突破声明。
2. **核心总结（禁抄 Abstract）**：背景一句带过，直击解决的问题与突破。
3. **3 Key Innovations + 3 Major Contributions（编号分栏不混）**：Innovation = 做了什么新东西；Contribution = 对领域有什么用。
4. **期刊 Aims & Scope 契合段（强制）**：技能不抓网页，**主动向用户索取目标刊 Aims & Scope 原文**（未给停下要，禁编造），用其具体主题/方法/读者群字眼勾连本文；**严禁通用套话**（如 `"broad readership"` 或换刊名仍成立的句子）。
5. **结尾**：无一稿多投/全体同意/COI 三声明，遵守去 AI 三禁（禁 em-dash/scare quotes/解释性冒号）。正式返修信转 `revise-sci` / `reviewer-response-sci`。

## 4. 终稿前作者自检（Soft 提醒，不阻断）

- [ ] 摘要内 P 值、n、效应量、百分比与正文及图表一致；英美拼写全文统一。
- [ ] **图像诚信 6 查**：无条带重复、区域克隆、不当拼接、选择性调亮/对比度、跨实验复用、柱图与源数据不符；显微图含 scale bar，≥300 DPI。
- [ ] iThenticate 查重（通常 <15–20%）、方法复用改写/注明、AIGC 合规声明（禁列作者）。
- [ ] CONSORT/ARRIVE/PRISMA 附件、`source_data.xlsx`、SI 编号连续且与正文一致。
