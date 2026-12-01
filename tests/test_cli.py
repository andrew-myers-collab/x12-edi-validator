"""CLI output formats and exit codes."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from x12val.builder import body, find, interchange, serialize
from x12val.cli import main

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def call(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def test_good_folder_exits_zero(self):
        code, out, _ = call(SAMPLES / "good")
        self.assertEqual(code, 0)
        self.assertIn("6 file(s), 0 error(s), 0 warning(s)", out)

    def test_bad_folder_exits_one(self):
        code, out, _ = call(SAMPLES / "bad")
        self.assertEqual(code, 1)
        self.assertIn("ERROR SEG002", out)

    def test_warning_only_exits_zero(self):
        code, out, _ = call(SAMPLES / "bad" / "997_unsupported.edi")
        self.assertEqual(code, 0)
        self.assertIn("WARNING TXN002", out)

    def test_json_output(self):
        code, out, _ = call("--format", "json", SAMPLES / "bad" / "945_bad.edi")
        data = json.loads(out)
        self.assertEqual(code, 1)
        self.assertEqual(data["summary"]["errors"], len(data["findings"]))
        self.assertEqual({f["rule"] for f in data["findings"]}, {"SEG002", "QTY002", "QTY001", "ENV005"})

    def test_missing_path_exits_two(self):
        code, _, err = call(SAMPLES / "nope.edi")
        self.assertEqual(code, 2)
        self.assertIn("not found", err)

    def test_list_rules(self):
        code, out, _ = call("--list-rules")
        self.assertEqual(code, 0)
        self.assertEqual(len(out.strip().splitlines()), 26)


def write_edi(folder, edit):
    """Write a 940 with one edit to the body. Return the path."""
    b = body("940")
    edit(b)
    path = Path(folder) / "t.edi"
    path.write_text(serialize(interchange(1, [("940", b)])), encoding="utf-8", newline="\n")
    return path


class CodesConfigCli(unittest.TestCase):
    def test_codes_config_adds_a_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            edi = write_edi(tmp, lambda b: find(b, "W01").__setitem__(2, "DZ"))
            cfg = Path(tmp) / "codes.json"
            cfg.write_text('{"codes": {"UOM": {"add": ["DZ"]}}}', encoding="utf-8")
            code, out, _ = call(edi)
            self.assertEqual(code, 1)
            self.assertIn("COD001", out)
            self.assertEqual(call("--codes-config", cfg, edi)[0], 0)

    def test_codes_config_replaces_a_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            edi = write_edi(tmp, lambda b: None)
            cfg = Path(tmp) / "codes.json"
            cfg.write_text('{"codes": {"UOM": {"replace": ["CA"]}}}', encoding="utf-8")
            code, out, _ = call("--codes-config", cfg, edi)
            self.assertEqual(code, 1)
            self.assertIn("W0102 value 'EA'", out)

    def test_bad_codes_config_exits_two(self):
        bad = ("{not json", '{"codes": {"NOPE": {"add": ["A"]}}}', '{"codes": {"UOM": {"remove": ["EA"]}}}',
               '{"codes": {"UOM": {"add": "DZ"}}}', '{"codes": {"UOM": {"add": [""]}}}', '{"extra": 1}', "[]")
        with tempfile.TemporaryDirectory() as tmp:
            edi = write_edi(tmp, lambda b: None)
            for n, text in enumerate(bad):
                with self.subTest(text=text):
                    cfg = Path(tmp) / f"c{n}.json"
                    cfg.write_text(text, encoding="utf-8")
                    code, _, err = call("--codes-config", cfg, edi)
                    self.assertEqual(code, 2)
                    self.assertIn("codes config", err)
            self.assertEqual(call("--codes-config", Path(tmp) / "missing.json", edi)[0], 2)

    def test_codes_config_applies_to_ack(self):
        with tempfile.TemporaryDirectory() as tmp:
            edi = write_edi(tmp, lambda b: find(b, "W01").__setitem__(2, "DZ"))
            cfg = Path(tmp) / "codes.json"
            cfg.write_text('{"codes": {"UOM": {"add": ["DZ"]}}}', encoding="utf-8")
            self.assertEqual(call("ack", edi)[0], 1)
            self.assertEqual(call("ack", "--codes-config", cfg, edi)[0], 0)

    def test_example_codes_file_loads(self):
        examples = Path(__file__).resolve().parent.parent / "examples"
        self.assertEqual(call("--codes-config", examples / "codes.json", SAMPLES / "good")[0], 0)

    def test_new_rules_in_list_rules(self):
        _, out, _ = call("--list-rules")
        for rule in ("COD001", "DAT001", "LEN001", "ORD001", "HL002"):
            self.assertIn(rule, out)

    def test_bad_option_value_exits_two(self):
        with tempfile.TemporaryDirectory() as tmp:
            edi = write_edi(tmp, lambda b: None)
            for text in ('{"options": {"QTY004": {"count": "some"}}}', '{"options": {"QTY004": {"mode": "all"}}}',
                         '{"options": {"DUP001": {"count": "all"}}}', '{"options": []}'):
                with self.subTest(text=text):
                    cfg = Path(tmp) / "r.json"
                    cfg.write_text(text, encoding="utf-8")
                    code, _, err = call("--rules-config", cfg, edi)
                    self.assertEqual(code, 2)
                    self.assertIn("rules config", err)


if __name__ == "__main__":
    unittest.main()
