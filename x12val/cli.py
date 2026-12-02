"""Command-line entry point. Exit 0 = no errors, 1 = errors found, 2 = usage problem.

Commands:
    x12val [options] PATH...          validate files and folders (default command)
    x12val ack FILE                   write a 997 functional acknowledgment
    x12val explain RULE-ID            describe a rule with a bad and a good example
    x12val diff FILE_A FILE_B         compare two files segment by segment
"""
import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from .validator import RULES, validate

EXTENSIONS = {".edi", ".x12", ".txt", ".dat"}
COMMANDS = ("ack", "explain", "diff")
MAX_BYTES = 52428800  # 50 MB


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


def read(path):
    return Path(path).read_text(encoding="utf-8", errors="replace")


def emit(text, output):
    """Write text to the output file (UTF-8), or to stdout when output is None."""
    if output:
        Path(output).write_text(text, encoding="utf-8", newline="\n")
    else:
        sys.stdout.write(text)


def get_config(path):
    """Return (config, None) or (None, exit code) after it prints the problem."""
    if not path:
        return None, None
    from .rules_config import load_config
    try:
        return load_config(path), None
    except (OSError, ValueError) as exc:
        print(f"x12val: rules config: {exc}", file=sys.stderr)
        return None, 2


def get_codes(path):
    """Return (code lists, None) or (None, exit code) after it prints the problem."""
    if not path:
        return None, None
    from .codes import load_codes
    try:
        return load_codes(path), None
    except (OSError, ValueError) as exc:
        print(f"x12val: codes config: {exc}", file=sys.stderr)
        return None, 2


def main(argv=None):
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv and argv[0] in COMMANDS:
        return {"ack": cmd_ack, "explain": cmd_explain, "diff": cmd_diff}[argv[0]](argv[1:])
    return cmd_validate(argv)


def cmd_validate(argv):
    ap = argparse.ArgumentParser(
        prog="x12val", description="Validate X12 940/945/846/947/856/944 warehouse files.",
        epilog="Other commands: x12val ack FILE | x12val explain RULE-ID | x12val diff FILE_A FILE_B")
    ap.add_argument("paths", nargs="*", help="files or folders (.edi, .x12, .txt, .dat)")
    ap.add_argument("--format", choices=["text", "json", "junit", "html", "sarif"], default="text")
    ap.add_argument("--list-rules", action="store_true", help="print the rule catalog and exit")
    ap.add_argument("--rules-config", metavar="JSON", help="JSON file that enables, disables, or re-grades rules")
    ap.add_argument("--codes-config", metavar="JSON", help="JSON file that adds or replaces codes in the code lists")
    ap.add_argument("--max-bytes", type=int, default=MAX_BYTES, metavar="N",
                    help=f"refuse a file larger than N bytes (default {MAX_BYTES})")
    ap.add_argument("-o", "--output", metavar="FILE", help="write the report to FILE (UTF-8) in place of stdout")
    args = ap.parse_args(argv)

    config, code = get_config(args.rules_config)
    if code:
        return code
    codes, code = get_codes(args.codes_config)
    if code:
        return code
    if args.list_rules:
        for rule, (severity, text) in RULES.items():
            if config:
                enabled, severity = config[rule]
                severity = severity if enabled else "off"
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

    if args.max_bytes < 1:
        print("x12val: --max-bytes must be 1 or more", file=sys.stderr)
        return 2
    for f in files:
        if f.stat().st_size > args.max_bytes:
            print(f"x12val: file is larger than --max-bytes {args.max_bytes}: {f.as_posix()}", file=sys.stderr)
            return 2

    sources = [(f.as_posix(), f) for f in files]  # validate reads each file in blocks
    names = [name for name, _ in sources]
    findings = validate(sources, config, codes)
    errors = sum(f.severity == "error" for f in findings)
    warnings = len(findings) - errors

    if args.format == "json":
        text = json.dumps({
            "files": names,
            "summary": {"files": len(sources), "errors": errors, "warnings": warnings},
            "findings": [asdict(f) for f in findings],
        }, indent=2) + "\n"
    elif args.format == "junit":
        from .reports import junit
        text = junit(names, findings, config)
    elif args.format == "html":
        from .reports import html_report
        text = html_report(names, findings)
    elif args.format == "sarif":
        from .reports import sarif
        text = sarif(findings, config)
    else:
        lines = []
        for f in findings:
            where = f"seg {f.segment} {f.segment_id}" if f.segment else "file"
            lines.append(f"{f.file}: {where}: {f.severity.upper()} {f.rule}: {f.message}")
        lines.append(f"{len(sources)} file(s), {errors} error(s), {warnings} warning(s)")
        text = "\n".join(lines) + "\n"
    emit(text, args.output)
    return 1 if errors else 0


def cmd_ack(argv):
    ap = argparse.ArgumentParser(prog="x12val ack", description="Write a 997 functional acknowledgment for one X12 file.")
    ap.add_argument("file")
    ap.add_argument("--control", type=int, default=1, help="ISA13/GS06 control number of the 997 (default 1)")
    ap.add_argument("--rules-config", metavar="JSON")
    ap.add_argument("--codes-config", metavar="JSON")
    ap.add_argument("-o", "--output", metavar="FILE")
    args = ap.parse_args(argv)
    config, code = get_config(args.rules_config)
    if code:
        return code
    codes, code = get_codes(args.codes_config)
    if code:
        return code
    if not 0 < args.control < 10 ** 9:
        print("x12val: --control must be 1 to 999999999", file=sys.stderr)
        return 2
    from .ack import build_997
    try:
        text, statuses = build_997(Path(args.file).as_posix(), read(args.file), args.control, config, codes=codes)
    except OSError:
        print(f"x12val: cannot read file: {args.file}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"x12val: {exc}", file=sys.stderr)
        return 2
    emit(text, args.output)
    # Exit 1 when one or more groups are not fully accepted (R or P).
    return 1 if any(s in ("R", "P") for s in statuses) else 0


def cmd_explain(argv):
    ap = argparse.ArgumentParser(prog="x12val explain", description="Describe a rule with a bad and a good example.")
    ap.add_argument("rule", help="rule ID, for example QTY001")
    args = ap.parse_args(argv)
    from .explain import explain
    try:
        print(explain(args.rule))
    except KeyError:
        print(f"x12val: unknown rule ID '{args.rule}'; see x12val --list-rules", file=sys.stderr)
        return 2
    return 0


def cmd_diff(argv):
    ap = argparse.ArgumentParser(prog="x12val diff", description="Compare two X12 files segment by segment.")
    ap.add_argument("file_a")
    ap.add_argument("file_b")
    ap.add_argument("--ignore-control", action="store_true",
                    help="ignore control numbers, dates, and times in ISA, GS, ST, SE, GE, IEA")
    args = ap.parse_args(argv)
    from .diff import diff_texts
    try:
        lines = diff_texts(read(args.file_a), read(args.file_b), args.ignore_control)
    except OSError as exc:
        print(f"x12val: cannot read file: {exc.filename}", file=sys.stderr)
        return 2
    for line in lines:
        print(line)
    print(f"{len(lines)} difference(s)")
    return 1 if lines else 0
