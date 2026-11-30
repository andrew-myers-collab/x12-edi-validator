"""Rule catalog and checks for X12 warehouse files (940, 945, 846, 947, 856, 944)."""
import re
from dataclasses import dataclass
from decimal import Decimal

from .parser import parse_text

# Rule ID -> (severity, description)
RULES = {
    "ENV001": ("error", "ISA header is missing or is not the fixed 106-character length."),
    "ENV002": ("error", "ISA13 interchange control number does not match IEA02."),
    "ENV003": ("error", "IEA01 does not equal the number of functional groups."),
    "ENV004": ("error", "GS06 group control number does not match GE02."),
    "ENV005": ("error", "GE01 does not equal the number of transaction sets in the group."),
    "ENV006": ("error", "ST02 transaction set control number does not match SE02."),
    "ENV007": ("error", "SE01 does not equal the number of segments from ST to SE."),
    "ENV008": ("error", "Envelope structure is broken: a trailer is missing or a segment is outside its envelope."),
    "ENV009": ("error", "The same ISA13 interchange control number is used by more than one interchange."),
    "SEG001": ("error", "A mandatory element is empty."),
    "SEG002": ("error", "A segment has fewer elements than its minimum (truncated or malformed)."),
    "SEG003": ("error", "A numeric element does not hold a number."),
    "TXN001": ("error", "A mandatory segment is missing from the transaction set."),
    "TXN002": ("warning", "The transaction set type is not supported; only envelope checks apply."),
    "DUP001": ("error", "The same order, report, or adjustment number is sent in more than one transaction set."),
    "QTY001": ("error", "The sum of the line quantities does not equal the total quantity."),
    "QTY002": ("error", "945 W12: quantity ordered minus quantity shipped does not equal the quantity difference."),
    "QTY003": ("error", "846 CTT01 does not equal the number of LIN line items."),
    "QTY004": ("error", "856 CTT01 does not equal the number of HL segments."),
    "QTY005": ("warning", "856 SN102 or 944 W0701 quantity is zero or negative."),
    "HL001": ("error", "856 HL01 is not in sequence from 1, or HL02 names a parent HL that does not come before it."),
}

# Segment ID -> (mandatory element positions, numeric element positions).
# The highest mandatory position is also the minimum element count.
SEGMENT_SPECS = {
    "GS": ((1, 2, 3, 4, 5, 6, 7, 8), (6,)),
    "ST": ((1, 2), ()),
    "SE": ((1, 2), (1,)),
    "GE": ((1, 2), (1, 2)),
    "IEA": ((1, 2), (1, 2)),
    "N1": ((1,), ()),
    "LX": ((1,), (1,)),
    "W05": ((1, 2), ()),
    "W01": ((1, 2, 5), (1,)),
    "W76": ((1,), (1, 2)),
    "W06": ((1, 2, 3), ()),
    "W12": ((1, 3, 5, 8), (2, 3, 4)),
    "W03": ((1,), (1, 2)),
    "BIA": ((1, 2, 3, 4), ()),
    "LIN": ((2, 3), ()),
    "QTY": ((1, 2), (2,)),
    "CTT": ((1,), (1, 2)),
    "W15": ((1, 2), ()),
    "W19": ((1, 2, 3), (2,)),
    "BSN": ((1, 2, 3, 4), ()),
    "HL": ((1, 3), (1, 2)),
    "SN1": ((2, 3), (2,)),
    "W17": ((1, 2, 3), ()),
    "W07": ((1, 2, 5), (1,)),
    "W14": ((1,), (1,)),
}

# Set ID -> mandatory segments and the (segment, position) of the document key.
SET_SPECS = {
    "940": {"required": ("W05", "W01", "W76"), "key": ("W05", 2)},
    "945": {"required": ("W06", "W12", "W03"), "key": ("W06", 2)},
    "846": {"required": ("BIA", "LIN"), "key": ("BIA", 3)},
    "947": {"required": ("W15", "W19"), "key": ("W15", 2)},
    "856": {"required": ("BSN", "HL", "SN1"), "key": ("BSN", 2)},
    "944": {"required": ("W17", "W07", "W14"), "key": ("W17", 3)},
}

NUM_RE = re.compile(r"-?(\d+\.?\d*|\.\d+)")


@dataclass
class Finding:
    rule: str
    severity: str
    file: str
    segment: int       # position in the file; 0 when the finding is for the whole file
    segment_id: str
    message: str


def num(value):
    """Return the value as a Decimal, or None when it is not a number."""
    value = value.strip()
    return Decimal(value) if NUM_RE.fullmatch(value) else None


def total(segments, pos):
    """Sum element pos over the segments. Return None if one value is not a number."""
    values = [num(s.get(pos)) for s in segments]
    return None if None in values else sum(values, Decimal(0))


def check_elements(seg, add):
    spec = SEGMENT_SPECS.get(seg.id)
    if not spec:
        return
    mandatory, numeric = spec
    count = len(seg.elements) - 1
    need = max(mandatory)
    if count < need:
        add("SEG002", seg, f"{seg.id} has {count} elements; it needs at least {need}")
    else:
        for p in mandatory:
            if not seg.get(p).strip():
                add("SEG001", seg, f"{seg.id}{p:02d} is mandatory but empty")
    for p in numeric:
        value = seg.get(p).strip()
        if value and num(value) is None:
            add("SEG003", seg, f"{seg.id}{p:02d} value '{value}' is not a number")


def differs(value, expected):
    """True when value is an integer that differs from expected."""
    value = value.strip()
    return value.isdigit() and int(value) != expected


def walk_envelope(segments, add, note_isa):
    """Check ISA/GS/ST nesting and trailers. Return a list of (ST segment, body)."""
    txns = []
    isa = gs = st = None
    groups = sets = 0
    body = []

    def close_open(seg_id):
        # Close envelopes that are still open when seg_id arrives.
        nonlocal isa, gs, st, body
        if st and seg_id in ("ST", "GS", "GE", "ISA", "IEA", None):
            add("ENV008", st, f"ST {st.get(2)} has no SE trailer")
            txns.append((st, body))
            st, body = None, []
        if gs and seg_id in ("GS", "ISA", "IEA", None):
            add("ENV008", gs, f"GS {gs.get(6)} has no GE trailer")
            gs = None
        if isa and seg_id in ("ISA", None):
            add("ENV008", isa, f"ISA {isa.get(13)} has no IEA trailer")
            isa = None

    for seg in segments:
        sid = seg.id
        if sid == "ISA":
            close_open(sid)
            isa, groups = seg, 0
            note_isa(seg)
        elif sid == "GS":
            close_open(sid)
            if not isa:
                add("ENV008", seg, "GS is outside an ISA envelope")
            gs, sets = seg, 0
            groups += 1
        elif sid == "ST":
            close_open(sid)
            if not gs:
                add("ENV008", seg, "ST is outside a GS group")
            st, body = seg, [seg]
            sets += 1
        elif sid == "SE":
            if not st:
                add("ENV008", seg, "SE has no matching ST")
                continue
            body.append(seg)
            if st.get(2).strip() != seg.get(2).strip():
                add("ENV006", seg, f"ST02 '{st.get(2)}' does not match SE02 '{seg.get(2)}'")
            if differs(seg.get(1), len(body)):
                add("ENV007", seg, f"SE01 says {seg.get(1)} segments; counted {len(body)}")
            txns.append((st, body))
            st, body = None, []
        elif sid == "GE":
            close_open(sid)
            if not gs:
                add("ENV008", seg, "GE has no matching GS")
                continue
            if gs.get(6).strip() != seg.get(2).strip():
                add("ENV004", seg, f"GS06 '{gs.get(6)}' does not match GE02 '{seg.get(2)}'")
            if differs(seg.get(1), sets):
                add("ENV005", seg, f"GE01 says {seg.get(1)} transaction sets; counted {sets}")
            gs = None
        elif sid == "IEA":
            close_open(sid)
            if not isa:
                add("ENV008", seg, "IEA has no matching ISA")
                continue
            if isa.get(13).strip() != seg.get(2).strip():
                add("ENV002", seg, f"ISA13 '{isa.get(13)}' does not match IEA02 '{seg.get(2)}'")
            if differs(seg.get(1), groups):
                add("ENV003", seg, f"IEA01 says {seg.get(1)} groups; counted {groups}")
            isa = None
        elif st:
            body.append(seg)
        else:
            add("ENV008", seg, f"{sid} is outside an ST/SE transaction set")
    close_open(None)
    return txns


def check_quantities(set_id, body, add):
    def segs(sid):
        return [s for s in body if s.id == sid]

    if set_id == "940":
        lines, totals = segs("W01"), segs("W76")
        line_sum = total(lines, 1)
        for t in totals:
            expected = num(t.get(1))
            if line_sum is not None and expected is not None and line_sum != expected:
                add("QTY001", t, f"W7601 total {expected} does not equal sum of W0101 lines {line_sum}")
    elif set_id == "945":
        lines, totals = segs("W12"), segs("W03")
        for w in lines:
            ordered, shipped, diff = num(w.get(2)), num(w.get(3)), num(w.get(4))
            if None not in (ordered, shipped, diff) and ordered - shipped != diff:
                add("QTY002", w, f"ordered {ordered} - shipped {shipped} = {ordered - shipped}, but W1204 is {diff}")
        line_sum = total(lines, 3)
        for t in totals:
            expected = num(t.get(1))
            if line_sum is not None and expected is not None and line_sum != expected:
                add("QTY001", t, f"W0301 total {expected} does not equal sum of W1203 lines {line_sum}")
    elif set_id == "846":
        lin_count = len(segs("LIN"))
        qty_sum = total(segs("QTY"), 2)
        for c in segs("CTT"):
            if differs(c.get(1), lin_count):
                add("QTY003", c, f"CTT01 says {c.get(1)} line items; counted {lin_count} LIN")
            hash_total = num(c.get(2))
            if hash_total is not None and qty_sum is not None and hash_total != qty_sum:
                add("QTY001", c, f"CTT02 hash total {hash_total} does not equal sum of QTY02 {qty_sum}")
    elif set_id == "856":
        hls, lines = segs("HL"), segs("SN1")
        check_hl_tree(hls, add)
        for s in lines:
            check_positive(s, 2, add)
        qty_sum = total(lines, 2)
        for c in segs("CTT"):
            if differs(c.get(1), len(hls)):
                add("QTY004", c, f"CTT01 says {c.get(1)} HL segments; counted {len(hls)}")
            hash_total = num(c.get(2))
            if hash_total is not None and qty_sum is not None and hash_total != qty_sum:
                add("QTY001", c, f"CTT02 hash total {hash_total} does not equal sum of SN102 {qty_sum}")
    elif set_id == "944":
        lines = segs("W07")
        for s in lines:
            check_positive(s, 1, add)
        line_sum = total(lines, 1)
        for t in segs("W14"):
            expected = num(t.get(1))
            if line_sum is not None and expected is not None and line_sum != expected:
                add("QTY001", t, f"W1401 total {expected} does not equal sum of W0701 lines {line_sum}")


def check_positive(seg, pos, add):
    value = num(seg.get(pos))
    if value is not None and value <= 0:
        add("QTY005", seg, f"{seg.id}{pos:02d} quantity is {value}")


def check_hl_tree(hls, add):
    """HL01 must count 1, 2, 3...; HL02 must name an earlier HL01."""
    seen = set()
    for n, hl in enumerate(hls, 1):
        hl_id, parent = hl.get(1).strip(), hl.get(2).strip()
        if hl_id != str(n):
            add("HL001", hl, f"HL01 is '{hl_id}'; expected {n}")
        if parent and parent not in seen:
            add("HL001", hl, f"HL02 parent '{parent}' is not an earlier HL")
        seen.add(hl_id)


def check_transaction(st, body, add, note_doc):
    set_id = st.get(1).strip()
    spec = SET_SPECS.get(set_id)
    if not spec:
        add("TXN002", st, f"transaction set '{set_id}' is not supported")
        return
    ids = {s.id for s in body}
    for req in spec["required"]:
        if req not in ids:
            add("TXN001", st, f"{set_id} {st.get(2)} has no {req} segment")
    key_id, key_pos = spec["key"]
    key_seg = next((s for s in body if s.id == key_id), None)
    if key_seg and key_seg.get(key_pos).strip():
        note_doc(set_id, key_seg.get(key_pos).strip(), key_seg)
    check_quantities(set_id, body, add)


def validate(sources, config=None):
    """Validate a list of (file name, text). Return a list of Finding.

    config maps rule ID -> (enabled, severity); see rules_config.load_config.
    """
    config = config or {}
    findings = []
    seen_isa, seen_docs = {}, {}
    for name, text in sources:
        def add(rule, seg, message):
            enabled, severity = config.get(rule, (True, RULES[rule][0]))
            if enabled:
                findings.append(Finding(rule, severity, name,
                                        seg.pos if seg else 0, seg.id if seg else "", message))

        def note_isa(seg):
            ctl = seg.get(13).strip()
            if ctl in seen_isa:
                add("ENV009", seg, f"ISA13 {ctl} was already used in {seen_isa[ctl]}")
            else:
                seen_isa[ctl] = f"{name} segment {seg.pos}"

        def note_doc(set_id, key, seg):
            if (set_id, key) in seen_docs:
                add("DUP001", seg, f"{set_id} document {key} was already sent in {seen_docs[(set_id, key)]}")
            else:
                seen_docs[(set_id, key)] = f"{name} segment {seg.pos}"

        start = len(findings)
        segments, isa_problem = parse_text(text)
        if isa_problem:
            add("ENV001", None, isa_problem)
        for seg in segments:
            check_elements(seg, add)
        for st, body in walk_envelope(segments, add, note_isa):
            check_transaction(st, body, add, note_doc)
        # Report each file in segment order.
        findings[start:] = sorted(findings[start:], key=lambda f: f.segment)
    return findings
