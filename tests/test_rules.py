"""One or more tests per rule ID, plus sample-file and parser tests."""
import unittest
from pathlib import Path

from x12val.builder import body, find, interchange, serialize
from x12val.codes import default_lists, parse_codes
from x12val.rules_config import parse_config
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

    def test_qty006_947_zero_quantity(self):
        found = run(build("947", edit_body=setval("W19", 2, "0", nth=1)))
        self.assertEqual(rules(found), {"QTY006"})
        self.assertEqual(found[0].severity, "warning")
        self.assertIn("is 0", found[0].message)

    def test_qty006_947_sign_conflict(self):
        def reason(code, qty):
            def edit(b):
                find(b, "W19")[1:3] = [code, qty]
            return edit
        found = run(build("947", edit_body=reason("DM", "3")))  # DM is a decrease
        self.assertEqual(rules(found), {"QTY006"})
        self.assertIn("reason DM", found[0].message)
        self.assertEqual(rules(run(build("947", edit_body=reason("FD", "-2")))), {"QTY006"})  # FD is an increase

    def test_qty006_947_good_and_unknown_reason(self):
        def reason(code, qty):
            def edit(b):
                find(b, "W19")[1:3] = [code, qty]
            return edit
        self.assertEqual(run(build("947")), [])
        self.assertEqual(run(build("947", edit_body=reason("DM", "-3"))), [])
        self.assertEqual(run(build("947", edit_body=reason("FD", "2"))), [])
        self.assertEqual(run(build("947", edit_body=reason("ZZ", "5"))), [])  # no sign rule for ZZ

    def test_qty006_off_by_config(self):
        cfg = parse_config({"rules": {"QTY006": {"enabled": False}}})
        self.assertEqual(validate([("a", build("947", edit_body=setval("W19", 2, "0")))], cfg), [])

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


def pair(found):
    return [(f.rule, f.segment_id) for f in found]


def swap_ends(b):
    b[0], b[-1] = b[-1], b[0]


class CodeAndDateRules(unittest.TestCase):
    def test_cod001_unit_of_measure(self):
        self.assertEqual(run(build("940", edit_body=setval("W01", 2, "CA"))), [])
        found = run(build("940", edit_body=setval("W01", 2, "XX")))
        self.assertEqual(pair(found), [("COD001", "W01")])
        self.assertIn("code list UOM", found[0].message)

    def test_cod001_entity_code(self):
        for good in ("ST", "SF", "BT"):
            self.assertEqual(run(build("940", edit_body=setval("N1", 1, good))), [])
        self.assertEqual(rules(run(build("940", edit_body=setval("N1", 1, "ZZ")))), {"COD001"})

    def test_cod001_purpose_code(self):
        self.assertEqual(run(build("846", edit_body=setval("BIA", 1, "05"))), [])
        self.assertEqual(rules(run(build("846", edit_body=setval("BIA", 1, "99")))), {"COD001"})

    def test_cod001_empty_optional_element_passes(self):
        # W1206 (unit of measure) is optional in the spec table.
        self.assertEqual(run(build("945", edit_body=setval("W12", 6, "", nth=0))), [])

    def test_cod001_uses_added_and_replaced_lists(self):
        lists = parse_codes({"codes": {"UOM": {"add": ["DZ"]}}})
        text = build("940", edit_body=setval("W01", 2, "DZ"))
        self.assertEqual(rules(validate([("a", text)])), {"COD001"})
        self.assertEqual(validate([("a", text)], codes=lists), [])
        only = parse_codes({"codes": {"UOM": {"replace": ["CA"]}}})
        self.assertEqual(rules(validate([("a", build("940"))], codes=only)), {"COD001"})
        self.assertEqual(set(default_lists()), {"UOM", "N101", "BIA01"})

    def test_dat001_february_30_fails(self):
        found = run(build("846", edit_body=setval("BIA", 4, "20260230")))
        self.assertEqual(pair(found), [("DAT001", "BIA")])

    def test_dat001_month_13_fails(self):
        self.assertEqual(rules(run(build("940", edit_segs=setval("GS", 4, "20261301")))), {"DAT001"})

    def test_dat001_leap_day(self):
        self.assertEqual(run(build("846", edit_body=setval("BIA", 4, "20240229"))), [])
        self.assertEqual(rules(run(build("846", edit_body=setval("BIA", 4, "20260229")))), {"DAT001"})

    def test_dat001_isa_date_is_six_digits(self):
        self.assertEqual(run(build("940", edit_segs=setval("ISA", 9, "240229"))), [])
        self.assertEqual(rules(run(build("940", edit_segs=setval("ISA", 9, "261331")))), {"DAT001"})

    def test_dat001_bad_length_and_letters_fail(self):
        for value in ("2026113", "2026-11-30", "2026113A"):
            with self.subTest(value=value):
                self.assertEqual(rules(run(build("846", edit_body=setval("BIA", 4, value)))), {"DAT001"})

    def test_dat001_time_elements(self):
        for good in ("1200", "120000", "2359"):
            self.assertEqual(run(build("940", edit_segs=setval("GS", 5, good))), [], good)
        for bad in ("2400", "1260", "12", "120060", "12AB"):
            with self.subTest(value=bad):
                self.assertEqual(rules(run(build("940", edit_segs=setval("GS", 5, bad)))), {"DAT001"})
        self.assertEqual(rules(run(build("940", edit_segs=setval("ISA", 10, "9999")))), {"DAT001"})

    def test_dat001_empty_optional_date_passes(self):
        self.assertEqual(run(build("940", edit_body=setval("G62", 2, ""))), [])


class LengthRules(unittest.TestCase):
    def test_len001_too_long(self):
        found = run(build("940", edit_body=setval("W05", 2, "D" * 23)))
        self.assertEqual(pair(found), [("LEN001", "W05")])
        self.assertEqual(found[0].severity, "warning")
        self.assertIn("has length 23", found[0].message)

    def test_len001_too_short(self):
        found = run(build("846", edit_body=setval("BIA", 2, "M")))
        self.assertEqual(pair(found), [("LEN001", "BIA")])
        self.assertIn("has length 1; the limit is 2", found[0].message)

    def test_len001_signed_number_counts_digits_only(self):
        self.assertEqual(run(build("947", edit_body=setval("W19", 2, "-1234567890"))), [])
        self.assertEqual(run(build("947", edit_body=setval("W19", 2, "123456789.5"))), [])
        self.assertEqual(rules(run(build("947", edit_body=setval("W19", 2, "-12345678901")))), {"LEN001"})

    def test_len001_boundary_equal_to_max_passes(self):
        self.assertEqual(run(build("940", edit_body=setval("W05", 2, "D" * 22))), [])
        self.assertEqual(run(build("846", edit_body=setval("BIA", 3, "I" * 30))), [])

    def test_len001_config_raises_to_error_or_turns_off(self):
        text = build("940", edit_body=setval("W05", 2, "D" * 23))
        cfg = parse_config({"rules": {"LEN001": {"severity": "error"}}})
        self.assertEqual([(f.rule, f.severity) for f in validate([("a", text)], cfg)], [("LEN001", "error")])
        off = parse_config({"rules": {"LEN001": {"enabled": False}}})
        self.assertEqual(validate([("a", text)], off), [])

    def test_len001_skips_non_numbers_and_empty_values(self):
        # A letter in a number is SEG003 only. An empty optional element is not measured.
        self.assertEqual(rules(run(build("940", edit_body=setval("W01", 1, "1O")))), {"SEG003"})
        self.assertEqual(run(build("940", edit_body=setval("W05", 3, ""))), [])


class OrderRules(unittest.TestCase):
    def test_ord001_940_swapped(self):
        def swap(b):
            b[0], b[1] = b[1], b[0]
        self.assertEqual(pair(run(build("940", edit_body=swap))), [("ORD001", "W05")])

    def test_ord001_945_swapped(self):
        found = run(build("945", edit_body=swap_ends))
        self.assertEqual(pair(found), [("ORD001", "N1")])

    def test_ord001_846_swapped(self):
        found = run(build("846", edit_body=swap_ends))
        self.assertEqual(rules(found), {"ORD001"})
        self.assertIn("LIN must come before CTT", found[0].message)

    def test_ord001_one_finding_per_set(self):
        found = run(build("846", edit_body=lambda b: b.reverse()))
        self.assertEqual([(f.rule, f.segment) for f in found], [("ORD001", 5)])  # the first QTY, not every later segment
        def swapped(ref):
            b = body("944")
            swap_ends(b)
            find(b, "W17")[3] = ref
            return b
        text = serialize(interchange(1, [("944", swapped("RCV-DEMO-4001")), ("944", swapped("RCV-DEMO-4009"))]))
        self.assertEqual([f.rule for f in run(text)], ["ORD001", "ORD001"])

    def test_ord001_loops_may_repeat(self):
        def two_parties(b):
            b[1:1] = [["N1", "SF", "Demo Origin", "92", "DEMO-SF-01"], ["N3", "1 Example Road"]]
        self.assertEqual(run(build("940", edit_body=two_parties)), [])

    def test_ord001_off_by_config(self):
        cfg = parse_config({"rules": {"ORD001": {"enabled": False}}})
        self.assertEqual(validate([("a", build("846", edit_body=swap_ends))], cfg), [])

    def test_ord001_good_856_passes(self):
        self.assertEqual(run(build("856")), [])

    def test_hl002_item_under_shipment(self):
        found = run(build("856", edit_body=setval("HL", 2, "1", nth=2)))
        self.assertEqual(pair(found), [("HL002", "HL")])
        self.assertIn("'I' is not allowed under level 'S'", found[0].message)

    def test_hl002_top_level_must_be_shipment(self):
        found = run(build("856", edit_body=setval("HL", 3, "O", nth=0)))
        self.assertEqual(rules(found), {"HL002"})
        self.assertIn("must be S", found[0].message)

    def test_hl002_pack_level_is_allowed(self):
        def with_pack(b):
            b.insert(6, ["HL", "3", "2", "P"])
            find(b, "HL", 3)[1:3] = ["4", "3"]
            find(b, "HL", 4)[1:3] = ["5", "3"]
            find(b, "CTT")[1] = "5"
        self.assertEqual(run(build("856", edit_body=with_pack)), [])

    def test_hl002_pack_under_item_fails(self):
        def pack_under_item(b):
            find(b, "HL", 3)[2:4] = ["3", "P"]
        found = run(build("856", edit_body=pack_under_item))
        self.assertEqual(rules(found), {"HL002"})
        self.assertIn("'P' is not allowed under level 'I'", found[0].message)

    def test_hl002_leaves_hl001_alone(self):
        self.assertEqual(rules(run(build("856", edit_body=setval("HL", 1, "7", nth=2)))), {"HL001"})
        self.assertEqual(rules(run(build("856", edit_body=setval("HL", 2, "9", nth=3)))), {"HL001"})

    def test_hl002_off_by_config(self):
        cfg = parse_config({"rules": {"HL002": {"enabled": False}}})
        self.assertEqual(validate([("a", build("856", edit_body=setval("HL", 2, "1", nth=2)))], cfg), [])


class CountMode(unittest.TestCase):
    ITEM_ONLY = {"options": {"QTY004": {"count": "item"}}}

    def test_qty004_default_mode_is_unchanged(self):
        text = build("856", edit_body=setval("CTT", 1, "2"))
        self.assertEqual(rules(run(text)), {"QTY004"})
        explicit = parse_config({"options": {"QTY004": {"count": "all"}}})
        self.assertEqual([f.message for f in validate([("a", text)], explicit)], [f.message for f in run(text)])

    def test_qty004_item_mode_counts_item_levels(self):
        cfg = parse_config(self.ITEM_ONLY)
        self.assertEqual(validate([("a", build("856", edit_body=setval("CTT", 1, "2")))], cfg), [])
        found = validate([("a", build("856"))], cfg)  # CTT01 is 4, item count is 2
        self.assertEqual(rules(found), {"QTY004"})
        self.assertEqual(found[0].message, "CTT01 says 4 item-level HL segments; counted 2")

    def test_qty004_bad_option_value(self):
        for data in ({"options": {"QTY004": {"count": "some"}}}, {"options": {"QTY004": {"x": 1}}},
                     {"options": {"HL001": {}}}, {"options": "all"}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                parse_config(data)

    def test_options_keep_rule_settings(self):
        cfg = parse_config(self.ITEM_ONLY)
        self.assertEqual(cfg["QTY004"], (True, "error"))
        self.assertEqual(cfg.options, {"QTY004": {"count": "item"}})


class Coverage(unittest.TestCase):
    def test_every_rule_has_a_test(self):
        names = {n for cls in (EnvelopeRules, SegmentRules, TransactionRules, QuantityRules,
                               CodeAndDateRules, LengthRules, OrderRules)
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
            "940_codes_bad.edi": {"COD001", "DAT001", "LEN001"},
            "856_levels_bad.edi": {"HL002"},
            "944_order_bad.edi": {"ORD001"},
            "947_qty_bad.edi": {"QTY006"},
        }
        self.assertEqual(by_file, expected)
        self.assertEqual(set().union(*expected.values()), set(RULES))


if __name__ == "__main__":
    unittest.main()
