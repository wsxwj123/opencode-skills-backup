# Operations, Environment & Scripts Reference

## 1. Environment Check（Phase 0.2 10 步速查）

逐项检测并记录 `os`/`git_available`/`pubmed_proxy`/`search_fallback` 写入 `outline.md`：
- **Step 0 OS+Python**：Python ≥ 3.7（低于即阻断）。
- **Step 1 curl**：`curl --version`（缺失阻断；Windows PowerShell 5.1+ 自带）。
- **Step 2 git**：缺失不阻断但询问是否安装（无 git 无回退；拒装记 `git_available: false`）。
- **Step 3 Zotero/pyzotero**：仅 Zotero 模式阻断（桌面端 + `import pyzotero`）。
- **Step 3b python-docx**：Polish 读 `.docx` 必需；Write 纯 `.md` 可选。
- **Step 4–6 PubMed/Proxy/NCBI_API_KEY**：测 `esearch`（缺失/原生 Windows 回退 paper-search MCP）；测 `eutils.ncbi.nlm.nih.gov` 直连或扫描本地端口 `7890/1080/8080/8888`；`NCBI_API_KEY` 可选（10 req/s）。
- **Step 7–8 MCP & 脚本**：核工具列表 `search_pubmed`/`search_arxiv`/`search_google_scholar`；确认 `[SKILL_DIR]/scripts/` 齐全 `REQUIRED_SCRIPTS`（含 `citation_remapper.py`、`section_gate.py`）。

**SKILL_DIR 自动定位**：扫描 `~/.claude/skills/review-writing`、`~/.cursor/skills/review-writing`、`~/.windsurf/skills/review-writing`、`~/.config/opencode/skills/review-writing` 中含 `zotero_manager.py` 的目录。

## 2. Zotero & Reference Manager Modes

- **Zotero（推荐）**：从 `zotero.org/settings` 取数字 `lib_id`、从 `/settings/keys` 建含 library/write/notes/file 权限私钥，执行 `zotero_manager.py save-credentials --lib-id <ID> --api-key <KEY>`（存 `~/.config/academic-skills/zotero.json`，chmod 600，不入 git，严禁写进 `outline.md`），再跑 `--status` 验证。403 错误重存新 key。
- **None / EndNote**：本地维护 `data/literature_index.json` + `data/synthesis_matrix.json`，终稿经 `export_bibtex.py --clean` 导出 `exports/references.bib`。
- **格式与中文库**：行内 `[1]`/`[2,3]`/`[4-6]` 置于句末标点前；CNKI/万方（仅中文综述）于初稿后导出 EndNote/RIS 补充，手动分配连续 `gid:N` 并在 Phase 4 前补齐索引。

## 3. Scripts CLI Quick Reference

| Script | 用途与关键参数 |
|---|---|
| `init_project.py` | `--title "<T>" --base . --skill-dir "[SKILL_DIR]"`（建目录、镜像脚本、写模板、`git init`） |
| `state_manager.py` | `init-index` / `set-phase --phase X [--completed true]` / `complete-search --section X.X` / `complete-section --section X.X` / `set-root-key --key K` / `append-literature` / `append-search-log` / `reindex` / `check-pending` / `count-citations` / `resolve-keys` / `set-screening-counts` |
| `zotero_manager.py` | `save-credentials` / `--status [--find-root-title "<T>"]` / `--init` / `--add-batch --section X.X --papers tmp/papers_X_X.json --root-key K --index data/literature_index.json` / `--get-section X.X` / `--export-bibtex` |
| `matrix_manager.py` | `bootstrap --index ... --matrix ... --section X.X --round 1` / `focus --matrix ... --section X.X` |
| `citation_guard.py` | `--index data/literature_index.json --log data/citation_guard_report.json --write-back`（补类型 `--backfill-article-type`） |
| `prewrite_gate.py` | `--section X.X --root .`（逃生口 `--allow-no-search` / `--allow-manual-review`） |
| `section_gate.py` | `--section X.X --file drafts/section_XX_XX.md --root . --language en\|cn\|zh [--min-words 100] [--max-words M]`（单文件 $O(1)$ 四联硬检，通过原子写 `.review_pass/`，失败原子删旧标记，参数/环境错 exit 2 不碰标记）；加 `--finalize --checklist` 为盲检后签发 |
| `citation_remapper.py` | `--drafts-dir drafts --check [--allow-subset] [--json]`（只读）；`--drafts-dir drafts --index data/literature_index.json --matrix data/synthesis_matrix.json --remap [--json]`（两阶段原子重排 `[1..M]`） |
| `validate_citations.py` | `--drafts-dir drafts --index-path data/literature_index.json --live --live-used-only --fail-on-orphan --fail-on-live --fail-on-trace --retries 2` |
| `check_global_citation_sequence.py` | `--drafts-dir drafts`（全局 `[1..N]` 连续性） |
| `style_checker.py` / `proofread.py` / `word_counter.py` | 反 AI（`--file <f> --passive-max 0.30`）/ 字符级硬门（`--manuscript-dir drafts --fail-on misspelling,chinese_punct,subsup_bare`）/ 计词（`--file <f> --language en\|cn`） |
| `abbreviation_consistency.py` | `--drafts-dir drafts`（全稿缩写硬门） |
| `compile_manuscript.py` / `consolidate_references.py` | `merge` / `xref-corpus`；合并单一参考表 |
| `structure_outline.py` | `--manuscript tmp/xref_corpus.md --project-root .`（Step 4d 锚抽取） |
| `delegate_review.py` / `export_docx.py` | 盲检 `pack`/`verify`（Phase 4 禁传 `--section`）；Pandoc 导出 `.docx` |

- `related_sections` 必为数组；入库前剔除 `language`/`off_topic`/`quality`/`outdated`。
- `citation_utils.py`/`citation_guard_core.py`/`manuscript_index.py`/`ref_section.py`/`ai_cliche_terms.py` 为 import-only 共享库。

## 4. Subagent Budget & Git / Edge Cases

- **子代理配额**：备料与写作不强制派子代理（仅单节 ≥40 篇按需派 1 次备料）；每节 1 次 `section-dod` 盲检，不通过最多复查 1 次；Phase 4 全稿统一 `manuscript-dod` 盲检 1 次 + 按需投稿包 `submission-pack-dod` 1 次。提纲/HALT/修订决策不可委托。
- **Git Checkpoint & Rollback**：每次改 `state.json` 后 `git add -A && git commit -m "[review] <msg>" --allow-empty-message 2>/dev/null || true`。单节恢复 `git checkout <sha> -- drafts/section_XX_XX.md`；撤销检查点 `git revert <sha>`；禁 `git reset --hard`。
- **常见异常**：PubMed CLI + MCP 双缺即 HALT（禁 websearch/tavily）；Zotero `--dedup` 仅限修复用且须 `--get-section` 重同步 index；Round 3 零命中记 `"round3_papers": 0` 继续；无 DOI 预印本按标题相似度 ≥0.85 去重。
