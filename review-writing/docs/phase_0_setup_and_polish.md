# Phase 0: Setup & Polish Mode Import

**Principle:** Complete ALL checks once before any other work. Prevent mid-task failures.

---

## Part A: Write & Polish Shared Setup（0.1–0.5）

### 0.1 Collect Parameters

一次性询问全部参数并附默认值（用户可默认接受）：
- **Review title / topic**（必填，作项目目录名）与 **Project location**（默认当前目录 `.`）
- **Target journal**（必填）与 **Writing language**（默认 English；选 Chinese 时提示中文库 CNKI/万方于初稿后补充，见 `references/ops_and_scripts.md`）
- **Discipline**（默认 Medical/Biomedical；决定检索优先级）
- **Review type**（默认 `narrative`）：
  - `narrative` / `critical`：标准 5 阶段流程；
  - `scoping`：用 PCC（Population/Concept/Context）替代 PICO，免 PROSPERO；
  - `systematic`：必读 `references/systematic_review_methodology.md`，叠加 PICO/PECO（Phase 0）、PRISMA 计数（Phase 2 `state_manager.py set-screening-counts --identified N --deduplicated N` / `--screened N --excluded N --included N` + `get-screening-counts`）、RoB 2/ROBINS-I 与可选 meta（Phase 3）、GRADE/SoF（Phase 4）；
  - `why-how-what`：必读 `references/why_how_what_mode.md`，按 WHY/HOW/WHAT 三层结构化对比。
- **Word count target**：EN 7,000–10,000 words / CN 15,000–20,000 chars；**Citations（软目标）**：生医 120–200 / CS 60–120
- **Reference manager**（默认 Zotero；可选 None / EndNote）与 **Subagent model**（默认同当前会话）

### 0.2 Full Environment Check

按 `references/ops_and_scripts.md` §1 依次执行 10 步检测（Step 0–8 + 3b）并逐项展示 ✅/❌，记入 `outline.md`（`os`/`git_available`/`pubmed_proxy`/`search_fallback`）：
- **阻断项**：Python < 3.7、缺 `curl`、Zotero 模式下缺 Zotero/`pyzotero`、缺必需脚本、或 PubMed CLI 与 paper-search MCP **双双不可用**（HALT，绝不退回 websearch/tavily）。
- **非阻断项**：缺 `git` 须询问是否安装（无 git 即无回退）；缺 `edirect` 自动回退 paper-search MCP；缺 `python-docx` 在 Polish Mode 读 `.docx` 时阻断、Write Mode 仅读 `.md` 时可选。

### 0.3 Zotero First-Time Setup（Zotero mode only）

凭据持久化于 `~/.config/academic-skills/zotero.json`（chmod 600，不入 git；详见 `references/ops_and_scripts.md` §2）：
```bash
python3 scripts/zotero_manager.py save-credentials --lib-id <NUMBER> --api-key <KEY>
python3 scripts/zotero_manager.py --status
```
若存在多个库，列出并请用户选定后重新保存。

### 0.4 Subagent Model Detection

列出当前客户端可用模型 → 用户确认子代理模型（默认同主会话）→ 写入 `outline.md` 的 `subagent_model:`。

### 0.5 Initialize Project Files

解析 `--title`、`--base`（默认 `.`）、`--skill-dir`（按客户端安装目录定位，自动探测命令见 `references/ops_and_scripts.md` §1）后运行脚手架：
```bash
python3 "[SKILL_DIR]/scripts/init_project.py" \
  --title "[review title]" \
  --base "[PROJECT_BASE]" \
  --skill-dir "[SKILL_DIR]"
```
脚本创建 `drafts/ exports/ scripts/ data/ tmp/ figures/`、镜像全部活跃脚本（含 `citation_remapper.py`、`section_gate.py`）、写 `state.json`（`phase: 0`）与 `outline.md` 骨架、执行 `git init` 并自装门禁 hook。记录其输出的 `DOD_CHECKLIST` / `SIGNOFF_CMD` / `RESUME_CMD` / `CITATION_CHECK_CMD` 全程沿用，随后 `cd "[PROJECT_BASE]/[TITLE]"`。
- **Write Mode** → 进入 `docs/phase_1_scoping_and_outline.md`。
- **Polish Mode** → 执行下方 Part B。

---

## Part B: Polish Mode Import & Diagnosis（Phase 0-P）

> 前置：Phase 0.1–0.5 已完成，`outline.md` 与 `state.json` 已就位。

### Step 0: Verify Parameters & Format Dependency Probes
不重复收集已有参数。仅对实际导入格式执行依赖探测，缺失即 **HALT** 询问安装：
- `.docx`：`python3 -c "import docx"` 失败则提示 `python3 -m pip install python-docx` 并复测，或请用户另存为 `.md`。
- `.pdf`：按优先级探测 `pdfplumber` > `pypdf` > `pdftotext`；全缺则 HALT 给安装选项，安装后必须复测。

### Step 1: Accept Draft（统一抽取）
```bash
python3 scripts/extract_headings.py --source '[FILE]' \
  --text-out tmp/draft_import.md --out tmp/heading_manifest.json
```
抽取后做长度体检：文件缺失或 `<200` 字符（疑似扫描版 PDF）或 `<2000` 字符均 **HALT** 与用户确认，通过后才进 Step 2。

### Step 2: Atomic Split + Two-Layer Reverse Verification
1. **路径判定**（读 `tmp/heading_manifest.json`）：`headings` 非空且无 `confidence=="low"` → 有标题路（机械切）；否则 → 无标题路（按 `references/split_subagent_prompt.md` 派拆分子代理按语义边界原样抄写落盘，内嵌《数据与指令隔离声明》）。
2. **有标题路机械切片**：
   ```bash
   python3 scripts/split_headings.py --text tmp/draft_import.md --headings tmp/heading_manifest.json \
     --atoms-dir drafts --naming 'section_{major}_{minor}.md' --split-to-level 2 \
     --manifest-out tmp/split_manifest.json
   ```
   （自动承接 `section_00_frontmatter.md` / `section_00b_abstract.md` / `section_zz_backmatter.md`。）
3. **Layer 1 机械比对（必跑）**：
   ```bash
   python3 scripts/split_audit.py --text tmp/draft_import.md --headings tmp/heading_manifest.json \
     --manifest tmp/split_manifest.json --atoms-glob 'drafts/section_*.md' \
     --split-to-level 2 --root . --report tmp/split_audit_report.json
   ```
   exit 非 0 必须回退重拆（最多 2 轮，仍败交用户），禁手改蒙混。
4. **Layer 2 LLM 边界核验（恒跑）**：组装 `tmp/split_verify_ctx.md`（标题树 + 各 atom 首尾锚定行，不倾倒全文），用 `delegate_review.py pack/verify --checklist "[DOD_CHECKLIST]" --gate split_boundary` 核验；`[WRONG]` 重切，`[UNCERTAIN]` 判 fail 交用户。
5. **用户确认门（HALT）**：展示拆分表与两层核验结果，待用户明确确认后再更新 `outline.md`（保留数字节号前缀）。

### Step 3–4: Diagnosis Report & User Priority Assignment（Hard Block）
对每节运行 `word_counter.py --file drafts/section_XX_XX.md`、统计每 500 词引用密度与反 AI 命中，按 `keep`（EN≥500w/CN≥1500字 且 ≥2 refs/500w 且 0 AI-flag）/ `polish` / `rewrite` / `missing` 输出诊断表。**Hard Block**：等用户为每节明确指定标签后方可进入 Step 5。

### Step 5: Citation Import
识别 `[N]` 或作者年份制（后者需先转 `[N]` 并建映射），提取参考列表至 `tmp/existing_refs.json`（**保留原 `[N]` 为整数 `global_id`，绝不重排**），写入 `data/literature_index.json`（含 `related_sections: []`, `verified: false`），并跑 `citation_guard.py --index data/literature_index.json --log data/citation_guard_report.json`；若无参考表则设 `citations_imported: false`。Zotero 模式按需用 `--find-root-title` / `--init` 建树，不建假 imported 集合。执行 Git Checkpoint（`[review] Phase 0-P: citations imported`）。

### Step 6: Initialize State & Route to Phase 3
写入 `state.json`（`mode: "polish"`, `phase: 3`, `completed_sections: [<keep>]`, `pending_sections: {rewrite, polish, missing}`, `zotero_root_key`, `citations_imported`）并执行 Git Checkpoint（`[review] Phase 0-P: polish mode initialized`），进入 `docs/phase_3_writing.md`。
