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
