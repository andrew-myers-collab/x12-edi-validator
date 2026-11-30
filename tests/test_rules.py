"""One or more tests per rule ID, plus sample-file and parser tests."""
import unittest
from pathlib import Path

from x12val.builder import body, find, interchange, serialize
from x12val.validator import RULES, validate

SAMPLES = Path(__file__).resolve().parent.parent / "samples"


def run(*texts):
    return validate([(f"f{i}.edi", t) for i, t in enumerate(texts)])


def rules(findings):
    return {f.rule for f in findings}


def build(set_id, edit_body=None, edit_segs=None, control=1):
    """Build one interchange as text. Edit the body before SE is counted, then the envelope."""
    b = body(set_id)
    if edit_body:
        b = edit_body(b) or b
    segs = interchange(control, [(set_id, b)])
    if edit_segs:
        segs = edit_segs(segs) or segs
    return serialize(segs)


def setval(seg_id, pos, value, nth=0):
    def edit(segs):
        find(segs, seg_id, nth)[pos] = value
    return edit


class CleanBaseline(unittest.TestCase):
    def test_clean_sets_have_no_findings(self):
        for set_id in ("940", "945", "846", "947", "856", "944"):
            with self.subTest(set_id=set_id):
                self.assertEqual(run(build(set_id)), [])

    def test_other_delimiters(self):
        segs = interchange(1, [("945", body("945"))], comp="^")
        self.assertEqual(run(serialize(segs, elem="|", term="\n")), [])

    def test_two_sets_in_one_group(self):
        segs = interchange(1, [("940", body("940")), ("940", setval_body(body("940"), "W05", 2, "DEMO-1002"))])
        self.assertEqual(run(serialize(segs)), [])


def setval_body(b, seg_id, pos, value):
    find(b, seg_id)[pos] = value
    return b


class EnvelopeRules(unittest.TestCase):
    def test_env001_missing_isa(self):
        segs = interchange(1, [("940", body("940"))])[1:]
        self.assertIn("ENV001", rules(run(serialize(segs))))

    def test_env001_short_isa(self):
        text = build("940").replace("DEMOSENDER     ", "DEMOSENDER", 1)
        found = run(text)
        self.assertIn("ENV001", rules(found))
        self.assertIn("101 characters", [f.message for f in found if f.rule == "ENV001"][0])

    def test_env002_iea_control(self):
        self.assertEqual(rules(run(build("940", edit_segs=setval("IEA", 2, "000000002")))), {"ENV002"})

    def test_env003_iea_group_count(self):
        self.assertEqual(rules(run(build("940", edit_segs=setval("IEA", 1, "2")))), {"ENV003"})

    def test_env004_ge_control(self):
        self.assertEqual(rules(run(build("940", edit_segs=setval("GE", 2, "7")))), {"ENV004"})

    def test_env005_ge_set_count(self):
        self.assertEqual(rules(run(build("940", edit_segs=setval("GE", 1, "3")))), {"ENV005"})

    def test_env006_se_control(self):
        self.assertEqual(rules(run(build("940", edit_segs=setval("SE", 2, "0009")))), {"ENV006"})

    def test_env007_se_count(self):
        found = run(build("945", edit_segs=setval("SE", 1, "11")))
        self.assertEqual(rules(found), {"ENV007"})
        self.assertIn("counted 12", found[0].message)

    def test_env008_missing_se(self):
        def drop_se(segs):
            return [s for s in segs if s[0] != "SE"]
        found = run(build("940", edit_segs=drop_se))
        self.assertIn("ENV008", rules(found))
        self.assertIn("no SE trailer", " ".join(f.message for f in found))

    def test_env008_segment_outside_set(self):
        def stray(segs):
            segs.insert(2, ["N9", "XX", "STRAY"])
        self.assertEqual(rules(run(build("940", edit_segs=stray))), {"ENV008"})

    def test_env009_reused_isa_control(self):
        a = build("940", control=5)
        b = build("945", control=5)
        found = run(a, b)
        self.assertEqual(rules(found), {"ENV009"})
        self.assertEqual(found[0].file, "f1.edi")


class SegmentRules(unittest.TestCase):
    def test_seg001_empty_mandatory(self):
        found = run(build("846", edit_body=setval("BIA", 3, "")))
        self.assertEqual(rules(found), {"SEG001"})
        self.assertIn("BIA03", found[0].message)

    def test_seg002_short_w12(self):
        def short(b):
            b[5] = ["W12", "CC", "10", "10"]
        found = run(build("945", edit_body=short))
        self.assertEqual(rules(found), {"SEG002"})
        self.assertEqual(found[0].segment_id, "W12")

    def test_seg003_non_numeric(self):
        found = run(build("940", edit_body=setval("W01", 1, "1O")))
        self.assertEqual(rules(found), {"SEG003"})


class TransactionRules(unittest.TestCase):
    def test_txn001_missing_segment(self):
        def drop(b):
            return [s for s in b if s[0] != "W76"]
        found = run(build("940", edit_body=drop))
        self.assertEqual(rules(found), {"TXN001"})
        self.assertIn("W76", found[0].message)

    def test_txn002_unsupported_set(self):
        segs = interchange(1, [("997", [["AK1", "OW", "1"]])])
        found = run(serialize(segs))
        self.assertEqual(rules(found), {"TXN002"})
        self.assertEqual(found[0].severity, "warning")

    def test_dup001_same_order_two_files(self):
        found = run(build("940", control=1), build("940", control=2))
        self.assertEqual(rules(found), {"DUP001"})
        self.assertIn("DEMO-1001", found[0].message)

    def test_dup001_needs_same_set_type(self):
        # A 940 and a 945 for one order is normal, not a duplicate.
        self.assertEqual(run(build("940", control=1), build("945", control=2)), [])


class QuantityRules(unittest.TestCase):
    def test_qty001_940_total(self):
        self.assertEqual(rules(run(build("940", edit_body=setval("W76", 1, "16")))), {"QTY001"})

    def test_qty001_945_total(self):
        self.assertEqual(rules(run(build("945", edit_body=setval("W03", 1, "15")))), {"QTY001"})

    def test_qty001_846_hash_total(self):
        self.assertEqual(rules(run(build("846", edit_body=setval("CTT", 2, "161")))), {"QTY001"})

    def test_qty001_decimal_equal(self):
        self.assertEqual(run(build("940", edit_body=setval("W76", 1, "15.0"))), [])

    def test_qty002_945_line_difference(self):
        found = run(build("945", edit_body=setval("W12", 4, "2", nth=1)))
        self.assertEqual(rules(found), {"QTY002"})

    def test_qty003_846_line_count(self):
        self.assertEqual(rules(run(build("846", edit_body=setval("CTT", 1, "3")))), {"QTY003"})

    def test_qty001_856_hash_total(self):
        found = run(build("856", edit_body=setval("CTT", 2, "14")))
        self.assertEqual(rules(found), {"QTY001"})
        self.assertIn("SN102 15", found[0].message)

    def test_qty001_856_no_hash_total_is_allowed(self):
        self.assertEqual(run(build("856", edit_body=setval("CTT", 2, ""))), [])

    def test_qty001_944_total(self):
        found = run(build("944", edit_body=setval("W14", 1, "31")))
        self.assertEqual(rules(found), {"QTY001"})
        self.assertIn("W0701 lines 30", found[0].message)

    def test_qty004_856_hl_count(self):
        found = run(build("856", edit_body=setval("CTT", 1, "2")))
        self.assertEqual(rules(found), {"QTY004"})
        self.assertIn("counted 4", found[0].message)

    def test_qty005_944_zero_received(self):
        def zero(b):
            find(b, "W07")[1] = "0"
            find(b, "W14")[1] = "6"
        found = run(build("944", edit_body=zero))
        self.assertEqual(rules(found), {"QTY005"})
        self.assertEqual(found[0].severity, "warning")

    def test_qty005_856_negative_shipped(self):
        def neg(b):
            find(b, "SN1", 1)[2] = "-5"
            find(b, "CTT")[2] = "5"
        self.assertEqual(rules(run(build("856", edit_body=neg))), {"QTY005"})

    def test_hl001_bad_sequence(self):
        found = run(build("856", edit_body=setval("HL", 1, "7", nth=2)))
        self.assertEqual(rules(found), {"HL001"})
        self.assertIn("expected 3", found[0].message)

    def test_hl001_unknown_parent(self):
        found = run(build("856", edit_body=setval("HL", 2, "9", nth=3)))
        self.assertEqual(rules(found), {"HL001"})
        self.assertIn("parent '9'", found[0].message)

    def test_hl001_forward_parent(self):
        # HL 2 names HL 3 as parent before HL 3 exists.
        self.assertEqual(rules(run(build("856", edit_body=setval("HL", 2, "3", nth=1)))), {"HL001"})


class NewSets(unittest.TestCase):
    def test_856_and_944_mandatory_segments(self):
        for set_id, seg_id in (("856", "SN1"), ("944", "W14")):
            with self.subTest(set_id=set_id):
                found = run(build(set_id, edit_body=lambda b: [s for s in b if s[0] != seg_id]))
                self.assertIn("TXN001", rules(found))

    def test_856_and_944_duplicate_keys(self):
        for set_id in ("856", "944"):
            with self.subTest(set_id=set_id):
                self.assertEqual(rules(run(build(set_id, control=1), build(set_id, control=2))), {"DUP001"})

    def test_944_short_w07(self):
        found = run(build("944", edit_body=setval("W07", 5, "")))
        self.assertEqual(rules(found), {"SEG001"})


class Coverage(unittest.TestCase):
    def test_every_rule_has_a_test(self):
        names = {n for cls in (EnvelopeRules, SegmentRules, TransactionRules, QuantityRules)
                 for n in dir(cls) if n.startswith("test_")}
        for rule in RULES:
            with self.subTest(rule=rule):
                self.assertTrue(any(n.startswith(f"test_{rule.lower()}") for n in names))


class SampleFiles(unittest.TestCase):
    def load(self, folder):
        return [(p.name, p.read_text(encoding="utf-8")) for p in sorted((SAMPLES / folder).glob("*.edi"))]

    def test_good_samples_are_clean(self):
        sources = self.load("good")
        self.assertEqual(len(sources), 6)
        self.assertEqual(validate(sources), [])

    def test_bad_samples(self):
        found = validate(self.load("bad"))
        by_file = {}
        for f in found:
            by_file.setdefault(f.file, set()).add(f.rule)
        expected = {
            "940_bad.edi": {"QTY001", "ENV007", "ENV002"},
            "940_no_isa.edi": {"ENV001", "ENV008"},
            "945_bad.edi": {"SEG002", "QTY002", "QTY001", "ENV005"},
            "945_resend.edi": {"DUP001", "ENV009"},
            "846_bad.edi": {"SEG001", "QTY003", "ENV006"},
            "947_bad.edi": {"TXN001", "SEG003", "ENV004", "ENV003"},
            "997_unsupported.edi": {"TXN002"},
            "856_bad.edi": {"HL001", "QTY004", "QTY001"},
            "944_bad.edi": {"QTY005", "QTY001"},
        }
        self.assertEqual(by_file, expected)
        self.assertEqual(set().union(*expected.values()), set(RULES))


if __name__ == "__main__":
    unittest.main()
