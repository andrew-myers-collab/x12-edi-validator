"""CLI output formats and exit codes."""
import contextlib
import io
import json
import unittest
from pathlib import Path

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
        self.assertEqual(len(out.strip().splitlines()), 21)


if __name__ == "__main__":
    unittest.main()
