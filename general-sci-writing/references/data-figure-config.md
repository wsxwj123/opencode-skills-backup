# 数据导表、识图、统计与研究方向配置 (data-figure-config)

> 合并原 `figure-protocol.md`、`stat-decision-tree.md`、`research-fields-config.md`。Stage 1 设领域、Stage 4 导表/识图/统计选型前 `Read` 本文件。

## 1. 结构化数据直通导入 (`/import-table`，首选免倒挂)

已有统计汇总表（`.csv` / `.tsv` / `.json`）时直接运行，无需先画图再反向识图：
```bash
python scripts/data_table_importer.py \
  --table <table.(csv|tsv|json)> --figure-id "Figure {N}" --section <section_id> \
  --title "<主题>" --stat-test "<检验方法>" --root <project_root>
```
- **格式与边界**：仅支持 `.csv`（UTF-8/UTF-8-SIG）、`.tsv`、`.json`（`list[dict]` / `{"data": list[dict]}` / 单 `dict`）；不支持后缀、`--root` 为文件、`--output-md`/`--output-json` 不在 `--root` 目录内 exit 2；空表、纯表头、坏编码、单元格解析不了、同一角色命中多列（含重复表头）、对照组行带 p 值或显著性标记、有面板列而面板为空、组名为空而该行其他单元格有内容、同一面板同一分组多行、找不到分组列、登记失败或写盘失败 exit 1（stderr 含 `导入失败`，不留本次新产物，且不删除或改动本次运行前已存在的文件）。
- **列名映射**（规范化后整名相等才识别，不分大小写，空格、连字符、点号视同下划线；一列只充当一个角色，同一角色命中多列时整次失败，`p_value` 不会被当成 `value`，其余列忽略）：分组 `group/treatment/condition/arm/sample`（必须有）；分面 `panel/subpanel/figure_panel/part`（无此列时全表为面板 `A`；有此列时每行面板不得为空，`Panel` 仅在后面不是字母时才当前缀去掉后转大写）；指标 `metric/assay/variable/endpoint/parameter/target`；均值 `mean/value/avg/average/median/response`；SD `sd/std/std_dev/stdev`；SEM `sem/se/std_err/stderr`；p 值 `p_value/p-value/pvalue/p_val/p.val/p`；显著性标记 `sig/significance/stars/asterisks`；样本量 `n/sample_size/count/replicates`；误差类型 `error_bar/error_type/err_type`；检验方法 `stat_test/statistical_test/test_method/test`。
- **单元格写法**：均值、SD、SEM 只认纯数字（可带正负号、小数点、科学计数法、末尾 `%`）；样本量只认非负整数；p 值认纯数字或以 `<`/`>`/`≤`/`≥` 开头的不等式（原样保留，不换算）；空、`NA`、`N/A`、`-` 视为缺失。`45 (3)`、`12.5 ± 1.2` 这类写法报错并指出行、列、原值，均值与误差须分列。草稿按表中原文显示数值。
- **组间比较**：表中第一个组为对照，对照组行的 p 值与显著性标记必须缺失；其余组所在行有 p 值或显著性标记才生成比较，都没有时草稿写表中未提供组间比较。显著性标记只取表中原值，脚本不根据 p 推算星号，也不写 `ns`。
- **产物**：安全落盘 `<root>/figure_analysis/figure_{N}.md`（路径穿越清洗，绝不逃逸 `figure_analysis/`）与 `<root>/.state/temp_*.json`，并调 `state_manager.py add-figure` 入库（可加 `--no-register` 仅导出）；登记成功后才写草稿。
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
