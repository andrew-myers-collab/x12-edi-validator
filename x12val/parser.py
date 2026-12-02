"""Split raw X12 text into segments. Delimiters come from the ISA header."""
from dataclasses import dataclass

ISA_LENGTH = 106  # fixed length of the ISA segment, terminator included


@dataclass
class Segment:
    pos: int          # 1-based position of the segment in its file
    id: str
    elements: list    # elements[0] is the segment ID

    def get(self, i):
        """Return element i, or an empty string when it is absent."""
        return self.elements[i] if i < len(self.elements) else ""


def find_delimiters(text):
    """Return (element, component, terminator, isa_problem) for the text."""
    if not text.startswith("ISA") or len(text) < 4:
        return "*", ">", "~", "file does not start with an ISA header"
    elem = text[3]
    idx, found = 3, 1
    # ISA16 is the one character after the 16th element separator.
    while found < 16:
        idx = text.find(elem, idx + 1)
        if idx < 0:
            return elem, ">", "~", "ISA header has fewer than 16 elements"
        found += 1
    if idx + 2 >= len(text):
        return elem, ">", "~", "ISA header is cut off"
    comp, term = text[idx + 1], text[idx + 2]
    length = idx + 3
    if length != ISA_LENGTH:
        return elem, comp, term, f"ISA header is {length} characters, not {ISA_LENGTH}"
    return elem, comp, term, None


def parse_text(text):
    """Return (segments, isa_problem). isa_problem is None for a valid ISA."""
    text = text.lstrip("﻿ \t\r\n")
    elem, _comp, term, problem = find_delimiters(text)
    segments = []
    for raw in text.split(term):
        raw = raw.strip()
        if raw:
            parts = raw.split(elem)
            segments.append(Segment(len(segments) + 1, parts[0].upper(), parts))
    return segments, problem


BLOCK_SIZE = 65536  # characters read from the file at one time


def isa_ready(head):
    """True when head holds the whole ISA header, or cannot hold one."""
    if len(head) < 4:
        return False
    if not head.startswith("ISA"):
        return True
    idx = 3
    for _ in range(15):  # find the 16th element separator
        idx = head.find(head[3], idx + 1)
        if idx < 0:
            return False
    return idx + 2 < len(head)


def iter_segments(path, problems=None, block=BLOCK_SIZE):
    """Yield the segments of a file one at a time. It reads the file in blocks.

    The result equals parse_text on the whole file. When problems is a list,
    it receives the ISA problem text, if there is one, before the first segment.
    """
    with open(path, encoding="utf-8", errors="replace") as fh:
        head, more = "", True
        while more and not isa_ready(head.lstrip("﻿ \t\r\n")):
            chunk = fh.read(ISA_LENGTH if not head else block)
            head, more = head + chunk, bool(chunk)
        buf = head.lstrip("﻿ \t\r\n")
        elem, _comp, term, problem = find_delimiters(buf)
        if problem and problems is not None:
            problems.append(problem)
        count = 0
        while True:
            *done, buf = buf.split(term)  # the last piece may be cut by the block edge
            for raw in done:
                raw = raw.strip()
                if raw:
                    count += 1
                    parts = raw.split(elem)
                    yield Segment(count, parts[0].upper(), parts)
            chunk = fh.read(block)
            if not chunk:
                break
            buf += chunk
        raw = buf.strip()
        if raw:
            parts = raw.split(elem)
            yield Segment(count + 1, parts[0].upper(), parts)


def read_segments(path, block=BLOCK_SIZE):
    """Return (segments, isa_problem) for a file, like parse_text, read in blocks."""
    problems = []
    segments = list(iter_segments(path, problems, block))
    return segments, (problems[0] if problems else None)
