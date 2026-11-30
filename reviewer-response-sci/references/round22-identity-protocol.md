# round22 评论身份、恢复安全与来信防误印协议

本文件记录 `build_full_package.py`、`strict_gate.py`、`run_pipeline.py` 与 `render_docx.py` 强制执行的底层身份与安全契约（按需排错或复核时加载）。

## 1. 高置信无编号拆分（`build_full_package.py`）
- 无编号意见块仅在两个确定性分支自动拆分：
  1. 同段至少两个一致的 inline marker（`(i)/(ii)/(iii)`，从 `(i)` 起连续）；
  2. 至少两个完整句分别以独立请求句式起始（`Please...` / `Could the authors...` / `The authors should...`）。
- 解释句与 `Please note...` 附着前一请求；已编号意见、含统一 `Reply:` 的块、单句复合请求（`and` 连接）、`Figure 2(a)/(b)` 一律不拆。
- 自动拆分产生合成编号 `0.1` / `0.2` / ...；模糊块保持编号 `0`，交 CP-1 用户对照原信核对。

## 2. Comment Fingerprint（版本化指纹）
- 每个 comment unit 在 `source.reviewer_comment_fingerprint` 写入 `sha256:v1:<64位小写hex>`。
- 载荷为 canonical JSON 数组 `[reviewer, section, comment_number, simplify_ws(comment_en)]`，不做小写化、标点删除或语义归一；`000_email.json` 豁免。
- 重建项目时，已有人工字段按 fingerprint 映射复用，不按旧文件名或 `order` 映射。

## 3. Raw 与 Semantic 双层身份
- `project_state.json["input_identity"]` 记录三输入（`comments`、`manuscript`、`si`）的绝对路径与字节 SHA-256（`raw_sha256`），以及 `semantic` 摘要：
  - `comments_sha256`：按原信顺序的 comment topology + 规范化 email 文本；
  - `manuscript_sha256` / `si_sha256`：可见文本 + 段落样式结构；SI 缺失时固定 `absent:v1`。
- 仅 `raw_sha256` 变化（例如重存 DOCX 元数据）时，`resume` 签名失效并重跑 `build`，但因 `semantic` 一致而保留既有人工字段。

## 4. 写前冲突检查（零写盘恢复合同）
- `build_full_package.py` 先在临时 staging 目录完成全部解析与身份计算，校验通过才落盘项目产物。
- 出现以下任一情形一律返回 **exit 2**，旧目录内 `units/`、`index.json`、`project_state.json`、`manuscript_edit_plan.md` 与 HTML 保持逐字节不变：
  - `comments` topology/文字/email 可见文本变化；
  - `manuscript` 或 `si` 可见文本、段落结构或存在性变化；
  - 旧项目缺少 round22 `input_identity` 或 `reviewer_comment_fingerprint`（legacy）。
- 拒绝时输出 `IDENTITY_CONFLICT` JSON 与旧目录外的新 `--project-root` + 新 `--output-html` 重建命令，以及旧人工回复路径（不做原位 rebind，旧目录零改动不删除）。

## 5. Resume Signature v2 与 TOCTOU 闭环
- `run_pipeline.py` 在 `logs/.pipeline.lock` 排他锁内计算 `signature_version=2`：绑定 CLI 参数、三输入字节 SHA-256（缺失/不可读使用稳定 sentinel，报错交 `preflight.py`）以及关键契约文件摘要（`build_full_package.py` / `strict_gate.py` / `render_from_atomic_json.py` / `atomic-unit-schema.json`）。
- `run_pipeline.py` 向 `build_full_package.py` 传入 `--expected-raw-sha256-json`，`build` 读字节后二次核对 raw 摘要，关闭 hash→read TOCTOU 窗口。

## 6. Strict Gate 当前源绑定
- `strict_gate.py` 重新读取 `input_identity` 记录的当前源文件，校验 raw/semantic 摘要、当前 comment topology 与每个 unit 自身的 `reviewer_comment_fingerprint`（email 豁免）；任一不符即 FAIL exit 1。
- 缺少 `input_identity` 的旧项目跳过本层（其收口在 build 侧 rc=2 要求新建 root）。

## 7. 编辑来信防误印摘要（`incoming_email_sha256`）
- `build_full_package.py` 在 `project_state.json` 顶层写入 `"incoming_email_sha256": "sha256:<hex>"`（对从 `comments.docx` 提取的来信原文执行空白折叠 `" ".join(s.split())` 后 UTF-8 SHA-256；无来信原文时为空串摘要 `sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855`），不改动 `units/000_email.json` 与 `comments_semantic_sha256`。
- `render_docx.py` 正式导出前校验 `units/000_email.json` 非空、无占位词且规范化哈希不等于 `incoming_email_sha256`（历史旧项目若缺失该键，依次回退至重读 `input_identity.comments.path` 或仅做非空非占位校验并打 stderr warning），未覆写一律 fail-closed exit 1 且不落盘 `.docx`。
