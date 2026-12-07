#!/usr/bin/env python3
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from build_full_package import render_html  # noqa: E402
from rebuttal_rules import (  # noqa: E402
    configure_utf8_stdio,
    get_valid_unit_exceptions,
    load_user_confirmations,
    validate_project_structure,
)


def main() -> int:
    configure_utf8_stdio()
    parser = argparse.ArgumentParser(description="Render final hierarchical HTML from atomic JSON units")
    parser.add_argument("--project-root", required=True)
    parser.add_argument("--output-html", required=True)
    parser.add_argument("--title", default="Reviewer Response Full Package")
    args = parser.parse_args()

    root = Path(args.project_root)
    out = Path(args.output_html)
    if out.exists() and out.is_dir():
        sys.stderr.write(f"ERROR: output_html is an existing directory: {out}\n")
        return 2

    struct, struct_err = validate_project_structure(
        root,
        require_email=True,
        require_project_state=False,
    )
    if struct_err is not None or struct is None:
        sys.stderr.write(f"ERROR: {struct_err}\n")
        return 2

    ledger, ledger_err = load_user_confirmations(root)
    if ledger_err is not None:
        sys.stderr.write(f"ERROR: {ledger_err}\n")
        return 2

    units = struct["units"]
    index_data = struct["index"]
    user_exceptions = {
        u["unit_id"]: get_valid_unit_exceptions(u, ledger=ledger)
        for u in struct["comment_units"]
    }

    try:
        html = render_html(
            project_title=args.title,
            index_data=index_data,
            units=units,
            user_exceptions=user_exceptions,
        )
    except Exception as exc:
        sys.stderr.write(f"ERROR: failed to render html ({exc.__class__.__name__}: {exc})\n")
        return 2

    tmp_path = out.parent / f".{out.name}.{os.getpid()}.tmp"
    try:
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp_path.write_text(html, encoding="utf-8")
        os.replace(tmp_path, out)
    except OSError as exc:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        sys.stderr.write(f"ERROR: failed to write output html ({out}): {exc}\n")
        return 2

    print(f"WROTE html: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
