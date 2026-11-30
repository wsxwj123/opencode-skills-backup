# Phase 0: Setup & Polish Mode Import

**Principle:** Complete ALL checks once before any other work. Prevent mid-task failures.

## Part A: Shared Setup（0.1–0.5）

### 0.1 Collect Parameters
一次性询问全部参数（附默认值，用户可静默接受）：标题（项目目录名）、目录（默认 `.`）、目标刊、语言（English/Chinese；中文提示初稿后补 CNKI/万方）、学科（默认 Medical/Biomedical）、**Review type**（默认 `narrative`，可选 `critical`/`scoping`[PCC]/`systematic`[读 `references/systematic_review_methodology.md`，叠加 PICO/PECO、PRISMA `state_manager.py set-screening-counts`/`get-screening-counts`、RoB 2/ROBINS-I、GRADE]/`why-how-what`[读 `references/why_how_what_mode.md`]）、字数软目标（EN 7k–10k / CN 15k–20k）、引用软目标（生医 120–200 / CS 60–120）、文献管理器（默认 Zotero，可选 None/EndNote）、子代理模型。

### 0.2 Full Environment Check
按 `references/ops_and_scripts.md` §1 执行 10 步检测并记入 `outline.md`（`os`/`git_available`/`pubmed_proxy`/`search_fallback`）。阻断项：Python < 3.7、缺 `curl`、Zotero 模式缺 Zotero/`pyzotero`、缺必需脚本、或 PubMed CLI 与 paper-search MCP 双缺（HALT，禁退回 websearch/tavily）。缺 `git` 询问是否安装（无 git 无回退）；缺 `python-docx` 在 Polish 读 `.docx` 时阻断。

### 0.3 Zotero First-Time Setup（Zotero mode only）
凭据存 `~/.config/academic-skills/zotero.json`（chmod 600，详见 `references/ops_and_scripts.md` §2）：
```bash
python3 scripts/zotero_manager.py save-credentials --lib-id <NUMBER> --api-key <KEY>
python3 scripts/zotero_manager.py --status
```

### 0.4 Subagent Model Detection
列客户端可用模型 → 用户确认 → 写入 `outline.md` `subagent_model:`。

### 0.5 Initialize Project Files
```bash
python3 "[SKILL_DIR]/scripts/init_project.py" --title "[review title]" --base "[PROJECT_BASE]" --skill-dir "[SKILL_DIR]"
```
建目录、镜像全部活跃脚本（含 `citation_remapper.py`、`section_gate.py`）、写 `state.json`/`outline.md`、`git init` 并自装门禁 hook；记录 `DOD_CHECKLIST`/`SIGNOFF_CMD`/`RESUME_CMD`/`CITATION_CHECK_CMD` 后 `cd "[PROJECT_BASE]/[TITLE]"`。Write Mode → `docs/phase_1_scoping_and_outline.md`；Polish Mode → Part B。

---

## Part B: Polish Mode Import & Diagnosis（Phase 0-P）

- **Step 0 依赖探测**：不重复收参数；仅测实际格式依赖，缺失即 **HALT**（`.docx` 测 `import docx`；`.pdf` 按 `pdfplumber` > `pypdf` > `pdftotext` 探测，装后必须复测）。
- **Step 1 统一抽取与初始化索引**：
  ```bash
  python3 scripts/extract_headings.py --source '[FILE]' --text-out tmp/draft_import.md --out tmp/heading_manifest.json
  python3 scripts/state_manager.py init-index
  ```
  长度体检：文件缺失、`<200` 字符（疑似扫描件）或 `<2000` 字符均 **HALT** 核实；`init-index` 确保即使导入草稿未附参考文献表，`data/literature_index.json` 与 `data/synthesis_matrix.json` 也已初始化为合法 JSON（防 `section_gate.py` 缺索引 exit 2）。
- **Step 2 原子拆分与双层核验**：
  1. 读 `tmp/heading_manifest.json`：`headings` 非空且无 `low` 置信度走有标题路，否则按 `references/split_subagent_prompt.md` 派拆分子代理（内嵌《数据与指令隔离声明》）。
  2. 有标题路机械切：
     ```bash
     python3 scripts/split_headings.py --text tmp/draft_import.md --headings tmp/heading_manifest.json \
       --atoms-dir drafts --naming 'section_{major}_{minor}.md' --split-to-level 2 --manifest-out tmp/split_manifest.json
     ```
  3. **Layer 1 必跑**：`python3 scripts/split_audit.py --text tmp/draft_import.md --headings tmp/heading_manifest.json --manifest tmp/split_manifest.json --atoms-glob 'drafts/section_*.md' --split-to-level 2 --root . --report tmp/split_audit_report.json`（exit≠0 回退重拆，最多 2 轮，禁手改蒙混）。
  4. **Layer 2 恒跑**：拼 `tmp/split_verify_ctx.md`（标题树 + 各 atom 首尾行），跑 `delegate_review.py pack/verify --checklist "[DOD_CHECKLIST]" --gate split_boundary`（`[WRONG]` 重切，`[UNCERTAIN]` 判 fail 交用户）。
  5. **HALT 确认与结构签字**：展示拆分表与核验结果，待用户明确确认后更新 `outline.md`（保留数字节号前缀），并执行结构签字落锁：`python3 scripts/structure_signoff_gate.py confirm --root . --note "polish-mode split confirmed"`（未经用户确认严禁运行）。
- **Step 3–4 诊断与优先级（Hard Block）**：逐节跑 `word_counter.py`、统计引用/500词与 AI 命中，归类 `keep`/`polish`/`rewrite`/`missing`，**须等用户为每节指定明确标签**。
- **Step 5 引文导入**：识别 `[N]` 或作者年份（先转 `[N]`），写 `tmp/existing_refs.json`（**保留原 `[N]` 为 `global_id`，不重排**）并入 `data/literature_index.json`，跑 `citation_guard.py`；无参考表则记 `citations_imported: false`。Zotero 用 `--find-root-title`/`--init` 建树。Git Checkpoint（`[review] Phase 0-P: citations imported`）。
- **Step 6 初始化状态**：写 `state.json`（`mode:"polish"`, `phase:3`, `completed_sections`, `keep_sections`, `section_status`, `pending_sections:{rewrite,polish,missing}`, `zotero_root_key`, `citations_imported`），Checkpoint（`[review] Phase 0-P: polish mode initialized`），进入 `docs/phase_3_writing.md`。
