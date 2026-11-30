"""Write the synthetic good and bad sample files under samples/. Run: py -3 tools/make_samples.py"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from x12val.builder import body, find, interchange, serialize  # noqa: E402


def write(rel, segs):
    path = ROOT / "samples" / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(serialize(segs), encoding="utf-8", newline="\n")


def main():
    # Good files: one per transaction set.
    for ctl, set_id in enumerate(("940", "945", "846", "947"), 101):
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


if __name__ == "__main__":
    main()
