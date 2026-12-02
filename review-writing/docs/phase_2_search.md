# Phase 2: Systematic Main Search & Real-Time Write

**Entry**：Read `outline.md` + `state.json` + `data/research_gap.json`（取 `selected` 主线）。跳过已在 `searched_sections` 的节。
**Phase gate**：`state.json` 缺失或 `phase < 1.7`（未落结构签字）→ **HALT** 回 Phase 1。

## Per-Section Search Loop（串行调用 ≥1s，禁并行与 websearch/tavily）

1. 若本节已在 `searched_sections` → 跳过。
2. 按 `SKILL.md` 工具优先级每节检索 ≥10 篇（补全 `title/authors/year/doi/pmid/abstract/source`；缺摘要先重取，仍缺标 `abstract:missing`）。
3. 记录检索台账（必填）：
   ```bash
   python3 scripts/state_manager.py append-search-log --section X.X --query "<QUERY>" --database pubmed --n-hits N_HITS --n-screened N_SCREENED
   ```
4. 相关性筛选（剔除 `language`/`off_topic`/`quality`/`outdated`）后写入 `tmp/papers_X_X.json`。
5. 写入文献库（按模式二选一，`related_sections` 必须为数组），随后两种模式均须更新综合矩阵：
   ```bash
   # [Zotero] 写入自动去重并同步 literature_index.json
   python3 scripts/zotero_manager.py --add-batch --section "X.X" --papers tmp/papers_X_X.json --root-key ROOT_KEY --index data/literature_index.json
   # [None/EndNote]
   python3 scripts/state_manager.py append-literature --section X.X --papers tmp/papers_X_X.json --index data/literature_index.json --source-provider pubmed-cli
   ```
   公共必跑（Zotero 与 None/EndNote 同步 `data/literature_index.json` 后均须写入 `data/synthesis_matrix.json`，防 Phase 3 `prewrite_gate.py` 读到 0 条矩阵阻断）：
   ```bash
   # [全部模式共用] 写入/更新综合矩阵 data/synthesis_matrix.json
   python3 scripts/matrix_manager.py bootstrap --index data/literature_index.json --matrix data/synthesis_matrix.json --section X.X --round 1
   ```
6. 联网反幻觉核验（红线，全部模式必跑）：
   ```bash
   python3 scripts/citation_guard.py --index data/literature_index.json --log data/citation_guard_report.json --write-back
   ```
   exit ≠ 0 立即停下修复；**严禁加 `--offline` 或省 `--write-back`**（DoD `R2b` 与 `article_type` 唯一真源）。
7. 标记检索完成并存档：`python3 scripts/state_manager.py complete-search --section X.X`（禁调 `complete-section`）+ Checkpoint（`[review] Phase 2: section X.X search complete`）。

**密度与存在性**：全稿目标 ≥100 篇；硬地板由 `prewrite_gate.py` 硬拦（三级叶子 ≥6 / 四级叶子 ≥3 / 容器父节 ≥1；软目标 10/5）；`section_search_done` 仅核检索是否跑过，不设条数阈值。systematic 模式每轮同步 `state_manager.py set-screening-counts`。

## Phase 2.5: Dedup & Global ID Assignment

**HALT**：展示总文献数、预估重复数与覆盖节次，待用户 `"Continue"` 后继续：
- **[Zotero]**：`--add-batch` 已去重，跳过 `--dedup`（仅修复场景参考 `references/ops_and_scripts.md` §5）。
- **[None/EndNote]**：DOI 精确匹配 → 标题相似度 ≥0.85 去重并按大纲顺排 `[1..N]`：
  ```bash
  python3 scripts/state_manager.py reindex --storyline outline.md --index data/literature_index.json --matrix data/synthesis_matrix.json
  ```
  稿件方括号不合规时退出码 2，不写文件。
更新阶段：`python3 scripts/state_manager.py set-phase --phase 2` + Checkpoint（`[review] Phase 2.5: dedup + global ID assigned`），进入 `docs/phase_3_writing.md`。
