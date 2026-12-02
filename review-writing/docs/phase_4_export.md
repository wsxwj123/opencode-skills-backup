# Phase 4: Export, Global Quality Audit & Submission Pack

**Entry**：Read `outline.md` + `state.json`。`phase=5, completed=true` 已完成；`phase=4, completed=true` 跳至 §7 投稿包。
**Polish 入口闸门**：`python3 scripts/state_manager.py check-pending`（未清空 `pending_sections` 即阻断）。

## Step 1–3: Round 3 补搜、原子重排与联网终检
> **HALT**：展示待扫节次并问 `"Proceed with Round 3 preprint sweep? (yes / skip)"`；选 skip 记 `"round3_papers": 0` 进 Step 2。

1. **Round 3 补搜**：扫近 6 个月 arXiv/preprints 补入对应节并联网核验。
2. **原子重排 `[1..M]` 与引文终检**（Polish 索引空或 `citations_imported=false` 时跳过联网核验并在 `outline.md` 注明）：
   - 重排在全部节签发之后运行。先对每个非 `keep` 节跑 `section_gate.py` 检查模式，stdout 的 `stage` 不是 `reviewed` 或 `manual` 即停下回 Phase 3。经用户裁决放行的节（含最后一节）用 `--manual-release`。索引为空时跳过重排，只跑 `citation_remapper.py --drafts-dir drafts --check --allow-subset`。
   ```bash
   python3 scripts/state_manager.py count-citations --drafts-dir drafts --threshold 150
   python3 scripts/citation_remapper.py --drafts-dir drafts --index data/literature_index.json --matrix data/synthesis_matrix.json --remap
   python3 scripts/check_global_citation_sequence.py --drafts-dir drafts
   python3 scripts/validate_citations.py --live --live-used-only --fail-on-orphan --fail-on-live --fail-on-trace --retries 2
   python3 scripts/citation_guard.py --index data/literature_index.json --log data/citation_guard_report.json --write-back --manual-review data/manual_review_queue.json
   ```
   仅当 `data/synthesis_matrix.json` 存在且非空时附加 `--matrix data/synthesis_matrix.json`；Polish Mode 无综合矩阵时省略 `--matrix`（仅重排正文与 `data/literature_index.json`）。非零即阻断；`--live` 不可达须明告「联网核验不可用」，禁自判通过，提示用户抽验 2–3 条 PMID/DOI。重排 exit 2 不写文件，按 stderr 的文件与行号改稿后重跑；重排后各节标记失效，续写前重新盲检或人工放行。
3. **导出 BibTeX**：Zotero 跑 `zotero_manager.py --export-bibtex --output exports/references.bib --root-key ROOT_KEY`；None/EndNote 跑 `export_bibtex.py --input data/literature_index.json --output exports/references.bib --clean`。

## Step 4: 编译、参考表、连贯性、缩写与交叉引用核查

4. **跨平台编译**（禁 PowerShell `>` 重定向防 UTF-16LE）：
   ```bash
   python3 scripts/compile_manuscript.py merge --drafts-dir drafts --out exports/Final_Review.md
   ```

4a. **合并单一参考表**：
   ```bash
   python3 scripts/consolidate_references.py --md exports/Final_Review.md --index data/literature_index.json
   ```

4b. **Cross-section coherence scan**：通读 `exports/Final_Review.md` 核查节间过渡、显式跨节引用（如 `Section 2.1`）、论证弧、漏斗引言与结论呼应；发现问题就地修改并同步回 `drafts/section_XX_XX.md`。

4c. **Abbreviation consistency scan（脚本硬门 + 清单）**：
   ```bash
   python3 scripts/abbreviation_consistency.py --drafts-dir drafts
   ```
   （本家脚本仅认 `--drafts-dir`。）拦截重复定义、未定义裸用与标题缩写；exit ≠ 0 必修正重跑至 exit 0，随后按 `references/writing_guidelines.md` §4 生成 `exports/abbreviation_list.md` 并核摘要独立首展。

4d. **交叉引用核查（xref 候选表直呈核对，排在 4b/4c 之后）**：
   因图题注登记在 `figures/figure_index.md` 而不在成稿内，必须先合成语料再抽锚（`--manuscript` 禁直指成稿）：
   ```bash
   python3 scripts/compile_manuscript.py xref-corpus --figure-index figures/figure_index.md --body exports/Final_Review.md --out tmp/xref_corpus.md
   python3 scripts/structure_outline.py --manuscript tmp/xref_corpus.md --project-root .
   ```
   读 `./outline.json` 生成 `sections`/`figures`/`tables` 候选表直呈核对（条目编号 `(1)`/`①` 跳过并说明）：
   - **跳过补充材料 S 前缀**：`Figure S*`、`Table S*`、`图 S*`、`Supplementary Fig. N` 一律跳过不报悬空；
   - **题注形态回查**：对 `caption_found=false` 的图/表先回查 `tmp/xref_corpus.md` 是否含粗体/斜体/全角冒号题注（如 `**Table N: ...**`、`Table N：...`），命中即豁免，仅报真悬空；
   - 真悬空即 **HALT**（保留语料）同步修改成稿与 `drafts/` 后重跑；无悬空后清理：
     ```bash
     rm -f tmp/xref_corpus.md
     ```

4e. **未来方向段与 Metadata / COI 块（须在 Step 5 `manuscript-dod` 盲检前写入，供 R15/R19 核验）**：
   - **未来方向段**：结论缺独立段时按 `references/writing_guidelines.md` §6 补 ≥3 条并回同步末节草稿；
   - **Metadata / COI 块**：按 `references/writing_guidelines.md` §7 在 `exports/Final_Review.md` 文末补齐检索截止日、数据库、COI、资助声明与数据可得性声明。

## Step 5–7: 全稿统一盲检、DOCX 导出与投稿包收尾

5. **终稿字数校验 + 1 次全稿统一 `manuscript-dod` 盲检（🔴 严禁传 `--section` / `--root`）**：
   ```bash
   python3 scripts/delegate_review.py pack --checklist "[DOD_CHECKLIST]" --gate manuscript-dod --files exports/Final_Review.md --workdir .
   python3 scripts/delegate_review.py verify --checklist "[DOD_CHECKLIST]" --gate manuscript-dod --return .review_return_manuscript-dod.json
   ```
   只查跨节与全稿级项。硬项失败修改并回同步 `drafts/`，最多复查 1 次，仍败则 HALT 交用户裁决；无法派独立子代理须明告降级。

5b. **导出 `.docx`**：`python3 scripts/export_docx.py --md exports/Final_Review.md --out exports/Final_Review.docx`（按需加 `--bib`/`--csl`）。

6. **Phase 4 收尾**：`python3 scripts/state_manager.py set-phase --phase 4 --completed true` + Checkpoint（`[review] Phase 4: export finalized`）+ 更新 `outline.md`。

7. **投稿包收尾（原 Phase 5，Write/Polish 均执行）**：
   Read `references/submission_and_review.md` → 向用户询问通讯作者/ORCID/CRediT/COI/Funding/致谢及 **目标刊 Aims & Scope 原文**（缺 Scope 原文即 **HALT** 索取）→ 生成 `exports/cover_letter.md`、`title_page.md`、`author_contributions.md`、`coi_statement.md`、`funding.md`、`data_availability.md`、`keywords.md` 及按需件 → 跑 `submission-pack-dod` 盲检（禁传 `--section`）：
   ```bash
   python3 scripts/delegate_review.py pack --checklist "[DOD_CHECKLIST]" --gate submission-pack-dod --files exports/cover_letter.md exports/title_page.md exports/author_contributions.md exports/coi_statement.md exports/keywords.md --workdir .
   python3 scripts/delegate_review.py verify --checklist "[DOD_CHECKLIST]" --gate submission-pack-dod --return .review_return_submission-pack-dod.json
   ```
   通过后跑 `python3 scripts/state_manager.py set-phase --phase 5 --completed true` + Checkpoint（`[review] Phase 5: submission pack`）并交付完整清单。
