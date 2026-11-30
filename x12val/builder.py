"""Build synthetic X12 interchanges for samples and tests. All data is fake."""
import copy

FUNC_IDS = {"940": "OW", "945": "SW", "846": "IB", "947": "AW", "856": "SH", "944": "RE", "997": "FA"}

# Clean transaction bodies (segments between ST and SE).
SAMPLE_BODIES = {
    "940": [
        ["W05", "N", "DEMO-1001", "PO-DEMO-1001"],
        ["N1", "ST", "Acme Distribution", "92", "DEMO-ST-01"],
        ["N3", "100 Example Road"],
        ["N4", "Sampletown", "ZZ", "00000"],
        ["G62", "10", "20261201"],
        ["LX", "1"],
        ["W01", "10", "EA", "", "VN", "DEMO-SKU-A"],
        ["LX", "2"],
        ["W01", "5", "CS", "", "VN", "DEMO-SKU-B"],
        ["W76", "15"],
    ],
    "945": [
        ["W06", "F", "DEMO-1001", "20261201", "SHIP-DEMO-1001"],
        ["N1", "ST", "Acme Distribution", "92", "DEMO-ST-01"],
        ["G62", "11", "20261201"],
        ["W27", "M", "DEMO"],
        ["LX", "1"],
        ["W12", "CC", "10", "10", "0", "EA", "", "VN", "DEMO-SKU-A"],
        ["N9", "LT", "LOT-DEMO-01"],
        ["LX", "2"],
        ["W12", "CP", "5", "4", "1", "CS", "", "VN", "DEMO-SKU-B"],
        ["W03", "14", "12.5", "LB"],
    ],
    "846": [
        ["BIA", "00", "MM", "INV-DEMO-1001", "20261130"],
        ["LIN", "1", "VN", "DEMO-SKU-A"],
        ["QTY", "33", "120", "EA"],
        ["LIN", "2", "VN", "DEMO-SKU-B"],
        ["QTY", "33", "40", "CS"],
        ["CTT", "2", "160"],
    ],
    "947": [
        ["W15", "20261130", "ADJ-DEMO-1001"],
        ["N1", "WH", "Demo Warehouse", "92", "DEMO-WH-01"],
        ["W19", "AA", "-3", "EA", "", "VN", "DEMO-SKU-A"],
        ["N9", "LT", "LOT-DEMO-01"],
        ["W19", "AU", "2", "CS", "", "VN", "DEMO-SKU-B"],
    ],
    "856": [
        ["BSN", "00", "SHIP-DEMO-3001", "20261201", "1200"],
        ["HL", "1", "", "S"],
        ["TD1", "CTN", "3"],
        ["N1", "ST", "Acme Distribution", "92", "DEMO-ST-01"],
        ["HL", "2", "1", "O"],
        ["PRF", "PO-DEMO-3001"],
        ["HL", "3", "2", "I"],
        ["LIN", "", "VN", "DEMO-SKU-A"],
        ["SN1", "", "10", "EA"],
        ["HL", "4", "2", "I"],
        ["LIN", "", "VN", "DEMO-SKU-B"],
        ["SN1", "", "5", "CS"],
        ["CTT", "4", "15"],
    ],
    "944": [
        ["W17", "F", "20261201", "RCV-DEMO-4001", "PO-DEMO-4001"],
        ["N1", "WH", "Demo Warehouse", "92", "DEMO-WH-01"],
        ["W07", "24", "EA", "", "VN", "DEMO-SKU-A"],
        ["N9", "LT", "LOT-DEMO-02"],
        ["W07", "6", "CS", "", "VN", "DEMO-SKU-B"],
        ["W14", "30"],
    ],
}


def body(set_id):
    """Return a fresh copy of the clean sample body."""
    return copy.deepcopy(SAMPLE_BODIES[set_id])


def isa(control, comp=">"):
    return ["ISA", "00", " " * 10, "00", " " * 10, "ZZ", "DEMOSENDER".ljust(15),
            "ZZ", "DEMORECEIVER".ljust(15), "261130", "1200", "U", "00401",
            f"{control:09d}", "0", "T", comp]


def interchange(control, sets, comp=">"):
    """Return a segment list for one ISA with one GS. sets = [(set_id, body), ...]."""
    segs = [isa(control, comp)]
    segs.append(["GS", FUNC_IDS.get(sets[0][0], "XX"), "DEMOSENDER", "DEMORECEIVER",
                 "20261130", "1200", str(control), "X", "004010"])
    for n, (set_id, seg_body) in enumerate(sets, 1):
        ctl = f"{n:04d}"
        segs.append(["ST", set_id, ctl])
        segs.extend(seg_body)
        segs.append(["SE", str(len(seg_body) + 2), ctl])
    segs.append(["GE", str(len(sets)), str(control)])
    segs.append(["IEA", "1", f"{control:09d}"])
    return segs


def serialize(segs, elem="*", term="~\n"):
    return "".join(elem.join(s) + term for s in segs)


def find(segs, seg_id, nth=0):
    """Return the nth segment with this ID (a mutable list)."""
    return [s for s in segs if s[0] == seg_id][nth]
