"""Tests for rule config, JUnit/HTML reports, 997 generator, explain, and diff."""
import contextlib
import io
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime
from pathlib import Path

from x12val.ack import build_997
from x12val.builder import body, find, interchange, serialize
from x12val.cli import main
from x12val.diff import diff_texts
from x12val.explain import EXPLAIN, example_sources, explain
from x12val.parser import parse_text
from x12val.reports import html_report, junit
from x12val.rules_config import parse_config
from x12val.validator import RULES, validate

ROOT = Path(__file__).resolve().parent.parent
SAMPLES = ROOT / "samples"
EXAMPLES = ROOT / "examples"
NOW = datetime(2026, 12, 1, 8, 0)


def call(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


def text_of(set_id, edit=None, control=1):
    b = body(set_id)
    if edit:
        edit(b)
    return serialize(interchange(control, [(set_id, b)]))


def segs_by_id(text):
    out = {}
    for s in parse_text(text)[0]:
        out.setdefault(s.id, []).append(s.elements)
    return out


class RulesConfig(unittest.TestCase):
    def test_disable_rule(self):
        cfg = parse_config({"rules": {"QTY001": {"enabled": False}}})
        bad = text_of("944", lambda b: find(b, "W14").__setitem__(1, "99"))
        self.assertEqual(validate([("a", bad)], cfg), [])
        self.assertEqual({f.rule for f in validate([("a", bad)])}, {"QTY001"})

    def test_change_severity(self):
        cfg = parse_config({"rules": {"QTY005": {"severity": "error"}}})
        def zero(b):
            find(b, "W07")[1] = "0"
            find(b, "W14")[1] = "6"
        found = validate([("a", text_of("944", zero))], cfg)
        self.assertEqual([(f.rule, f.severity) for f in found], [("QTY005", "error")])

    def test_bad_configs(self):
        for data in ({"rules": {"NOPE01": {}}}, {"rules": {"QTY001": {"severity": "fatal"}}},
                     {"rules": {"QTY001": {"enabled": "no"}}}, {"rules": {"QTY001": {"color": 1}}}, []):
            with self.subTest(data=data), self.assertRaises(ValueError):
                parse_config(data)

    def test_cli_config_file(self):
        code, out, _ = call("--rules-config", EXAMPLES / "rules.json", SAMPLES / "bad" / "944_bad.edi")
        self.assertEqual(code, 1)
        self.assertIn("ERROR QTY005", out)
        code, out, _ = call("--rules-config", EXAMPLES / "rules.json", SAMPLES / "bad" / "997_unsupported.edi")
        self.assertEqual((code, out.strip()), (0, "1 file(s), 0 error(s), 0 warning(s)"))

    def test_cli_list_rules_with_config(self):
        _, out, _ = call("--rules-config", EXAMPLES / "rules.json", "--list-rules")
        self.assertRegex(out, r"TXN002\s+off")
        self.assertRegex(out, r"DUP001\s+warning")

    def test_cli_bad_config_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "r.json"
            path.write_text("{not json", encoding="utf-8")
            code, _, err = call("--rules-config", path, SAMPLES / "good")
        self.assertEqual(code, 2)
        self.assertIn("not valid JSON", err)


class Reports(unittest.TestCase):
    def test_junit(self):
        code, out, _ = call("--format", "junit", SAMPLES / "bad" / "945_bad.edi", SAMPLES / "good" / "945_good.edi")
        self.assertEqual(code, 1)
        root = ET.fromstring(out.split("\n", 1)[1])
        self.assertEqual(root.get("tests"), str(2 * len(RULES)))
        self.assertEqual(root.get("failures"), "4")
        failed = {c.get("name").split()[0] for c in root.iter("testcase") if c.find("failure") is not None}
        self.assertEqual(failed, {"SEG002", "QTY002", "QTY001", "ENV005"})
        suites = root.findall("testsuite")
        self.assertEqual([s.get("failures") for s in suites], ["4", "0"])

    def test_junit_warning_passes(self):
        findings = validate([("w.edi", (SAMPLES / "bad" / "997_unsupported.edi").read_text())])
        root = ET.fromstring(junit(["w.edi"], findings).split("\n", 1)[1])
        self.assertEqual(root.get("failures"), "0")
        case = [c for c in root.iter("testcase") if c.get("name").startswith("TXN002")][0]
        self.assertIn("WARNING", case.find("system-out").text)

    def test_junit_skips_disabled_rules(self):
        cfg = parse_config({"rules": {"HL001": {"enabled": False}}})
        root = ET.fromstring(junit(["a"], [], cfg).split("\n", 1)[1])
        self.assertEqual(root.get("tests"), str(len(RULES) - 1))

    def test_html_is_self_contained_and_escaped(self):
        bad = text_of("940", lambda b: find(b, "W01").__setitem__(1, "<b>"))
        page = html_report(["x<y>.edi"], validate([("x<y>.edi", bad)]))
        self.assertTrue(page.startswith("<!doctype html>"))
        self.assertIn("&lt;b&gt;", page)
        self.assertIn("x&lt;y&gt;.edi", page)
        self.assertNotIn("<b>", page)
        self.assertNotRegex(page, r"(src|href)=")

    def test_html_output_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "report.html"
            code, out, _ = call("--format", "html", "-o", out_file, SAMPLES / "good")
            page = out_file.read_text(encoding="utf-8")
        self.assertEqual((code, out), (0, ""))
        self.assertEqual(page.count("No findings."), 6)


class Ack997(unittest.TestCase):
    def test_clean_file_accepted(self):
        text, statuses = build_997("a.edi", text_of("856"), control=5, now=NOW)
        segs = segs_by_id(text)
        self.assertEqual(statuses, ["A"])
        self.assertEqual(segs["AK1"], [["AK1", "SH", "1"]])
        self.assertEqual(segs["AK2"], [["AK2", "856", "0001"]])
        self.assertEqual(segs["AK5"], [["AK5", "A"]])
        self.assertEqual(segs["AK9"], [["AK9", "A", "1", "1", "1"]])
        self.assertNotIn("AK3", segs)
        # The 997 itself has a valid envelope (only the unsupported-set warning).
        self.assertEqual({f.rule for f in validate([("ack", text)])}, {"TXN002"})
        self.assertEqual(segs["ISA"][0][13], "000000005")
        self.assertEqual(segs["ISA"][0][6].strip(), "DEMORECEIVER")  # sender and receiver swap

    def test_segment_errors_reject(self):
        text, statuses = build_997("b.edi", (SAMPLES / "bad" / "945_bad.edi").read_text(), now=NOW)
        segs = segs_by_id(text)
        self.assertEqual(statuses, ["R"])
        self.assertEqual(segs["AK3"], [["AK3", "W12", "7", "", "8"], ["AK3", "W12", "10", "", "8"],
                                       ["AK3", "W03", "11", "", "8"]])
        self.assertEqual(segs["AK5"], [["AK5", "R", "5"]])
        self.assertEqual(segs["AK9"], [["AK9", "R", "2", "1", "0", "5"]])  # GE01 says 2: code 5

    def test_missing_segment_and_set_codes(self):
        def drop(segs):
            return [s for s in segs if s[0] != "W76"]
        b = drop(body("940"))
        segs = interchange(1, [("940", b)])
        find(segs, "SE")[2] = "0009"
        text, _ = build_997("c.edi", serialize(segs), now=NOW)
        out = segs_by_id(text)
        self.assertEqual(out["AK3"], [["AK3", "W76", "1", "", "3"]])
        self.assertEqual(out["AK5"], [["AK5", "R", "3", "5"]])

    def test_partial_acceptance(self):
        good, bad = body("944"), body("944")
        find(bad, "W17")[3] = "RCV-DEMO-4009"
        find(bad, "W14")[1] = "1"
        text, statuses = build_997("d.edi", serialize(interchange(1, [("944", good), ("944", bad)])), now=NOW)
        out = segs_by_id(text)
        self.assertEqual(statuses, ["P"])
        self.assertEqual([s[1] for s in out["AK5"]], ["A", "R"])
        self.assertEqual(out["AK9"], [["AK9", "P", "2", "2", "1"]])

    def test_warning_only_is_e(self):
        def zero(b):
            find(b, "W07")[1] = "0"
            find(b, "W14")[1] = "6"
        text, statuses = build_997("e.edi", text_of("944", zero), now=NOW)
        self.assertEqual(statuses, ["E"])
        self.assertEqual(segs_by_id(text)["AK5"], [["AK5", "E", "5"]])

    def test_config_changes_ack(self):
        cfg = parse_config({"rules": {"QTY001": {"enabled": False}}})
        bad = text_of("944", lambda b: find(b, "W14").__setitem__(1, "99"))
        self.assertEqual(build_997("f.edi", bad, config=cfg, now=NOW)[1], ["A"])

    def test_example_files_are_current(self):
        for name, ctl in (("944_good", 901), ("945_bad", 902), ("856_bad", 903)):
            src = next(SAMPLES.glob(f"*/{name}.edi"))
            rel = src.relative_to(SAMPLES).as_posix()
            text, _ = build_997(f"samples/{rel}", src.read_text(encoding="utf-8"), ctl, now=NOW)
            self.assertEqual(text, (EXAMPLES / "ack" / f"{name}.997").read_text(encoding="utf-8"))

    def test_cli_ack(self):
        code, out, _ = call("ack", SAMPLES / "good" / "940_good.edi", "--control", "7")
        self.assertEqual(code, 0)
        self.assertIn("AK9*A*1*1*1~", out)
        code, out, _ = call("ack", SAMPLES / "bad" / "856_bad.edi")
        self.assertEqual(code, 1)
        self.assertIn("AK5*R*5~", out)
        self.assertEqual(call("ack", SAMPLES / "nope.edi")[0], 2)
        self.assertEqual(call("ack", SAMPLES / "good" / "940_good.edi", "--control", "0")[0], 2)

    def test_no_group_is_usage_error(self):
        with self.assertRaises(ValueError):
            build_997("g.edi", "ISA*00~", now=NOW)


class Explain(unittest.TestCase):
    def test_every_rule_has_an_example(self):
        self.assertEqual(set(EXPLAIN), set(RULES))

    def test_bad_example_triggers_rule_and_good_is_clean(self):
        for rule in RULES:
            with self.subTest(rule=rule):
                self.assertEqual(validate(example_sources(rule, bad=False)), [])
                self.assertIn(rule, {f.rule for f in validate(example_sources(rule, bad=True))})

    def test_explain_text(self):
        text = explain("qty001")
        self.assertIn("QTY001  (error)", text)
        self.assertIn("W14*32~", text)
        self.assertIn("W14*30~", text)
        self.assertIn("(W76 segment removed)", explain("TXN001"))

    def test_cli_explain(self):
        code, out, _ = call("explain", "HL001")
        self.assertEqual(code, 0)
        self.assertIn("HL*4*9*I~", out)
        code, _, err = call("explain", "XYZ999")
        self.assertEqual(code, 2)
        self.assertIn("unknown rule", err)


class Diff(unittest.TestCase):
    def test_same_file(self):
        t = text_of("945")
        self.assertEqual(diff_texts(t, t), [])

    def test_element_change(self):
        a = text_of("945")
        b = text_of("945", lambda s: find(s, "W03").__setitem__(1, "13"))
        self.assertEqual(diff_texts(a, b), ["~ seg 13->13 W0301: '14' -> '13'"])

    def test_insert_and_delete(self):
        a = text_of("940")
        b = text_of("940", lambda s: s.insert(5, ["N9", "PO", "EXTRA"]))
        lines = diff_texts(a, b)
        self.assertIn("+ seg 9: N9*PO*EXTRA", lines)
        self.assertIn("~ seg 14->15 SE01: '12' -> '13'", lines)
        self.assertIn("- seg 9: N9*PO*EXTRA", diff_texts(b, a))

    def test_ignore_control(self):
        a, b = text_of("940", control=1), text_of("940", control=2)
        self.assertTrue(diff_texts(a, b))
        self.assertEqual(diff_texts(a, b, ignore_control=True), [])

    def test_other_delimiters_compare_equal(self):
        segs = interchange(1, [("945", body("945"))])
        self.assertEqual(diff_texts(serialize(segs), serialize(segs, elem="|", term="\n")), [])

    def test_trailing_empty_elements_ignored(self):
        a = text_of("940")
        self.assertEqual(diff_texts(a, a.replace("W76*15~", "W76*15**~")), [])

    def test_cli_diff_examples(self):
        code, out, _ = call("diff", "--ignore-control", EXAMPLES / "diff" / "945_v1.edi", EXAMPLES / "diff" / "945_v2.edi")
        self.assertEqual(code, 1)
        self.assertIn("W1203: '4' -> '3'", out)
        self.assertIn("+ seg 11: N9*LT*LOT-DEMO-02", out)
        self.assertTrue(out.strip().endswith("difference(s)"))
        code, out, _ = call("diff", SAMPLES / "good" / "940_good.edi", SAMPLES / "good" / "940_good.edi")
        self.assertEqual((code, out.strip()), (0, "0 difference(s)"))
        self.assertEqual(call("diff", SAMPLES / "nope.edi", SAMPLES / "nope.edi")[0], 2)


class OldCommandStillWorks(unittest.TestCase):
    def test_json_shape_unchanged(self):
        _, out, _ = call("--format", "json", SAMPLES / "bad" / "846_bad.edi")
        data = json.loads(out)
        self.assertEqual(set(data), {"files", "summary", "findings"})
        self.assertEqual(set(data["findings"][0]), {"rule", "severity", "file", "segment", "segment_id", "message"})


if __name__ == "__main__":
    unittest.main()
