# CHANGELOG

## [2.32.1] - 2026-12-07

补齐两处拦截后的文档与提示文案，不改判定逻辑与参数：
- `si_index.py` 与 `review-panel-and-anchors.md`。单类零识别提示增另一文件原因与合并重跑说明。第二节补第三种答复两步办法、无主文索引三点约束及留痕要求，收窄从宽禁令。
- `humanizer_zh.py`、`review-report-spec.md` 与 `review-verification.md`。扩展 `scare_quotes` 建议含紧邻回引改法。报告规范补 6 条放行例句与去引号规则，核查规范加指向说明。

## [2.32.0] - 2026-12-07

外部重构复查缺陷修复轮：
- `scripts/fact_verify.py`：`pack` 按实际出现类别内联 6 类逐字核查判据，为 `xref` 写入防同源漏抽隔离约束，执行前清理旧 `.fact_verify_return.json` 并原子写出 `.fact_verify_meta.json` 绑定全部输入指纹。`verify` 按序校验清单、返回数组与元数据，新增按类别隔离的双轨原文证据回查（支持 `.md`、`.markdown`、`.txt`、跨 run `.docx` 段落与表格及白名单静态锚，`xref` 排除 `outline.json`），输出 `disposition` 字段将 `uncertain` 归入 `manual_review_required_ids`（策略固定为 `hold_for_manual_confirmation`）。
- `scripts/humanizer_zh.py`：使用纯 ASCII 码点常量修复同名配对引号正则，同时拦截半角双引号与中文弯引号包裹的 2 至 8 字中文短语。取消整行 `证据锚点` 与整句关键词宽豁免，收紧为四类紧邻回引前缀及并列回引链，保持与共享词表 `ai_cliche_terms.py` 的绑定和顺序不变。
- `scripts/si_index.py`：将双类同时零识别交人工条件收紧为单类零识别判定。主文引用补充图而补充材料识别出 0 张附图，或主文引用补充表而补充材料识别出 0 张附表，均返回退出码 2、清空标准输出并清除旧索引。同时改为显式 `encoding="utf-8"` 读取并手动剥离 BOM。
- `scripts/env_preflight.py`：在 `main()` 最前面增加 `-h` 与 `--help` 纯文本帮助分支并返回退出码 0，零写盘且不调用钩子安装器。
- 新增 `scripts/finalize_report.py`：提供 `pack-dod` 与 `deliver` 子命令，分离草稿与正式交付路径，实现跨平台同路径硬拦截、返回路径与 `pack_finished_at_ns` 时间戳绑定、草稿 SHA-256 指纹核验，依次复核三道硬门禁后以二进制原子写出正式报告，零改动共享 `delegate_review.py`。
- 评审流程、文档与模板：评审团扩充为 4 人并发盲评并独立拆出 R4 魔鬼代言人，去除全流程 5 次子代理硬顶并写入复查上限 1 次规则，恢复 6 组被删核查细则。`assets/report_template.html` 新增 `.reviewer-r4` 样式与 4 人评审团文案，`references/dod_checklist.json` 同步更新 `B1`、`B4` 与 `B8`。

## [2.31.0] - 2026-12-02

table-si-fix，补充材料索引脚本 `scripts/si_index.py` 修复会生成错误缺失结论的缺陷：
- 复数词尾不再当 S 前缀：题注与引用共四个识别正则要求图表词先作为完整单词结束、其后另有 S 才算补充图表。此前主文的 `Figures 2 and 3`、`Tables 1 and 2`、`FIGURES 4` 被读成 Figure S2、S3、S4 与 Table S2 并报缺失，补充材料里以 `Figures 2 and 3` 开头的行被登记成附图。`Figure S1`、`Figs. S2-S4`、`Supplementary Figure 5`、`Supplementary Tables 6 and 7` 与中文各形态的识别结果不变。
- 文本按 UTF-8 严格解码并去掉 BOM：解不出时退出码 2，stderr 提示另存为 UTF-8，脚本不自动尝试 GBK 等其他编码。此前无法解码的字节被换成替换符继续处理，GBK 编码的补充材料会得到"全部缺失"；带 BOM 的文件第一行题注不被识别。
- 补充材料或主文没有任何文字内容（空文件、只有空白、`.docx` 没有文字）时退出码 2。此前空补充材料退出码 0，并把主文引用的补充图表全部报为缺失。
- 补充材料有内容但一个附图附表题注都没识别出、而主文引用了补充图表时退出码 2，stderr 说明两种可能（题注写法脚本不认识，或补充材料里确实没有）并要求人工核对。主文没有引用补充图表或没有传主文时照常成功。
- 以上失败 stderr 均以 `错误：` 开头，stdout 不输出成功 JSON，不写 `supplementary_index.json`。文件头退出码说明同步。
- `references/review-panel-and-anchors.md`：写明脚本退出码 2 时把 stderr 原文转告用户并等用户处理，不得按未提供 SI 的从宽口径继续，不得自行认定主文引用的补充图表缺失（无论全部还是部分），不得使用目录里先前留下的索引文件，并补充人工核对后的两类出口；`SKILL.md` 第 5 静态锚处同步指向该段处理规则。
- 旧索引不残留：脚本开始处理前先移除目录下已有的 `supplementary_index.json`，任何失败后该文件均不存在。

## [2.30.0] - 2026-11-30

option3-streamline P0 止血与 P1 极致精简重构：
- 新增正向语义统一事实核查脚本 `scripts/fact_verify.py`（`pack` 盲检字段白名单隔离，强制剥离 `severity`/`reasoning`/`finding`/`recommendation`；`verify` 严格要求正向小写三态 `confirmed`/`refuted`/`uncertain`，结构合规恒 exit 0，含零疑点工作流旁路，替代原先 4 次反极性核查）。
- 接通 `scripts/si_index.py` 作为第 5 静态锚并在 `SKILL.md` 第一步增加可选补充材料（SI）输入，修正 `(2b)` 核验规则禁止在提供 SI 时无条件剔除 `si_methods_missing` 与 `missing_in_si` 虚引指控；统一 `supplementary_index.json` 输出结构与 stdout 单行 JSON（含 `output_file` 与 `summary`）。
- 8 视角 + 4 反向验证 + DoD（13 次子代理）收敛为 5 阶段主线 + 5 次子代理预算（3 人专业评审团 R1/R2/R3 + 1 次 `fact_verify.py` + 1 次 `report-dod` 盲检）。
- 更新 `assets/report_template.html`（清除第 718 行强制回复草案旧文案，接入 3 人评审团标签、Type A/B/C 抢救修复矩阵样式与 `reviewer-response-sci` 路由指路，保留 21 占位符无损）并刷新 `scripts/regression_baseline.json`。
- 清理 `references/dod_checklist.json` 全部 4 处 `~/.claude/skills/` 硬编码运行期路径为 `$SKILL_DIR/scripts/...` 并同步 `B8`。
- `SKILL.md` 压至 ≤18 KB，13 份碎片 `references/` 精确合并为 5 份（`dod_checklist.json`、`review_rubric.md`、`review-panel-and-anchors.md`、`review-verification.md`、`review-report-spec.md`）。

## [2.29.16] - 2026-08-20

第二十六轮（中文 Windows 兼容，两条外部用户实证的上游 bug）：① `install_gate_hook.py` 选解释器由"只判在不在 PATH"改成"先实跑一次再定"——Windows 商店那个 0 字节 `python3.exe` 占位程序在 PATH 里存在、实跑 rc=9009，此前会被选中，导致门禁三个钩子静默失效且不报错；② `env_preflight.py` / `proofread_report.py` / `install_gate_hook.py`的 subprocess 文本调用补 `encoding="utf-8", errors="replace"`——`text=True` 缺 `encoding=` 时按 locale 解码，cp936 中文 Windows 下遇 UTF-8 输出即 `UnicodeDecodeError`。判定逻辑与输出格式零改动。

## [2.29.15] - 2026-08-17

第二十五轮：与 nsfc-proposal 共用的 12 条正则 + VAGUE 6 条收编共享真源 `scripts/ai_cliche_terms.py`（vendored，开发真源 `_shared/`）——`humanizer_zh.py` 的 `BANNED_PATTERNS` 15 条改由具名常量拼装（RSIM_TEMPLATE_TRANSITION/RSIM_AI_TRANSITION/RSIM_METAPHOR_NOUN4 差异层带家名，排列顺序本家口径、与 nsfc 有意不同），`VAGUE_PATTERNS = list(VAGUE_TABLE)`。判定行为零变化，`BULLET_PATTERNS` 3 条本家独有不动。

## [2.29.14] - 2026-08-10

第十六轮共享件同步（SPEC-round16，盲检判合格）：delegate_review（base 同步）畸形返回 exit 2；中毒缓存结构性判别（联网轨或 provider 轨，真实账本 271→271 回归锁）。

## [2.29.13] - 2026-08-09

第十五轮（SPEC-round15，盲检判合格）：C4 SKILL.md:130 空 index 措辞点破——豁免的是写作步骤（报告不写外部文献结论），不是脚本退出码，citation_guard 空 index 仍 exit 2 属正常返回（命令本体未动）；共享件同步：proofread 参考文献段剥离收敛 ref_section 单一口径（新增 vendored ref_section.py）。

## [2.29.12] - 2026-08-06

第十四轮（SPEC-round14）：5 处硬编码 ~/.claude/skills 路径改为 $SKILL_DIR 动态解析（新增技能安装目录解析节，三 runtime 安装位列出）；本机 9 条命令实测全 exit 0，脚本名/参数/退出码语义未动。

## [2.29.11] - 2026-08-06

第十三轮同款 bug 修复（SPEC-round13）：env_preflight parse_list argv 越界守卫。

## [2.29.10] - 2026-08-06

第十二轮共享件同步（SPEC-round12）：citation_guard_core 的 _http_get_json
补 ssl.SSLError / BadStatusLine 异常覆盖（fail-closed，retry 语义不变）。
## 2.29.9 — 2026-08-06

写保护批次（SPEC-round10-protected）：install_gate_hook settings.json 写盘原子化
+ hooks 非 list 点名报错；structure_signoff_gate 签字凭证写盘原子化；
context_guard_core 的 _gsw_left / _nsfc_left 两条判定修正同步。

## 2.29.8 — 2026-08-05

第十轮共享件修复同步（SPEC-round10）：delegate_review 重复 id 往严处倒 +
--section 路径消毒（#14/#15）；citation_guard_core 连接重置/IncompleteRead
fail-closed（#6）；proofread 4 位年份不再误报数字格式不一致（#9）。

## 2.29.7 — 2026-08-05

- fix(citation_guard) E3a 数据安全：`--offline --write-back` 不再把索引里此前在线验过的
  `verified: true` 记录刷成 false——离线轮写回时 claimed-true 记录整条保留原值；
  缺新鲜时间戳/在线来源证明（防护拿不到证据）的记录同样保留并 stderr 留痕（fail-closed）。
- fix(citation_guard) E3b 缓存复用：TTL 内已在线核验的条目在线跑短路复用上次写回结果
  （复用 `_shared/citation_guard_core.py` 的 `entry_is_fresh_verified`，含
  `--require-mcp` / 在线强度的 strictness 语义）；离线跑绝不短路。
- fix(citation_guard) E1：离线时 report `ok` 压成 false（语义改为"整体可采信"，
  仅 `status=verified` 为 true）；status 仍 unverified、无硬失败仍 exit 0、
  退出码映射一字不变（verified/unverified→0，failed/empty→2）。
- 测试：新增 `scripts/test_citation_offline_writeback.py`（9 条：E3a 两步样本 +
  防护失效路径 2 条 + E3b 短路/不短路/过期缓存 3 条 + E1 三条）。
