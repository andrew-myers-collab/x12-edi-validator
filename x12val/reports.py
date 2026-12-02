"""JUnit XML and self-contained HTML reports."""
import html
import xml.etree.ElementTree as ET

from .validator import RULES


def enabled_rules(config):
    config = config or {}
    return [r for r in RULES if config.get(r, (True, None))[0]]


def junit(files, findings, config=None):
    """One <testsuite> per file and one <testcase> per enabled rule.

    An error finding is a <failure>. A warning keeps the test passing and goes to <system-out>.
    """
    rules = enabled_rules(config)
    root = ET.Element("testsuites", name="x12val")
    total_tests = total_fail = 0
    for name in files:
        mine = [f for f in findings if f.file == name]
        suite = ET.SubElement(root, "testsuite", name=name)
        failures = 0
        for rule in rules:
            case = ET.SubElement(suite, "testcase", classname=name, name=f"{rule} {RULES[rule][1]}")
            hits = [f for f in mine if f.rule == rule]
            errors = [f for f in hits if f.severity == "error"]
            lines = "\n".join(f"seg {f.segment} {f.segment_id}: {f.severity.upper()}: {f.message}" for f in hits)
            if errors:
                failures += 1
                fail = ET.SubElement(case, "failure", type=rule,
                                     message=f"{len(errors)} error(s): {errors[0].message}")
                fail.text = lines
            elif hits:
                ET.SubElement(case, "system-out").text = lines
        suite.set("tests", str(len(rules)))
        suite.set("failures", str(failures))
        suite.set("errors", "0")
        total_tests += len(rules)
        total_fail += failures
    root.set("tests", str(total_tests))
    root.set("failures", str(total_fail))
    root.set("errors", "0")
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


CSS = """
body{font-family:system-ui,sans-serif;margin:24px;color:#1b1f24;background:#fff}
h1{font-size:20px}h2{font-size:16px;margin-top:28px}
table{border-collapse:collapse;width:100%;font-size:14px}
th,td{border:1px solid #d0d7de;padding:4px 8px;text-align:left;vertical-align:top}
th{background:#f3f4f6}.error{color:#b42318;font-weight:600}.warning{color:#9a6700;font-weight:600}
.ok{color:#1a7f37}.summary span{margin-right:16px}code{font-family:ui-monospace,monospace}
"""


def html_report(files, findings):
    """Return one HTML page with inline CSS and no external links."""
    esc = html.escape
    errors = sum(f.severity == "error" for f in findings)
    warnings = len(findings) - errors
    out = ["<!doctype html>", '<html lang="en"><head><meta charset="utf-8">',
           "<title>x12val report</title>", f"<style>{CSS}</style></head><body>",
           "<h1>x12val report</h1>",
           f'<p class="summary"><span>{len(files)} file(s)</span>'
           f'<span class="error">{errors} error(s)</span>'
           f'<span class="warning">{warnings} warning(s)</span></p>']
    for name in files:
        mine = [f for f in findings if f.file == name]
        out.append(f"<h2><code>{esc(name)}</code></h2>")
        if not mine:
            out.append('<p class="ok">No findings.</p>')
            continue
        out.append("<table><tr><th>Seg</th><th>ID</th><th>Severity</th><th>Rule</th><th>Message</th></tr>")
        for f in mine:
            out.append(f"<tr><td>{f.segment or 'file'}</td><td>{esc(f.segment_id)}</td>"
                       f'<td class="{f.severity}">{f.severity}</td><td>{f.rule}</td><td>{esc(f.message)}</td></tr>')
        out.append("</table>")
    out.append("</body></html>")
    return "\n".join(out) + "\n"


SARIF_SCHEMA = "https://json.schemastore.org/sarif-2.1.0.json"
SARIF_LEVELS = {"error": "error", "warning": "warning"}


def sarif(findings, config=None):
    """Return a SARIF 2.1.0 log as text: one run, one rule per RULES entry, one result per finding.

    The segment position is the line number. A finding for the whole file has no region.
    """
    import json
    config = config or {}
    ids = list(RULES)
    rules = [{"id": r, "shortDescription": {"text": RULES[r][1]},
              "defaultConfiguration": {"level": SARIF_LEVELS[config.get(r, (True, RULES[r][0]))[1]]}}
             for r in ids]
    results = []
    for f in findings:
        location = {"artifactLocation": {"uri": f.file}}
        if f.segment:
            location["region"] = {"startLine": f.segment}
        results.append({"ruleId": f.rule, "ruleIndex": ids.index(f.rule), "level": SARIF_LEVELS[f.severity],
                        "message": {"text": f.message}, "locations": [{"physicalLocation": location}]})
    log = {"$schema": SARIF_SCHEMA, "version": "2.1.0",
           "runs": [{"tool": {"driver": {"name": "x12val", "rules": rules}}, "results": results}]}
    return json.dumps(log, indent=2) + "\n"
