"""Compare two X12 files segment by segment."""
import difflib

from .parser import parse_text

# Elements that change on every resend: control numbers, dates, and times.
CONTROL_ELEMENTS = {"ISA": (9, 10, 13), "GS": (4, 5, 6), "ST": (2,), "SE": (2,), "GE": (2,), "IEA": (2,)}


def normalize(seg, ignore_control):
    """Return the segment as a tuple of trimmed elements. Blank control elements if asked."""
    values = [e.strip() for e in seg.elements]
    if ignore_control:
        for p in CONTROL_ELEMENTS.get(seg.id, ()):
            if p < len(values):
                values[p] = ""
    while len(values) > 1 and values[-1] == "":
        values.pop()  # trailing empty elements carry no data
    return tuple(values)


def show(seg):
    return "*".join(seg.elements)


def element_changes(a, b, na, nb):
    """Return lines that name each changed element of one segment pair."""
    lines = []
    for p in range(1, max(len(na), len(nb))):
        va = na[p] if p < len(na) else ""
        vb = nb[p] if p < len(nb) else ""
        if va != vb:
            lines.append(f"~ seg {a.pos}->{b.pos} {a.id}{p:02d}: '{va}' -> '{vb}'")
    return lines


def diff_texts(text_a, text_b, ignore_control=False):
    """Return a list of difference lines. An empty list means the files match."""
    segs_a, _ = parse_text(text_a)
    segs_b, _ = parse_text(text_b)
    na = [normalize(s, ignore_control) for s in segs_a]
    nb = [normalize(s, ignore_control) for s in segs_b]
    lines = []
    matcher = difflib.SequenceMatcher(None, na, nb, autojunk=False)
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            continue
        if op == "replace" and i2 - i1 == j2 - j1 and all(
                segs_a[i].id == segs_b[j].id for i, j in zip(range(i1, i2), range(j1, j2))):
            for i, j in zip(range(i1, i2), range(j1, j2)):
                lines += element_changes(segs_a[i], segs_b[j], na[i], nb[j])
            continue
        lines += [f"- seg {segs_a[i].pos}: {show(segs_a[i])}" for i in range(i1, i2)]
        lines += [f"+ seg {segs_b[j].pos}: {show(segs_b[j])}" for j in range(j1, j2)]
    return lines
