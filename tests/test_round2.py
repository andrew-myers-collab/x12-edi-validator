"""Tests for the QTY002 mode option, streaming read, --max-bytes, SARIF output, and QTY006."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from x12val.builder import body, find, interchange, serialize
from x12val.cli import main
from x12val.parser import iter_segments, parse_text, read_segments
from x12val.rules_config import parse_config
from x12val.validator import RULES, validate

SAMPLES = Path(__file__).resolve().parent.parent / "samples"
ALL_SAMPLES = sorted(SAMPLES.rglob("*.edi"))


def call(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


def w12_text(ordered, shipped, diff):
    """A 945 whose second W12 line has the given quantities. The W03 total follows the shipped sum."""
    b = body("945")
    w = find(b, "W12", 1)
    w[2], w[3], w[4] = ordered, shipped, diff
    find(b, "W03")[1] = str(10 + int(float(shipped)))
    return serialize(interchange(1, [("945", b)]))


def qty002(text, mode=None):
    cfg = parse_config({"options": {"QTY002": {"mode": mode}}}) if mode else None
    return [f for f in validate([("a", text)], cfg) if f.rule == "QTY002"]


class Qty002Mode(unittest.TestCase):
    def test_modes_pass_and_fail(self):
        # ordered 4, shipped 5: ordered - shipped = -1, shipped - ordered = 1, absolute = 1.
        cases = {"ordered_minus_shipped": ("-1", "1"), "shipped_minus_ordered": ("1", "-1"), "absolute": ("1", "-1")}
        for mode, (good, bad) in cases.items():
            with self.subTest(mode=mode):
                self.assertEqual(qty002(w12_text("4", "5", good), mode), [])
                self.assertEqual(len(qty002(w12_text("4", "5", bad), mode)), 1)

    def test_absolute_message_and_decimal(self):
        found = qty002(w12_text("4", "5", "2"), "absolute")
        self.assertEqual(found[0].message, "abs(ordered 4 - shipped 5) = 1, but W1204 is 2")
        self.assertEqual(qty002(w12_text("4.0", "5", "1.00"), "absolute"), [])

    def test_default_is_unchanged(self):
        text = w12_text("5", "4", "3")
        default = qty002(text)
        self.assertEqual(default[0].message, "ordered 5 - shipped 4 = 1, but W1204 is 3")
        self.assertEqual([f.message for f in qty002(text, "ordered_minus_shipped")], [f.message for f in default])
        self.assertEqual(qty002(w12_text("5", "4", "-1")), qty002(w12_text("5", "4", "-1"), "ordered_minus_shipped"))

    def test_bad_mode_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "r.json"
            for text in ('{"options": {"QTY002": {"mode": "signed"}}}', '{"options": {"QTY002": {"count": "all"}}}'):
                cfg.write_text(text, encoding="utf-8")
                code, _, err = call("--rules-config", cfg, SAMPLES / "good" / "945_good.edi")
                self.assertEqual(code, 2)
                self.assertIn("rules config", err)


class StreamingRead(unittest.TestCase):
    def test_same_segments_and_findings_on_every_sample(self):
        self.assertGreaterEqual(len(ALL_SAMPLES), 18)
        for path in ALL_SAMPLES:
            with self.subTest(path=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertEqual(read_segments(path), parse_text(text))
                self.assertEqual(validate([(path.name, path)]), validate([(path.name, text)]))

    def test_terminator_split_across_block_boundary(self):
        path = SAMPLES / "good" / "940_good.edi"
        expected = parse_text(path.read_text(encoding="utf-8"))
        for block in (1, 2, 3, 7, 50, 106, 107, 108, 109, 110):  # covers each cut around the ISA end
            with self.subTest(block=block):
                self.assertEqual(read_segments(path, block), expected)

    def test_positions_are_one_based_and_lazy(self):
        gen = iter_segments(SAMPLES / "good" / "940_good.edi", block=16)
        first = next(gen)
        self.assertEqual((first.pos, first.id), (1, "ISA"))
        self.assertEqual([s.pos for s in gen][:2], [2, 3])

    def test_empty_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "empty.edi"
            path.write_text("", encoding="utf-8")
            self.assertEqual(read_segments(path), ([], "file does not start with an ISA header"))
            self.assertEqual([f.rule for f in validate([("empty.edi", path)])], ["ENV001"])
            self.assertEqual(call(path)[0], 1)

    def test_crlf_after_terminators(self):
        text = (SAMPLES / "good" / "945_good.edi").read_text(encoding="utf-8").replace("\n", "\r\n")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "crlf.edi"
            path.write_bytes(text.encode("utf-8"))
            self.assertIn(b"\r\n", path.read_bytes())
            self.assertEqual(read_segments(path, 9), parse_text(text))
            self.assertEqual(validate([("crlf.edi", path)]), [])

    def test_max_bytes_refuses_a_large_file(self):
        good = SAMPLES / "good" / "940_good.edi"
        size = good.stat().st_size
        code, _, err = call("--max-bytes", size - 1, good)
        self.assertEqual(code, 2)
        self.assertIn("--max-bytes", err)
        self.assertEqual(call("--max-bytes", size, good)[0], 0)
        self.assertEqual(call("--max-bytes", 0, good)[0], 2)


class SarifOutput(unittest.TestCase):
    def sarif(self, *args):
        code, out, _ = call("--format", "sarif", *args)
        return code, json.loads(out)

    def test_valid_json_keys(self):
        code, log = self.sarif(SAMPLES / "bad" / "945_bad.edi")
        self.assertEqual(code, 1)
        self.assertEqual(log["version"], "2.1.0")
        self.assertIn("sarif-2.1.0", log["$schema"])
        self.assertEqual(len(log["runs"]), 1)
        driver = log["runs"][0]["tool"]["driver"]
        self.assertEqual(driver["name"], "x12val")
        self.assertEqual([r["id"] for r in driver["rules"]], list(RULES))
        results = log["runs"][0]["results"]
        self.assertEqual(len(results), 4)
        self.assertEqual(driver["rules"][results[0]["ruleIndex"]]["id"], results[0]["ruleId"])
        loc = results[0]["locations"][0]["physicalLocation"]
        self.assertTrue(loc["artifactLocation"]["uri"].endswith("samples/bad/945_bad.edi"))
        self.assertEqual(loc["region"]["startLine"], 9)  # the short W12 is segment 9

    def test_level_mapping(self):
        _, log = self.sarif(SAMPLES / "bad" / "947_qty_bad.edi", SAMPLES / "bad" / "945_bad.edi")
        levels = {r["ruleId"]: r["level"] for r in log["runs"][0]["results"]}
        self.assertEqual((levels["QTY006"], levels["QTY001"]), ("warning", "error"))
        defaults = {r["id"]: r["defaultConfiguration"]["level"] for r in log["runs"][0]["tool"]["driver"]["rules"]}
        self.assertEqual((defaults["QTY006"], defaults["QTY001"]), ("warning", "error"))

    def test_config_changes_level(self):
        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "r.json"
            cfg.write_text('{"rules": {"QTY006": {"severity": "error"}}}', encoding="utf-8")
            code, log = self.sarif("--rules-config", cfg, SAMPLES / "bad" / "947_qty_bad.edi")
        self.assertEqual(code, 1)
        self.assertEqual({r["level"] for r in log["runs"][0]["results"]}, {"error"})

    def test_zero_findings_gives_empty_results(self):
        code, log = self.sarif(SAMPLES / "good")
        self.assertEqual(code, 0)
        self.assertEqual(log["runs"][0]["results"], [])
        self.assertEqual(len(log["runs"][0]["tool"]["driver"]["rules"]), len(RULES))

    def test_whole_file_finding_has_no_region(self):
        _, log = self.sarif(SAMPLES / "bad" / "940_no_isa.edi")
        whole = [r for r in log["runs"][0]["results"] if r["ruleId"] == "ENV001"][0]
        self.assertNotIn("region", whole["locations"][0]["physicalLocation"])

    def test_output_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_file = Path(tmp) / "x12val.sarif"
            code, out, _ = call("--format", "sarif", "-o", out_file, SAMPLES / "bad" / "947_qty_bad.edi")
            self.assertEqual(code, 0)
            self.assertEqual(out, "")
            log = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(len(log["runs"][0]["results"]), 2)


class Qty006Cli(unittest.TestCase):
    def test_listed_and_explained(self):
        self.assertIn("QTY006", call("--list-rules")[1])
        code, out, _ = call("explain", "QTY006")
        self.assertEqual(code, 0)
        self.assertIn("W19*DM*3*EA", out)

    def test_sample_exits_zero_with_warnings(self):
        code, out, _ = call(SAMPLES / "bad" / "947_qty_bad.edi")
        self.assertEqual(code, 0)
        self.assertIn("2 warning(s)", out)


if __name__ == "__main__":
    unittest.main()
