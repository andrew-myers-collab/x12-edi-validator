"""Build a 997 functional acknowledgment from validator findings."""
import re
from datetime import datetime

from .parser import parse_text
from .validator import validate

# AK5 transaction set error codes (X12 element 718).
SET_CODES = {"TXN002": "1", "ENV006": "3", "ENV007": "4"}
# AK905 functional group error codes (X12 element 716).
GROUP_CODES = {"ENV004": "4", "ENV005": "5"}
MISSING_RE = re.compile(r"has no (\w+) segment")
TRAILERS = ("ST", "SE", "GS", "GE", "ISA", "IEA")


def groups_in(segments):
    """Return [{gs, ge, sets: [{st, start, end, closed}]}] for each GS group."""
    groups, group, txn = [], None, None
    for seg in segments:
        if seg.id in ("GS", "ISA", "IEA") or seg.id == "ST" and txn:
            txn = None
        if seg.id == "GS":
            group = {"gs": seg, "ge": None, "sets": []}
            groups.append(group)
        elif seg.id == "GE":
            txn = None
            if group:
                group["ge"] = seg
            group = None
        elif seg.id == "ST" and group:
            txn = {"st": seg, "start": seg.pos, "end": seg.pos, "closed": False}
            group["sets"].append(txn)
        elif txn:
            txn["end"] = seg.pos
            if seg.id == "SE":
                txn["closed"] = True
                txn = None
    return groups


def ak3_code(f):
    if f.rule == "TXN001":
        return "3"   # mandatory segment missing
    if f.rule == "ENV008":
        return "2"   # unexpected segment
    return "8"       # segment has data element errors


def set_response(txn, findings):
    """Return (status, AK3 segments, AK5 segment) for one transaction set."""
    st = txn["st"]
    mine = [f for f in findings if txn["start"] <= f.segment <= txn["end"]]
    ak3, seen = [], set()
    for f in mine:
        if f.rule in SET_CODES:
            continue
        seg_id = f.segment_id
        if f.rule == "TXN001":
            m = MISSING_RE.search(f.message)
            seg_id = m.group(1) if m else seg_id
        key = (seg_id, f.segment, ak3_code(f))
        if key not in seen:
            seen.add(key)
            ak3.append(["AK3", seg_id, str(f.segment - txn["start"] + 1), "", ak3_code(f)])
    codes = []
    if not txn["closed"]:
        codes.append("2")  # trailer missing
    codes += [SET_CODES[f.rule] for f in mine if f.rule in SET_CODES]
    if ak3:
        codes.append("5")  # one or more segments in error
    codes = list(dict.fromkeys(codes))[:5]
    if any(f.severity == "error" for f in mine) or not txn["closed"]:
        status = "R"
    elif mine:
        status = "E"
    else:
        status = "A"
    return status, ak3, ["AK5", status] + codes


def isa_value(isa, pos, default):
    value = isa.get(pos).strip() if isa else ""
    return value or default


def build_997(name, text, control=1, config=None, now=None, codes=None):
    """Return (997 text, list of AK9 statuses). Raise ValueError when the file has no GS group."""
    segments, _ = parse_text(text)
    findings = validate([(name, text)], config, codes)
    groups = groups_in(segments)
    if not groups:
        raise ValueError(f"{name}: no functional group (GS) found; nothing to acknowledge")
    isa = next((s for s in segments if s.id == "ISA"), None)
    now = now or datetime.now()
    out = [[
        "ISA", "00", " " * 10, "00", " " * 10,
        isa_value(isa, 7, "ZZ"), isa_value(isa, 8, "UNKNOWN").ljust(15)[:15],
        isa_value(isa, 5, "ZZ"), isa_value(isa, 6, "UNKNOWN").ljust(15)[:15],
        now.strftime("%y%m%d"), now.strftime("%H%M"), "U", isa_value(isa, 12, "00401"),
        f"{control:09d}", "0", isa_value(isa, 15, "P")[:1], ">",
    ]]
    first_gs = groups[0]["gs"]
    out.append(["GS", "FA", first_gs.get(3).strip() or "UNKNOWN", first_gs.get(2).strip() or "UNKNOWN",
                now.strftime("%Y%m%d"), now.strftime("%H%M"), str(control), "X",
                first_gs.get(8).strip() or "004010"])
    statuses = []
    for n, group in enumerate(groups, 1):
        ctl = f"{n:04d}"
        body = [["AK1", group["gs"].get(1).strip(), group["gs"].get(6).strip()]]
        accepted = 0
        results = []
        for txn in group["sets"]:
            status, ak3, ak5 = set_response(txn, findings)
            results.append(status)
            accepted += status in ("A", "E")
            body.append(["AK2", txn["st"].get(1).strip(), txn["st"].get(2).strip()])
            body += ak3
            body.append(ak5)
        ge_pos = group["ge"].pos if group["ge"] else -1
        group_errors = [f for f in findings if f.segment == ge_pos and f.rule in GROUP_CODES]
        received = len(group["sets"])
        if any(f.severity == "error" for f in group_errors) or (received and accepted == 0):
            ak901 = "R"
        elif accepted < received:
            ak901 = "P"
        elif group_errors or "E" in results:
            ak901 = "E"
        else:
            ak901 = "A"
        ge01 = group["ge"].get(1).strip() if group["ge"] else ""
        included = ge01 if ge01.isdigit() else str(received)
        group_codes = list(dict.fromkeys(GROUP_CODES[f.rule] for f in group_errors))[:5]
        body.append(["AK9", ak901, included, str(received), str(accepted)] + group_codes)
        statuses.append(ak901)
        out.append(["ST", "997", ctl])
        out += body
        out.append(["SE", str(len(body) + 2), ctl])
    out.append(["GE", str(len(groups)), str(control)])
    out.append(["IEA", "1", f"{control:09d}"])
    return "".join("*".join(s) + "~\n" for s in out), statuses
