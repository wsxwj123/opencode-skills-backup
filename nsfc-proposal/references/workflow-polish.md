# Polish Mode 全流程与统一评审体系（单一真源）

> 本文件合并原 Polish Mode 流程、执行清单与自审评审模块。润色不仅限于语言微调，而是按评审专家标准对实验设计、科学假说、跨节一致性、写作风格与篇幅进行全量诊断后再逐节修订。

---

## 一、六步执行主线

```text
Step 0  导入整稿 → extract_headings 抽标题真值 → 机械原子化拆分（两路 + Layer 1/2 核验 + 归属终端确认 + 结构签字）
Step 1  生成严格评审报告（data/polish_review_report.md + data/diagnosis_report.json）
Step 2  与用户议定逐节优先级（rewrite / polish / keep，硬阻断，未确认不进 Step 3）
Step 3  按「学术设计 → 一致性 → 写作风格 → 格式篇幅」逐节修订
Step 4  跨节一致性修复与全文复审（diagnosis_engine full-review + consistency_mapper validate + word_counter page-estimate --detailed）
Step 5  合并输出（section_merger.py merge / merge-docx）
```

---

## 二、Step 0：导入与机械原子化拆分

### 2.1 接收草稿与旧版 `.doc` 转换

支持 `.md` / `.docx` / `.txt` / 直接粘贴文本。旧版 `.doc` 不能直接导入，须先转为 `.docx`；不要用 macOS 自带的 `textutil`，它对旧 Mac 编码的 `.doc` 会转出乱码。改用 LibreOffice（或在 Word 中另存为 `.docx`），`--outdir` 必须使用新建的空目录以免覆盖同名文件：

```bash
soffice --headless --convert-to docx --outdir <新建空目录> <文件.doc>
```

转完先抽查开头几行中文是否正常，出现乱码立即停下说明。

### 2.2 抽取标题真值（`extract_headings.py`）

```bash
python3 scripts/extract_headings.py --source '<整稿路径>' \
  --text-out tmp/draft_import.md --out tmp/heading_manifest.json
```

- `.md`/`.txt` 识别 `#` 标题；`.docx` 走 `styles.xml` 反查 Word 标题样式；`.pdf` 或无样式 `.docx` 输出 `headings: []` 触发无标题路。
- 抽后校验：`tmp/draft_import.md` 不存在或 `<200 字` 立即 HALT（疑似扫描件或漏页）。

### 2.3 路径判定与两路切分

读取 `tmp/heading_manifest.json`：`trusted = (headings 非空 且 无 low-confidence 项)`。

- **有标题路（`trusted == true`）**：
  ```bash
  python3 scripts/split_headings.py --text tmp/draft_import.md --headings tmp/heading_manifest.json \
    --atoms-dir sections --naming 'section_{major}_{标题简称}.md' \
    --split-to-level <最小标题层级> --manifest-out tmp/split_manifest.json
  ```
  国自然 P2 新结构下，若原稿研究目标段无编号，需将其原子文件重命名为带 `2.0` 的文件名（如 `section_2_2.0研究目标.md`）并同步更新 `tmp/split_manifest.json` 的 `file`/`id`，再重跑 `split_audit.py` 确认 exit 0（此改名须在归属确认之前完成）。
- **无标题路（headless：`.pdf` / 无样式 `.docx` / 纯 `.txt`）**：子代理只认标题、不抄正文：
  1. 编行号：`python3 scripts/heading_locate.py lines --text tmp/draft_import.md --out tmp/draft_lines.txt`
  2. 派认标题子代理（角色 prompt `references/headless_heading_prompt.md`）读 `tmp/draft_lines.txt` 写出 `tmp/llm_headings.json`（每项含 `line`/`text`/`level`）。
  3. 定位核对：`python3 scripts/heading_locate.py locate --text tmp/draft_import.md --headings-in tmp/llm_headings.json --out tmp/heading_manifest.json`（exit 1 将 `errors` 原样交回子代理重做，最多 2 次；exit 0 取输出的 `split_to_level`）。
  4. 按文档顺序号切分（无需研究目标改名）：
     ```bash
     python3 scripts/split_headings.py --text tmp/draft_import.md --headings tmp/heading_manifest.json \
       --atoms-dir sections --naming 'section_{n:02d}_{标题简称}.md' \
       --split-to-level <split_to_level> --manifest-out tmp/split_manifest.json
     ```

### 2.4 Layer 1 确定性核验与 Layer 2 边界盲检（两路恒跑）

1. **Layer 1a 拆分审计**：
   ```bash
   python3 scripts/split_audit.py --text tmp/draft_import.md --headings tmp/heading_manifest.json \
     --manifest tmp/split_manifest.json --atoms-glob 'sections/*.md' \
     --split-to-level <N> --root . --report tmp/split_audit_report.json
   ```
   exit 0 方可继续；exit 1（漏/造/串/漂移）必须回退重拆，禁止手工改文件蒙混。无标题路清单不含图注项，若稿内有图注则 `split_audit.py` 可能输出 `figure_parity` 提示，该提示不影响退出码，也不必为此停下。
2. **Layer 1b 逐字节拼接核对**：
   ```bash
   python3 scripts/split_concat_check.py --text tmp/draft_import.md --manifest tmp/split_manifest.json --root .
   ```
   exit 0 方可进入 Layer 2；exit 1（`BYTES_DIFFER`/`LENGTH_DIFFER`/`ATOM_MISSING`/`STRAY_FILE`）停下说明，不手改。
3. **Layer 2 边界盲检（`split_boundary`）**：将 `tmp/split_verify_ctx.md`（标题树 + 各 atom 锚定行，不含全文正文）经 `delegate_review.py` 交独立子代理核验。`[OK]`→pass 前进，`[WRONG]`→回退重切，`[UNCERTAIN]`→fail 交用户裁决。

### 2.5 用户确认拆分表、小文件归属与结构签字

1. **编写归属草稿 `tmp/parts_draft.json`**：键为小文件名（不含 `sections/`），值取 `P1` / `P2` / `P3` / `P4` / `其他`。默认归类：P1（立项依据/研究意义/国内外现状/研究假说）、P2（研究内容/研究目标/研究方案/技术路线/特色与创新/关键科学问题/年度计划/预期成果）、P3（研究基础/工作条件/正在承担/已完成项目）、P4（其他需要说明的情况）、其他（首段/参考文献/跨部分容器标题）。
2. **生成拆分表**：
   ```bash
   python3 scripts/section_parts.py table --manifest tmp/split_manifest.json \
     --draft tmp/parts_draft.json --out tmp/split_table.md --root .
   ```
   将 `tmp/split_table.md` 展示给用户并逐条解释提示列（容器、前后同属他组、疑似正文句等）。
3. **用户在本人终端运行 `confirm`（AI 严禁代跑，非终端退出码 3）**：把绝对路径填入后交给用户运行：
   ```bash
   python3 "<技能目录绝对路径>/scripts/section_parts.py" confirm \
     --manifest "<项目根绝对路径>/tmp/split_manifest.json" \
     --draft "<项目根绝对路径>/tmp/parts_draft.json" --root "<项目根绝对路径>"
   ```
   逐组核对（输入 `序号 归属` 修改，如 `7 P2`），汇总输入 `确认` 落盘 `<项目根>/section_parts.json`（查看状态用 `section_parts.py show --sections-dir sections`）。重拆或回滚后须重新确认归属。
4. **结构签字解锁逐节修订**：归属确认完成后，由用户授意运行 `python3 scripts/structure_signoff_gate.py confirm --root . --note "<确认要点>"` 解锁后续 Write/Edit。拆分脚本经 Bash 写盘不触发 signoff hook，但 Step 3 逐节改写受其硬拦截。
5. **拆分后初始化**：建立 `proposal_profile.json`（`mode: "polish"`）、`data/consistency_map.json`、`data/literature_index.json` 并落首份快照。国自然 P2 子结构参照 `references/workflow-write.md` 的 P2 子结构真源；旧结构在写稿件不强制迁移，由用户决定是否迁移。

---

## 三、Step 1 ~ Step 5：诊断、协商、逐节修订与终审

1. **Step 1 生成严格评审报告**：运行 `diagnosis_engine.py polish-review` 产出 `data/polish_review_report.md` 与 `data/diagnosis_report.json`（若脚本失败则输出覆盖一致性/引文/写作风格/格式篇幅的手工核查表）。
   - **放行范围说明**：写作风格评级对两类文件放行中文括号编号及分项行与年度计划行的第一个冒号，一类是文件名以 `P2` 开头的节，另一类是 `section_parts.json` 里经用户确认归属为 P2 或 P3 的小文件，两类取并集，只加放行不撤销。未经确认归属的 `section_` 原子暂不放行，需先完成归属确认或改写标点。项目符号与数字点列表在正文段落中均需修改。
2. **Step 2 议定优先级（硬阻断）**：向用户呈现逐节问题清单，明确每节采取 `rewrite` / `polish` / `keep` 策略；未获用户确认不得进入 Step 3。
3. **Step 3 逐节修订**：严格按「学术设计与假说 → 跨节一致性 → 写作风格与去 AI → 格式与篇幅」顺序逐节修改，每节修改后同步 `consistency_map.json` / `literature_index.json` / `context_memory.md` 并落检查点。
4. **Step 4 全局修复与全文复审**：跑 `diagnosis_engine.py full-review`、`consistency_mapper.py validate`、`humanizer_zh.py scan-all`、`word_counter.py check --root . --pages sections` 及 `word_counter.py page-estimate --detailed`、交叉引用候选抽取与终稿独立盲检（`p7-dod`）。
5. **Step 5 合并输出**：通过后运行 `section_merger.py merge`（按需 `merge-docx`）输出终稿。

---

## 四、统一评审维度体系与诚实化边界

### 4.1 十维评审体系（L1 节级自审 / L2 全文评审）

| 维度 | 名称 | 机制类型 | 核查重点 |
|---|---|---|---|
| D-01 | 科学意义与立项依据 | 仅统计（无等级） | P1 字数与引用条数；实质价值由专家或独立盲检判断 |
| D-02 | 创新性 | 仅统计（无等级） | 创新点条目数；实质新颖性与科学问题属性论证由盲检判断 |
| D-03 | 研究方案合理性 | 可机械评级 | V-03 / V-06 覆盖及核心/高风险方法 V-12 备选路线 |
| D-04 | 可行性 | 仅统计（无等级） | 可行性证据 F 条数与 V-07 合规；实质支撑度由盲检判断 |
| D-05 | 四维对应完整性 | 可机械评级 | V-01/02/03/05/06（支持 1:N 拓扑覆盖） |
| D-06 | 跨节逻辑一致性 | 可机械评级 | V-08 关键词追踪与 V-10 无孤立条目 |
| D-07 | 写作风格 | 可机械评级 | `humanizer_zh.py` 风格与节奏问题数 |
| D-08 | 格式规范 | 可机械评级 | 总页数上限（默认 30 页）与引文三向矩阵 |
| D-09 | 预算合理性 | 可机械评级 | B1–B3 文件齐全、V-09 追溯与 `budget_check.py` 求和 |
| D-10 | 摘要质量 | 可机械评级 | 中英文摘要字数上限（`word_counter.resolve_word_limit` 单一真源） |

### 4.2 诚实化边界与非国自然裁剪

- `diagnosis_engine.py` 对 **D-01 / D-02 / D-04 仅报统计信息、不评 A/B/C/D 等级**，不计入总评与门控；实质质量仅能由人类专家或独立盲检子代理裁定。
- 可机械判定维度（D-03 / D-05~D-10）：任意维度为 D → `blocked`（阻断）；>3 个维度为 C → `conditional`（建议整体修订）。
- **非国自然项目裁剪（`funding_scheme: "other"`）**：合法已确认的 `structure_profile.json` 将按封闭集（`SPA-REQUIRED` / `HRCK-V-RULES` / `HRCK-DIMS` / `SPA-JUSTIFY`）减免国自然专属检查，并在 `diagnosis_report.json` / Markdown 报告末尾「未执行的检查」及 `dod_project.py` 投影产物 `skipped_checks` 中如实留痕。
