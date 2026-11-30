#!/usr/bin/env python3
"""Deterministic P3 closing gate for nsfc-proposal (INTERFACE §4.3).

Validates P3_1 (or all P3_*.md) via deterministic subscripts and issues
`<root>/.review_pass/P3_1.json` on pass so `context_guard_core.py` F10
unblocks P3_2–P6 without requiring an extra P3 blind-review subagent.

Exit codes:
  0 — all 4 deterministic checks passed; `.review_pass/P3_1.json` atomically written
  1 — business check failed; stale `.review_pass/P3_1.json` atomically removed if present
  2 — CLI argument or environment/input error; `.review_pass/` untouched
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PLACEHOLDERS = ("CITE_PENDING", "DATA_PENDING", "【待")
REQUIRED_SUBSCRIPTS = ("consistency_mapper.py", "humanizer_zh.py", "word_counter.py")
CORE_SUBSCRIPTS = ("humanizer_zh.py", "word_counter.py")

_SAFE_SECTION_RE = re.compile(r"^[0-9A-Za-z_\u4e00-\u9fff][0-9A-Za-z_\u4e00-\u9fff.\-]{0,127}$")
_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
try:  # 与 prewrite_gate.py 同口径：老项目缺模块时按国自然最严口径收敛
    import structure_profile as _structure_profile
except ImportError:
    _structure_profile = None


def _v_rules_off(root: Path) -> bool:
    """HRCK-V-RULES 是否已合法豁免（fail-safe 收紧为 False）。"""
    if _structure_profile is None:
        return False
    try:
        return bool(_structure_profile.v_rules_disabled(root))
    except Exception:
        return False


class EnvError(Exception):
    """Parameter or environment error -> exit 2 without touching .review_pass/."""


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _resolve_subscript(name: str, project_root: Path) -> Path:
    candidates = (
        Path(__file__).resolve().parent / name,
        project_root / "scripts" / name,
    )
    for cand in candidates:
        if cand.is_file():
            return cand
    raise EnvError(
        f"缺少必需子脚本 {name}（已查找 {candidates[0]} 与 {candidates[1]}）"
    )


def _run_py(
    script: Path,
    args: list[str],
    *,
    cwd: Path | None = None,
    timeout: int = 120,
) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    try:
        return subprocess.run(
            [sys.executable, str(script), *args],
            cwd=str(cwd) if cwd is not None else None,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise EnvError(f"执行子脚本 {script.name} 失败：{exc}") from exc


def _parse_json_output(raw: str, label: str) -> Any:
    text = (raw or "").strip()
    if not text:
        raise EnvError(f"{label} stdout 为空，无法解析 JSON")
    try:
        return json.loads(text)
    except ValueError as exc:
        raise EnvError(f"{label} stdout 无法解析为合法 JSON：{exc}") from exc


def _atomic_write_json(target: Path, payload: dict[str, Any]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    serialized = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix=f".{target.name}.", suffix=".tmp", dir=str(target.parent)
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(serialized)
        os.replace(tmp_path, target)
    except BaseException:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def _remove_stale_marker(marker_path: Path) -> bool:
    try:
        if marker_path.exists() or marker_path.is_symlink():
            marker_path.unlink()
            return True
    except FileNotFoundError:
        return False
    return False


def _validate_section_id(raw: str) -> str:
    """校验自定义 --section 安全标识符，拒绝路径穿越、非法字符与 Windows 保留名。"""
    if not isinstance(raw, str) or not raw or raw != raw.strip():
        raise EnvError(f"--section 非法（不能为空或含首尾空白）：{raw!r}")
    if (
        ".." in raw
        or "/" in raw
        or "\\" in raw
        or ":" in raw
        or "\x00" in raw
        or raw.startswith(".")
        or raw.endswith(".")
    ):
        raise EnvError(f"--section 含非法路径字符：{raw!r}")
    if not _SAFE_SECTION_RE.fullmatch(raw):
        raise EnvError(
            f"--section 须符合安全标识符格式（中英文、数字、下划线、连字符、单点，长度 1–128）：{raw!r}"
        )
    base_name = raw.split(".", 1)[0].upper()
    if base_name in _WINDOWS_RESERVED_NAMES:
        raise EnvError(f"--section 不允许使用 Windows 保留名：{raw!r}")
    return raw


def _resolve_custom_section_file(sections_dir: Path, section_id: str) -> Path:
    """唯一匹配 sections/<section_id>.md 或 sections/<section_id>_*.md；缺失或歧义均抛出 EnvError。"""
    exact = sections_dir / f"{section_id}.md"
    prefixed = sorted(p for p in sections_dir.glob(f"{section_id}_*.md") if p.is_file())
    matches: list[Path] = []
    if exact.is_file():
        matches.append(exact)
    for cand in prefixed:
        if cand != exact:
            matches.append(cand)
    if not matches:
        raise EnvError(
            f"未在 {sections_dir} 下找到 {section_id}.md 或 {section_id}_*.md 文件"
        )
    if len(matches) > 1:
        names = ", ".join(p.name for p in matches)
        raise EnvError(
            f"sections/ 下匹配到多个 {section_id} 章节文件（歧义）：{names}"
        )
    target = matches[0]
    if target.resolve().parent != sections_dir.resolve():
        raise EnvError(f"章节文件路径越界：{target}")
    return target


def _validate_environment(
    root: Path,
    scope: str,
    min_words: int,
    *,
    skip_consistency: bool = False,
    section: str | None = None,
) -> tuple[Path, Path | None, dict[str, Path], Path | None]:
    if section is not None:
        section = _validate_section_id(section)
    elif scope not in ("P3_1", "all"):
        raise EnvError(f"--scope 非法：{scope!r}（仅允许 P3_1 或 all）")
    if min_words < 1:
        raise EnvError(f"--min-words 须为正整数（>= 1），实际：{min_words}")
    if not root.exists() or not root.is_dir():
        raise EnvError(f"--root 不存在或不是目录：{root}")

    sections_dir = root / "sections"
    if not sections_dir.exists() or not sections_dir.is_dir():
        raise EnvError(f"缺少 sections 目录：{sections_dir}")

    cmap_path: Path | None = None
    if not skip_consistency:
        cmap_path = root / "data" / "consistency_map.json"
        if not cmap_path.exists() or not cmap_path.is_file():
            raise EnvError(f"缺少一致性映射表：{cmap_path}")
        try:
            cmap_data = json.loads(cmap_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise EnvError(f"一致性映射表不可读或 JSON 损坏（{cmap_path}）：{exc}") from exc
        if not isinstance(cmap_data, dict):
            raise EnvError(f"一致性映射表顶层须为 JSON 对象：{cmap_path}")

    needed = CORE_SUBSCRIPTS if skip_consistency else REQUIRED_SUBSCRIPTS
    subscripts = {name: _resolve_subscript(name, root) for name in needed}

    if section is not None:
        target_path = _resolve_custom_section_file(sections_dir, section)
        return sections_dir, cmap_path, subscripts, target_path

    p3_1_matches = sorted(
        p for p in sections_dir.glob("P3_1_*.md") if p.is_file()
    )
    if len(p3_1_matches) > 1:
        names = ", ".join(p.name for p in p3_1_matches)
        raise EnvError(f"sections/ 下匹配到多个 P3_1_*.md 文件（歧义）：{names}")

    p3_1_path = p3_1_matches[0] if p3_1_matches else None
    return sections_dir, cmap_path, subscripts, p3_1_path


def _run_custom_section_gate(
    root: Path,
    section_id: str,
    min_words: int,
    skip_consistency: bool,
    sections_dir: Path,
    cmap_path: Path | None,
    subscripts: dict[str, Path],
    target_path: Path,
) -> tuple[int, dict[str, Any]]:
    review_pass_dir = root / ".review_pass"
    marker_path = review_pass_dir / f"{section_id}.json"
    if marker_path.resolve().parent != review_pass_dir.resolve():
        raise EnvError(f"标记文件路径越界：{marker_path}")

    checks: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    word_count = 0

    # Check 1: section_word_count
    wc_proc = _run_py(subscripts["word_counter.py"], ["count", str(target_path)])
    if wc_proc.returncode != 0:
        raise EnvError(
            f"word_counter.py count 返回异常 rc={wc_proc.returncode}：{wc_proc.stderr.strip()}"
        )
    raw_count = (wc_proc.stdout or "").strip()
    try:
        word_count = int(raw_count)
    except ValueError as exc:
        raise EnvError(
            f"word_counter.py count 输出无法解析为整数：{raw_count!r}"
        ) from exc
    if word_count < min_words:
        checks.append({"name": "section_word_count", "ok": False, "rc": 1})
        failures.append(
            {
                "check": "section_word_count",
                "code": "below_min_words",
                "message": f"{target_path.name} 字数 {word_count} 低于最低阈值 {min_words}",
            }
        )
    else:
        checks.append({"name": "section_word_count", "ok": True, "rc": 0})

    # Check 2: consistency_phase3 (skipped when HRCK-V-RULES is disabled)
    if skip_consistency:
        checks.append(
            {
                "name": "consistency_phase3",
                "ok": True,
                "rc": 0,
                "skipped": True,
                "reason": "v_rules_disabled",
            }
        )
    else:
        assert cmap_path is not None
        cm_proc = _run_py(
            subscripts["consistency_mapper.py"],
            ["--path", str(cmap_path), "validate", "--phase", "3"],
        )
        if cm_proc.returncode == 2:
            raise EnvError(
                f"consistency_mapper.py validate --phase 3 环境错误：{cm_proc.stderr.strip()}"
            )
        if cm_proc.returncode != 0:
            checks.append(
                {"name": "consistency_phase3", "ok": False, "rc": cm_proc.returncode}
            )
            detail = (cm_proc.stderr or cm_proc.stdout or "").strip()[:300]
            failures.append(
                {
                    "check": "consistency_phase3",
                    "code": "consistency_phase3_failed",
                    "message": f"consistency_mapper.py validate --phase 3 失败（rc={cm_proc.returncode}）：{detail}",
                }
            )
        else:
            checks.append({"name": "consistency_phase3", "ok": True, "rc": 0})

    # Check 3: humanizer_scan
    humanizer_ok = True
    cmd_args = ["scan", str(target_path)]
    if target_path.name.startswith("P3_3") or target_path.name.startswith("P3_4"):
        cmd_args.append("--allow-lists")
    h_proc = _run_py(subscripts["humanizer_zh.py"], cmd_args)
    if h_proc.returncode != 0:
        raise EnvError(
            f"humanizer_zh.py scan {target_path.name} 异常退出 rc={h_proc.returncode}：{h_proc.stderr.strip()}"
        )
    h_data = _parse_json_output(h_proc.stdout, f"humanizer_zh.py scan {target_path.name}")
    if not isinstance(h_data, dict) or not isinstance(h_data.get("scan"), dict):
        raise EnvError(f"humanizer_zh.py scan {target_path.name} 缺少 scan 对象")
    issues = h_data["scan"].get("issues")
    if not isinstance(issues, list):
        raise EnvError(f"humanizer_zh.py scan {target_path.name} 缺少 scan.issues 列表")
    err_issues = [
        it
        for it in issues
        if isinstance(it, dict) and it.get("severity") == "ERROR"
    ]
    if err_issues:
        humanizer_ok = False
        codes = sorted({str(it.get("code", "unknown")) for it in err_issues})
        failures.append(
            {
                "check": "humanizer_scan",
                "code": "humanizer_error",
                "message": f"{target_path.name} 检出 {len(err_issues)} 处 ERROR 级写作/标点违规：{', '.join(codes)}",
            }
        )
    checks.append(
        {"name": "humanizer_scan", "ok": humanizer_ok, "rc": 0 if humanizer_ok else 1}
    )

    # Check 4: placeholders
    ph_ok = True
    try:
        content = target_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise EnvError(f"无法按 UTF-8 读取章节文件 {target_path}：{exc}") from exc
    hits = [tok for tok in PLACEHOLDERS if tok in content]
    if hits:
        ph_ok = False
        failures.append(
            {
                "check": "placeholders",
                "code": "placeholder_found",
                "message": f"{target_path.name} 含未清零占位符：{', '.join(hits)}",
            }
        )
    checks.append({"name": "placeholders", "ok": ph_ok, "rc": 0 if ph_ok else 1})

    if failures:
        stale_removed = _remove_stale_marker(marker_path)
        return 1, {
            "ok": False,
            "passed": False,
            "section": section_id,
            "scope": "section",
            "word_count": word_count,
            "marker_path": str(marker_path.resolve()),
            "stale_marker_removed": stale_removed,
            "checks": checks,
            "failures": failures,
        }

    section_sha256 = "sha256:" + hashlib.sha256(target_path.read_bytes()).hexdigest()
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    marker_payload = {
        "passed": True,
        "mode": "deterministic_p3_gate",
        "section": section_id,
        "scope": "section",
        "section_file": f"sections/{target_path.name}",
        "section_sha256": section_sha256,
        "word_count": word_count,
        "checks": checks,
        "timestamp": now_iso,
    }
    _atomic_write_json(marker_path, marker_payload)
    return 0, {
        "ok": True,
        "passed": True,
        "section": section_id,
        "scope": "section",
        "word_count": word_count,
        "marker_path": str(marker_path.resolve()),
        "stale_marker_removed": False,
        "checks": checks,
        "failures": [],
    }


def run_gate(
    root: Path,
    scope: str,
    min_words: int,
    section: str | None = None,
) -> tuple[int, dict[str, Any]]:
    skip_consistency = _v_rules_off(root)
    sections_dir, cmap_path, subscripts, target_path = _validate_environment(
        root, scope, min_words, skip_consistency=skip_consistency, section=section
    )
    if section is not None:
        assert target_path is not None
        return _run_custom_section_gate(
            root=root,
            section_id=section,
            min_words=min_words,
            skip_consistency=skip_consistency,
            sections_dir=sections_dir,
            cmap_path=cmap_path,
            subscripts=subscripts,
            target_path=target_path,
        )
    p3_1_path = target_path
    marker_path = root / ".review_pass" / "P3_1.json"

    checks: list[dict[str, Any]] = []
    failures: list[dict[str, str]] = []
    p3_1_word_count = 0

    # Check 1: p3_1_word_count
    if p3_1_path is None:
        checks.append({"name": "p3_1_word_count", "ok": False, "rc": 1})
        failures.append(
            {
                "check": "p3_1_word_count",
                "code": "missing_p3_1",
                "message": f"未在 {sections_dir} 下找到 P3_1_*.md 文件",
            }
        )
    else:
        wc_proc = _run_py(subscripts["word_counter.py"], ["count", str(p3_1_path)])
        if wc_proc.returncode != 0:
            raise EnvError(
                f"word_counter.py count 返回异常 rc={wc_proc.returncode}：{wc_proc.stderr.strip()}"
            )
        raw_count = (wc_proc.stdout or "").strip()
        try:
            p3_1_word_count = int(raw_count)
        except ValueError as exc:
            raise EnvError(
                f"word_counter.py count 输出无法解析为整数：{raw_count!r}"
            ) from exc
        if p3_1_word_count < min_words:
            checks.append({"name": "p3_1_word_count", "ok": False, "rc": 1})
            failures.append(
                {
                    "check": "p3_1_word_count",
                    "code": "below_min_words",
                    "message": f"{p3_1_path.name} 字数 {p3_1_word_count} 低于最低阈值 {min_words}",
                }
            )
        else:
            checks.append({"name": "p3_1_word_count", "ok": True, "rc": 0})

    # Check 2: consistency_phase3 (skipped when HRCK-V-RULES is disabled)
    if skip_consistency:
        checks.append(
            {
                "name": "consistency_phase3",
                "ok": True,
                "rc": 0,
                "skipped": True,
                "reason": "v_rules_disabled",
            }
        )
    else:
        assert cmap_path is not None
        cm_proc = _run_py(
            subscripts["consistency_mapper.py"],
            ["--path", str(cmap_path), "validate", "--phase", "3"],
        )
        if cm_proc.returncode == 2:
            raise EnvError(
                f"consistency_mapper.py validate --phase 3 环境错误：{cm_proc.stderr.strip()}"
            )
        if cm_proc.returncode != 0:
            checks.append(
                {"name": "consistency_phase3", "ok": False, "rc": cm_proc.returncode}
            )
            detail = (cm_proc.stderr or cm_proc.stdout or "").strip()[:300]
            failures.append(
                {
                    "check": "consistency_phase3",
                    "code": "consistency_phase3_failed",
                    "message": f"consistency_mapper.py validate --phase 3 失败（rc={cm_proc.returncode}）：{detail}",
                }
            )
        else:
            checks.append({"name": "consistency_phase3", "ok": True, "rc": 0})

    # Target files for checks 3 & 4
    if scope == "P3_1":
        target_files = [p3_1_path] if p3_1_path is not None else []
    else:
        target_files = sorted(p for p in sections_dir.glob("P3_*.md") if p.is_file())

    # Check 3: humanizer_scan
    humanizer_ok = True
    for fpath in target_files:
        cmd_args = ["scan", str(fpath)]
        if fpath.name.startswith("P3_3") or fpath.name.startswith("P3_4"):
            cmd_args.append("--allow-lists")
        h_proc = _run_py(subscripts["humanizer_zh.py"], cmd_args)
        if h_proc.returncode != 0:
            raise EnvError(
                f"humanizer_zh.py scan {fpath.name} 异常退出 rc={h_proc.returncode}：{h_proc.stderr.strip()}"
            )
        h_data = _parse_json_output(h_proc.stdout, f"humanizer_zh.py scan {fpath.name}")
        if not isinstance(h_data, dict) or not isinstance(h_data.get("scan"), dict):
            raise EnvError(f"humanizer_zh.py scan {fpath.name} 缺少 scan 对象")
        issues = h_data["scan"].get("issues")
        if not isinstance(issues, list):
            raise EnvError(f"humanizer_zh.py scan {fpath.name} 缺少 scan.issues 列表")
        err_issues = [
            it
            for it in issues
            if isinstance(it, dict) and it.get("severity") == "ERROR"
        ]
        if err_issues:
            humanizer_ok = False
            codes = sorted({str(it.get("code", "unknown")) for it in err_issues})
            failures.append(
                {
                    "check": "humanizer_scan",
                    "code": "humanizer_error",
                    "message": f"{fpath.name} 检出 {len(err_issues)} 处 ERROR 级写作/标点违规：{', '.join(codes)}",
                }
            )
    if p3_1_path is None and scope == "P3_1":
        humanizer_ok = False
    checks.append(
        {"name": "humanizer_scan", "ok": humanizer_ok, "rc": 0 if humanizer_ok else 1}
    )

    # Check 4: placeholders_and_p3_4_limit
    ph_ok = True
    for fpath in target_files:
        try:
            content = fpath.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise EnvError(f"无法按 UTF-8 读取章节文件 {fpath}：{exc}") from exc
        hits = [tok for tok in PLACEHOLDERS if tok in content]
        if hits:
            ph_ok = False
            failures.append(
                {
                    "check": "placeholders_and_p3_4_limit",
                    "code": "placeholder_found",
                    "message": f"{fpath.name} 含未清零占位符：{', '.join(hits)}",
                }
            )

    if scope == "all":
        p3_4_files = sorted(p for p in sections_dir.glob("P3_4_*.md") if p.is_file())
        for p3_4 in p3_4_files:
            rel_file = f"sections/{p3_4.name}"
            chk_proc = _run_py(
                subscripts["word_counter.py"],
                ["check", "--root", str(root), "--file", rel_file],
                cwd=root,
            )
            if chk_proc.returncode != 0:
                raise EnvError(
                    f"word_counter.py check {rel_file} 异常退出 rc={chk_proc.returncode}：{chk_proc.stderr.strip()}"
                )
            chk_data = _parse_json_output(
                chk_proc.stdout, f"word_counter.py check {rel_file}"
            )
            if not isinstance(chk_data, dict) or "ok" not in chk_data:
                raise EnvError(
                    f"word_counter.py check {rel_file} 返回 JSON 缺少 ok 字段"
                )
            if chk_data.get("ok") is False:
                ph_ok = False
                failures.append(
                    {
                        "check": "placeholders_and_p3_4_limit",
                        "code": "p3_4_word_limit_exceeded",
                        "message": (
                            f"{p3_4.name} 字数 {chk_data.get('count')} "
                            f"超过上限 {chk_data.get('limit')}（来源：{chk_data.get('limit_source')}）"
                        ),
                    }
                )
    if p3_1_path is None and scope == "P3_1":
        ph_ok = False
    checks.append(
        {
            "name": "placeholders_and_p3_4_limit",
            "ok": ph_ok,
            "rc": 0 if ph_ok else 1,
        }
    )

    if failures:
        stale_removed = _remove_stale_marker(marker_path)
        return 1, {
            "ok": False,
            "passed": False,
            "section": "P3_1",
            "scope": scope,
            "p3_1_word_count": p3_1_word_count,
            "marker_path": str(marker_path.resolve()),
            "stale_marker_removed": stale_removed,
            "checks": checks,
            "failures": failures,
        }

    assert p3_1_path is not None
    p3_1_sha256 = "sha256:" + hashlib.sha256(p3_1_path.read_bytes()).hexdigest()
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    marker_payload = {
        "passed": True,
        "mode": "deterministic_p3_gate",
        "section": "P3_1",
        "scope": scope,
        "p3_1_file": f"sections/{p3_1_path.name}",
        "p3_1_sha256": p3_1_sha256,
        "p3_1_word_count": p3_1_word_count,
        "checks": checks,
        "timestamp": now_iso,
    }
    _atomic_write_json(marker_path, marker_payload)
    return 0, {
        "ok": True,
        "passed": True,
        "section": "P3_1",
        "scope": scope,
        "p3_1_word_count": p3_1_word_count,
        "marker_path": str(marker_path.resolve()),
        "stale_marker_removed": False,
        "checks": checks,
        "failures": [],
    }


def main() -> int:
    _configure_stdio()
    parser = argparse.ArgumentParser(
        description="Deterministic P3 gate and .review_pass/P3_1.json issuer for nsfc-proposal."
    )
    parser.add_argument("--root", required=True, help="NSFC project root directory")
    parser.add_argument(
        "--scope",
        default="all",
        choices=("P3_1", "all"),
        help="Validation scope: P3_1 (before writing P3_2) or all (full P3 closing)",
    )
    parser.add_argument(
        "--section",
        default=None,
        help="Optional custom section stem for non-NSFC templates (issues .review_pass/<section>.json)",
    )
    parser.add_argument(
        "--min-words",
        type=int,
        default=50,
        help="Minimum word count required for P3_1_*.md or custom --section (default: 50)",
    )
    args = parser.parse_args()

    try:
        rc, payload = run_gate(Path(args.root), args.scope, args.min_words, section=args.section)
    except EnvError as exc:
        print(f"P3_GATE_ENV_ERROR: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
