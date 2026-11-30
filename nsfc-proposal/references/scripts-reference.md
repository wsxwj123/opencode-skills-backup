# 脚本命令速查与合并规则（单一真源）

> 本文件合并原脚本清单与入口文档，仅列实际可执行 CLI 与退出码契约，不含内部正则实现细节。所有命令均在项目根目录运行（Windows 下将 `python3` 替换为 `python`）。

---

## 一、核心脚本职责总览

| 脚本 | 职责 |
|---|---|
| `env_preflight.py` | Phase 0 环境预检、打印 `RESUME_CMD` / `SIGNOFF_CMD` / `CITATION_CHECK_CMD` |
| `session_journal.py` | 跨会话续写汇报（`resume`）与临时要求记录（`log`） |
| `state_manager.py` | 项目初始化、profile 配置、上下文加载、`write-cycle`、快照/回滚、`sync-all`、`gate-check` |
| `git_checkpoint.py` | Git 版本检查点（`init` / `commit` / `status`），不可用时自动退回 snapshot |
| `structure_profile.py` | 非国自然模板五步提取链（`extract-text` / `verify` / `confirm` / `show`） |
| `structure_signoff_gate.py` | 结构签字门禁确认（`confirm`，用户授意后落锁解锁 `sections/*.md`） |
| `outline_manager.py` | P1（及非国自然 P2）段落级大纲真源 `data/outline.json` 的 `confirm` / `check` |
| `dod_project.py` | DoD 清单项目类型与协商关项投影（`project`） |
| `prewrite_gate.py` | 开写前硬门禁（检查上节完成、`.review_pass/`、`outline_fresh`、`consistency_map`） |
| `delegate_write.py` | P1 备料与盲写编排（`pack-prep` / `pack-write` / `verify-write`） |
| `delegate_review.py` | 独立子代理盲检（`pack` / `verify`，仅用于 P1 / P2 / P7 及 Polish `split_boundary`） |
| `p3_gate.py` | **Phase 3 确定性收口门禁**（`--scope P3_1\|all`），校验通过自动签发 `.review_pass/P3_1.json` |
| `consistency_mapper.py` | 一致性映射表 CRUD 与 V-01~V-12 校验（支持 V-02 1:N 拓扑与 V-12 常规技术自动豁免） |
| `citation_validator.py` | 文献核验（`verify-all` / `verify-entry` / `matrix-check` / `check-gates` / `normalize-sections`） |
| `citation_claim_check.py` | P1 承重论点↔真实摘要核证门禁 |
| `citation_renumber.py` | `[@key]` 并表（`merge-refs`）与按 P1 首现序翻号（`renumber --check` / `--in-place`） |
| `humanizer_zh.py` | 中文去 AI 风格与节奏检查（`scan` / `scan-all` / `rhythm-check`） |
| `word_counter.py` | 字数统计、模板上限核验（`check`）与图文表参综合排版页数估算（`page-estimate --detailed`） |
| `budget_check.py` | `data/budget_table.json` 分项求和与总额硬核对 |
| `diagnosis_engine.py` | 节级与全文诊断报告生成（`diagnose-section` / `diagnose-all` / `full-review` / `polish-review` / `export-report`） |
| `structure_outline.py` | Phase 7 语料结构锚与图表交叉引用候选抽取 |
| `section_merger.py` | 章节顺序校验（`validate-order`）、Markdown 合并（`merge`）与 Word 导出（`merge-docx`） |
| `extract_headings.py` / `split_headings.py` / `split_audit.py` | Polish 模式标题真值抽取、机械切分与 Layer 1 审计 |
| `heading_locate.py` / `split_concat_check.py` / `section_parts.py` | Polish 无标题路行号定位、逐字节拼接核对与小文件归属终端确认 |

---

## 二、常用命令与退出码速查

### 2.1 初始化、续写与门禁

```bash
python3 scripts/env_preflight.py . --cli esearch
python3 scripts/session_journal.py resume --root .
python3 scripts/session_journal.py log --root . --note "<用户临时要求>"
python3 scripts/state_manager.py --root . init
python3 scripts/state_manager.py --root . sync-all --auto-fix
python3 scripts/git_checkpoint.py init .
python3 scripts/git_checkpoint.py commit . "[nsfc] P1 done"
python3 scripts/git_checkpoint.py status .
```

### 2.2 结构签字、大纲与 DoD 投影

```bash
# 非国自然模板五步提取链
python3 scripts/structure_profile.py extract-text --source <模板文件>
python3 scripts/structure_profile.py verify --draft tmp/structure_draft.json --text tmp/structure_source.txt
python3 scripts/structure_profile.py confirm --from tmp/structure_candidate.json --root . --note "<用户确认原话>"
python3 scripts/structure_profile.py show --root .

# 结构签字与 P1 大纲（均须用户明确确认后执行）
python3 scripts/structure_signoff_gate.py confirm --root . --note "<用户确认原话>"
python3 scripts/outline_manager.py confirm --from tmp/outline_draft.json --root . --note "<用户确认原话>"
python3 scripts/outline_manager.py check --root .

# DoD 投影（存在 data/dod_selection.json 或 structure_profile.json 时执行）
python3 scripts/dod_project.py project --root . --gate <gate> --out tmp/dod_active_<gate>.json
```

### 2.3 逐节写作、`write-cycle` 与 Phase 3 确定性收口

```bash
python3 scripts/prewrite_gate.py --section P1 --root .
python3 scripts/state_manager.py --root . load --section P1 --minimal
python3 scripts/state_manager.py --root . load --global
python3 scripts/state_manager.py --root . write-cycle --section P1   --token-budget 4000
python3 scripts/state_manager.py --root . write-cycle --section P2   --token-budget 4000
python3 scripts/state_manager.py --root . write-cycle --section P3_1 --token-budget 3000
python3 scripts/state_manager.py --root . write-cycle --section P3_2 --token-budget 2000
python3 scripts/state_manager.py --root . write-cycle --section P3_3 --token-budget 1000
python3 scripts/state_manager.py --root . write-cycle --section P3_4 --token-budget 1000
python3 scripts/state_manager.py --root . write-cycle --section P4   --token-budget 500

# Phase 3 确定性收口（双触发时序，不派 P3 盲检子代理）
# 1) 写完 P3_1、动笔 P3_2 之前运行，全通签发 .review_pass/P3_1.json 解除 F10 拦截：
python3 scripts/p3_gate.py --root . --scope P3_1
# 2) 写完 P3_1–P3_4 全部子文件后复跑收口（含 P3_4 字数上限与全量 P3_*.md 扫描）：
python3 scripts/p3_gate.py --root . --scope all
```

`p3_gate.py` 退出码：`0` = 4 项确定性校验全通并原子写入 `.review_pass/P3_1.json`；`1` = 业务失败并原子删除既有脏标记（`stale_marker_removed`）；`2` = 参数或环境错误（如缺 `consistency_map.json`、多个 `P3_1_*.md`、坏 JSON），不修改也不删除 `.review_pass/`。

### 2.4 一致性、文献、风格与字数/页数

```bash
# 一致性校验（exit 0 通过；exit 1 规则不通过或未知顶层键；exit 2 坏 JSON 或非法参数）
python3 scripts/consistency_mapper.py --path data/consistency_map.json validate --phase 2
python3 scripts/consistency_mapper.py --path data/consistency_map.json validate --phase 3
python3 scripts/consistency_mapper.py --path data/consistency_map.json validate
python3 scripts/consistency_mapper.py --path data/consistency_map.json validate-one V-02

# 文献核验与翻号
python3 scripts/citation_validator.py verify-all --index data/literature_index.json --p1 sections/P1_立项依据.md --mcp-cache data/mcp_literature_cache.json --mcp-ttl-days 30 --require-mcp
python3 scripts/citation_validator.py matrix-check --p1 sections/P1_立项依据.md --index data/literature_index.json --ref sections/REF_参考文献.md
python3 scripts/citation_validator.py normalize-sections --index data/literature_index.json
python3 scripts/citation_claim_check.py --root .
python3 scripts/citation_renumber.py merge-refs --root . --return .write_return_P1.json
python3 scripts/citation_renumber.py renumber --root . --check
python3 scripts/citation_renumber.py renumber --root . --in-place

# 风格、预算与字数/页数（含图文表参综合估算）
python3 scripts/humanizer_zh.py scan sections/P2_研究内容.md --allow-cn-numbered
python3 scripts/humanizer_zh.py scan-all sections
python3 scripts/budget_check.py --root .
python3 scripts/word_counter.py check --root . --file sections/P3_4_完成基金项目情况.md
python3 scripts/word_counter.py check --root . --pages sections
python3 scripts/word_counter.py summary sections
python3 scripts/word_counter.py page-estimate <total_words> --figures <N> --tables <N> --refs <N> --detailed
```

`word_counter.py page-estimate --detailed` 参数护栏：任何负数统计项（`total_words`/`--figures`/`--tables`/`--refs`/`--fig-page-equiv`/`--table-page-equiv`/`--warning-threshold`）或非正分母（`--words-per-page <= 0` / `--refs-per-page <= 0`）均返回 **exit 2**，杜绝除零异常；输出 JSON 含 `estimated_pages`、`raw_total_pages`、`warning_threshold`、`is_warning`、`warning_message` 及 `breakdown`。

### 2.5 全文评审、交叉引用与合并规则

```bash
python3 scripts/diagnosis_engine.py full-review --sections-dir sections --consistency data/consistency_map.json --index data/literature_index.json --p1 sections/P1_立项依据.md --ref sections/REF_参考文献.md --output data/diagnosis_report.json --root .
python3 scripts/diagnosis_engine.py polish-review --sections-dir sections --consistency data/consistency_map.json --index data/literature_index.json --p1 sections/P1_立项依据.md --ref sections/REF_参考文献.md --json-output data/diagnosis_report.json --md-output data/polish_review_report.md --root .
python3 scripts/diagnosis_engine.py export-report --input data/diagnosis_report.json --output data/diagnosis_report.md --root .

# 合并前结构锚核查与最终合并
mkdir -p tmp && python3 scripts/section_merger.py merge --sections-dir sections --output tmp/xref_corpus.md --root .
python3 scripts/structure_outline.py --manuscript tmp/xref_corpus.md --project-root .
python3 scripts/section_merger.py validate-order --sections-dir sections --root .
python3 scripts/section_merger.py merge --sections-dir sections --output output/申请书_合并.md --root .
python3 scripts/section_merger.py merge --sections-dir sections --only P1_立项依据.md,P2,REF_参考文献.md --output output/阶段稿_合并.md
python3 scripts/section_merger.py merge-docx --input output/申请书_合并.md --output output/申请书_合并.docx --root .
```

**合并顺序规则**：
1. 无 `structure_profile.json` 时按国自然 2026 固定顺序：`00_摘要_中文` → `00_摘要_英文` → `B1~B3` → `P1` → `P2`（若拆分，含 `P2_2.0_研究目标.md` 排在 `2.1` 之前）→ `P3_1~P3_4` → `P4` → `REF_参考文献`。
2. 存在合法已确认 `structure_profile.json` 且声明 `chapters` 时，按 `chapters[].order` 升序合并，未列出的现场文件按数字键附在末尾。
3. `figure_prompts.md`、空文件、P2 父子共存时的子文件均记录于 `excluded[]`，不静默丢弃。

### 2.6 Polish 无标题路与归属确认脚本

```bash
python3 scripts/heading_locate.py lines --text tmp/draft_import.md --out tmp/draft_lines.txt
python3 scripts/heading_locate.py locate --text tmp/draft_import.md --headings-in tmp/llm_headings.json --out tmp/heading_manifest.json
python3 scripts/split_concat_check.py --text tmp/draft_import.md --manifest tmp/split_manifest.json --root .
python3 scripts/section_parts.py table --manifest tmp/split_manifest.json --draft tmp/parts_draft.json --out tmp/split_table.md --root .
python3 scripts/section_parts.py confirm --manifest tmp/split_manifest.json --draft tmp/parts_draft.json --root .
python3 scripts/section_parts.py show --sections-dir sections
```
