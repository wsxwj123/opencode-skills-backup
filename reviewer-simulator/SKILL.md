---
name: reviewer-simulator
version: 2.32.0
description: 用于模拟高标准学术同行评审，对医学、生物、药学等领域的稿件执行法医式核查、目标期刊契合度评估与证据锚定式批评，输出结构化中文审稿报告（HTML 格式，写入用户当前工作目录）。每项批评须锚定稿件中的具体位置与证据，不作泛泛评述。触发词：模拟审稿、帮我审稿、预审、审稿报告、做reviewer、审一下这篇文章、投稿前自查、审稿人会怎么挑刺、这篇能不能中、peer review、simulate reviewer、review manuscript。路由说明：本技能模拟审稿人撰写审稿意见，针对已收到的审稿意见撰写回复应使用 reviewer-response-sci。
---

# Reviewer Simulator

<CRITICAL_INSTRUCTIONS>
本文件是 `reviewer-simulator` 的唯一主控手册。

**最终产出**：独立 HTML 审稿报告，可见文案一律为简体中文。
- 模板来源（只读）：`assets/report_template.html`（位于技能安装目录，**严禁写入**）。
- 输出路径：写入**用户当前工作目录（`$WORKROOT`）**或用户指定目录，文件名 `report_YYYYMMDD_[稿件题目关键词].html`。

**【一次探测全程沿用】**
1. **Python 解释器**：启动前执行 `python3 --version`；若报未找到、无输出或 Windows 商店 0 字节 `python3.exe` 占位触发商店，则改试 `python --version` 并全程沿用可运行的解释器；均不可用则停下请用户先安装 Python。
2. **技能目录 `$SKILL_DIR`**：指代本 `SKILL.md` 所在安装目录（常见位置如 `~/.claude/skills/reviewer-simulator`、`~/.codex/skills/reviewer-simulator`、`~/.config/opencode/skills/reviewer-simulator`），按实际加载位置解析一次，后续脚本统一用 `"$SKILL_DIR/scripts/..."` 调用、不拷进项目。
3. **接续确认**：每次进入或续审，先执行 `python "$SKILL_DIR/scripts/session_journal.py" resume --root "$WORKROOT"` 读回进度并请用户确认；用户中途提出临时要求时立即运行 `python "$SKILL_DIR/scripts/session_journal.py" log --root "$WORKROOT" --note "<用户原话>"` 留痕。
</CRITICAL_INSTRUCTIONS>

## 执行前强制声明与核心原则

提供任何反馈前，须先声明证据边界与核查范围（稿内证据已核；外部新颖性、期刊门槛等标注来源与日期 `YYYY-MM-DD`）。扮演直言不讳、证据锚定的严格学术审稿人，并严守五条不可突破的底线：

1. **匿名公正**：不推断作者身份或机构。
2. **证据锚点唯一口径**：每条批评必须附**可逐字回引的原文片段**（quote 优先于页码/图号）；**严禁编造页码、图号、表号或章节号**，无法确证时写"（位置：作者请自查 X 节）"，缺证据则直写证据缺失。
3. **数字评分禁令**：禁止任何数字打分或量化评级，仅使用四档定性结论（`拒稿` / `大修` / `小修` / `接收`）。
4. **实事求是禁凑数**：有多少问题说多少问题，不设目标条数、不拉平致命伤与排版小瑕疵权重。
5. **CRITICAL 阻断逻辑**：凡 R4 魔鬼代言人或核心审计发现动摇核心结论的 CRITICAL 级漏洞或不可挽救的 Type C 硬伤，最终结论严禁为接收（可补救最高大修，不可修复判拒稿），且须在第十节判定依据中指名触发原因与证据锚点。

---

## 5 阶段主流程与盲评复查规程

| 阶段 | 核心动作与必需按需文档 | 子代理安排 | 硬停关卡 |
|---|---|---|---|
| **Stage 1** | 明确输入（含可选 SI）、开场监工卡、稿件类型识别、环境预检与初始化 | `0` 次 | 必填三项缺失阻断 |
| **Stage 2** | 全文通读三点初判与外部基准串行检索及引文核验（读 `references/review-panel-and-anchors.md`、`references/review-verification.md`） | `0` 次 | 无 |
| **Stage 3** | 4+1 静态锚提取（含第 5 锚 `si_index.py`）与 **4 人专业评审团**并发盲评（读 `references/review_rubric.md`、`references/review-panel-and-anchors.md`） | **`4` 次**（R1、R2、R3、R4） | 无 |
| **Stage 4** | 正向语义统一事实核查（`scripts/fact_verify.py`，含零疑点旁路与证据回查）与核心批评人工核对（读 `references/review-verification.md`） | **`0 至 1` 次**（未通过修改后复查上限 1 次） | **硬人肉关 1（核心批评与 uncertain 核对必停）** |
| **Stage 5** | 写入草稿 HTML、产前三大脚本门禁、`report-dod` 独立盲检与 `finalize_report.py` 交付封口（读 `references/review-report-spec.md`、`references/dod_checklist.json`） | **`1` 次**（未通过修改后复查上限 1 次） | **硬人肉关 2（DoD 确认必停）** |
| **说明** | 取消全流程子代理总次数硬顶，任一盲检未通过时修改后最多复查 1 次，仍未通过则停下交由用户裁决 | 按需并发与上限 1 次复查 | 保留 2 个必停人肉关 |

---

### Stage 1：明确输入信息与环境初始化

1. **收集输入**：
   - **必填三项**：① 待审稿件全文或详细草稿；② 投稿目标期刊/会议名称及方向；③ 研究领域。
   - **可选第四项（推荐）**：④ **补充材料（Supplementary Information, SI）文件**（`.md` / `.markdown` / `.txt` / `.docx`）。提供后将在 Stage 3 启用第 5 静态锚 `si_index.py` 做跨文件实证核验；未提供时对主文指向 SI 之处按从宽口径处理并在报告明示局限。
   - **【强制阻断】**：必填三项任一缺失时立即停止，逐项列出缺失项等待补充，禁止猜测推进。

2. **【开场监工卡 · 每次启动必原样打印，不得省略】**
   这份审稿报告很可能被拿去给别人看（导师、合作者、编辑）。AI 在审稿里最危险的失误是**凭空造批评**：说某图缺对照组、某处数据自相矛盾，但稿子里根本没有那张图、那处数据。请全程盯住下面几条：
   1. **每条核心批评先给"引用的原文片段"再下结论**：出报告前，AI 必须把每条决定录用与否的批评连同它引用的稿件原文（逐字片段）一并给你；你回稿子里核这段原文是否真实存在、AI 的解读有没有曲解或过度延伸。
   2. **禁编页码图号**：AI 不许编造页码、图号、表号、章节号。凡定位不能确证的，一律写"（位置：请自查 X 节）"，不许硬填一个看着像真的编号。
   3. **判定档位要指名致命伤**：给出接收 / 大修 / 拒稿档位时，AI 必须说清是哪一条（或哪几条）致命问题把它压到这个档；你可以质疑"这条真有这么致命吗"。
   4. **说不清就标存疑，不要圆场**：稿件内证据不足以支撑某条批评时，AI 必须标"稿内证据不足/需作者澄清"，不许用漂亮话把没核实的判断包装成结论。
   5. **核对方式**：拿到报告后，逐条对着 1–3 项过一遍；发现任一条批评在稿子里找不到对应原文，即为造批评，退回重写该条。

3. **稿件体裁识别与可选模式**：
   - 识别体裁（原创研究 / 系统综述 / Meta 分析 / 叙述性综述 / 病例报告 / 方法学或研究协议），按 `references/review_rubric.md` 第四节路由报告规范；体裁不明先确认。
   - 若稿件明显不够格（无法评审、核心方法不可修复错误、无数据无新意或疑似整篇造假），可先征得用户同意走**快速拒稿轻通道**；若用户要求"校准 / calibration"，进入**Calibration 模式**（两项细则见 `references/review_rubric.md` 第九节）。

4. **环境预检与 `$WORKROOT/data/` 初始化**：
   - 运行：`python "$SKILL_DIR/scripts/env_preflight.py" "$WORKROOT" --cli esearch`（`BLOCKED` 停；`ASK` 逐项问用户；`OK` 继续）。
   - 若 `$WORKROOT/data/` 为空，运行跨平台初始化命令写出空索引及项目消歧标记 `.reviewer_sim_project.json`：
     ```bash
     python -c "import os,json; r=os.getcwd(); d=os.path.join(r,'data'); os.makedirs(d,exist_ok=True); [open(os.path.join(d,f),'w',encoding='utf-8').write('[]') for f in ['literature_index.json','mcp_literature_cache.json','manual_review_queue.json','verification_run_log.json']]; json.dump({'citations':[]}, open(os.path.join(d,'citation_guard_report.json'),'w',encoding='utf-8')); json.dump({'skill':'reviewer-simulator'}, open(os.path.join(r,'.reviewer_sim_project.json'),'w',encoding='utf-8'), ensure_ascii=False)"
     ```

---

### Stage 2：全文通读与外部基准核查

执行前 Read `references/review-panel-and-anchors.md`（第一节）与 `references/review-verification.md`（第一节）：
1. 完整通读稿件，形成核心主张、新颖性初印象、重要性三点内部初判（不对外输出）。
2. 按学科路由串行执行外部基准核查（生医→PubMed CLI 首选，CS/AI/工程→paper-search MCP 首选；**严禁 `tavily` / `websearch` / `openalex`**；每次检索间隔 ≥1s）：依次核查目标期刊门槛、近期新颖性与关键文献覆盖。
3. 命中的外部文献先写入 `$WORKROOT/data/literature_index.json`，并运行 `citation_guard.py` 核验（`ok=true` 方可引据；空 index `status=="empty"` 不阻断交付，但**绝不豁免**"不新颖/已有相似/与文献矛盾"三类批评的检索举证义务）。

---

### Stage 3：4+1 静态锚提取与 4 人专业评审团并发盲评

执行前 Read `references/review-panel-and-anchors.md`（第二至四节）与 `references/review_rubric.md`：

1. **提取 4+1 静态锚（输出全部锚定 `$WORKROOT`）**：
   ```bash
   python "$SKILL_DIR/scripts/manuscript_index.py" --manuscript <稿件> --project-root "$WORKROOT"
   python "$SKILL_DIR/scripts/structure_outline.py" --manuscript <稿件> --project-root "$WORKROOT"
   python "$SKILL_DIR/scripts/numeric_candidates.py" --manuscript <稿件> --project-root "$WORKROOT"
   python "$SKILL_DIR/scripts/methods_terms.py" --manuscript <稿件> --project-root "$WORKROOT"
   ```
   **第 5 静态锚（当用户提供补充材料 SI 时必跑）**：
   ```bash
   python "$SKILL_DIR/scripts/si_index.py" --supplementary <SI文件> --manuscript <稿件> --project-root "$WORKROOT"
   ```
   产出 `$WORKROOT/supplementary_index.json`（含 `has_methods_section`、`figures`、`tables`、`missing_in_si`、`si_methods_missing`），作为跨文件核查唯一权威真值。单类零识别或格式异常返回退出码 2 时停下，按 `references/review-panel-and-anchors.md` 第二节处理。

2. **并发派出 4 人专业评审团（4 次独立上下文子代理，禁止主 agent 自评）**：
   - **R1（方法学与统计）**：设计、对照、效能与统计 7 项，叠加数值一致性（`numeric_candidates.json`）与方法学交代完整性（`methods_terms.json` 与可选 `supplementary_index.json`）。
   - **R2（领域新颖性与科学事实）**：目标期刊契合度、科学增量、检索证据门下的文献对比，以及定律、公式、单位与剂量硬错排查。
   - **R3（法医级一致性与合规审计）**：交叉引用与补充图表虚引（`outline.json` 与可选 `supplementary_index.json`）、术语异名混用（`abbreviation_index.json`，其中 `duplicate_definition` 由主会话确定性软直报）、图文与参考文献完整性、AIGC 痕迹（禁估百分比，无原图须声明不核像素造假）与合规透明度 7 项。
   - **R4（独立魔鬼代言人）**：仅读稿件全文、目标期刊与领域、已核验外部文献摘要及 `references/review_rubric.md` 第八节，与前三名审稿人上下文完全隔离。站在否定核心结论立场执行五类对抗审查，动摇核心结论的漏洞标 `CRITICAL` 阻断接收。
   - **汇总与共现提级**：四名子代理互不共享上下文且不给总体结论，按统一 JSON 返回 `findings`（含 `Type A / Type B / Type C` 分级）与待核清单 `fact_claims`。主会话汇总时执行多审稿人共现提级，同一实质缺陷被两名及以上独立审稿人发现时自动上调严重度一档。
   - **盲评降级告警**：若环境无法派出真正独立的子代理，严禁同一 AI 自问自答冒充盲评，须明确告知用户本环境盲评不可靠并请用户亲自复核核心批评证据。

---

### Stage 4：正向语义统一事实核查与核心批评核对

执行前 Read `references/review-verification.md`（第二节）：

1. **统一事实核查（`scripts/fact_verify.py`，0 至 1 次独立盲检子代理）**：
   - 主会话汇总 4 人评审团（R1 至 R4）产出的全部待核事实疑点，合成 `$WORKROOT/fact_verify_claims.json`。
   - **零疑点旁路**：若待核疑点为 0 条，合法跳过 `fact_verify.py`（不传空数组），并在报告第二节技术审计中注明待核疑点为 0 条且免执行二次事实核查。
   - **疑点 ≥1 条时**：
     1. 生成盲检任务包（自动清理旧 `.fact_verify_return.json`、按类别内联逐字判据与 `xref` 防同源漏抽隔离、剥离带节奏字段并写出 `.fact_verify_meta.json` 绑定源文件指纹）：
        `python "$SKILL_DIR/scripts/fact_verify.py" pack --claims "$WORKROOT/fact_verify_claims.json" --manuscript <稿件> --workdir "$WORKROOT" [--supplementary <SI>] [--anchors ...]`
     2. 派 **1 名独立盲检子代理**仅据原稿、SI 与允许静态锚裁决小写三态 `confirmed`、`refuted`、`uncertain`，附逐字原文证据（否定性结论须先附主文引用句或结果句原句）写回 `$WORKROOT/.fact_verify_return.json`。提供 SI 时须执行修正后的 `(2b)` 跨文件规则。
     3. 校验落盘：`python "$SKILL_DIR/scripts/fact_verify.py" verify --claims "$WORKROOT/fact_verify_claims.json" --workdir "$WORKROOT" --out "$WORKROOT/fact_verify_report.json"`。脚本会校验绑定指纹并按类别隔离回查原文证据。退出码 0 时，`confirmed` 保留进核心问题，`refuted` 剔除备查，`uncertain` 归入 `disposition.manual_review_required_ids` 且不默认进入报告。退出码 1（`FACT_VERIFY_FAILED`）时按失败项修改并重跑，复查上限 1 次，仍未通过则停下向用户说明原因并等待指令。退出码 2 时按 stderr 恢复命令重跑 `pack`。

2. **硬人肉关 1（核心批评与 uncertain 核对必停，出报告前）**：
   把每条 `CRITICAL` 与 `MAJOR` 核心批评连同逐字原文片段摆给用户核对，同时单独列出全部 `uncertain` 条目与现有依据。`uncertain` 条目仅经用户明确确认后才写入报告，写入时须标注稿内证据不足且需作者澄清，不得作为硬批评下结论。待用户确认后方可进入 Stage 5。

---

### Stage 5：草稿生成、产前脚本门禁、DoD 盲检与交付封口

执行前 Read `references/review-report-spec.md` 与 `references/review-verification.md`（第三节）：

1. **写入独立草稿路径**：基于只读模板 `assets/report_template.html`，按 13 节结构与 21 占位符映射表先写出独立草稿（如 `$WORKROOT/.report_draft.html`），不得直接占用正式交付文件名 `$WORKROOT/report_YYYYMMDD_[关键词].html`。第七节核心缺陷标注 R1、R2、R3、R4 归口标签与抢救修复矩阵；第十三节默认呈现抢救优先级与 `reviewer-response-sci` 路由说明。
2. **产前三大脚本门禁（针对草稿 HTML 依次执行）**：
   - `python "$SKILL_DIR/scripts/validate_report_html.py" "$WORKROOT/.report_draft.html"`（硬门禁，校验 21 占位符与结论一致）
   - `python "$SKILL_DIR/scripts/scan_report_humanize.py" "$WORKROOT/.report_draft.html"`（硬门禁，拦截套话主干、装饰破折号、强调引号与解释性冒号）
   - `python "$SKILL_DIR/scripts/proofread_report.py" "$WORKROOT/.report_draft.html"`（软体检，恒退出码 0）
   - 前两条任一失败不得静默修改直接交付，须向用户说明失败项与位置并等待用户指令；脚本不可用时须在报告头部注明人工核查声明。
3. **DoD 独立盲检与交付封口（以 `references/dod_checklist.json` gate=`report-dod` 13 项为唯一真源）**：
   - 打包并绑定草稿指纹：`python "$SKILL_DIR/scripts/finalize_report.py" pack-dod --draft "$WORKROOT/.report_draft.html" --manuscript <原稿路径> --workdir "$WORKROOT" [--supplementary <SI路径>] [--literature-index "$WORKROOT/data/literature_index.json"]`。该命令清理旧返回、写出 `.report_dod_meta.json`，内部调用 `python "$SKILL_DIR/scripts/delegate_review.py" pack --checklist "$SKILL_DIR/references/dod_checklist.json" --gate report-dod --workdir "$WORKROOT" --files <草稿HTML路径> <原稿路径> [SI路径] [literature_index.json]`。
   - 派 **1 名独立盲检子代理**（无本次审稿上下文）逐项核验并写回 `$WORKROOT/.review_return_report-dod.json`（派不出独立子代理时按降级告警交回用户人工核验）。
   - 执行交付封口：`python "$SKILL_DIR/scripts/finalize_report.py" deliver --draft "$WORKROOT/.report_draft.html" --output "$WORKROOT/report_YYYYMMDD_[关键词].html" --workdir "$WORKROOT"`。脚本复核草稿指纹、返回路径与时间戳以及全部三道硬门禁，全通过后二进制原子写出正式交付 HTML。任一门禁失败（退出码 1）时修改草稿后最多复查 1 次，仍未通过则停下交由用户裁决。
4. **硬人肉关 2（DoD 确认必停）**：
   `deliver` 返回退出码 0 后仍须停下，向用户逐项展示 DoD 结论与推荐档位致命伤锚点，等待用户确认后才声明审稿报告完成。

---

## 流程跳步的用户干预方法

若发现 AI 跳过关卡或编造批评，可直接发送：
- 「把你列的每条核心问题引用的原文片段逐字贴出来，我要回稿子里逐句核对」
- 「问题 X 说缺对照/数值矛盾，在稿子哪一节？把原文那句贴给我」
- 「这个拒稿/大修结论是哪条致命问题导致的？把证据摆出来，我不认可请重判」

请提供待审稿件、目标期刊/会议、研究领域（以及可选的补充材料 SI 文件）。
