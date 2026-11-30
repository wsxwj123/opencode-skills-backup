---
name: reviewer-response-sci
version: 2.30.0
description: 用于 SCI 审稿意见的逐条回复，适用于期刊大修或小修阶段。技能将审稿信拆解为原子化意见清单，逐条撰写回复，产出 HTML 格式回复包、可选正式 Word 回复信及主稿修改计划（manuscript_edit_plan.md），但不直接修改主稿正文。证据不足处统一标记待补，不予杜撰。触发词：审稿意见回复、回复审稿人、回复reviewer、response letter、回复信、rebuttal、逐条回复、Response to Reviewer、revise and resubmit、R&R、reviewer comments。路由说明：本技能仅产出回复包而不修改主稿，若需同时修改主稿并输出修订稿 docx，应使用 revise-sci；本技能针对已收到的审稿意见撰写回复，模拟生成审稿意见应使用 reviewer-simulator。
---

# Reviewer Response SCI

## 开场监工卡（每次启动必须原样打印给用户）
> 本技能仅产出回复信，不修改主稿正文，以下事项须用户自行把控。启动时须将下列提示原样输出给用户：
> 1. **一段多诉求最易遗漏**：审稿人一段话中常包含多个独立要求。拆解完成后 AI 会输出意见清单，须对照审稿原信逐条核对，确认每个要求均已单独成条，未被合并或遗漏。
> 2. **主稿须用户自行在 Word 中修改**：本技能不修改主稿。须依照 `manuscript_edit_plan.md` 在 Word 中手动修改正文，完成后回头核对回复信中的**行号、引文、逐字片段**与最终稿件是否一致。
> 3. **承诺必须兑现**：AI 在回复中每写一句"已添加/已修改/已补充"，改稿清单中须有对应落点。AI 会生成一张回复与改稿的对照表，用于识别"回复中承诺但稿件中未落实"的条目。
> 4. **缺失数据仅标记、不杜撰**：证据不足处 AI 一律标注 `Not provided by user`，此为待补项而非已完成项。交付前须逐个补齐，或确认可以留空。

**【Python 解释器探测（启动前置，一次探测全程沿用）】** 先执行 `python3 --version`；若正常输出版本号则全程用 `python3`；若报未找到、无输出或 Windows 弹出应用商店（命中 0 字节 `python3.exe` 占位程序）则改试 `python --version` 并全程沿用 `python`；两者均不可用则停下请用户先装 Python。

## 跨会话接续（每次开局前置）
切换会话或隔日续写时，**须先执行接续命令重建上下文并等待用户确认**，不得凭记忆直接续写：
```bash
python "<技能>/scripts/session_journal.py" resume --root <project_root>
```
用户中途提出新要求或变更决定时，立即追加日志：
```bash
python "<技能>/scripts/session_journal.py" log --root <project_root> --note "<用户原话>"
```
（两命令的绝对路径由 `env_preflight.py` 输出为 `RESUME_CMD` / `LOG_CMD`。）

## 输入、保存位置与交付契约
- **必需输入**：`comments_docx_path`（审稿意见）、`manuscript_docx_path`（论文正文）、`project_root`（输出根目录）、`output_html_path`（最终 HTML 路径）；**可选**：`si_docx_path`（补充材料）、`output_docx_path`（正式 Word 回复信）。
- **保存路径与环境预检**：执行前先与用户确认保存目录（未指定时在当前目录新建 `projects/<task_name_or_date>/`），随后运行软门禁：
  ```bash
  python3 scripts/env_preflight.py <project_root> --cli esearch --py docx
  ```
  `BLOCKED` 停并引导升级 Python；`ASK` 逐项问用户是否安装缺失工具；`OK` 继续。
- **项目原子布局**：`project_state.json`、`index.json`、`citation_registry.json`、`manuscript_edit_plan.md`、`units/000_email.json`、`units/*.json`（每条意见一文件，遵循 `references/atomic-unit-schema.json`）、`manuscript_units/*.json`、`si_units/*.json`。
- **交付边界与收口提醒**：
  - **主交付 = 单文件分层 HTML**（由 `build_full_package.py::render_html()` 硬编码生成，AI 无需手写 HTML；UI 细则见 `references/output-template.md`）+ **`manuscript_edit_plan.md`**；可选经 `scripts/render_docx.py` 导出期刊投稿用 Word 回复信 `Response_to_Reviewers.docx`（默认**隐藏** `[Push back]`/`[Partial]` 等内部策略标签，仅显式传 `--internal-draft` 时显示供内部审阅）。
  - 本技能**不修改主稿**、不生成 Word track-changes 修订稿；交付时必须提醒用户在 Word 改完主稿后回头校准回复信里的定位锚点与引用片段。

## 核心规则与写作纪律
1. **真实性与边界**：严禁虚构实验、统计数据、图表或文献；证据缺失统一标 `Not provided by user`，无法匹配段落时设 `atomic_location.confidence = "low"` 并标 `status.excerpt_state = "needs_manual_revision"`，绝不编造定位。两类待定项默认由门禁拦截，**仅经用户明确确认留待后续补齐或手改后**，方可置 `status.user_confirmed_deferred: true` 或 `status.user_confirmed_manual: true` 解锁放行。
2. **定位用稳定锚点**：`response_en` 指路用「章节名 + 小节 + 原文关键短句」（如 `in the Methods, the paragraph beginning 'Cells were cultured...'`），不写易漂移的硬行号或整段复制。
3. **文献检索（串行、间隔 ≥1s）**：生命医学首选 PubMed CLI（`~/edirect/esearch`/`efetch`，带 `< /dev/null`；Windows 走 WSL 或改走 MCP），CS/AI/工程首选 paper-search MCP；主路无结果互为回退。**严禁** `tavily` / `websearch` / `openalex`（pyalex）及并行检索。
4. **纯反驳合法态（`scripts/rebuttal_rules.py` 单一真源）**：仅当 `content.strategy` 精确命中封闭反驳集合（`Push back` / `Acknowledge` / `Respectfully disagree with evidence` / `Respectfully disagree` / `Rebuttal` / `No change`，大小写/空白规范化，**排除复合策略**）且 `revised_excerpt_en`/`zh` **双侧对称**为无修改词（`无`/`none`/`n/a`/`no change`/`not applicable`/`无需修改`/`无修改`）时，`final_content_gate.py` 豁免空 `modification_actions: []`，`strict_gate.py` 豁免空/null `manuscript_unit_id` 与 `manuscript_sentence_index`。单侧无修改或非反驳/复合策略填无修改词一律 FAIL。
5. **AI 风格与去 AI 标点控制（唯一真源）**：
   - **🔴 硬门禁（`risk_check.py` 命中即 FAIL 阻断）**：禁破折号（`—`/`——`/em-dash，连字符与数值 en-dash 除外）；禁 scare quotes（普通词/自造词加引号；豁免首次术语定义、逐字短引审稿人原话、HTML/代码属性引号）；禁装饰性解释冒号（`"Main revision: we added..."`；豁免比例 `2:1`/时间/列表引导/标题/图号）；清 AI 套话（`it is important to note that`/`notably`/`importantly`、`we greatly/sincerely/deeply appreciate`/`this is an excellent suggestion`、`in order to`/`we would like to point out that`/`as the reviewer rightly noted`、连续 ≥3 条同模板开头）。**外交缓冲豁免（Push back / Partial）**：允许每条至多一句无副词缓冲（如 `We thank the reviewer for this valuable comment.`），其后紧跟实质回应（见 `references/decision-rules.md` B/C 段）。
   - **写作纪律**：禁比喻与连续 ≥3 句同框架排比。
   - **⚠️ 软提示（`risk_check.py` 仅 WARN，不机械剁句）**：英文单句倾向 ≤30 词、少用逗号挂 `-ing` 分词；中文单句倾向 ≤50 字、从句 ≤2 层。
6. **门禁修复纪律**：禁建临时 `fix_*.py` 补丁脚本；失败直接改对应 `units/*.json` 重跑，上限 **3 轮**，超限停下向用户列出未解 unit ID。
7. **特殊边界**：无意见审稿人仅出致谢邮件；审稿人意见矛盾时在双方 `notes_core_zh` 与 `manuscript_edit_plan.md` 标 `[CONFLICTING ADVICE]` 并据实说明取舍；非英文意见先译英文存 `reviewer_comment_en` 再从原语言直译中文并注 `source_language`；无标准章节标题时按段落拆为 `paragraph_block`；≥5 条意见命中同段时按 `Editor > R1 > R2 > R3` 合并并标 `[INTRA-PARAGRAPH CONFLICT]`。

## 五阶段主线与四硬检查点

> **自动化模型**：`scripts/build_full_package.py` 一次性完成拆解、正文/SI 原子化、骨架生成与 HTML 渲染；AI 只需在 **4 个高价值人工检查点（CP-1 至 CP-4）** 停下确认，**不再设置机械的原子化停顿**。

### Stage 1：审稿信解析与逐条核对（CP-1）
1. 解析 `comments_docx_path`：`split_reviewer_blocks` 将 **Editor 意见块**（`Editor:` / `Editorial Comments` / `编辑意见` 等）识别为独立顶层 `reviewer="Editor"` 节点，排在所有 `Reviewer #N` 之前，绝不并入任意审稿人；无编号多诉求块按确定性规则拆分（详见 `references/round22-identity-protocol.md`）。若 `.docx` 损坏无法解析，立即中止并报告精确错误。
2. **【CP-1 硬检查点】** 输出解析汇总表（顶层节点数、各节点 Major/Minor/General 条数、每条前 20 词），并主动提示用户：**对照原始审稿信逐段核对是否有一段多诉求被合并或遗漏**，问 `Comment parsing complete. Does this match the reviewer letter? (yes / abort / correct:N)`。未确认不进入 Stage 2。

### Stage 2：回复策略规划与新增文献验真（CP-2）
1. 构建策略表（列：`Reviewer | # | Section | Strategy | Rationale | Data Needed`），策略取四大核心姿态之一：`Accept` / `Partial` / `Push back` / `Acknowledge`（每条 `Push back` 至少绑定一条具体证据）。
2. **撰稿前按场景加载 `references/decision-rules.md` 对应规则**：
   - **C/D 段**：Push back/Partial 外交措辞 craft（先认后限定、部分让步、reframe）；跨审稿人重复意见指定一条作 canonical，其余填 `content.cross_ref` 交叉指引不重复展开；
   - **F 段（过度补实验代偿决策树）**：面对不可行长周期实验/队列，按「公开数据库代偿 → 统计效能与敏感性分析 → 伦理与方法学范围限定」三级顺序拟定抗辩方案；
   - **G 段（审稿人误读应对范式）**：采用「温和指路 + 稳定锚点 + 强化突出度修改」三段式，不卑不亢；
   - **H 段（EndNote/Zotero 动态编号兼容）**：回复信优先使用 `[Author et al., Year, DOI:...; citation_registry Ref #N]` 双标，并在 `manuscript_edit_plan.md` 与 `notes_support_zh` 提示作者在 Word 插件插入新文献、勿手改序号（`citation_ref_tracker.py` 已原生识别 `[N]`、`Ref #N` 与 `DOI:`）。
3. **【CP-2 硬检查点】** 展示策略表并问 `Strategy plan ready. Approve? (yes / adjust:R1.2 → Accept / abort)`。确认后将策略写入各 `units/*.json` 的 `content.strategy`。
4. **新增引用两道硬核验**（凡 `Data Needed` 新增文献必做）：
   - 建 `project_root/citation_registry.json`（记录 `original_ref_count` 与自 `original_ref_count + 1` 顺延的 `entries[]`，含 `ref_number`、`title`、`doi`/`pmid`、`source_provider`、`source_id`）；
   - **真实性**：`python3 scripts/citation_guard.py --project-root <root> --fail-on-unverified`（严禁加 `--offline` 冒充交付核验；撤稿或验不过一律删换）；
   - **支撑度**：基于检索到的真实摘要写 `project_root/claim_evidence.json`，运行 `python3 scripts/citation_claim_check.py --root <root>`（自动复用 `ref_evidence_cache.json`；承重论点句 `contradict`/`unknown` 或缺摘要直接 exit 2 fail-closed，须逐条 `user_confirmed=true`）。

### Stage 3：原子骨架构建、逐条撰稿与承诺审查（CP-3）
1. 运行 `scripts/build_full_package.py`（或首轮带 `--allow-placeholder` 的 `run_pipeline.py`）一次性生成 `manuscript_units/`、`si_units/`、`units/*.json`、`index.json`、`project_state.json`（顶层写入 `incoming_email_sha256`）与 `manuscript_edit_plan.md` 骨架。
2. 修改 `units/*.json` 前先建快照：`python3 scripts/state_manager.py snapshot --project-root <root>`（改坏随时 `rollback`）。
3. **必须覆写 `units/000_email.json`**：将 `content.response_en` 改写为作者发给编辑的英文总回复邮件（含开场致谢、按审稿人逐条摘要、礼貌结语，无中文）；未覆写（仍为编辑来信原文或占位符）将在 `render_docx.py` 导出时被 fail-closed 拦截。
4. **逐条填写 comment unit**（按 reviewer → major → minor → general 排序；>15 条时每批 ≤10 条分批落盘；核对 `references/atomic-unit-schema.json`）：
   - `reviewer_comment_zh`（直译不意译）、`reviewer_intent_zh`（≤3 句中文意图摘要）；
   - `response_en`（≥3 句且 ≤300 词，严格执行 AI 风格控制与 `decision-rules.md`）、`response_zh`（信息等价、自然中文）；
   - `revised_excerpt_en` / `revised_excerpt_zh`（与 `original_excerpt_en` 有实质差异；仅精确纯反驳无需改文时双侧对称填 `无`/`none` 等无修改词）；
   - `modification_actions`（含 `action_type`/`target`/`reason`；精确纯反驳无修改允许 `[]`）、`notes_core_zh`（🔴核心）、`notes_support_zh`（🟡辅助）；需改图/新图时按 `references/figure-prompt-template.md` 填 `figure_prompt`。
   - **Mini-Gate 自查**：抽查前 3 个 comment unit 确认无占位符与原文照抄。
5. **【CP-3 硬检查点 — 质量与承诺审查】**
   - 逐条展示 `unit_id | reviewer | section` + 审稿意见摘要 + **完整 `response_en` 全文（禁止截断）** + 修订状态，并高亮 `needs_manual_revision` / `confidence=low` 条目；
   - 生成并原样贴出承诺↔落点对照表：
     ```bash
     python3 scripts/consistency_check.py --project-root <root> --emit-table <root>/commitment_landing_table.md
     ```
     🔴 实质新增承诺无落点必须当场补落点或改回复；问 `Response content ready for rendering. Review OK? (yes / fix:unit_id / abort)`。
6. 确认后回填改稿清单：`python3 scripts/state_manager.py aggregate-edit-plan --project-root <root>`（须 `still PENDING: 0` 且 exit 0）。

### Stage 4：全量硬门禁与交付物渲染
1. 运行一键管道（去掉 `--allow-placeholder`；如需同步导出 Word 回复信则加 `--output-docx`，内部审阅加 `--internal-draft`，正式投稿不加）：
   ```bash
   python3 scripts/run_pipeline.py \
     --comments <comments.docx> --manuscript <manuscript.docx> [--si <si.docx>] \
     --project-root <root> --output-html <root>/reviewer_response.html \
     [--output-docx <root>/Response_to_Reviewers.docx] [--internal-draft]
   ```
   管道自动串行执行 `preflight` → `build` → `strict_gate` → `final_content_gate` → `consistency_check` → `final_consistency_report` → `render_html` → `html_format_check` → `risk_check` → `citation_guard` → `citation_ref_tracker` → `state_sync`（及可选 `render_docx`）。
   - 注意：`citation_guard` 与 `citation_ref_tracker` 在管道内为 advisory/WARN 级，须按 Stage 2 与 Stage 5 单独确认 `--fail-on-unverified` / `--fail-on-undefined`。
2. 运行字符级硬门禁（DoD RR16，仅扫作者写的 `response_en`/`response_zh`）：
   ```bash
   python3 scripts/proofread_response.py --project-root <root>
   ```

### Stage 5：独立盲检与最终放行（CP-4）
> 🔴 **出具前置闸口**：主 agent 严禁自评 DoD 与承诺↔落点一致性；`delegate_review.py verify` 必须 exit 0（覆盖 `references/dod_checklist.json` 唯一真源 16 项 **RR1–RR16**），否则不得声明完成。

1. 生成盲检任务包（**必带 `--comments`** 嵌入审稿原信，防止漏回与塌缩）：
   ```bash
   python3 scripts/delegate_review.py pack \
     --checklist references/dod_checklist.json --gate response-dod \
     --files <root>/units/*.json --comments <comments_docx_path>
   ```
   （Windows 非 bash 终端需显式列出 `units/` 下各 json 文件。）
2. 派独立上下文 subagent（Claude Code 用 `academic-blind-reviewer`，不传写作上下文）按任务包返回裁决 JSON。若环境无法派生独立 subagent，严禁自问自答冒充盲检，须明示降级并请用户亲自复核逐条覆盖与承诺落点。
3. 校验返回：`python3 scripts/delegate_review.py verify --checklist references/dod_checklist.json --gate response-dod --return <return.json>`（任一缺项/fail/无证据即 fail-closed）。
4. **【CP-4 硬检查点 — 摆结论再交付】** `verify` exit 0 后，向用户逐项呈报 RR1–RR16 结论、关键证据一句话及承诺↔落点对照表，停下问：`盲检已过，上面是逐项结论，确认出具回复信吗？(yes / 看某项证据 / 改某条)`，待确认后再交付并附上主稿手改后回校提醒。

## 局部重渲（Re-Render Workflow）
手工修改单个 `units/*.json` 后无需重建全包：保持 `index.json` 不变 → 运行 `scripts/render_from_atomic_json.py` 重渲 HTML → `scripts/state_manager.py sync --project-root <root>` → 必跑 `scripts/final_content_gate.py` 与 `scripts/html_format_check.py`（若导出 Word 则重跑 `scripts/render_docx.py`）。

## 常用脚本速查
- `scripts/run_pipeline.py`：全链路总入口（支持 `--resume`、`--allow-placeholder`、`--output-docx`、`--internal-draft`、`--fail-on-conflict`、`--fail-on-gap`）。
- `scripts/render_docx.py`：独立导出 `Response_to_Reviewers.docx`（默认隐藏内部策略标签并校验 `000_email.json` 已覆写；内部草稿可加 `--internal-draft` / `--allow-undrafted-email`）。
- `scripts/rebuttal_rules.py`：纯反驳策略与无修改词封闭白名单（供 `final_content_gate.py` / `strict_gate.py` / `render_docx.py` 共用）。
- `scripts/citation_ref_tracker.py`：交叉核验 `[N]`、`Ref #N` 与 `DOI:` 引文编号与登记表一致性（支持 `--fail-on-undefined` / `--fail-on-gap`）。
- `scripts/citation_guard.py` / `scripts/citation_claim_check.py`：新增文献真实性、撤稿与摘要支撑度核验。
- `scripts/state_manager.py`：`snapshot` / `rollback` / `sync` / `show` / `aggregate-edit-plan`。

## References（按需加载）
- `references/decision-rules.md`：回复姿态、外交措辞、跨审稿人去重（A–E）及代偿抗辩/误读应对/文献软件兼容（F–H）。
- `references/atomic-unit-schema.json`：单元 JSON 结构定义。
- `references/atomic-workflow.md`：原子化构建与增量重渲流程说明。
- `references/output-template.md`：分层 HTML 交付与 UI 验收对照细则。
- `references/figure-prompt-template.md`：改图/新图结构化提示词模板。
- `references/round22-identity-protocol.md`：round22 评论指纹、raw/semantic 源绑定、零写盘冲突恢复、resume v2 与 `incoming_email_sha256` 协议。
- `references/consistency-rules.json`：`consistency_check.py` 默认加载的一致性规则集（gate 自动读取）。
- `references/dod_checklist.json`：DoD 16 项（RR1–RR16）机器可读唯一真源。

## 流程跳步的用户干预方法
发现 AI 遗漏审稿意见、承诺未落实或以摘要替代完整内容时，可将以下指令直接发送给 AI：
- 「Reviewer X 那段我看像有 3 个问题，你只拆了 1 条，重新拆」
- 「把你在回复里承诺的所有动作列出来，逐个告诉我在改稿清单哪一行落地了」
- 「这条回复我只想看它到底答没答审稿人的问题，把 response 全文贴我，别给摘要」
