# Phase 2: Systematic Main Search & Real-Time Write

**Entry**：Read `outline.md` + `state.json` + `data/research_gap.json`（取 `selected` 主线）。跳过已在 `searched_sections` 中的节（`searched_sections` 独立于 Phase 3 的 `completed_sections`）。
**Phase gate**：`state.json` 不存在或 `phase < 1.7`（未落结构签字）→ **HALT**，先完成 Phase 1。

---

## Per-Section Search Loop（串行调用，间隔 ≥1s，禁并行与 websearch/tavily）

按 `SKILL.md` 的 Search Tool Priority（生医优先 PubMed CLI、CS/AI 优先 paper-search MCP，互为兜底；不足时补 `search_google_scholar`）逐节执行：

1. **检查进度**：若本节已在 `state.json.searched_sections` → 跳过。
2. **检索与摘要补全**：每节目标 ≥10 篇，收集 `title / authors / year / doi / pmid / abstract / source`；缺摘要先重取，仍缺标 `abstract:missing` 暂跳过。
3. **记录可复现检索日志（必填）**：
   ```bash
   python3 scripts/state_manager.py append-search-log \
     --section X.X --query "<QUERY>" --database pubmed \
     --n-hits N_HITS --n-screened N_SCREENED
   ```
4. **入库前相关性筛选**：按标题/摘要剔除 `language` / `off_topic` / `quality` / `outdated`，保留结果写入 `tmp/papers_X_X.json`（点号换下划线）。
5. **写入文献库（按 Reference Manager 二选一）**：
   ```bash
   # [Zotero mode] 写入时自动去重并同步 literature_index.json
   python3 scripts/zotero_manager.py --add-batch \
     --section "X.X" --papers tmp/papers_X_X.json \
     --root-key ROOT_KEY --index data/literature_index.json

   # [None/EndNote mode] 写入本地索引并初始化本节综合矩阵
   python3 scripts/state_manager.py append-literature \
     --section X.X --papers tmp/papers_X_X.json \
     --index data/literature_index.json --source-provider pubmed-cli
   python3 scripts/matrix_manager.py bootstrap \
     --index data/literature_index.json --matrix data/synthesis_matrix.json \
     --section X.X --round 1
   ```
   每条记录使用 `related_sections` 数组（如 `["2.1", "3.1"]`），禁止用单字符串。
6. **联网反幻觉核验（红线，全部模式必跑）**：
   ```bash
   python3 scripts/citation_guard.py \
     --index data/literature_index.json \
     --log data/citation_guard_report.json \
     --write-back
   ```
   - exit 非 0 即停下修复；**严禁加 `--offline` 或省略 `--write-back`**（这是 DoD `R2b` 联网核验与 `article_type` 回填的唯一真源）。
7. **标记检索完成与快照**：
   ```bash
   python3 scripts/state_manager.py complete-search --section X.X
   ```
   （严禁在此调用 `complete-section`。）执行 Git Checkpoint（`[review] Phase 2: section X.X search complete`）。

**覆盖与密度规则**：
- 全稿检索目标 ≥100 篇（去重前）；单节 <10 篇时提示扩词。
- **硬地板（Phase 3 `prewrite_gate.py` check3 硬拦）**：三级叶子节（如 `2.1`）≥6 条、四级叶子节（如 `2.1.1`）≥3 条、容器父节 ≥1 条；软目标三级 ≥10 / 四级 ≥5（未达仅 warning）。
- **检索存在性独立于条数**：`prewrite_gate.py` `section_search_done` 只核本节是否存在非空 `tmp/papers_X_X.json` 或 `data/search_log.json` 记录，与数量阈值解耦。
- systematic 模式在每轮检索/去重后更新 PRISMA 计数：`state_manager.py set-screening-counts`。

---

## Phase 2.5: Dedup & Global ID Assignment

**HALT（去重前确认）**：向用户展示总文献数、预估重复数与覆盖节次，待明确 `"Continue"` 后继续：
- **[Zotero mode]**：`--add-batch` 已在写入时去重，正常流程跳过 `--dedup`（修复场景注意事项见 `references/ops_and_scripts.md` §5）。
- **[None/EndNote mode]**：按大纲顺序去重（DOI 精确匹配 → 规范化标题相似度 ≥0.85）并分配全局 `[1..N]`：
  ```bash
  python3 scripts/state_manager.py reindex \
    --storyline outline.md --index data/literature_index.json \
    --matrix data/synthesis_matrix.json
  ```
更新阶段并存档：
```bash
python3 scripts/state_manager.py set-phase --phase 2
```
执行 Git Checkpoint（`[review] Phase 2.5: dedup + global ID assigned`），进入 `docs/phase_3_writing.md`。
