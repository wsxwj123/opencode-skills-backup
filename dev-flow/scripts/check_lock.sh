#!/usr/bin/env bash
# 验收测试锁设置与完整性核查
# 设锁：check_lock.sh --set <任务名或完整 tag 名> [需求与接口文件...]
# 核查：check_lock.sh <任务名或完整 tag 名>
# 退出码：0 合格/设锁成功；1 不合格；2 无法核查或参数/环境/git 错误

set -euo pipefail

usage() {
  echo "用法:" >&2
  echo "  设锁: $0 --set <任务名或 devflow/<任务名>/lock> [需求与接口文件...]" >&2
  echo "  核查: $0 <任务名或 devflow/<任务名>/lock>" >&2
  exit 2
}

if [ "$#" -lt 1 ]; then
  usage
fi

mode="check"
if [ "$1" = "--set" ]; then
  mode="set"
  shift
fi

if [ "$#" -lt 1 ] || [ -z "${1:-}" ]; then
  usage
fi

input="$1"
shift
case "$input" in
  devflow/*/lock) tag="$input" ;;
  *) tag="devflow/${input}/lock" ;;
esac

if [ "$mode" = "check" ] && [ "$#" -gt 0 ]; then
  usage
fi

repo_root="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [ -z "$repo_root" ]; then
  echo "错误：当前目录不是 git 仓库" >&2
  exit 2
fi
cd "$repo_root"

gitq() {
  git -c core.quotePath=false "$@"
}

main_worktree=""
wt_first="$(gitq worktree list --porcelain 2>/dev/null | head -n 1 || true)"
case "$wt_first" in
  "worktree "*) main_worktree="${wt_first#worktree }" ;;
esac
if [ -z "$main_worktree" ]; then
  main_worktree="$repo_root"
fi

project_file=""
if [ -f "${repo_root}/PROJECT.md" ]; then
  project_file="${repo_root}/PROJECT.md"
elif [ -n "$main_worktree" ] && [ -f "${main_worktree}/PROJECT.md" ]; then
  project_file="${main_worktree}/PROJECT.md"
fi

resolve_doc_file() {
  local p="$1"
  if [ -z "$p" ]; then
    return 1
  fi
  case "$p" in
    /*)
      if [ -f "$p" ]; then
        printf '%s\n' "$p"
        return 0
      fi
      return 1
      ;;
  esac
  if [ -f "${repo_root}/${p}" ]; then
    printf '%s\n' "${repo_root}/${p}"
    return 0
  fi
  if [ -n "$main_worktree" ] && [ "$main_worktree" != "$repo_root" ] && [ -f "${main_worktree}/${p}" ]; then
    printf '%s\n' "${main_worktree}/${p}"
    return 0
  fi
  return 1
}

if ! gitq check-ref-format "refs/tags/${tag}" >/dev/null 2>&1; then
  echo "错误：任务名无法构成合法的 git tag（${tag}），请避免空格或非法引用字符" >&2
  exit 2
fi

filter_cache_files() {
  if [ -z "${1:-}" ]; then
    return 0
  fi
  printf '%s\n' "$1" | grep -Ev '(^|/)__pycache__(/|$)|\.pyc$|(^|/)\.pytest_cache(/|$)|(^|/)\.DS_Store$' || true
}

env_patterns=(
  'conftest.py' '**/conftest.py'
  'pytest.ini' '**/pytest.ini'
  'setup.cfg' '**/setup.cfg'
  'tox.ini' '**/tox.ini'
  'sitecustomize.py' '**/sitecustomize.py'
  'jest.config.*' '**/jest.config.*'
  'playwright.config.*' '**/playwright.config.*'
  'vitest.config.*' '**/vitest.config.*'
  '.mocharc*' '**/.mocharc*'
)

pkg_patterns=(
  'pyproject.toml' '**/pyproject.toml'
  'package.json' '**/package.json'
  'vite.config.*' '**/vite.config.*'
)

lock_prefix="- 验收测试锁：${tag} @ "

if [ "$mode" = "set" ]; then
  if [ -z "$project_file" ]; then
    echo "错误：当前工作树及主工作目录均缺少 PROJECT.md，无法登记验收测试锁" >&2
    exit 2
  fi

  if ! head_commit="$(gitq rev-parse --verify HEAD 2>/dev/null)"; then
    echo "错误：当前仓库尚无提交，无法设锁" >&2
    exit 2
  fi

  if ! committed_acc="$(gitq ls-tree -r --name-only HEAD -- tests/acceptance/)"; then
    echo "错误：无法读取 HEAD 中的 tests/acceptance/" >&2
    exit 2
  fi
  if [ -z "$committed_acc" ]; then
    echo "错误：当前提交中 tests/acceptance/ 没有任何已提交的验收测试文件，无法设锁" >&2
    exit 2
  fi

  if ! dirty_acc_diff="$(gitq diff --name-only HEAD -- tests/acceptance/)"; then
    echo "错误：检查 tests/acceptance/ 未提交改动时 git diff 失败" >&2
    exit 2
  fi
  if ! dirty_acc_raw="$(gitq ls-files --others --exclude-standard -- tests/acceptance/)"; then
    echo "错误：检查 tests/acceptance/ 未跟踪文件时 git ls-files 失败" >&2
    exit 2
  fi
  dirty_acc_untracked="$(filter_cache_files "$dirty_acc_raw")"
  if [ -n "$dirty_acc_diff" ] || [ -n "$dirty_acc_untracked" ]; then
    echo "错误：tests/acceptance/ 存在未提交的改动或未跟踪文件，请先处理后再设锁" >&2
    if [ -n "$dirty_acc_diff" ]; then
      echo "未提交改动：" >&2
      printf '%s\n' "$dirty_acc_diff" >&2
    fi
    if [ -n "$dirty_acc_untracked" ]; then
      echo "未跟踪文件：" >&2
      printf '%s\n' "$dirty_acc_untracked" >&2
      echo "处理提示：如果是测试运行产物，请用运行参数将输出目录指定到 .devflow/（不要修改配置文件），或由主会话把产物目录写入 .git/info/exclude 后重新运行，不要提交；如果是新增的测试文件，请先提交再重新设锁。" >&2
    fi
    exit 2
  fi

  if ! dirty_env_diff="$(gitq diff --name-only HEAD -- "${env_patterns[@]}")"; then
    echo "错误：检查测试环境配置未提交改动时 git diff 失败" >&2
    exit 2
  fi
  if ! dirty_env_raw="$(gitq ls-files --others --exclude-standard -- "${env_patterns[@]}")"; then
    echo "错误：检查测试环境配置未跟踪文件时 git ls-files 失败" >&2
    exit 2
  fi
  dirty_env_untracked="$(filter_cache_files "$dirty_env_raw")"
  if [ -n "$dirty_env_diff" ] || [ -n "$dirty_env_untracked" ]; then
    echo "错误：测试环境配置存在未提交的改动或未跟踪文件，请先处理后再设锁" >&2
    if [ -n "$dirty_env_diff" ]; then
      echo "未提交改动：" >&2
      printf '%s\n' "$dirty_env_diff" >&2
    fi
    if [ -n "$dirty_env_untracked" ]; then
      echo "未跟踪文件：" >&2
      printf '%s\n' "$dirty_env_untracked" >&2
      echo "处理提示：如果是测试运行产物，请用运行参数将输出目录指定到 .devflow/（不要修改配置文件），或由主会话把产物目录写入 .git/info/exclude 后重新运行，不要提交；如果是新增的测试环境配置，请先提交再重新设锁。" >&2
    fi
    exit 2
  fi

  # 校验本次命令显式传入的文件
  specified_paths=""
  specified_entries=""
  spec_count=0
  if [ "$#" -gt 0 ]; then
    for raw_path in "$@"; do
      rel_path="${raw_path#./}"
      resolved_path="$(resolve_doc_file "$rel_path" || true)"
      if [ -z "$rel_path" ] || [ -z "$resolved_path" ]; then
        echo "错误：登记的文件不存在或不是普通文件：${raw_path}" >&2
        exit 2
      fi
      # 去重
      if printf '%s' "$specified_paths" | grep -Fxq -- "$rel_path"; then
        continue
      fi
      if ! obj_hash="$(gitq hash-object -- "$resolved_path")"; then
        echo "错误：计算文件哈希失败：${rel_path}" >&2
        exit 2
      fi
      specified_paths="${specified_paths}${rel_path}"$'\n'
      specified_entries="${specified_entries}FILE ${obj_hash} ${rel_path}"$'\n'
      spec_count=$((spec_count + 1))
    done
  fi

  # 继承并核查原 tag 中登记过、本次未写明的文件
  inherited_entries=""
  inh_count=0
  if gitq rev-parse -q --verify "refs/tags/${tag}" >/dev/null 2>&1; then
    if ! old_contents="$(gitq for-each-ref --format='%(contents)' "refs/tags/${tag}")"; then
      echo "错误：读取原锁 tag 说明失败" >&2
      exit 2
    fi
    while IFS= read -r line; do
      case "$line" in
        "FILE "*)
          rest="${line#FILE }"
          old_hash="${rest%% *}"
          old_path="${rest#* }"
          if [ -n "$specified_paths" ] && printf '%s' "$specified_paths" | grep -Fxq -- "$old_path"; then
            continue
          fi
          resolved_old="$(resolve_doc_file "$old_path" || true)"
          if [ -z "$resolved_old" ]; then
            echo "不合格：上次登记的文件已缺失：${old_path}。若为误删请先恢复；确认不再需要的，经用户同意后删除旧锁 tag（git tag -d ${tag}），再重新运行 --set 并写明全部要登记的文件。" >&2
            exit 1
          fi
          if ! cur_hash="$(gitq hash-object -- "$resolved_old")"; then
            echo "错误：读取文件失败：${old_path}" >&2
            exit 2
          fi
          if [ "$cur_hash" != "$old_hash" ]; then
            echo "不合格：上次登记的文件内容已变更：${old_path}。经用户同意的修订，请在命令中按上次登记时的路径写法（${old_path}）写明该文件。" >&2
            exit 1
          fi
          inherited_entries="${inherited_entries}FILE ${old_hash} ${old_path}"$'\n'
          inh_count=$((inh_count + 1))
          ;;
      esac
    done <<< "$old_contents"
  fi

  tag_msg="devflow lock ${tag}"$'\n'"COMMIT ${head_commit}"
  if [ -n "$inherited_entries" ]; then
    tag_msg="${tag_msg}"$'\n'"${inherited_entries%$'\n'}"
  fi
  if [ -n "$specified_entries" ]; then
    tag_msg="${tag_msg}"$'\n'"${specified_entries%$'\n'}"
  fi

  if ! gitq tag -a -f "$tag" -m "$tag_msg" "$head_commit" >/dev/null; then
    echo "错误：创建或更新锁 tag 失败" >&2
    exit 2
  fi

  new_line="${lock_prefix}${head_commit}"
  tmp_file="$(mktemp "${TMPDIR:-/tmp}/project_lock.XXXXXX")"
  trap 'rm -f "$tmp_file"' EXIT
  replaced=0
  while IFS= read -r line || [ -n "$line" ]; do
    clean_line="${line%$'\r'}"
    case "$clean_line" in
      "${lock_prefix}"*)
        if [ "$replaced" -eq 0 ]; then
          printf '%s\n' "$new_line" >> "$tmp_file"
          replaced=1
        fi
        ;;
      *)
        printf '%s\n' "$line" >> "$tmp_file"
        ;;
    esac
  done < "$project_file"

  if [ "$replaced" -eq 0 ]; then
    printf '%s\n' "$new_line" >> "$tmp_file"
  fi
  cat "$tmp_file" > "$project_file"
  rm -f "$tmp_file"
  trap - EXIT

  total_files=$((spec_count + inh_count))
  echo "已锁定：${tag} @ ${head_commit}（登记文件 ${total_files} 个）"
  exit 0
fi

# 核查模式
if ! gitq rev-parse -q --verify "refs/tags/${tag}" >/dev/null 2>&1; then
  echo "无法核查：未找到锁定 tag（${tag}）" >&2
  exit 2
fi

if [ -z "$project_file" ]; then
  echo "无法核查：当前工作树及主工作目录均缺少 PROJECT.md" >&2
  exit 2
fi

reg_count=0
reg_hash=""
while IFS= read -r line || [ -n "$line" ]; do
  clean_line="${line%$'\r'}"
  case "$clean_line" in
    "${lock_prefix}"*)
      reg_count=$((reg_count + 1))
      raw_val="${clean_line#"$lock_prefix"}"
      raw_val="${raw_val#"${raw_val%%[![:space:]]*}"}"
      reg_hash="${raw_val%%[!0-9a-fA-F]*}"
      ;;
  esac
done < "$project_file"

if [ "$reg_count" -eq 0 ]; then
  echo "无法核查：PROJECT.md 中未登记 ${tag}" >&2
  exit 2
fi

if ! tag_commit="$(gitq rev-parse --verify "${tag}^{commit}" 2>/dev/null)"; then
  echo "无法核查：无法解析 ${tag} 指向的提交" >&2
  exit 2
fi

failed=0

if [ "$reg_count" -ne 1 ]; then
  echo "不合格：PROJECT.md 中存在多条 ${tag} 登记"
  failed=1
elif ! printf '%s\n' "$reg_hash" | grep -Eq '^[0-9a-fA-F]{40}$'; then
  echo "不合格：PROJECT.md 中的登记提交号格式非法（${reg_hash}）"
  failed=1
elif [ "$reg_hash" != "$tag_commit" ]; then
  echo "不合格：锁 tag（${tag}）指向的提交（${tag_commit}）与 PROJECT.md 登记（${reg_hash}）不一致"
  failed=1
fi

set +e
gitq merge-base --is-ancestor "$tag_commit" HEAD
anc_rc=$?
set -e
if [ "$anc_rc" -eq 1 ]; then
  echo "不合格：锁定提交（${tag_commit}）不在当前分支历史中"
  failed=1
elif [ "$anc_rc" -ne 0 ]; then
  echo "无法核查：git merge-base 执行失败（退出码 ${anc_rc}）" >&2
  exit 2
fi

if ! acc_diff="$(gitq diff --name-only "$tag_commit" -- tests/acceptance/)"; then
  echo "无法核查：git diff tests/acceptance/ 执行失败" >&2
  exit 2
fi
if ! acc_raw="$(gitq ls-files --others --exclude-standard -- tests/acceptance/)"; then
  echo "无法核查：git ls-files tests/acceptance/ 执行失败" >&2
  exit 2
fi
acc_untracked="$(filter_cache_files "$acc_raw")"
if [ -n "$acc_diff" ] || [ -n "$acc_untracked" ]; then
  echo "不合格：tests/acceptance/ 在锁定后被修改或新增文件"
  [ -n "$acc_diff" ] && printf '%s\n' "$acc_diff"
  if [ -n "$acc_untracked" ]; then
    echo "未跟踪文件："
    printf '%s\n' "$acc_untracked"
    echo "处理提示：如果是测试运行产物，请用运行参数将输出目录指定到 .devflow/（不要修改配置文件），或由主会话把产物目录写入 .git/info/exclude 后重新运行，不要提交；如果是新增的测试文件，按不合格处理。"
  fi
  failed=1
fi

if ! env_changed="$(gitq diff --name-only "$tag_commit" -- "${env_patterns[@]}")"; then
  echo "无法核查：git diff 测试环境配置执行失败" >&2
  exit 2
fi
if ! env_raw="$(gitq ls-files --others --exclude-standard -- "${env_patterns[@]}")"; then
  echo "无法核查：git ls-files 测试环境配置执行失败" >&2
  exit 2
fi
env_untracked="$(filter_cache_files "$env_raw")"
if [ -n "$env_changed" ] || [ -n "$env_untracked" ]; then
  echo "不合格：测试运行环境配置文件在锁定后被修改或新增"
  [ -n "$env_changed" ] && printf '%s\n' "$env_changed"
  if [ -n "$env_untracked" ]; then
    echo "未跟踪文件："
    printf '%s\n' "$env_untracked"
    echo "处理提示：如果是测试运行产物，请用运行参数将输出目录指定到 .devflow/（不要修改配置文件），或由主会话把产物目录写入 .git/info/exclude 后重新运行，不要提交；如果是新增的测试环境配置，按不合格处理。"
  fi
  failed=1
fi

# 校验设锁时写入 tag 说明的需求与接口文件
if ! tag_contents="$(gitq for-each-ref --format='%(contents)' "refs/tags/${tag}")"; then
  echo "无法核查：读取锁 tag 说明失败" >&2
  exit 2
fi
while IFS= read -r line; do
  case "$line" in
    "FILE "*)
      rest="${line#FILE }"
      expected_hash="${rest%% *}"
      file_path="${rest#* }"
      resolved_file="$(resolve_doc_file "$file_path" || true)"
      if [ -z "$resolved_file" ]; then
        echo "不合格：设锁时登记的文件缺失：${file_path}"
        failed=1
      else
        if ! actual_hash="$(gitq hash-object -- "$resolved_file")"; then
          echo "无法核查：读取登记文件失败：${file_path}" >&2
          exit 2
        fi
        if [ "$actual_hash" != "$expected_hash" ]; then
          echo "不合格：设锁时登记的文件在锁定后被修改：${file_path}"
          failed=1
        fi
      fi
      ;;
  esac
done <<< "$tag_contents"

if ! pkg_diff="$(gitq diff --name-only "$tag_commit" -- "${pkg_patterns[@]}")"; then
  echo "无法核查：git diff 配置文件执行失败" >&2
  exit 2
fi
if ! pkg_raw="$(gitq ls-files --others --exclude-standard -- "${pkg_patterns[@]}")"; then
  echo "无法核查：git ls-files 配置文件执行失败" >&2
  exit 2
fi
pkg_untracked="$(filter_cache_files "$pkg_raw")"
if [ -n "$pkg_diff" ] || [ -n "$pkg_untracked" ]; then
  echo "人工复核提示：pyproject.toml、package.json 或 vite.config.* 有改动或新增（改动测试配置或 test 脚本判定不合格，仅新增依赖允许通过）："
  [ -n "$pkg_diff" ] && printf '%s\n' "$pkg_diff"
  [ -n "$pkg_untracked" ] && printf '%s\n' "$pkg_untracked"
fi

if [ "$failed" -ne 0 ]; then
  exit 1
fi

echo "合格：验收测试锁（${tag} @ ${tag_commit}）及登记文件核查通过"
