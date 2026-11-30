# Operations, Environment & Scripts Reference

本文件合并环境检测、Zotero 设置、引文格式与文献管理模式、脚本 CLI 速查、子代理配额、Git 回滚与异常处置。

## 1. Environment Check（Phase 0.2 速查）

按序检测并记录 `os` / `git_available` / `pubmed_proxy` / `search_fallback` 写入 `outline.md`：
- **Step 0 OS + Python**：`python3 -c "import sys,platform; assert sys.version_info>=(3,7); print(sys.version, platform.system())"`（<3.7 阻断）。
- **Step 1 curl**：`curl --version`（缺失阻断；Windows PowerShell 5.1+ 自带）。
- **Step 2 git**：`git --version`（缺失不阻断，但需告知用户无快照回退并询问是否安装；拒装记 `git_available: false`）。
- **Step 3 Zotero / pyzotero**（仅 Zotero 模式阻断）：检测桌面端与 `python3 -c "import pyzotero"`。
- **Step 3b python-docx**：`python3 -c "import docx"`（Polish Mode 读 `.docx` 必需；Write Mode 仅读 `.md` 时可选）。
- **Step 4 edirect**（医学/生医）：`shutil.which('esearch')`；缺失（含原生 Windows）自动回退 paper-search MCP 并记 `search_fallback: paper-search-mcp`。
- **Step 5 Proxy + PubMed**：测试 `eutils.ncbi.nlm.nih.gov`，直连不通时扫描本地端口 `7890/1080/8080/8888`，记入 `pubmed_proxy`。
- **Step 6 NCBI_API_KEY**：可选，设置后提速至 10 req/s。
- **Step 7 paper-search MCP**：检查会话工具列表是否含 `search_pubmed`/`search_arxiv`/`search_google_scholar`。
- **Step 8 脚本齐全**：确认 `[SKILL_DIR]/scripts/` 包含 `init_project.py` `REQUIRED_SCRIPTS` 全部核心脚本（含 `citation_remapper.py`、`section_gate.py`）。

**SKILL_DIR 自动定位**：扫描 `~/.claude/skills/review-writing`、`~/.cursor/skills/review-writing`、`~/.windsurf/skills/review-writing`、`~/.config/opencode/skills/review-writing` 中含 `zotero_manager.py` 的目录。

## 2. Zotero Setup & Reference Manager Modes

- **Zotero 模式（推荐）**：在 `zotero.org/settings` 取数字 `lib_id`，在 `zotero.org/settings/keys` 建私钥（勾选 library / write / notes / file 权限），保存一次凭据：
  ```bash
  python3 scripts/zotero_manager.py save-credentials --lib-id <NUMBER> --api-key <KEY>
  python3 scripts/zotero_manager.py --status
  ```
  凭据存于 `~/.config/academic-skills/zotero.json`（chmod 600，不入 git），严禁把 `api_key` 写入 `outline.md` 或仓库。403 错误时重跑 `save-credentials`。
- **None / EndNote 模式**：本地维护 `data/literature_index.json` + `data/synthesis_matrix.json`，终稿经 `export_bibtex.py --clean` 导出 `exports/references.bib`（EndNote 用户手动导入）。
- **引文格式**：行内 `[1]`, `[2,3]`, `[4-6]` 置于句末标点前；Nature/Vancouver 风格参考表由 `consolidate_references.py` 统一生成。
- **CNKI / 万方（仅中文综述）**：建议初稿完成后统一导出 EndNote/RIS 补充，手动分配连续 `gid:N` 并在 Phase 4 前补全 `data/literature_index.json`。

## 3. Core Scripts CLI Reference

| Script | 用途 | 常用命令 |
|---|---|---|
| `init_project.py` | Phase 0.5 建目录、镜像脚本、写 `state.json`/`outline.md`、装门禁 | `python3 "[SKILL_DIR]/scripts/init_project.py" --title "<T>" --base . --skill-dir "[SKILL_DIR]"` |
| `state_manager.py` | 工作流状态与 None 模式索引 | `init-index` / `set-phase --phase X` / `complete-search --section X.X` / `complete-section --section X.X` / `set-root-key --key K` / `append-literature` / `append-search-log` / `reindex` / `check-pending` / `count-citations` / `resolve-keys` / `set-screening-counts` |
| `zotero_manager.py` | Zotero 云端读写 | `save-credentials` / `--status --find-root-title "<T>"` / `--init --title "<T>" --outline outline.md` / `--add-batch --section X.X --papers tmp/papers_X_X.json --root-key K --index data/literature_index.json` / `--get-section X.X` / `--export-bibtex` |
| `matrix_manager.py` | 文献综合矩阵 | `bootstrap --index data/literature_index.json --matrix data/synthesis_matrix.json --section X.X --round 1` / `focus --matrix data/synthesis_matrix.json --section X.X` |
| `citation_guard.py` | 文献真实性与 `article_type` 核验 | `python3 scripts/citation_guard.py --index data/literature_index.json --log data/citation_guard_report.json --write-back`（补类型加 `--backfill-article-type`） |
| `prewrite_gate.py` | Phase 3 开写硬拦截 | `python3 scripts/prewrite_gate.py --section X.X --root .`（逃生口 `--allow-no-search` / `--allow-manual-review`） |
| `section_gate.py` | Phase 3 单文件 $O(1)$ 逐节确定性硬检 + `.review_pass/` 原子签发/清理 | `python3 scripts/section_gate.py --section X.X --file drafts/section_XX_XX.md --root . --language en\|cn [--min-words 100]` |
| `citation_remapper.py` | 断号预检与两阶段原子重排 `[1..M]` | `--drafts-dir drafts --check [--allow-subset] [--json]` / `--drafts-dir drafts --index data/literature_index.json --matrix data/literature_matrix.json --remap [--json]` |
| `validate_citations.py` | 草稿与索引交叉核验 + 联网核验 | `--drafts-dir drafts --index-path data/literature_index.json --live --live-used-only --fail-on-orphan --fail-on-live --fail-on-trace --retries 2` |
| `check_global_citation_sequence.py` | 全局 `[1..N]` 连续性校验 | `python3 scripts/check_global_citation_sequence.py --drafts-dir drafts` |
| `style_checker.py` | 反 AI 风格检测（被动阈值 0.30） | `python3 scripts/style_checker.py --file drafts/section_XX_XX.md --passive-max 0.30` |
| `proofread.py` | 字符级硬检（拼写/中标/上下标） | `python3 scripts/proofread.py --manuscript-dir drafts --fail-on misspelling,chinese_punct,subsup_bare` |
| `word_counter.py` | 中英文单节/全文计词 | `python3 scripts/word_counter.py --file drafts/section_XX_XX.md --language en\|cn` |
| `abbreviation_consistency.py` | 全稿缩写一致性硬门 | `python3 scripts/abbreviation_consistency.py --drafts-dir drafts` |
| `compile_manuscript.py` | 跨平台合并与 xref 语料合成 | `merge --drafts-dir drafts --out exports/Final_Review.md` / `xref-corpus --figure-index figures/figure_index.md --body exports/Final_Review.md --out tmp/xref_corpus.md` |
| `consolidate_references.py` | 合并各节参考表为文末单一列表 | `python3 scripts/consolidate_references.py --md exports/Final_Review.md --index data/literature_index.json` |
| `structure_outline.py` | Phase 4 Step 4d 结构锚抽取 | `python3 scripts/structure_outline.py --manuscript tmp/xref_corpus.md --project-root .` |
| `delegate_review.py` | 独立盲检 `pack`/`verify` | `pack --checklist "[DOD_CHECKLIST]" --gate <gate> --files ... --workdir .` / `verify ...`（Phase 4 禁传 `--section`） |
| `export_docx.py` | Pandoc 导出排版 `.docx` | `python3 scripts/export_docx.py --md exports/Final_Review.md --out exports/Final_Review.docx` |

- `related_sections` 必须为数组（如 `["2.1", "3.1"]`），禁止用单字符串。入库前须剔除 `language`/`off_topic`/`quality`/`outdated` 文献。
- `citation_utils.py`、`citation_guard_core.py`、`manuscript_index.py`、`ref_section.py`、`ai_cliche_terms.py` 为 import-only 共享库。

## 4. Subagent Budget（全稿上限 ≤4 次）

- **默认主会话执行**：Phase 0–2 检索入库、Phase 3 主会话直写 + `section_gate.py` 逐节确定性硬检、Phase 4 候选表直呈 xref。
- **子代理配额**：
  1. Phase 3 仅当单节文献 ≥40 篇时按需派备料子代理（`delegate_write.py pack-prep` + `references/prep_subagent_prompt.md`），0–2 次；
  2. Phase 4 全稿统一盲检 `manuscript-dod`（1 次，禁传 `--section`）；
  3. Phase 4 投稿包 `submission-pack-dod` 盲检（按需 1 次）；
  4. Polish Mode 仅在无标题拆分或 `split_boundary` 核验时派发。
- **不可委托**：提纲设计、HALT 决策、用户确认与修订决策。

## 5. Git Checkpoint / Rollback & Edge Cases

- **Checkpoint**：每次更新 `state.json` 后（`git_available: true`）执行 `git add -A && git commit -m "[review] <Phase/Step>" --allow-empty-message 2>/dev/null || true`。
- **回滚**：单节恢复 `git checkout <sha> -- drafts/section_XX_XX.md`；撤销整步 `git revert <sha>`；整库回退 `git checkout <sha> -- .`（禁止 `git reset --hard`）。回退后 None/EndNote 模式重跑 `state_manager.py reindex`。
- **关键异常**：
  - PubMed CLI 与 paper-search MCP 均不可用 → HALT，绝不退回 websearch/tavily；
  - Zotero `--dedup` 仅限修复用（`--add-batch` 已写入去重），运行后须用 `--get-section` 重同步 `literature_index.json`；
  - 中断续写靠 `state.json` 的 `searched_sections`（Phase 2）与 `completed_sections`（Phase 3）分别跳过已完成节；
  - Round 3 预印本补搜 0 命中 → 记 `"round3_papers": 0` 正常继续；
  - 无 DOI 预印本去重回退规范化标题相似度 ≥0.85。
