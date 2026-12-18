#!/usr/bin/env bash
# 发布前安全与仓库卫生检查（不输出密钥明文）
# 用法：check_release.sh [--public|--private] [--since-remote <远端名>]
# 退出码：0 合格；1 不合格；2 用法错误、不在 git 仓库内或远端不存在

set -euo pipefail
export LC_ALL=C

usage() {
  echo "用法: $0 [--public|--private] [--since-remote <远端名>]" >&2
  exit 2
}

mode="public"
since_remote=""

while [ "$#" -gt 0 ]; do
  case "$1" in
    --public)
      mode="public"
      shift
      ;;
    --private)
      mode="private"
      shift
      ;;
    --since-remote)
      if [ "$#" -lt 2 ] || [ -z "${2:-}" ]; then
        echo "错误：--since-remote 缺少远端名" >&2
        exit 2
      fi
      case "$2" in
        -*)
          echo "错误：--since-remote 缺少远端名" >&2
          exit 2
          ;;
      esac
      since_remote="$2"
      shift 2
      ;;
    *)
      usage
      ;;
  esac
done

repo_root="$(git rev-parse --show-toplevel 2>/dev/null || true)"
if [ -z "$repo_root" ]; then
  echo "错误：当前目录不是 git 仓库" >&2
  exit 2
fi
cd "$repo_root"

gitq() {
  git -c core.quotePath=false -c log.showRoot=true "$@"
}

if [ -n "$since_remote" ]; then
  if ! gitq remote get-url "$since_remote" >/dev/null 2>&1; then
    echo "错误：远端不存在：${since_remote}" >&2
    exit 2
  fi
fi

has_head=0
if gitq rev-parse --verify HEAD >/dev/null 2>&1; then
  has_head=1
fi

branch_name="无提交"
if [ "$has_head" -eq 1 ]; then
  branch_name="$(gitq symbolic-ref --short HEAD 2>/dev/null || gitq rev-parse --short HEAD 2>/dev/null || echo 'HEAD')"
fi

full_scan=1
scope_label="全部历史"
rev_args=()

if [ "$has_head" -eq 1 ]; then
  if [ -n "$since_remote" ]; then
    remote_refs="$(gitq for-each-ref --format='%(refname)' "refs/remotes/${since_remote}/" | grep -Fxv "refs/remotes/${since_remote}/HEAD" || true)"
    if [ -n "$remote_refs" ]; then
      full_scan=0
      scope_label="未推送部分（相对 ${since_remote}）"
      rev_args=(HEAD --not "--exclude=${since_remote}/HEAD" "--remotes=${since_remote}")
    else
      full_scan=1
      scope_label="全部历史（本地无 ${since_remote} 分支记录）"
      rev_args=(HEAD)
    fi
  else
    rev_args=(HEAD)
  fi
  if [ "$full_scan" -eq 1 ]; then
    if [ "$(gitq rev-parse --is-shallow-repository 2>/dev/null || true)" = "true" ]; then
      echo "错误：当前仓库为浅克隆，无法检查全部历史，请先执行 git fetch --unshallow" >&2
      exit 2
    fi
  fi
  commit_count="$(gitq rev-list --count "${rev_args[@]}")"
else
  commit_count=0
fi

echo "检查范围：分支 ${branch_name} | ${scope_label} | 共 ${commit_count} 个提交"

# 纯 bash 路径匹配（零子进程，支持中文、空格与引号文件名）
is_sensitive_path_sh() {
  local base="${1##*/}"
  case "$base" in
    .env.example|.env.sample|.env.template) return 1 ;;
    .env|.env.*|*.pem|*.key|*.p12|*.pfx|id_rsa|id_ed25519|credentials.json) return 0 ;;
    *) return 1 ;;
  esac
}

is_process_path_sh() {
  local p="$1"
  local base="${p##*/}"
  case "$p" in
    .devflow/*|*/.devflow/*) return 0 ;;
  esac
  case "$base" in
    .devflow|.devflow.*|PROJECT.md|PROJECT.md.*|PROJECT.md~|LEARNINGS.md|LEARNINGS.md.*|LEARNINGS.md~) return 0 ;;
    *) return 1 ;;
  esac
}

# 共用 AWK 检测函数（兼容 macOS BSD awk 与 Linux mawk，不使用 {n,} 量词）
AWK_SECRET_FUNCS='
function is_placeholder(tok,   low) {
  low = tolower(tok)
  if (index(low, "example") > 0) return 1
  if (index(low, "your_") > 0) return 1
  if (index(low, "placeholder") > 0) return 1
  if (index(low, "dummy") > 0) return 1
  if (index(low, "fake") > 0) return 1
  if (index(low, "test") > 0) return 1
  if (index(low, "xxxxxxxx") > 0) return 1
  if (index(low, "00000000") > 0) return 1
  return 0
}

function is_word_or_dash(ch) {
  return (ch ~ /^[A-Za-z0-9_-]$/)
}

function is_digit(ch) {
  return (ch ~ /^[0-9]$/)
}

function check_pattern_tokens(s, pat, min_len, check_prev_word,   rem, pos, tok, prev) {
  rem = s
  while (match(rem, pat)) {
    pos = RSTART
    tok = substr(rem, RSTART, RLENGTH)
    prev = (pos > 1) ? substr(rem, pos - 1, 1) : ""
    if ((!check_prev_word || !is_word_or_dash(prev)) && length(tok) >= min_len) {
      if (!is_placeholder(tok)) return 1
    }
    rem = substr(rem, RSTART + RLENGTH)
  }
  return 0
}

function check_telegram(s,   rem, cpos, dstart, dlen, prev, tail, tlen, tok) {
  rem = s
  while ((cpos = index(rem, ":")) > 0) {
    dstart = cpos - 1
    while (dstart >= 1 && is_digit(substr(rem, dstart, 1))) {
      dstart--
    }
    dstart++
    dlen = cpos - dstart
    prev = (dstart > 1) ? substr(rem, dstart - 1, 1) : ""
    tail = substr(rem, cpos + 1, 40)
    if (match(tail, /^[A-Za-z0-9_-]+/)) {
      tlen = RLENGTH
      if (!is_digit(prev) && dlen >= 8 && dlen <= 10 && tlen == 35) {
        tok = substr(rem, dstart, dlen) ":" substr(tail, 1, tlen)
        if (!is_placeholder(tok)) return 1
      }
    }
    rem = substr(rem, cpos + 1)
  }
  return 0
}

function has_real_secret(s) {
  if (!(s ~ /(AKIA|gh[pousr]_|github_pat_|sk-|sk_live_|rk_live_|AIza|PRIVATE KEY|[0-9]:[A-Za-z0-9_-])/)) return 0
  if (match(s, /-----BEGIN (RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----/)) return 1
  if (check_pattern_tokens(s, "AKIA[0-9A-Z]+", 20, 0)) return 1
  if (check_pattern_tokens(s, "gh[pousr]_[A-Za-z0-9_]+", 24, 0)) return 1
  if (check_pattern_tokens(s, "github_pat_[A-Za-z0-9_]+", 31, 0)) return 1
  if (check_pattern_tokens(s, "sk-[A-Za-z0-9_-]+", 23, 1)) return 1
  if (check_pattern_tokens(s, "(sk_live_|rk_live_)[A-Za-z0-9_]+", 24, 1)) return 1
  if (check_pattern_tokens(s, "AIza[A-Za-z0-9_-]+", 39, 0)) return 1
  if (check_telegram(s)) return 1
  return 0
}

function is_sensitive_path(p) {
  if (p ~ /(^|\/)\.env\.(example|sample|template)$/) return 0
  if (p ~ /(^|\/)\.env(\.[^\/]+)?$/) return 1
  if (p ~ /(^|\/).*\.(pem|key|p12|pfx)$/) return 1
  if (p ~ /(^|\/)id_(rsa|ed25519)$/) return 1
  if (p ~ /(^|\/)credentials\.json$/) return 1
  return 0
}

function is_process_path(p) {
  if (p ~ /(^|\/)\.devflow(\/|\.|$)/) return 1
  if (p ~ /(^|\/)PROJECT\.md(\..*|~)?$/) return 1
  if (p ~ /(^|\/)LEARNINGS\.md(\..*|~)?$/) return 1
  return 0
}

function unquote_git_path(p,   inner, out, i, n, ch, nxt) {
  if (substr(p, 1, 1) == "\"" && substr(p, length(p), 1) == "\"") {
    inner = substr(p, 2, length(p) - 2)
    out = ""
    n = length(inner)
    for (i = 1; i <= n; i++) {
      ch = substr(inner, i, 1)
      if (ch == "\\" && i < n) {
        nxt = substr(inner, i + 1, 1)
        if (nxt == "\"" || nxt == "\\") {
          out = out nxt
          i++
          continue
        }
      }
      out = out ch
    }
    return out
  }
  return p
}
'

failed=0

# 1. 全量扫描时检查当前已跟踪的敏感文件、过程文件及工作树中的密钥特征
if [ "$full_scan" -eq 1 ]; then
  cur_sens=""
  cur_proc=""
  while IFS= read -r -d '' file; do
    if is_sensitive_path_sh "$file"; then
      cur_sens="${cur_sens}${file}"$'\n'
    fi
    if [ "$mode" = "public" ] && is_process_path_sh "$file"; then
      cur_proc="${cur_proc}${file}"$'\n'
    fi
  done < <(gitq ls-files -z)

  if [ -n "$cur_sens" ]; then
    echo "不合格：以下敏感文件正被 git 跟踪，请先移除并加入 .gitignore："
    printf '%s' "$cur_sens"
    failed=1
  fi

  if [ "$mode" = "public" ] && [ -n "$cur_proc" ]; then
    echo "不合格：公开仓库中以下过程文件（含备份副本）正被 git 跟踪："
    printf '%s' "$cur_proc"
    failed=1
  fi

  # 粗筛当前已跟踪文本文件，再用 awk 精确校验边界和占位符（不打印明文）
  cur_secret_hits=""
  prefilter_regex='AKIA|gh[pousr]_|github_pat_|sk-|sk_live_|rk_live_|AIza|PRIVATE KEY|[0-9]{8,10}:[A-Za-z0-9_-]{35}'
  tmp_grep="$(mktemp "${TMPDIR:-/tmp}/rel_grep.XXXXXX")"
  trap 'rm -f "$tmp_grep"' EXIT
  set +e
  gitq grep --no-color -I -n -E -z "$prefilter_regex" > "$tmp_grep" 2>/dev/null
  grep_rc=$?
  set -e
  if [ "$grep_rc" -eq 0 ]; then
    awk_grep_prog="${AWK_SECRET_FUNCS}"'
      {
        if (NF >= 3) {
          file = $1
          lineno = $2
          content = substr($0, length(file) + length(lineno) + 3)
          if (has_real_secret(content)) {
            print file ":" lineno
          }
        }
      }
    '
    cur_secret_hits="$(tr '\0' '\037' < "$tmp_grep" | awk -F $'\037' "$awk_grep_prog")"
  elif [ "$grep_rc" -gt 1 ]; then
    rm -f "$tmp_grep"
    echo "错误：扫描当前文件时 git grep 执行失败（退出码 ${grep_rc}）" >&2
    exit 2
  fi
  rm -f "$tmp_grep"
  trap - EXIT

  if [ -n "$cur_secret_hits" ]; then
    echo "不合格：以下当前文件疑似包含硬编码密钥或私钥（已隐去明文，请逐条核实）："
    printf '%s\n' "$cur_secret_hits"
    failed=1
  fi
fi

# 2. 公开仓库模式下始终检查本地过程文件（含备份副本）是否已被忽略
if [ "$mode" = "public" ]; then
  unignored_proc=""
  while IFS= read -r -d '' ufile; do
    if is_process_path_sh "$ufile"; then
      unignored_proc="${unignored_proc}${ufile}"$'\n'
    fi
  done < <(gitq ls-files --others --exclude-standard -z)

  if [ -n "$unignored_proc" ]; then
    echo "不合格：本地存在以下未忽略的过程文件（含备份副本），请加入 .gitignore 或 .git/info/exclude："
    printf '%s' "$unignored_proc"
    failed=1
  fi
fi

# 3. 单次 git log 扫描检查范围内的提交历史（敏感文件、过程文件、新增行与合并提交新内容）
if [ "$has_head" -eq 1 ] && [ "$commit_count" -gt 0 ]; then
  awk_hist_prog="${AWK_SECRET_FUNCS}"'
    function record_sens(rev, path,   k) {
      k = rev "\t" path
      if (!(k in seen_sens)) {
        seen_sens[k] = 1
        sens_list[++sens_n] = rev " " path
      }
    }
    function record_proc(rev, path,   k) {
      k = rev "\t" path
      if (!(k in seen_proc)) {
        seen_proc[k] = 1
        proc_list[++proc_n] = rev " " path
      }
    }
    function record_sec(rev, path,   k) {
      k = rev "\t" path
      if (!(k in seen_sec)) {
        seen_sec[k] = 1
        sec_list[++sec_n] = rev " " path
      }
    }
    function extract_plus_path(raw,   p) {
      if (raw == "/dev/null") return ""
      p = unquote_git_path(raw)
      if (substr(p, 1, 2) == "b/") return substr(p, 3)
      return p
    }

    /^__DEVFLOW_COMMIT__ / {
      cur_commit = substr($0, 20)
      cur_file = ""
      in_hunk = 0
      plus_prefix = "+"
      next
    }

    !in_hunk && /^:+[0-9]/ {
      tab_pos = index($0, "\t")
      if (tab_pos > 0) {
        meta = substr($0, 1, tab_pos - 1)
        rest = substr($0, tab_pos + 1)
        n_meta = split(meta, mp, " ")
        status = mp[n_meta]
        tab2 = index(rest, "\t")
        raw_p = (tab2 > 0) ? substr(rest, tab2 + 1) : rest
        path = unquote_git_path(raw_p)
        if (status !~ /^D+$/) {
          if (is_sensitive_path(path)) record_sens(cur_commit, path)
          if (check_proc == 1 && is_process_path(path)) record_proc(cur_commit, path)
        }
      }
      next
    }

    /^diff --cc / {
      cur_file = ""
      in_hunk = 0
      next
    }

    /^diff --git / {
      cur_file = ""
      in_hunk = 0
      plus_prefix = "+"
      next
    }

    /^\+\+\+ / && !in_hunk {
      cur_file = extract_plus_path(substr($0, 5))
      next
    }

    /^@@ / {
      in_hunk = 1
      plus_prefix = "+"
      next
    }

    /^@@@+ / {
      in_hunk = 1
      match($0, /^@+/)
      n_parents = RLENGTH - 1
      plus_prefix = ""
      for (i = 1; i <= n_parents; i++) plus_prefix = plus_prefix "+"
      next
    }

    in_hunk && cur_file != "" {
      plen = length(plus_prefix)
      if (substr($0, 1, plen) == plus_prefix) {
        added = substr($0, plen + 1)
        if (has_real_secret(added)) {
          record_sec(cur_commit, cur_file)
        }
      }
      next
    }

    END {
      if (sens_n > 0) {
        print "SECTION:SENS"
        for (i = 1; i <= sens_n; i++) print sens_list[i]
      }
      if (proc_n > 0) {
        print "SECTION:PROC"
        for (i = 1; i <= proc_n; i++) print proc_list[i]
      }
      if (sec_n > 0) {
        print "SECTION:SEC"
        for (i = 1; i <= sec_n; i++) print sec_list[i]
      }
    }
  '

  hist_report="$(
    gitq log --no-color --format='__DEVFLOW_COMMIT__ %H' --raw -p --cc -U0 --no-textconv --no-ext-diff "${rev_args[@]}" \
    | awk -v check_proc="$([ "$mode" = "public" ] && echo 1 || echo 0)" "$awk_hist_prog"
  )"

  if [ -n "$hist_report" ]; then
    while IFS= read -r line; do
      case "$line" in
        SECTION:SENS)
          echo "不合格：检查范围内历史提交包含以下敏感文件（提交号 文件名）："
          failed=1
          ;;
        SECTION:PROC)
          echo "不合格：检查范围内历史提交包含以下过程文件（含备份副本，提交号 文件名）："
          failed=1
          ;;
        SECTION:SEC)
          echo "不合格：检查范围内历史提交的新增行疑似包含硬编码密钥或私钥（已隐去明文，提交号 文件名）："
          failed=1
          ;;
        *)
          printf '%s\n' "$line"
          ;;
      esac
    done <<< "$hist_report"
  fi
fi

# 4. 公开模式下提示检查范围内的非匿名提交邮箱（脱敏，不影响返回码）
if [ "$mode" = "public" ] && [ "$has_head" -eq 1 ] && [ "$commit_count" -gt 0 ]; then
  awk_email_prog='
    function is_noreply(e,   low) {
      low = tolower(e)
      if (low == "") return 1
      if (index(low, "noreply@") == 1) return 1
      if (length(low) >= 25 && substr(low, length(low) - 24) == "@users.noreply.github.com") return 1
      return 0
    }
    function mask_email(e,   at, lp, dom, keep) {
      at = index(e, "@")
      if (at > 1) {
        lp = substr(e, 1, at - 1)
        dom = substr(e, at + 1)
        keep = (length(lp) >= 2) ? substr(lp, 1, 2) : substr(lp, 1, 1)
        return keep "***@" dom
      }
      keep = (length(e) >= 2) ? substr(e, 1, 2) : substr(e, 1, 1)
      return keep "***"
    }
    function record_email(rev, raw,   low, ck) {
      if (is_noreply(raw)) return
      low = tolower(raw)
      ck = rev "\t" low
      if (ck in seen_commit_email) return
      seen_commit_email[ck] = 1
      if (!(low in cnt)) {
        order[++n_ord] = low
        sample[low] = raw
      }
      cnt[low]++
    }
    {
      rev = $1
      if (NF >= 2) record_email(rev, $2)
      if (NF >= 3) record_email(rev, $3)
    }
    END {
      for (i = 1; i <= n_ord; i++) {
        k = order[i]
        print "  " mask_email(sample[k]) "（" cnt[k] " 个提交）"
      }
    }
  '
  email_hints="$(
    gitq log --no-color --format='%H%x09%ae%x09%ce' "${rev_args[@]}" \
    | awk -F '\t' "$awk_email_prog"
  )"
  if [ -n "$email_hints" ]; then
    echo "人工复核提示：检查范围内以下提交邮箱非匿名邮箱（已脱敏，不影响返回码）："
    printf '%s\n' "$email_hints"
  fi
fi

if [ "$failed" -ne 0 ]; then
  exit 1
fi

echo "合格：发布前仓库卫生与密钥特征检查通过（模式：${mode}）"
