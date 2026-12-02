"""Write the synthetic good and bad sample files under samples/. Run: py -3 tools/make_samples.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from datetime import datetime  # noqa: E402

from x12val.ack import build_997  # noqa: E402
from x12val.builder import body, find, interchange, serialize  # noqa: E402

ACK_TIME = datetime(2026, 12, 1, 8, 0)  # fixed, so the 997 samples do not change on each run


def write(rel, segs):
    path = ROOT / "samples" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(serialize(segs), encoding="utf-8", newline="\n")


def main():
    # Good files: one per transaction set.
    for ctl, set_id in enumerate(("940", "945", "846", "947", "856", "944"), 101):
        write(f"good/{set_id}_good.edi", interchange(ctl, [(set_id, body(set_id))]))

    # 940: total mismatch (QTY001), bad SE count (ENV007), bad IEA02 (ENV002).
    b = body("940")
    find(b, "W05")[2] = "DEMO-2001"
    find(b, "W76")[1] = "20"
    segs = interchange(201, [("940", b)])
    find(segs, "SE")[1] = "99"
    find(segs, "IEA")[2] = "000000999"
    write("bad/940_bad.edi", segs)

    # 945: short W12 (SEG002), line diff (QTY002), total (QTY001), GE01 count (ENV005).
    b = body("945")
    find(b, "W06")[2] = "DEMO-2002"
    b[5] = ["W12", "CC", "10", "10"]
    find(b, "W12", 1)[4] = "3"
    find(b, "W03")[1] = "20"
    segs = interchange(202, [("945", b)])
    find(segs, "GE")[1] = "2"
    write("bad/945_bad.edi", segs)

    # 945 resend: same order and same ISA13 as 945_bad (DUP001, ENV009).
    b = body("945")
    find(b, "W06")[2] = "DEMO-2002"
    write("bad/945_resend.edi", interchange(202, [("945", b)]))

    # 846: empty BIA03 (SEG001), CTT01 count (QTY003), ST02/SE02 mismatch (ENV006).
    b = body("846")
    find(b, "BIA")[3] = ""
    find(b, "CTT")[1] = "3"
    segs = interchange(203, [("846", b)])
    find(segs, "SE")[2] = "0002"
    write("bad/846_bad.edi", segs)

    # 947: no W15 (TXN001), bad W19 qty (SEG003), GE02 (ENV004), IEA01 (ENV003).
    b = [s for s in body("947") if s[0] != "W15"]
    find(b, "W19")[2] = "2O"
    segs = interchange(204, [("947", b)])
    find(segs, "GE")[2] = "999"
    find(segs, "IEA")[1] = "2"
    write("bad/947_bad.edi", segs)

    # 940 with the ISA header dropped (ENV001, ENV008).
    b = body("940")
    find(b, "W05")[2] = "DEMO-2005"
    write("bad/940_no_isa.edi", interchange(205, [("940", b)])[1:])

    # 997 acknowledgment: not a supported set (TXN002 warning).
    write("bad/997_unsupported.edi", interchange(206, [("997", [["AK1", "OW", "201"], ["AK9", "A", "1", "1", "1"]])]))

    # 856: HL01 out of sequence (HL001), CTT01 HL count (QTY004), CTT02 hash total (QTY001).
    b = body("856")
    find(b, "BSN")[2] = "SHIP-DEMO-3002"
    find(b, "HL", 3)[1] = "5"
    find(b, "CTT")[1] = "3"
    find(b, "CTT")[2] = "16"
    write("bad/856_bad.edi", interchange(207, [("856", b)]))

    # 944: zero received quantity (QTY005 warning) and W14 total (QTY001).
    b = body("944")
    find(b, "W17")[3] = "RCV-DEMO-4002"
    find(b, "W07")[1] = "0"
    write("bad/944_bad.edi", interchange(208, [("944", b)]))

    # 940: unknown unit code (COD001), Feb 30 date (DAT001), order number too long (LEN001 warning).
    b = body("940")
    find(b, "W05")[2] = "DEMO-2006-EXTRA-LONG-VALUE"
    find(b, "W01")[2] = "XX"
    find(b, "G62")[2] = "20260230"
    write("bad/940_codes_bad.edi", interchange(209, [("940", b)]))

    # 856: item level (I) directly under the shipment level (S) (HL002).
    b = body("856")
    find(b, "BSN")[2] = "SHIP-DEMO-3003"
    find(b, "HL", 2)[2] = "1"
    write("bad/856_levels_bad.edi", interchange(210, [("856", b)]))

    # 944: N1 comes after the W07 lines (ORD001).
    b = body("944")
    find(b, "W17")[3] = "RCV-DEMO-4003"
    n1 = b.pop(1)
    b.insert(len(b) - 1, n1)  # before the W14 total
    write("bad/944_order_bad.edi", interchange(211, [("944", b)]))

    # 947: a damage write-off (DM) with a positive quantity and a zero found-stock (FD) line (QTY006 warnings).
    b = body("947")
    find(b, "W15")[2] = "ADJ-DEMO-2007"
    find(b, "W19", 0)[1:3] = ["DM", "3"]
    find(b, "W19", 1)[1:3] = ["FD", "0"]
    write("bad/947_qty_bad.edi", interchange(212, [("947", b)]))

    # Examples outside samples/, so the folder demo does not pick them up.
    # 997 acknowledgments for one good and two bad files.
    for n, rel in enumerate(("good/944_good.edi", "bad/945_bad.edi", "bad/856_bad.edi"), 901):
        src = ROOT / "samples" / rel
        text, _ = build_997(f"samples/{rel}", src.read_text(encoding="utf-8"), n, now=ACK_TIME)
        out = ROOT / "examples" / "ack" / (src.stem + ".997")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8", newline="\n")

    # Two versions of one 945 for the diff command: v2 is a resend with one changed line.
    write_example("diff/945_v1.edi", interchange(301, [("945", body("945"))]))
    b = body("945")
    find(b, "W12", 1)[3] = "3"
    find(b, "W12", 1)[4] = "2"
    find(b, "W03")[1] = "13"
    b.insert(7, ["N9", "LT", "LOT-DEMO-02"])
    write_example("diff/945_v2.edi", interchange(302, [("945", b)]))


def write_example(rel, segs):
    path = ROOT / "examples" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(serialize(segs), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
