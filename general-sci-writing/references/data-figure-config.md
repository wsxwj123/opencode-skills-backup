# 数据导表、识图、统计与研究方向配置 (data-figure-config)

> 合并原 `figure-protocol.md`、`stat-decision-tree.md`、`research-fields-config.md`。Stage 1 设领域、Stage 4 导表/识图/统计选型前 `Read` 本文件。

## 1. 结构化数据直通导入 (`/import-table`，首选免倒挂)

已有统计汇总表（`.csv` / `.tsv` / `.json`）时直接运行，无需先画图再反向识图：
```bash
python scripts/data_table_importer.py \
  --table <table.(csv|tsv|json)> --figure-id "Figure {N}" --section <section_id> \
  --title "<主题>" --stat-test "<检验方法>" --root <project_root>
```
- **格式与边界**：仅支持 `.csv`（UTF-8/UTF-8-SIG）、`.tsv`、`.json`（`list[dict]` / `{"data": list[dict]}` / 单 `dict`）；不支持后缀、`--root` 为文件、`--output-md`/`--output-json` 不在 `--root` 内 exit 2；空表、纯表头、坏编码、单元格解析不了、同角色多列（含重复表头）、疑似统计未识别列、同面板不同 `metric`、对照组带统计列、空面板、空组名含内容、同面板同组多行、缺分组列、登记或写盘失败 exit 1（stderr 含 `导入失败`，零新产物，正常 I/O 不动既有文件）。
- **列名映射**（整名匹配，空格/连字符/点号视同下划线，同角色多列失败，`p_value` 不当 `value`）：分组 `group/treatment/condition/arm/sample`；分面 `panel/subpanel/figure_panel/part`（缺则 `A`，有则非空且 `Panel` 后非字母才去前缀转大写）；指标 `metric/assay/variable/endpoint/parameter/target`；均值 `mean/value/avg/average/median/response`；SD `sd/std/std_dev/stdev`；SEM `sem/se/std_err/stderr`；p 值 `p_value/p-value/pvalue/p_val/p.val/p`；显著性 `sig/significance/stars/asterisks`；样本量 `n/sample_size/count/replicates`；误差类型 `error_bar/error_type/err_type`；检验方法 `stat_test/statistical_test/test_method/test`。未识别列驼峰拆词后（排除备注与单位后缀）命中疑似统计词表即报错 exit 1；普通未识别列在 stdout `ignored_columns` 与 stderr `已忽略未识别列` 中明示。
- **单元格与样本量**：均值、SD、SEM 只认纯数字（含科学计数法与 `%`）；样本量只认非负整数；p 值认纯数字或 `<`/`>`/`≤`/`≥` 不等式；空、`NA`、`N/A`、`-` 视缺失。`45 (3)`、`12.5 ± 1.2` 报错指出行、列、原值。每面板输出 `n_by_group` 字典；全组同值时 `n` 为整数，异值或缺失时 `n` 为 `null`，草稿按同值、异值、部分缺失（`N/A`）与全缺失渲染。草稿标题用冒号无破折号，结果与讨论行不写无数据依据的差异或假设支持模板句。
- **组间比较**：首组为对照且不得带 p 值或显著性；其余组有 p 值或显著性才生成比较，无则写表中未提供组间比较；不推算星号，不写 `ns`。
- **产物与全快照回滚**：安全落盘 `figure_analysis/figure_{N}.md` 与产物 JSON（`--no-register` 仅导出）。带登记运行时先写输出并存快照，再对 `figures_database.json`、`writing_progress.json`、`context_memory.md`、`storyline.json` 做快照并用临时文件调 `add-figure`，任一步失败全量回滚。
- **失败处理**：脚本以非 0 退出时，把 stderr 原文转告用户并等用户改表，不得自行修改用户的表后重跑，不得改为手工编写该图的数据条目或草稿。

## 2. 实验图符号化识图规程 (`/figure`)

- **读图红线**：只读已印出的符号化信息（分组、轴与量纲、星号、印出 P 值、误差棒有无、趋势方向）；**严禁像素定量、数散点或病理判读**；误差棒类型/`n`/阈值/模糊字一律列 `❓待确认` 问用户；中文确认后再译英文落盘 `figure_analysis/figure_{N}.md`，缺文献处标 `<!-- [CITE_PENDING: 关键词] -->`。
- **逐图循环与收口**：建档或增量续接（禁整文件覆盖）；仅口述无图则转口述数据模式并要求提供数值与统计；每图查 Design/Reliability，整大图完后核跨 Panel 一致性；收口运行 `state_manager.py add-figure <one_figure.json>`（缺核心定量设 `data_status="pending"`）、`update` 记 `section_memory`、补 `add-abbreviation` 并 `snapshot`（勿调 `postwrite`）。
- **配图代码（opt-in，默认关）**：仅用户明示“生成画图代码”时产出可运行 matplotlib/seaborn 代码（不写 `figure_analysis/`，色盲安全配色、300 DPI、带单位、禁 3D/饼图）。

```markdown
# Figure {N}: <大图主题>   <!-- section: <section_id> -->
> 进度: [3/5 识别中 | 完成]
## Panel A — <图类型>
- **分组 / 坐标**: <组1, 组2> | <Y轴(单位); 线性/log>
- **组间比较**: <组1 vs 组2 = ***> <!-- source: star_on_graph -->
- **❓待确认**: 误差棒类型? n=? 星号阈值?
- **结果(Results)**: <客观描述方向与比较>
- **讨论(Discussion)**: <基于本图数据的推理> <!-- [CITE_PENDING: 关键词] -->
```

```json
{"figure_id":"Figure 2","section":"results_3.2","title":"Cytotoxicity","data_status":"ready",
 "panels":[{"panel":"A","assay":"CCK-8","groups":["Control","NP-H"],
 "comparisons":[{"pair":["NP-H","Control"],"sig":"***","p":null,"source":"star_on_graph"}],
 "error_bar":"SD","stat_test":"one-way ANOVA + Tukey","n":3}]}
```

## 3. 统计方法决策树 (`/stat-helper`)

| 场景 | 参数检验 | 非参备选 |
|---|---|---|
| 两组独立 / 配对连续变量 | unpaired (不齐用 Welch) / paired t-test | Mann-Whitney / Wilcoxon |
| ≥3 组独立 / 重复测量 / 两因素 | one-way ANOVA+Tukey / RM-ANOVA / two-way ANOVA+Šídák | Kruskal-Wallis+Dunn / Friedman / Scheirer-Ray-Hare |
| 分类 / 生存 / 剂量-反应 / 相关 | Chi-square(n<5 Fisher) / Log-rank+Cox / 4-PL / Pearson | McNemar / — / — / Spearman |

- **必问**：正态性（Shapiro-Wilk/K-S）、方差齐性（Levene）、n<5 走非参且 ≥3 组必校正、配对 vs 独立、预设离群规则（ROUT Q=1%）。
- **红线**：禁 ≥3 组无校正多重 t 检验、禁 HARKing、禁 n<3 下结论、禁 P>0.05 写“趋势性显著”。
- **落地**：`python scripts/state_manager.py add-stat-method --figure-id "Figure 2" --panel A --stat-test "one-way ANOVA + Tukey" --n 6 --error-bar SEM --software "GraphPad Prism v10.1"`。

## 4. 研究方向配置 (`configs/` · `set-field` · `config_manager.py`)

内置 ID：`default`（通用）、`biomedical_pharma`（医药总配）、`drug_delivery`（药物递送）、`clinical_pharmacy_llm`（临床药学+大模型）、`computer_science`（计算机）、`quantitative_pharmacology`（定量药理）。自定义配置放项目 `configs/` 或 `~/.general-sci-writing/configs/`（优先于内置）。
```bash
python scripts/config_manager.py list|validate|create --field <id>
python scripts/state_manager.py set-field --field <id>
```
