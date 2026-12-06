# 全局命令系统 (commands)

> 执行斜杠命令前先 `Read`；版本唯一真源为 `SKILL.md` `version:`，变更史见 `CHANGELOG.md`。

| 命令 | 阶段 | 功能与关键脚本入口 |
|---|---|---|
| `/init` | Stage 1 | 自包含建项目、拷资产、`set-field`、`env_preflight.py`、`git_checkpoint.py init` |
| `/resume` | 任意 | 先 `RESUME_CMD`（`session_journal.py resume`）握手确认，再 `state_manager.py load` → `write-cycle --section [last_section]` |
| `/preview` | 按需 | 可选 ~3000 词可行性报告；已有完整数据/表直通 Stage 2 |
| `/storyline` | Stage 2 | 体裁确认 → 按期刊上限建融合提纲、引用密度、3 working titles → 确认后跑 `SIGNOFF_CMD` 落锁 |
| `/figure-plan` | Stage 2 | 规划 Figure 1–N 载荷与 Main/SI，可回修 storyline，写 `figures_database.json` 草版 |
| `/literature` | Stage 3 | 学科路由检索 → `citation_guard.py --require-mcp --write-back` → 小节矩阵与连续重编号 |
| `/import-table` | Stage 4 | **直导表格**：`python scripts/data_table_importer.py --table <path.(csv\|tsv\|json)> --figure-id "Figure {N}" --section <section_id> --title "<主题>" --stat-test "<方法>" --root <project_root>` |
| `/figure` | Stage 4 | 实验图符号化识图（中文确认 → 英文落 `figure_analysis/figure_{N}.md`）→ `add-figure` + `add-abbreviation` + `snapshot` |
| `/rename-figure` | Stage 4 | `state_manager.py rename-figure --old "Figure 3" --new "Figure 5" --dry-run`（确认去 `--dry-run`） |
| `/stat-helper` | Stage 4 | 统计检验决策树，结论经 `state_manager.py add-stat-method` 写入对应 panel |
| `/write` | Stage 5 | `write-cycle` → `prewrite_gate.py` → `figure_analysis_gate.py` → `citation_claim_check.py` → 写作 → `git_checkpoint.py commit` → `python scripts/section_gate.py --root . --section <id> --file <md> --json` → 每节 1 次 `delegate_review.py pack --gate section-dod` 盲检 → `section_gate.py --finalize --checklist "[DOD_CHECKLIST]"` → `write-cycle --finalize --refs-confirmed` |
| `/abstract` | Stage 5 | 全正文后写 `manuscripts/01_Abstract.md`（≤250 词，独立展开缩写，禁 `[n]`） |
| `/check` | Stage 6 | 全稿确定性检查（字数/引文/联网 `citation_guard`/`style_checker`/`proofread`/占位/缩写/跨节对账）+ 三静态锚第 2 层独立检测与第 3 层 `python scripts/refute_verifier.py pack/verify --checklist .state/check/consistency_verify_checklist.json --gate consistency-verify --workdir .state/check --expect-refute` + 全稿 1 次 `delegate_review.py pack/verify --gate manuscript-dod --workdir .state/check` |
| `/proofread` | Stage 6 | `python scripts/proofread.py --manuscript-dir manuscripts --report proofread_report.json --threshold 70` |
| `/compliance-check` | Stage 6 | 七项合规门禁，产出 `submission/compliance_report.md` |
| `/submission-pack` | Stage 7 | Cover Letter（含 Aims & Scope 契合）+ Statements/Highlights/Keywords/Source Data + `submission-pack-dod` 盲检 |
| `/presubmission-inquiry` | Stage 7 | Nature/Cell/Science 系可选 ≤1 页预审询函 |
| `/merge` | Stage 7 | 联网 `citation_guard --require-mcp --write-back` 通过后跑 `merge_manuscript.py`。终稿模式合并前逐节核对 `.review_pass/` 通过标记，未通过返回退出码 2 且不写盘。非终稿模式（`--skip-docx` 中间稿）不阻断并输出 `SECTION_GATE_WARN` 告警 |
| `/export_bib` | Stage 7 | `python scripts/export_bibtex.py --index-file literature_index.json --output-file references.bib` |
| `/mentor-review` | 辅助 | 导师多轮批注追踪（`reviews/mentor_plan.json`） |
| `/change-journal` / `/upgrade-scripts` | 辅助 | 中途转投调配置 / 从 `$SKILL_DIR` 升级项目 `scripts/` 与 `references/` |
| `/snapshot` / `/rollback` / `/stats` | 辅助 | `state_manager.py snapshot` / `rollback` / `stats [--section <id>]` |
| `/reviewer` | 路由 | 模拟审稿→`reviewer-simulator`；退稿改稿→`revise-sci`；仅回复包→`reviewer-response-sci` |
