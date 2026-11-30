"""Command-line entry point. Exit 0 = no errors, 1 = errors found, 2 = usage problem."""
import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .validator import RULES, validate

EXTENSIONS = {".edi", ".x12", ".txt", ".dat"}


def collect(paths):
    files = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(f for f in p.rglob("*") if f.is_file() and f.suffix.lower() in EXTENSIONS)
        elif p.is_file():
            files.append(p)
        else:
            raise FileNotFoundError(p)
    return files


def main(argv=None):
    ap = argparse.ArgumentParser(prog="x12val", description="Validate X12 940/945/846/947 warehouse files.")
    ap.add_argument("paths", nargs="*", help="files or folders (.edi, .x12, .txt, .dat)")
    ap.add_argument("--format", choices=["text", "json"], default="text")
    ap.add_argument("--list-rules", action="store_true", help="print the rule catalog and exit")
    args = ap.parse_args(argv)

    if args.list_rules:
        for rule, (severity, text) in RULES.items():
            print(f"{rule}  {severity:<7}  {text}")
        return 0
    if not args.paths:
        ap.print_usage(sys.stderr)
        return 2
    try:
        files = collect(args.paths)
    except FileNotFoundError as exc:
        print(f"x12val: path not found: {exc}", file=sys.stderr)
        return 2
    if not files:
        print("x12val: no X12 files found", file=sys.stderr)
        return 2

    sources = [(f.as_posix(), f.read_text(encoding="utf-8", errors="replace")) for f in files]
    findings = validate(sources)
    errors = sum(f.severity == "error" for f in findings)
    warnings = len(findings) - errors

    if args.format == "json":
        print(json.dumps({
            "files": [name for name, _ in sources],
            "summary": {"files": len(sources), "errors": errors, "warnings": warnings},
            "findings": [asdict(f) for f in findings],
        }, indent=2))
    else:
        for f in findings:
            where = f"seg {f.segment} {f.segment_id}" if f.segment else "file"
            print(f"{f.file}: {where}: {f.severity.upper()} {f.rule}: {f.message}")
        print(f"{len(sources)} file(s), {errors} error(s), {warnings} warning(s)")
    return 1 if errors else 0
