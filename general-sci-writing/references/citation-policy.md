# 文献政策与核验规程 (citation-policy)

> Stage 3 `/literature`、增量补引、承重核证与合并前核验必先 `Read`；底线见 `SKILL.md` P0#1。

## 1. 学科检索路由与串行纪律（Mandatory）
- **生命科学/医学/药学** → 首选 PubMed CLI（`~/edirect/esearch` + `efetch`，必带 `< /dev/null`，代理 `http_proxy=http://127.0.0.1:<PROXY_PORT>`；Windows 走 WSL 或回退 paper-search MCP）。
- **CS/AI/工程/预印本/跨学科** → 首选 paper-search MCP（`search_arxiv` / `search_pubmed` / `search_semantic` 等）。
- **严禁检索源**：`tavily`、`websearch`、`openalex` 一律禁止检索/入库；`tavily` 仅限摘要补全末级回退或反向佐证，不可改写 `source_provider`/`source_id`。所有检索必须串行，间隔 ≥1s。
- **工具不可用防编造红线**：检索工具（含 Windows 下 edirect CLI 或 paper-search MCP）不可用或无返回时，必须停下并明确告知用户。同时禁止假装已检索，禁止凭记忆编造文献标题、PMID 或 DOI。

## 2. Zero-Fabrication 核验硬约束
- 入库条目须来自检索原结果，带 `source_provider`（仅 `pubmed-cli` / `paper-search`）与 `source_id`（PMID/DOI/arXiv/S2 ID），禁交叉拼接元数据。
- 双向核验失败（`title_mismatch` / `doi_invalid` / `pmid_invalid` / `id_mismatch`）一律 `verified=false` 进 `manual_review_queue.json`，**禁正文 `[n]` 引用与进参考列表**。
- **强制核验命令**（Stage 3 结束与 `/merge` 前必带 `--require-mcp`，**严禁 `--offline` 绕过**）：
  ```bash
  python scripts/citation_guard.py --index literature_index.json --mcp-cache mcp_literature_cache.json --mcp-ttl-days 30 --manual-review manual_review_queue.json --log verification_run_log.json --report citation_guard_report.json --require-mcp --write-back
  ```
  `--write-back` 落盘 `verified` 与 `checked_at` 供 TTL 短路复用；返回非 0、`ok=false` 或 `source_unreachable` 一律阻断。经最多 2 轮仍无法核实则置 `status=dropped` 并正文标 `<!-- [REF_DROPPED: 原标题] -->`，Stage 6 交用户三选一（补替/删句/弱化）。

## 3. 引用类型纪律（`article_type × claim_kind`）
背景铺垫（`background`）可用 Review；**承重机制/实验声明**必用 `original_research`（禁 Review 顶替）；疗效声明（`efficacy`）可用 `original_research`/`clinical_trial`/`meta_analysis`；`preprint` 须标 `[Preprint]`。由 `citation_claim_check.py` 机械核验（违规 exit 2），并已接入 `section_gate.py`、`state_manager.py write-cycle --finalize` 与 `prewrite_gate.py` 三处脚本级硬拦截，默认主会话直写路径无法绕过未确认或矛盾的承重引文。

## 4. 分节矩阵绑定与全局重编号
首轮及每次增量检索（增/删/重分配/去重/改元数据）后，须将文献分配至小节级 `section_id`（如 `results_3.1`）落盘 `literature_matrix.json`，并按小节顺序全局重编号 `1..N`。写某节仅引该节矩阵内文献；`sync-literature --apply` 与 `write-cycle --finalize` 默认硬校验矩阵重编号。

## 5. 中文文献人工取证支线（按需）
AI 用 paper-search Google Scholar 给候选（不爬知网/万方/维普，不直接入库）→ 用户三选一：**A（推荐）** 补官方 DOI/CSTR 走常规 `citation_guard`；**B** 供 PDF 与完整元数据，带 `verified=false, needs_manual_review=true, requires_human_attest=true` 入人工队列，引用前须确认并在 `.bib` 标 `[CN-Manual]`；**C** 换等价英文文献。
