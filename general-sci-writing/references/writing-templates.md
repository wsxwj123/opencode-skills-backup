# 章节写作模板、排版契约与写作底线 (writing-templates)

> 整合原 `writing-templates.md`、`typography.md`、`writing-taboos.md`。写 Introduction / Methods / Discussion、生 Figure Prompt 或排版前 `Read`。

## 1. 章节结构模板（Mandatory）

- **Introduction 五层漏斗**：① Broad Context（1–2 段，宏观背景）→ ② Narrow Focus（1–2 段，代表性原始研究）→ ③ Gap Statement（1 段，明指局限并引近期文献）→ ④ Our Approach（1 段，提出策略与假设）→ ⑤ Overview（1–2 句，`Herein, we...`）。
- **Methods 可重复性规范（全 Results 完成后写）**：试剂标厂商货号，抗体带 `RRID`；细胞系标来源+STR+支原体日期；动物标株系/性别/周龄/来源/饲养/**IACUC**；临床标 **IRB**/知情同意/年份；组学带 GEO/SRA/PRIDE accession；软件给版本/参数/种子；数值精确（禁"适量"/"室温"）；末段统计声明须汇总 `figures_database.json` 全部 `stat_test`；仅引方法学原始文献。Nature 系正文精简版（≤2000 词）+ Online Methods；Cell 系 **STAR Methods** 五段式（含 Key Resources Table）。
- **Discussion 四段式**（分离式专用）：① 主要发现总结（≤150 词，提炼科学现象，禁复述数值）→ ② 文献对比与机制解读（走 `citation_guard` 真引）→ ③ **Limitations（强制，3–5 条具体可验证局限，禁 `"future studies are needed"` 空话）** → ④ Outlook（≤100 词，指明下一步问题）。

## 2. Figure Prompt 规范（AI 绘示意图专用；配色 Stage 1 锁入 `configs/figure_palette.json`）

```text
[FIGURE PROMPT — Figure N: <title>]
TYPE: Data plot | Schematic | Mechanistic pathway | Workflow | Statistical | Structural
SUBJECT: <one-sentence scientific content>
STYLE: BioRender-style, white background (#FFFFFF), publication-quality for <target journal>
COLOR SCHEME: Primary #2E86AB | Secondary #A23B72 | Accent #F18F01 | Neutral #4A4A4A (colorblind-safe)
ELEMENTS: - <Element>: <shape, position, label, arrows>
LAYOUT & TYPOGRAPHY: <panel grid> | Arial/Helvetica 8-10pt English, 12pt bold panel letters
SCALE/LEGEND & KEY MESSAGE: <scale/legend> | <one-sentence conclusion>
AVOID: 3D, drop shadows, gradients, clip art, decorative borders, excessive inline text
```

## 3. 字符级排版契约（手写即标，供 pandoc 渲染）

- **斜体 `*...*`**：物种拉丁名（`*E. coli*`）、基因名（`*TP53*`，蛋白不斜）、统计符（`*p*`/`*t*`/`*n*`/`*F*`/`*r*`/`*P*`）、拉丁缩写（`*in vitro*`/`*in vivo*`/`*et al.*`/`*vs.*`）。
- **上下标 `^...^` / `~...~`**：`10^6^`、`cm^2^`、`^14^C`、`Ca^2+^`、`H~2~O`、`CO~2~`、`IC~50~`；**禁裸写 `H2O`/`CO2`/`IC50`**（`proofread.py` 硬拦）。
- **标点与引文**：中文全角、英文数字单位半角；加粗仅标题或必要强调；正文默认 `[n]`，仅期刊明示上标时用 `^[n]^`。

## 4. 三条写作禁忌与反例黑名单

- **三禁**：① 禁割裂（融合 Results 不得只列数值把解释全推后）；② 禁简略（Key Findings 须展开，软提示不硬拦）；③ 禁遗忘（写前必 `write-cycle`，仅续写加 `--include-draft`）。
- **反例黑名单**：跳过 `storyline→figure-plan→figure/import-table→write`；用 `websearch`/`tavily`/`openalex` 检索或以 Review 顶替原始实验论点；像素定量/数散点/缺数据填 `"XX%"`；手改 `Full_Manuscript.md`/`.docx` 或整章合写单文件；连续自动写多节或主代理自评冒充盲检；带 `CITE_PENDING`/`DATA_PENDING`/`REF_DROPPED` 合并；Discussion 缺 Limitations、正文用列点或装饰性破折号（`—`/`——`/` – `）；投稿包留 `{{VAR}}` 或 Source Data 与图不符。

## 5. 模板说明
`templates/project_init.json` 为初始状态模板；`templates/reviewer_concerns.json` 由 `set-field` 按领域生成到项目根。
