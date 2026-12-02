"""Explanations with a bad and a good example for every rule.

Each example is a recipe on a clean synthetic interchange: set segment (id, nth) to the
good values or to the bad values (None removes the segment). Tests run every recipe, so
the bad example must trigger its rule and the good example must be clean.
"""
from .builder import body, interchange, isa, serialize
from .validator import RULES

ENVELOPE = {"ISA", "GS", "ST", "SE", "GE", "IEA"}


def W12(diff):
    return ["W12", "CP", "5", "4", diff, "CS", "", "VN", "DEMO-SKU-B"]


# rule -> (why, set ID, [(segment ID, nth, good values, bad values)], first file set ID or None)
EXPLAIN = {
    "ENV001": ("Without a 106-character ISA the receiver cannot find the delimiters or the sender.",
               "940", [("ISA", 0, isa(1), None)], None),
    "ENV002": ("The receiver matches the IEA to the ISA by control number; a mismatch rejects the interchange.",
               "940", [("IEA", 0, ["IEA", "1", "000000001"], ["IEA", "1", "000000002"])], None),
    "ENV003": ("A wrong group count makes the receiver think a group was lost in transit.",
               "940", [("IEA", 0, ["IEA", "1", "000000001"], ["IEA", "2", "000000001"])], None),
    "ENV004": ("The GE must close the GS with the same control number.",
               "940", [("GE", 0, ["GE", "1", "1"], ["GE", "1", "7"])], None),
    "ENV005": ("A wrong set count makes the receiver think a transaction set was lost.",
               "940", [("GE", 0, ["GE", "1", "1"], ["GE", "3", "1"])], None),
    "ENV006": ("The SE must close the ST with the same control number.",
               "940", [("SE", 0, ["SE", "12", "0001"], ["SE", "12", "0009"])], None),
    "ENV007": ("SE01 counts every segment from ST to SE, both included. An off-by-one count rejects the set.",
               "945", [("SE", 0, ["SE", "12", "0001"], ["SE", "11", "0001"])], None),
    "ENV008": ("A missing trailer or a stray segment means the file was cut off or joined badly.",
               "940", [("SE", 0, ["SE", "12", "0001"], None)], None),
    "ENV009": ("A reused ISA13 usually means a resend; many receivers drop it as a duplicate.",
               "945", [("ISA", 0, isa(2), isa(1)),
                       ("IEA", 0, ["IEA", "1", "000000002"], ["IEA", "1", "000000001"])], "940"),
    "SEG001": ("An empty mandatory element is a syntax error at the receiver.",
               "846", [("BIA", 0, ["BIA", "00", "MM", "INV-DEMO-1001", "20261130"],
                        ["BIA", "00", "MM", "", "20261130"])], None),
    "SEG002": ("A short segment is usually a truncated line from the mapper or a bad export.",
               "945", [("W12", 0, ["W12", "CC", "10", "10", "0", "EA", "", "VN", "DEMO-SKU-A"],
                        ["W12", "CC", "10", "10"])], None),
    "SEG003": ("A letter in a quantity (O for 0, l for 1) stops the receiver from posting the line.",
               "940", [("W01", 0, ["W01", "10", "EA", "", "VN", "DEMO-SKU-A"],
                        ["W01", "1O", "EA", "", "VN", "DEMO-SKU-A"])], None),
    "TXN001": ("Without its mandatory segments the set cannot be posted (here the 940 has no W76 total).",
               "940", [("W76", 0, ["W76", "15"], None)], None),
    "TXN002": ("Only envelope checks apply to a set type this tool does not know.",
               "940", [("ST", 0, ["ST", "940", "0001"], ["ST", "997", "0001"])], None),
    "DUP001": ("The same order number twice can ship or receive the same goods twice.",
               "940", [("W05", 0, ["W05", "N", "DEMO-1002", "PO-DEMO-1002"],
                        ["W05", "N", "DEMO-1001", "PO-DEMO-1001"])], "940"),
    "QTY001": ("A total that does not match its lines means a line was lost or a quantity was changed.",
               "944", [("W14", 0, ["W14", "30"], ["W14", "32"])], None),
    "QTY002": ("W1204 must equal ordered minus shipped, or the partner books the wrong backorder.",
               "945", [("W12", 1, W12("1"), W12("2"))], None),
    "QTY003": ("CTT01 counts LIN loops; a wrong count means an item line was dropped.",
               "846", [("CTT", 0, ["CTT", "2", "160"], ["CTT", "3", "160"])], None),
    "QTY004": ("In this layout CTT01 counts HL segments; a wrong count means an HL loop was dropped.",
               "856", [("CTT", 0, ["CTT", "4", "15"], ["CTT", "2", "15"])], None),
    "QTY005": ("A zero or negative quantity on an ASN or receipt line is usually a mapping error.",
               "944", [("W07", 0, ["W07", "24", "EA", "", "VN", "DEMO-SKU-A"],
                        ["W07", "0", "EA", "", "VN", "DEMO-SKU-A"]),
                       ("W14", 0, ["W14", "30"], ["W14", "6"])], None),
    "HL001": ("A broken HL tree puts items under the wrong order or pack, or under no parent at all.",
              "856", [("HL", 3, ["HL", "4", "2", "I"], ["HL", "4", "9", "I"])], None),
    "COD001": ("A code the partner does not know can reject the line or map to the wrong unit.",
               "940", [("W01", 0, ["W01", "10", "EA", "", "VN", "DEMO-SKU-A"],
                        ["W01", "10", "XX", "", "VN", "DEMO-SKU-A"])], None),
    "DAT001": ("A date such as February 30 passes a length check but no system can post it.",
               "846", [("BIA", 0, ["BIA", "00", "MM", "INV-DEMO-1001", "20261130"],
                        ["BIA", "00", "MM", "INV-DEMO-1001", "20260230"])], None),
    "LEN001": ("Some receivers truncate or reject a value that is longer than the element allows.",
               "940", [("W05", 0, ["W05", "N", "DEMO-1001", "PO-DEMO-1001"],
                        ["W05", "N", "DEMO-1001-EXTRA-LONG-VALUE", "PO-DEMO-1001"])], None),
    "ORD001": ("The receiver reads segments in order. Here a W14 total comes before the W07 lines it totals.",
               "944", [("N1", 0, ["N1", "WH", "Demo Warehouse", "92", "DEMO-WH-01"], ["W14", "30"])], None),
    "QTY006": ("A zero adjustment does nothing, and a sign that conflicts with the reason (a write-off that adds stock) posts the wrong stock.",
               "947", [("W19", 0, ["W19", "DM", "-3", "EA", "", "VN", "DEMO-SKU-A"],
                        ["W19", "DM", "3", "EA", "", "VN", "DEMO-SKU-A"])], None),
    "HL002": ("Item level (I) must sit under an order (O) or pack (P), not directly under the shipment (S).",
              "856", [("HL", 2, ["HL", "3", "2", "I"], ["HL", "3", "1", "I"])], None),
}


def apply(segs, seg_id, nth, values):
    idx = [i for i, s in enumerate(segs) if s[0] == seg_id][nth]
    if values is None:
        del segs[idx]
    else:
        segs[idx] = list(values)


def example_sources(rule, bad):
    """Return [(file name, text)] for the bad or the good example of a rule."""
    _, set_id, edits, first = EXPLAIN[rule]
    control = 2 if first else 1
    b = body(set_id)
    pick = [(sid, nth, bad_v if bad else good_v) for sid, nth, good_v, bad_v in edits]
    for sid, nth, values in pick:
        if sid not in ENVELOPE:
            apply(b, sid, nth, values)
    segs = interchange(control, [(set_id, b)])
    for sid, nth, values in pick:
        if sid in ENVELOPE:
            apply(segs, sid, nth, values)
    sources = [("example.edi", serialize(segs))]
    if first:
        sources.insert(0, ("first.edi", serialize(interchange(1, [(first, body(first))]))))
    return sources


def explain(rule):
    """Return the explanation text for one rule ID. Raise KeyError for an unknown ID."""
    rule = rule.upper()
    severity, text = RULES[rule]
    why, set_id, edits, first = EXPLAIN[rule]

    def segs(which):
        shown = ["*".join(e[which]) + "~" if e[which] is not None else f"({e[0]} segment removed)"
                 for e in edits]
        return "\n".join("    " + s for s in shown)

    lines = [f"{rule}  ({severity})", text, "", f"Why: {why}", "",
             f"Example in a {set_id} transaction set:"]
    if first:
        lines.append(f"  (a clean {first} file with ISA13 000000001 is sent first)")
    lines += ["  Bad:", segs(3), "  Good:", segs(2)]
    return "\n".join(lines)
