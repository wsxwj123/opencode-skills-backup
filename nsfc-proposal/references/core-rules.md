# 核心规则与质量门禁（单一真源）

> 本文件合并原设计总览、目录配置、核心机制、文献管理、字段契约、质量门禁与图提示词规范，仅在需要核查规则或排查门禁时按需读取。

---

## 一、项目目录结构与配置

### 1.1 标准目录布局（2026 版国自然模板）

```text
${project_root}/
├── sections/                                # 节级原子文件（唯一写作源）
│   ├── 00_摘要_中文.md                       # ≤400 汉字
│   ├── 00_摘要_英文.md                       # ≤300 英文词
│   ├── B1_预算说明_直接费用.md                # 设备费 + 业务费 + 劳务费
│   ├── B2_预算说明_合作外拨.md                # 合作外拨（或"无"）
│   ├── B3_预算说明_其他来源.md                # 其他来源资金
│   ├── P1_立项依据.md                        # 研究意义/现状/SQ/KSQ + 末段科学假说
│   ├── P2_研究内容.md                        # 研究目标段 + 2.1~2.7
│   ├── P3_1_研究基础与可行性分析.md            # 前期基础 + 可行性 + 风险应对
│   ├── P3_2_工作条件.md                      # 实验条件与平台
│   ├── P3_3_正在承担的相关项目.md              # 在研项目列表
│   ├── P3_4_完成基金项目情况.md                # 结题项目总结 ≤500 字 + 成果目录
│   ├── P4_其他需要说明的情况.md                # ≤500 字
│   ├── REF_参考文献.md                       # 仅 P1 引用
│   └── figure_prompts.md                    # 绘图提示词（merge 时自动排除）
├── output/                                  # 申请书_合并.md / 申请书_合并.docx
├── data/                                    # consistency_map.json, literature_index.json,
│                                            # mcp_literature_cache.json, outline.json,
│                                            # experimental_design.json, budget_table.json,
│                                            # diagnosis_report.json, dod_selection.json
├── .review_pass/                            # 盲检或确定性门禁通过标记（P1/P2/P3_1）
├── snapshots/                               # 快照备份
├── project_state.json / proposal_profile.json / context_memory.md / history_log.json
├── structure_profile.json                   # 可选：非国自然模板结构真源（缺失 = 国自然默认）
└── section_parts.json                       # 可选：Polish 模式用户终端确认的小文件归属
```

反漂移约束：不在上述目录外新建额外目录。手工拆分 P2 时，无编号研究目标段命名为 `P2_2.0_研究目标.md`，保证合并顺序落在 2.1 之前。

### 1.2 `proposal_profile.json` 核心字段

- `project_type`：面上项目 / 青年基金等；`duration_years`：面上项目填 4（4 年），青年基金填 3（3 年），决定 2.6 年度研究计划行数。
- `research_attribute`：分类评审「自由探索类」或「目标导向类」。
- `science_problem_attribute`（与 `research_attribute` 独立，**仅国自然项目必填**）：四选一官方标准措辞——`鼓励探索、突出原创` / `聚焦前沿、独辟蹊径` / `需求牵引、突破瓶颈` / `共性导向、交叉融通`。未选定在 Phase 7 `gate-check` 触发 `failed_at=profile`。当 `structure_profile.json` 合法确认 `funding_scheme: "other"` 时豁免。
- `page_limit`：默认 30；`word_targets` 各节协商目标；`citation_targets` 默认 `min_total: 30`（硬门）、`min_recent_5yr: 20`（软）、`min_cn_journals: 5`（软）。
- `p2_sub_structure`：默认八项（研究目标段 + 2.1~2.7），用户可自定义但 2.4/2.6/2.7 不可删。
- `hypothesis_objective_mapping.count`：Phase 0 协商的 H/O/RC/KSQ 映射数量。
- `applicant_authors`：申请人姓名列表，供自引检测使用（留空则跳过）。

### 1.3 `section_parts.json` 与冒号/列表放行来源

中文括号编号的列表例外与分项行/年度计划行第一个冒号放行有三种来源，取并集、只加不撤：
1. 文件名以 `P2` 开头（`scan-all` / `diagnose-all` 自动放行）；
2. 单文件扫描显式传入 `--allow-cn-numbered`；
3. 项目根 `section_parts.json` 中经用户在终端确认归属为 P2 或 P3 的小文件（文件名以 `P3` 开头不按文件名自动放行）。

---

## 二、跨节一致性映射与 V 规则（`data/consistency_map.json`）

### 2.1 单中心假说与 1:N 拓扑覆盖

标书围绕 1 个中心科学假说展开；**科学假说写在 `P1_立项依据` 末段**（H 条目的 `source_section` 为 `P1_立项依据`），O / RC / KSQ 写在 `P2_研究内容`。支持 **1:N 拓扑覆盖**（单个中心假说 H1 可映射至多个目标 O、研究内容 RC 与关键科学问题 KSQ），同时兼容旧 1:1 字符串格式，要求无孤立节点、无悬空引用。

- **研究目标（O）**：行动导向，说明要做什么（如"阐明 XXX 的机制"）。
- **关键科学问题（KSQ）**：问题导向，写成疑问句（如"XXX能否通过YYY调控ZZZ，其调控规律是什么？"）。

### 2.2 顶层 9 键 Schema

允许的顶层键严格为 9 个（拼错键名将触发 `unknown_top_level_keys` 硬失败）：
`scientific_questions`（SQ，无下行字段，由 H/KSQ 的 `mapped_from_sq` 反向链接）、`hypotheses`（H，含 `mapped_from_sq` / `mapped_to_objective` / `mapped_to_rc` / `mapped_to_ksq`）、`objectives`（O）、`key_scientific_problems`（KSQ，含 `mapped_from_sq`）、`research_contents`（RC，含 `mapped_to_method` / `annual_plan_year`）、`methodologies`（M，含 `key_technique` / `mapped_from_rc` / `is_routine` / `is_key_risk` / `alternative_plan` / `budget_trace`）、`innovations`（IN，含 `mapped_from_rc` / `mapped_from_method`）、`feasibility_evidence`（F，含 `source_section` / `supports_method` / `type` / `representative_works`）、`keywords_trace`。

### 2.3 V-01 ~ V-12 验证规则与分层

| 规则 | 判定内容 | 级别 | 生效阶段 |
|---|---|---|---|
| V-01 | 每个 SQ 至少映射到一个 H 和一个 KSQ | ERROR | `--phase 2/3/7` |
| V-02 | H/O/RC/KSQ 拓扑覆盖完整（支持 1:N 映射，无孤立/悬空节点） | ERROR | `--phase 2/3/7` |
| V-03 | 每个 RC 至少映射到一个 M（支持 `RC.mapped_to_method` 或反向 `M.mapped_from_rc`） | ERROR | `--phase 2/3/7` |
| V-04 | 每个 RC 关联 `annual_plan_year` | WARNING | `--phase 2/3/7` |
| V-05 | 每个 IN 追溯到 RC 和 M | ERROR | `--phase 2/3/7` |
| V-06 | 每个 M 至少有一条 F（可行性证据） | ERROR | `--phase 7` |
| V-07 | F 来源为 `P3_1_研究基础与可行性分析` 或 `P3_2_工作条件` | WARNING | `--phase 7` |
| V-08 | 关键词在摘要、P1、P2 中均出现 | WARNING | `--phase 2/3/7` |
| V-09 | M 的 `budget_trace` 可追溯到 `budget_table.json` | INFO | `--phase 7` |
| V-10 | 无孤立条目 | WARNING | `--phase 7` |
| V-11 | `prior_work` 类 F 须有 `representative_works` 且与对应 M 的 `key_technique` 有交集 | WARNING | `--phase 7` |
| V-12 | 核心/高风险方法 M 须有非空 `alternative_plan`（优先级：`is_key_risk=true` 强制 > `is_key_risk=false` 或 `is_routine=true` 豁免 > `is_routine=false` 强制 > 内置常规技术关键词如 Western blot/qPCR/ELISA/FACS/IHC/IF/HE/CCK-8/统计分析自动豁免） | ERROR | `--phase 3/7` |

### 2.4 反遗忘三层防线与强制同步

- L1 节级摘要（`key_facts` ≤10 条×80 字）+ L2 `consistency_map` 关联切片 + L3 `context_memory.md` 操作摘要。
- 每节写完/改完必须同步 `consistency_map.json`、`literature_index.json`、`context_memory.md`、`project_state.json`、`history_log.json`，否则阻断推进。

---

## 三、文献管理与字段契约

### 3.1 检索工具与核验纪律

- **生医/药学/临床首选 PubMed CLI**（`~/edirect/esearch` + `efetch`，须带 `< /dev/null`）；**CS/AI/工程/跨学科及预印本用 paper-search MCP**（`search_pubmed` / `search_semantic` / `search_google_scholar` / `search_arxiv` / `search_biorxiv` / `search_medrxiv` 等）。
- **严禁**使用 `tavily`、`websearch`、`openalex`/`pyalex`、`webfetch` 获取引文证据；`citation_validator.py` 对上述 `search_source` 触发 `source_provider_forbidden` 硬失败。
- **串行检索**：所有检索逐条发起，连续调用间隔 ≥1 秒。
- **文体与角色**：具体机制/实验论点优先引 Original Article；临床证据引 Clinical Trial / Meta-analysis；预印本仅作兜底并标注 `[Preprint]`。`role` 取 `gap_evidence` / `method_support` / `prior_work` / `comparison` / `background`。
- **离线门控口径**：`--offline` 永不签发 `verified: true`；终审 `gate-check` 必须在线并携带 `--require-mcp`。
- **三向引文矩阵**：P1 正文 `[N]`、`data/literature_index.json`（`used_in_sections` 写裸节标识 `["P1"]`，旧值 `"P1_立项依据"` 跑 `normalize-sections` 归一）、`sections/REF_参考文献.md` 顺序三向一致，无孤儿引用与孤儿条目。

### 3.2 脚本静默必填字段契约

| 字段 | 所在文件 | 错用后果 | 最小要求 |
|---|---|---|---|
| `verified_at` 或 `checked_at` | `data/mcp_literature_cache.json` 每条 | `mcp_timestamp_missing`（硬失败） | ISO-8601 时间戳（勿写 `retrieved_at`） |
| `key_finding` | `data/literature_index.json` P1 条目 | `context_mismatch`（软失败降分） | 非空主要发现句 |
| `search_source` | `data/literature_index.json` 每条 | `source_provider_forbidden`（硬失败） | 仅填 `pubmed`/`semantic`/`google_scholar`/`arxiv`/`biorxiv`/`medrxiv` |

---

## 四、质量门禁、反例黑名单与失败处置

### 4.1 阻断条件与原子门禁命令

以下任一项失败阻断阶段推进：ERROR 级一致性规则未过、P1 存在未核验引文、引文三向矩阵不一致、全局评审出现 D 级维度或 >3 个 C 级维度、页数超限。

```bash
python3 scripts/state_manager.py --root . gate-check \
  --sections-dir sections --index data/literature_index.json \
  --p1 sections/P1_立项依据.md --ref sections/REF_参考文献.md \
  --mcp-cache data/mcp_literature_cache.json --mcp-ttl-days 30 --require-mcp
```

### 4.2 高危反例速查

- 未完成 Mode Handshake 或未落结构签字直接写正文。
- 混淆「研究属性」与「科学问题属性」，或国自然项目未在 Phase 0 选定科学问题属性。
- H/O/RC/KSQ 出现孤立节点或悬空引用（V-01/V-02），或混淆 O（做什么）与 KSQ（问什么）。
- 国自然项目科学假说未写在 P1 末段，或在 P2 另设假说节（保留旧结构除外）。
- 核心/高风险方法 M（`is_key_risk=true` 或非常规技术）缺少含触发条件、替代路线与切换代价的 `alternative_plan`（V-12）；或 M 缺来自 P3_1/P3_2 的可行性 F（V-06）。
- P2 正文出现文献编号 `[n]`；正文误用项目符号/数字点列表；留下装饰性破折号、scare quotes 或解释性冒号（P2/P3 分项行与年度计划行按冒号放行规则写的第一个冒号不算）。
- 虚构/跳过核验引文，使用被禁通用搜索引擎，或并行并发检索。
- 超出字数/页数硬限（以 `word_counter.py check` 和 `page-estimate --detailed` 为准）。
- 跳步自评代替 P1/P2/P7 独立盲检，或跳过 P3 确定性收口 `p3_gate.py`。

### 4.3 `gate-check` 失败处置手册

| `failed_at` | 处置动作 |
|---|---|
| `profile` | 回 Phase 0 确认四类「科学问题属性」并 `state_manager.py profile --json '{"science_problem_attribute":"..."}'` 后重跑 |
| `sync` | 跑 `state_manager.py --root . sync-all --auto-fix` 后重跑 |
| `citation` | 修复索引与 MCP 缓存，跑 `citation_validator.py verify-all --require-mcp` 后重跑 |
| `literature_total` | 补检录入使 `total_count >= 30`（近 5 年≥20、中文≥5、P1 引用≥20 为软 warn） |
| `matrix` | 跑 `citation_validator.py matrix-check` 与 `reorder` 对齐三向矩阵 |
| `review` | 按诊断报告修复 D/C 级维度后重跑 |
| `literature_index` | 按报错 0 基下标人工修复 `data/literature_index.json` 中非对象元素（勿指望 `sync-all` 删条目） |

### 4.4 已知边界（如实登记）

- 非国自然项目（`funding_scheme: "other"`）若未建 `consistency_map.json` 与 `experimental_design.json`，结构签字 `outline_bound: false`，修改结构不会自动触发重签。
- `citation_validator.py` 在线核验对标题回查的诊断提示不落 `verification_details`，验不过的条目直接按 `failure_reasons` 排查。

---

## 五、Figure Prompt 与交互精简规范

- **触发时机**：Phase 2 独立小节 `2.3 技术路线` 必须生成技术路线图提示词，存入 `sections/figure_prompts.md`；Phase 1 含多层机制链时推荐生成研究框架图；预期结果用 `[Preliminary Data Fig N]` 占位。
- **统一规范**：BioRender 科研示意图风格（白底 `#FFFFFF`，16:9 横向流或分层结构，禁用 3D 与冗余配色）；统一色板：主色深蓝 `#1A5276`（主线）、辅色绿 `#148F77`（创新点）、强调橙 `#D35400`（预期产出）、中性灰 `#566573`；每张图须映射 `consistency_map.json` 中至少一个 RC。
- **交互原则**：直接给结论、门禁状态与阻塞解封动作，不做情绪缓冲与奉承；反向拷问与延伸追问按需使用，非每次回复强制。
