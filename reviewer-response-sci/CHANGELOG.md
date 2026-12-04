# Changelog - Reviewer Response SCI Skill

## [2.31.3] - 2026-12-04

- `render_docx.py` 带 `--internal-draft` 时均写草稿横幅。

## [2.31.2] - 2026-12-04

1. `render_docx.py` 正式导出写盘前接入 `evaluate_project_risk`，硬风险返回 1 且零落盘。
2. `build_full_package.py` 与 `risk_check.py` 支持表格核对，原始字节一致时纳入完整写法及 P 值列裸数值，不一致时输出降级提示。
3. 同步更新 `SKILL.md` 与 `decision-rules.md`。

## [2.31.1] - 2026-12-04

补修 2.31.0 统计量风险核对的信任边界缺陷。

1. 抽取零写盘内存切分函数。在 `build_full_package.py` 抽取 `atomize_docx_units_in_memory`，`atomize_docx_units` 改为复用该函数后写盘。
2. 统计量核对改为溯源至源文件。在 `risk_check.py` 取消 `original_excerpt_en`、`reviewer_comment_en` 与磁盘切片的统计量采信资格。未覆盖统计量单元按 `project_state.json` 校验原稿、被引用附件与审稿信源文件的语义哈希，并在内存中重切原稿与附件切片及执行审稿信单条评论去重映射。
3. 保持兼容与错误契约稳定。无统计量单元与账本 `user_stat` 全覆盖单元直接短路，邮件单元不参与审稿信评论映射，三源文件独立核验并输出 17 个 `source_verification_error` 稳定原因码。
4. 同步文档口径。更新 `SKILL.md` 与 `references/decision-rules.md` 中统计量溯源至源文件与语义哈希核验的说明。

## [2.31.0] - 2026-12-04

修复 2.30.0 复查发现的六类门禁与契约缺陷。

1. 独立确认账本。取消单元布尔解锁字段，在 `state_manager.py` 新增纯终端交互命令 `record-exception` 与 `revoke-exception`。确认记录按内容指纹绑定至 `logs/user_confirmations.json`，并追加写入 `logs/USER_CONFIRMATION_AUDIT.log`。账本损坏时全部门禁与渲染脚本拒绝放行。
2. 交叉引用图解析。将解析逻辑收敛至 `rebuttal_rules.py` 的纯函数 `resolve_cross_ref_target`，删除 `consistency_check.py` 中的重复实现。统一拦截自指、二元环、多元环、入环路径、传递链、空目标与非反驳指向纯反驳目标。
3. 风险检查收紧。审稿人原话引用豁免改为要求同句明确归因且短语见于审稿原文，修订摘录段不予豁免。统计量核对剔除模型自写修订与证据字段，仅采信当前单元原文、关联原稿与附件单元及账本 `user_stat`。修复中文三禁标点误跳过，将 `overpromise` 升为硬门禁，五类 AI 套话维持告警。
4. 渲染门禁与两层恢复签名。抽取 `validate_project_structure` 供 `render_docx.py` 与 `render_from_atomic_json.py` 共用，补齐缺失邮件、旧默认模板、全渲染字段占位符与无效交叉引用拦截。草稿开关须配合 `--internal-draft` 使用，并输出顶部草稿横幅。`run_pipeline.py` 升级为两层恢复签名，单元或导出参数变动时保留上游构建并重跑全部下游门禁。
5. 旧版语义哈希兼容。在 `build_full_package.py` 新增支持 BOM 与换行归一的 `extract_semantic_email`，恢复 2.29.1 旧项目语义哈希兼容。
6. 文档与清单对齐。同步更新 `SKILL.md`、`atomic-unit-schema.json`、`decision-rules.md`、`round22-identity-protocol.md` 与 `dod_checklist.json`（补齐 RR1 与 RR13 引文失败开关并统一 RR5 分级）。

## [2.30.0] - 2026-11-30

option3-streamline P0 止血修通 + P1 精简重构：①新增单一真源模块 `scripts/rebuttal_rules.py`（封闭精确集合匹配 + 字符串类型守卫），统一 `final_content_gate.py` 与 `strict_gate.py` 纯反驳放行口径（精确反驳策略 + 中英双侧无修改词豁免空 `modification_actions` 与空 `atomic_location`，严拒复合策略与单侧无修改不一致，坏 JSON 稳定 exit 1 无 Traceback）；②`build_full_package.py` 在 `project_state.json` 顶层写入 `incoming_email_sha256`（不改动 `000_email.json` 与 round22 语义哈希），损坏 DOCX 稳定 exit 2；③`render_docx.py` 默认隐藏 `[Push back]`/`[Partial]` 等内部策略标签（仅 `--internal-draft` 显示）并默认 fail-closed 拦截未覆写的 `000_email.json`（支持 `--allow-undrafted-email` 与历史项目两级回退），`run_pipeline.py` 支持可选 `--output-docx`/`--internal-draft` 并原样传播失败码；④`citation_ref_tracker.py` 原生兼容 `[N]`、`Ref #N` 与 `DOI:` 识别去重及未登记 DOI 报告；⑤修复 `references/dod_checklist.json` RR2 断链为 `scripts/citation_claim_check.py`；⑥文档瘦身：外置 round22 底层协议至 `references/round22-identity-protocol.md`，删除 3 份废弃旧 HTML 模板参考文档，`SKILL.md` 压至 ≤20 KB 并收敛为 5 阶段主线与 4 硬检查点（接通 `decision-rules.md` F/G/H 与 `render_docx.py`，修复错位行）。

## [2.29.1] - 2026-08-20

第二十六轮（中文 Windows 兼容，两条外部用户实证的上游 bug）：① `install_gate_hook.py` 选解释器由"只判在不在 PATH"改成"先实跑一次再定"——Windows 商店那个 0 字节 `python3.exe` 占位程序在 PATH 里存在、实跑 rc=9009，此前会被选中，导致门禁三个钩子静默失效且不报错；② `env_preflight.py` / `proofread_response.py` / `install_gate_hook.py`的 subprocess 文本调用补 `encoding="utf-8", errors="replace"`——`text=True` 缺 `encoding=` 时按 locale 解码，cp936 中文 Windows 下遇 UTF-8 输出即 `UnicodeDecodeError`。判定逻辑与输出格式零改动。

## [2.29.0] - 2026-08-17

第二十二轮 P0 流程完整性（R2）：评论身份与恢复安全。①高置信无编号拆分——只拆同段一致 `(i)/(ii)/(iii)` inline marker 或 ≥2 个独立请求句（Please/Could the authors/The authors should 起始），解释句与 `Please note` 附着前一请求，已编号/统一 Reply:/单句复合请求/Figure 面板不拆，合成编号 `0.1/0.2/...`、模糊块保持 `0`。②每个 comment unit 落版本化 `source.reviewer_comment_fingerprint`（`sha256:v1:`+canonical `[reviewer, section, comment_number, simplify_ws(comment_en)]`，email 豁免），人工字段按 fingerprint 映射。③`project_state.input_identity` 保存三输入 raw 字节 SHA-256 与 semantic 摘要（comments=topology+规范化 email；manuscript/SI=可见文本+段落结构；SI 缺失 `absent:v1`）；build 全量 staging 解析后写前比较：topology/text/email、manuscript/SI semantic 变化或 legacy 缺身份一律 rc=2 零产品写入，并给旧目录外新 root+新 HTML 恢复合同（旧人工回复原样保留）；raw 变化 semantic 相同则重跑 build 并保留人工字段。④resume signature v2：lock 内计算，绑定三输入字节 SHA-256+pipeline contract SHA-256（build/strict/render/unit schema），path-only 旧 checkpoint 一次性失效；build 读取时二次核 raw（`--expected-raw-sha256-json`，关 TOCTOU）；preflight 结构化拦目录型不可读输入。⑤strict gate 读当前三输入核 raw/semantic/topology/unit fingerprint。unit schema 增 `reviewer_comment_fingerprint` 字段说明。

## [2.28.6] - 2026-08-10

第十六轮共享件同步（SPEC-round16，盲检判合格）：折叠报告写失败全量明细回退 stdout；delegate_review（rr fork 同构跟进）畸形返回 exit 2；中毒缓存结构性判别（联网轨或 provider 轨）。

## [2.28.5] - 2026-08-09

第十五轮共享件同步（SPEC-round15，盲检判合格）：proofread 参考文献段剥离收敛 ref_section 单一口径（新增 vendored ref_section.py）；citation_claim_check 垃圾摘要按缺失处理 + 大批量警告折叠落报告。

## [2.28.4] - 2026-08-06

第十三轮同款 bug 修复（SPEC-round13）：env_preflight parse_list argv 越界守卫。

## [2.28.3] - 2026-08-06

第十二轮共享件同步（SPEC-round12）：citation_guard_core 的 _http_get_json
补 ssl.SSLError / BadStatusLine 异常覆盖（fail-closed，retry 语义不变）。

## [2.28.2] - 2026-08-06

写保护批次（SPEC-round10-protected）：install_gate_hook settings.json 写盘原子化
+ hooks 非 list 点名报错；structure_signoff_gate 签字凭证写盘原子化；
context_guard_core 的 _gsw_left / _nsfc_left 两条判定修正同步。

## [2.28.1] - 2026-08-05

第十轮共享件修复同步（SPEC-round10）：delegate_review 重复 id 往严处倒 +
--section 路径消毒（#14/#15，fork 同构修）；citation_claim_check 非 str 摘要
防崩（#16）；citation_guard_core 连接重置/IncompleteRead fail-closed（#6）；
proofread 4 位年份不再误报数字格式不一致（#9）。
