"""Small code lists and the date and time element tables, plus the --codes-config loader.

The lists cover only the codes the synthetic samples use. They are a starter set, not
a copy of any X12 code list. Use --codes-config to add or replace codes.

File format:
    {"codes": {"UOM": {"add": ["DZ"]}, "N101": {"replace": ["ST", "SF"]}}}
"""
import json
from datetime import date

# Code list name -> allowed codes.
DEFAULT_LISTS = {
    "UOM": ("EA", "CA", "CS", "PL", "BX"),   # unit of measure
    "N101": ("ST", "SF", "BT", "WH"),        # entity identifier code
    "BIA01": ("00", "05"),                   # transaction set purpose code
}

# 947 W1901 adjustment reason -> the sign its quantity must have. DM (damage write-off) and FD (found stock)
# are synthetic codes, not a copy of an X12 list. Reasons not listed accept any sign.
ADJUSTMENT_SIGNS = {"DM": "negative", "FD": "positive"}

# (segment ID, element position) -> code list name.
CODED_ELEMENTS = {
    ("W01", 2): "UOM", ("W12", 6): "UOM", ("W07", 2): "UOM", ("W19", 3): "UOM",
    ("SN1", 3): "UOM", ("QTY", 3): "UOM",
    ("N1", 1): "N101",
    ("BIA", 1): "BIA01",
}

# (segment ID, element position) -> number of digits. 8 = CCYYMMDD, 6 = YYMMDD (ISA09).
DATE_ELEMENTS = {
    ("ISA", 9): 6, ("GS", 4): 8, ("BIA", 4): 8, ("W06", 3): 8, ("W17", 2): 8,
    ("W15", 1): 8, ("BSN", 3): 8, ("G62", 2): 8,
}

# Time elements: HHMM or HHMMSS.
TIME_ELEMENTS = {("ISA", 10), ("GS", 5), ("BSN", 4)}


def default_lists():
    return {name: set(codes) for name, codes in DEFAULT_LISTS.items()}


def valid_date(value, digits):
    """True when value is a real calendar date with the given digit count."""
    if len(value) != digits or not (value.isascii() and value.isdigit()):
        return False
    year = int(value[:digits - 4])
    if digits == 6:
        year += 2000  # YYMMDD: assume 20YY
    try:
        date(year, int(value[digits - 4:digits - 2]), int(value[digits - 2:]))
    except ValueError:
        return False
    return True


def valid_time(value):
    """True when value is HHMM or HHMMSS in range."""
    if len(value) not in (4, 6) or not (value.isascii() and value.isdigit()):
        return False
    hh, mm = int(value[:2]), int(value[2:4])
    ss = int(value[4:]) if len(value) == 6 else 0
    return hh < 24 and mm < 60 and ss < 60


def load_codes(path):
    """Return code lists with the file applied. Raise ValueError or OSError for a bad file."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path}: not valid JSON: {exc}") from exc
    return parse_codes(data, str(path))


def parse_codes(data, name="codes config"):
    if not isinstance(data, dict) or set(data) - {"codes"} or not isinstance(data.get("codes", {}), dict):
        raise ValueError(f"{name}: expected an object with only a 'codes' object")
    lists = default_lists()
    for list_name, entry in data.get("codes", {}).items():
        if list_name not in lists:
            raise ValueError(f"{name}: unknown code list '{list_name}'")
        if not isinstance(entry, dict) or not entry or set(entry) - {"add", "replace"}:
            raise ValueError(f"{name}: list {list_name} allows only 'add' and 'replace'")
        for key in ("replace", "add"):  # replace first, then add
            if key not in entry:
                continue
            values = entry[key]
            if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
                raise ValueError(f"{name}: list {list_name} '{key}' must be a list of non-empty strings")
            values = {v.strip() for v in values}
            lists[list_name] = values if key == "replace" else lists[list_name] | values
    return lists
