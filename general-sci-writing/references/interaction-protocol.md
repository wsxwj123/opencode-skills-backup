# 核心交互与运行协议 (interaction-protocol)

> 初始化、写入安全、章节上下文预加载、摘要补全、转投或升级脚本时 `Read` 本文件。

## 1. Python 探测与自包含初始化

1. **Python 解释器探测（一次全程沿用）**：先测 `python3 --version`；若报错、无输出或弹出商店（Windows 0 字节 `python3.exe`），改测 `python --version` 并全程使用；均不可用则停下提示安装。
2. **便携部署（严禁依赖技能安装路径）**：`/init` 前先确认项目路径，拷贝 `$SKILL_DIR`（技能安装目录）资源至项目根（Windows 用等价 PowerShell `New-Item`/`Copy-Item`）：
   - 建目录：`scripts/`、`configs/`、`references/`、`manuscripts/`、`section_memory/`、`figures/`、`figure_analysis/`、`reviews/`、`submission/`。
   - 拷文件：`scripts/*.py` 与 `scripts/*.json`（删项目内 `scripts/test_*.py` 与 `env_status*.json`）、`templates/*.json` 与 `templates/reference.docx`（漏拷致首次导 docx 失败）、`configs/*.json`、`references/*`（必拷，`dod_checklist.json` 等为硬依赖）。

## 2. 数据熔断、原子化写盘与安全机制

1. **数据熔断（仅 Stage 5 Results/Discussion）**：写前核 `figures_database.json`；核心定量（P 值/关键 n/效应量）缺且 `data_status=pending` → 停写并输出数据收集表；仅辅助元数据缺 → 可写但标 `<!-- [DATA_PENDING: 项目] -->` 且 Stage 6 清零。严禁在提纲阶段阻断。
2. **原子化文件**：一 sub-section 一 `.md`（`manuscripts/{Chapter}_{SectionID}_{Keyword}.md`），禁整章合写，**严禁改 `Full_Manuscript.md` / `*.docx` 派生稿**。局部润色先 `grep -rn` 定位原子源文件；多处命中问用户；0 命中走无状态纯文本润色，改完提醒重跑 `/merge`。
3. **防误覆盖与快照**：整文件重写前检查 diff 并备份 `.bak` 或预警；新正文、关键决策或新入库文献后主动 `/snapshot`。

## 3. 章节局部上下文与 Token 预算

每次 `/write [section]` 必经统一入口，禁私读其他章节正文：
- **Prewrite**：`python scripts/state_manager.py write-cycle --section [section_id] --token-budget 6000 --tail-lines 80`（仅续写/改写加 `--include-draft`；Results/Discussion 另行显式 `Read figure_analysis/figure_{N}.md`）。
- **Postwrite（缺 `--refs-confirmed` 或承重引文核证未通过均 exit 2 硬阻断）**：`python scripts/state_manager.py write-cycle --section [section_id] --finalize --refs-confirmed --sync-literature --sync-apply --strict-references --summary "<一句话摘要>"`（未完传 `--status draft`）。
- **读取白名单**：`project_config.json`、当前节 `storyline`/`figures_database`/`literature_index` 切片、`section_memory/[section_id].md`、`figure_analysis/figure_{N}.md`（及 `--include-draft` 时的本节草稿）。
- **预算熔断**：依次裁剪当前节正文 tail → 章节记忆 tail → 压缩文献/图字段；仍超报 `over_budget=true`。加载明细默认不输出，禁写入稿件。

## 4. 质量回路、SI 闭环与响应格式

- **内部自检与格式**：生成正文按 `Draft → Critique → Polish` 内审只呈定稿；正文仅用 `[n]`，节末附 Vancouver；每节初稿完检查逻辑缺环与 `si_database.json`，缺对照则主动询问、落盘并插入 `(Figure S1)`；核心论点深写，辅助数据简写。
- **取消机械末尾仪式块**：常规回复直给结论与下一步动作；用户提供新实验数据时附 `🧪 实验逻辑批判`（Design / Reliability / Consistency → `Reliable` 或 `Flaw Detected`）；状态仪表盘默认内部维护；**不再在每条回复末尾强制附带 `反向拷问` / `你可能想知道`**，仅在核心决策节点按需提供。

## 5. 摘要补全回退链与维护命令

- **摘要补全（不覆盖原始 `source_provider`/`source_id`）**：paper-search Google Scholar → paper-search PubMed / PubMed CLI → 仍失败才用 Tavily 查 `"Title abstract"`（无 DOI/PMID 进 `manual_review_queue.json`，不可标 `verified=true`）；三步失败标 `Abstract Missing`。
- **`/change-journal`**：更 `project_config` 的 `target_journal`/`word_limits` → `/check` 核字数 → `/submission-pack` 仅更变化项 → 按需调 STAR/Online Methods。
- **`/upgrade-scripts`**：`cp -r scripts scripts.bak.$(date +%Y%m%d)` → 从技能安装目录 `$SKILL_DIR` 同步 `cp "$SKILL_DIR"/scripts/*.py "$SKILL_DIR"/scripts/*.json ./scripts/` 与 `mkdir -p references && cp "$SKILL_DIR"/references/* ./references/`（含新版 `section_gate.py`、`prewrite_gate.py`、`refute_verifier.py`、`data_table_importer.py` 与 `dod_checklist.json`，删项目内 `scripts/test_*.py`）→ 跑 `state_manager.py --help` 校验。
