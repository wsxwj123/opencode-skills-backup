# Phase 4: Export, Global Quality Audit & Submission Pack

**Entry**：Read `outline.md` + `state.json`。若 `phase=5` 且 `completed=true`，全部已完成；若 `phase=4` 且 `completed=true`，跳至 §投稿包收尾。

**Polish Mode 入口闸门（必跑）**：
```bash
python3 scripts/state_manager.py check-pending
```
存在未完成 `pending_sections` 即阻断（Write Mode 自动通过）。

---

## Step 1–3: Round 3 补搜、引用重排与真实性终检

> **HALT（Round 3 补搜确认）**：列出待扫节次并询问 `"Proceed with Round 3 preprint sweep? (yes / skip)"`。若选 skip，在 `state.json` 记 `"round3_papers": 0` 直接进 Step 2。

1. **Round 3 预印本补搜**：扫描近 6 个月 arXiv/preprints 补入对应节并联网核验。
2. **引用总量校验、原子重排 `[1..M]` 与联网终检**：
   - Polish Mode 若 `literature_index.json` 为空或 `citations_imported=false`，跳过联网核验并在 `outline.md` 注明人工核查。
   - 统计唯一引用数（软目标警告不阻断），**编译前先用 `citation_remapper.py --remap` 两阶段原子重排**消除断号并同步 `literature_index.json` / `literature_matrix.json`，再跑全局连续性与联网硬检：
     ```bash
     python3 scripts/state_manager.py count-citations --drafts-dir drafts --threshold 150
     python3 scripts/citation_remapper.py --drafts-dir drafts \
       --index data/literature_index.json --matrix data/literature_matrix.json --remap
     python3 scripts/check_global_citation_sequence.py --drafts-dir drafts
     python3 scripts/validate_citations.py --live --live-used-only \
       --fail-on-orphan --fail-on-live --fail-on-trace --retries 2
     python3 scripts/citation_guard.py --index data/literature_index.json \
       --log data/citation_guard_report.json --write-back \
       --manual-review data/manual_review_queue.json
     ```
   - 任一非零退出即阻断编译；`--live` 不可达时必须明告用户「联网核验不可用」，严禁自判通过。提示用户随机抽验 2–3 条 PMID/DOI。
3. **导出 BibTeX**：
   ```bash
   # [Zotero]
   python3 scripts/zotero_manager.py --export-bibtex --output exports/references.bib --root-key ROOT_KEY
   # [None/EndNote]
   python3 scripts/export_bibtex.py --input data/literature_index.json --output exports/references.bib --clean
   ```

---

## Step 4: 编译、参考表合并、连贯性、缩写与交叉引用核查

4. **跨平台合并成稿**（禁止在 PowerShell 下用 `cat ... >` 重定向，防止 UTF-16LE 污染）：
   ```bash
   python3 scripts/compile_manuscript.py merge --drafts-dir drafts --out exports/Final_Review.md
   ```

4a. **合并单一参考文献列表**：
   ```bash
   python3 scripts/consolidate_references.py \
     --md exports/Final_Review.md --index data/literature_index.json
   ```
   剥离各节散落的 `## References`，按 `[1..M]` 在文末重建唯一 Vancouver 参考表（幂等）。

4b. **Cross-section coherence scan**（通读 `exports/Final_Review.md`）：
   - 核查节间过渡连贯性（无突兀跳跃）、显式跨节引用（如 `as discussed in Section 2.1`）、全篇论证弧（无重复或未调和矛盾）、漏斗引言完整性与结论对 RQ 的呼应。
   - 发现问题就地修 `exports/Final_Review.md` 并同步回源 `drafts/section_XX_XX.md`。

4c. **Abbreviation consistency scan（脚本硬门 + 清单导出）**：
   ```bash
   python3 scripts/abbreviation_consistency.py --drafts-dir drafts
   ```
   （本家脚本仅认 `--drafts-dir`，不认 `--root`。）拦截跨节重复定义、未定义裸用缩写与标题含缩写；exit ≠ 0 必须修回 `drafts/section_XX_XX.md` 重跑至 exit 0。随后核查仅定义一次未再用的缩写，按 `references/writing_guidelines.md` §4 生成 `exports/abbreviation_list.md`，并确认摘要内缩写独立首展。

4d. **交叉引用核查（xref 候选表直呈核对，排在 4b/4c 之后）**：
   综述图题注登记在 `figures/figure_index.md` 而不在成稿内，必须先合成语料再抽结构锚（`--manuscript` 严禁直接指向成稿，防 100% 假阳）：
   ```bash
   python3 scripts/compile_manuscript.py xref-corpus \
     --figure-index figures/figure_index.md --body exports/Final_Review.md --out tmp/xref_corpus.md
   python3 scripts/structure_outline.py --manuscript tmp/xref_corpus.md --project-root .
   ```
   读取 `./outline.json` 生成候选核对表并直呈核对（`sections`/`figures`/`tables`；条目编号 `(1)`/`①` 跳过并在交付中注明）：
   - **跳过补充材料 S 前缀**：`Figure S*`、`Table S*`、`图 S*`、`Supplementary Fig. N`（易被抽成假 `Figure N`）一律跳过不报悬空；
   - **图/表定义回查**：对 `caption_found=false` 的表/图先回查 `tmp/xref_corpus.md` 是否存在粗体 `**Table N: ...**`、斜体或全角冒号 `Table N：...` 等题注形态，命中即豁免，仅向用户报告真悬空引用；
   - **处置与清理**：存在真实悬空引用时 **HALT**（保留 `tmp/xref_corpus.md`），修改 `exports/Final_Review.md` 并反向同步 `drafts/section_XX_XX.md` 后重跑；确认无悬空后清理临时语料：
     ```bash
     rm -f tmp/xref_corpus.md
     ```

---

## Step 5–8: 全稿统一盲检、补齐交付块、导出 DOCX 与投稿包收尾

5. **终稿字数校验与全稿统一 `manuscript-dod` 独立盲检（1 次）**：
   核对全文总字数达标（`word_counter.py`），并派 1 次独立盲检子代理审查合并终稿（🔴 **严禁传 `--section` / `--root`**，防止在 Phase 4 伪造 Phase 3 `.review_pass/<section>.json` 标记）：
   ```bash
   python3 scripts/delegate_review.py pack --checklist "[DOD_CHECKLIST]" \
     --gate manuscript-dod --files exports/Final_Review.md --workdir .
   # 派独立上下文子代理（academic-blind-reviewer / general-purpose）按任务包返回 JSON
   python3 scripts/delegate_review.py verify --checklist "[DOD_CHECKLIST]" \
     --gate manuscript-dod --return .review_return_manuscript-dod.json
   ```
   若存在硬项失败，最多修订 2 轮并同步回 `drafts/`，仍失败则 **HALT** 交用户裁决；环境无法派独立子代理时明告降级，禁自问自答冒充。

5b. **结构化未来方向段**：若结论缺独立 `Future Directions and Open Questions` 段，按 `references/writing_guidelines.md` §6 补齐 ≥3 条（含 gap 原因与突破路径，同步回末节草稿）。

5c. **Manuscript Metadata 块**：按 `references/writing_guidelines.md` §7 在 `exports/Final_Review.md` 末尾补齐检索截止日、数据库、COI 与资助声明。

5d. **导出最终 `.docx`**：
   ```bash
   python3 scripts/export_docx.py --md exports/Final_Review.md --out exports/Final_Review.docx
   ```
   （需 BibTeX/CSL 时追加 `--bib exports/references.bib [--csl style.csl]`。）

6. **更新 Phase 4 状态与快照**：
   ```bash
   python3 scripts/state_manager.py set-phase --phase 4 --completed true
   ```
   执行 Git Checkpoint（`[review] Phase 4: export finalized`）并更新 `outline.md` 当前状态。

7. **投稿包收尾（原 Phase 5，Write/Polish 两模式均执行）**：
   - 先 Read `references/submission_and_review.md`（强制/询问分级、Cover Letter 规范、CRediT 14 类与 soft 投稿前自检）；
   - 逐项向用户询问通讯作者/ORCID/CRediT/COI/Funding/致谢及 **目标刊 Aims & Scope 原文**（未提供 Scope 原文时 **HALT** 索取，禁套话与编造）；
   - 在 `exports/` 下生成强制件（`cover_letter.md`, `title_page.md`, `author_contributions.md`, `coi_statement.md`, `funding.md`, `data_availability.md`, `keywords.md`）及按需件（`acknowledgements.md`, `highlights.md`, `suggested_reviewers.md`）；
   - 执行 `submission-pack-dod` 独立盲检（同样禁传 `--section`）：
     ```bash
     python3 scripts/delegate_review.py pack --checklist "[DOD_CHECKLIST]" \
       --gate submission-pack-dod \
       --files exports/cover_letter.md exports/title_page.md exports/author_contributions.md \
               exports/coi_statement.md exports/keywords.md --workdir .
     python3 scripts/delegate_review.py verify --checklist "[DOD_CHECKLIST]" \
       --gate submission-pack-dod --return .review_return_submission-pack-dod.json
     ```
   - 完成后标记终态并存档：
     ```bash
     python3 scripts/state_manager.py set-phase --phase 5 --completed true
     ```
     执行 Git Checkpoint（`[review] Phase 5: submission pack`），向用户交付全部产物清单与标 `N/A` 的询问级项。
