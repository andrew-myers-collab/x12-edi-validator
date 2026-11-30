# x12-edi-validator

Warehouse EDI files (X12 940 shipping orders, 945 shipping advices, 846 inventory reports, 947 inventory adjustments) often fail at the trading partner for small reasons: a control number that does not match its trailer, an SE segment count that is off by one, a truncated W12 line, an order sent twice, or line quantities that do not add up to the total. These problems are easy to find in code and hard to find by eye. `x12val` is a small Python standard-library CLI that reads X12 files, applies a fixed set of numbered rules, and reports each problem with its file, segment position, and rule ID, as text or JSON. It exits nonzero when it finds an error, so it can gate a pipeline.

## Quick start (30 seconds)

Requires Python 3 (tested on 3.14). Standard library only; no packages to install.

```
cd x12-edi-validator
py -3 -m x12val samples                 # demo: good and bad sample files
py -3 -m x12val --format json samples/bad/846_bad.edi
py -3 -m x12val --list-rules
py -3 -m unittest discover -s tests -t .
```

On Linux or macOS, use `python3` in place of `py -3`.

Exit codes: `0` = no errors (warnings are allowed), `1` = one or more errors, `2` = usage problem (for example, a path that does not exist).

## Sample output

```
> py -3 -m x12val samples/bad/945_bad.edi samples/bad/945_resend.edi
samples/bad/945_bad.edi: seg 9 W12: ERROR SEG002: W12 has 3 elements; it needs at least 8
samples/bad/945_bad.edi: seg 12 W12: ERROR QTY002: ordered 5 - shipped 4 = 1, but W1204 is 3
samples/bad/945_bad.edi: seg 13 W03: ERROR QTY001: W0301 total 20 does not equal sum of W1203 lines 14
samples/bad/945_bad.edi: seg 15 GE: ERROR ENV005: GE01 says 2 transaction sets; counted 1
samples/bad/945_resend.edi: seg 1 ISA: ERROR ENV009: ISA13 000000202 was already used in samples/bad/945_bad.edi segment 1
samples/bad/945_resend.edi: seg 4 W06: ERROR DUP001: 945 document DEMO-2002 was already sent in samples/bad/945_bad.edi segment 4
2 file(s), 6 error(s), 0 warning(s)
```

JSON output (`--format json`) has the same findings plus a summary:

```json
{
  "files": ["samples/bad/846_bad.edi"],
  "summary": {"files": 1, "errors": 3, "warnings": 0},
  "findings": [
    {"rule": "SEG001", "severity": "error", "file": "samples/bad/846_bad.edi",
     "segment": 4, "segment_id": "BIA", "message": "BIA03 is mandatory but empty"}
  ]
}
```

`segment` is the 1-based position of the segment in its file. It is `0` for a finding about the whole file.

## Rules

| ID | Severity | Check |
|----|----------|-------|
| ENV001 | error | ISA header is missing or is not the fixed 106-character length. |
| ENV002 | error | ISA13 interchange control number does not match IEA02. |
| ENV003 | error | IEA01 does not equal the number of functional groups. |
| ENV004 | error | GS06 group control number does not match GE02. |
| ENV005 | error | GE01 does not equal the number of transaction sets in the group. |
| ENV006 | error | ST02 transaction set control number does not match SE02. |
| ENV007 | error | SE01 does not equal the number of segments from ST to SE. |
| ENV008 | error | A trailer is missing or a segment is outside its envelope. |
| ENV009 | error | The same ISA13 is used by more than one interchange (across all input files). |
| SEG001 | error | A mandatory element is empty. |
| SEG002 | error | A segment has fewer elements than its minimum (for example a short W12). |
| SEG003 | error | A numeric element does not hold a number. |
| TXN001 | error | A mandatory segment is missing from the transaction set. |
| TXN002 | warning | The transaction set type is not supported; only envelope checks apply. |
| DUP001 | error | The same order, report, or adjustment number is sent in more than one transaction set (across all input files). |
| QTY001 | error | Sum of line quantities does not equal the total (940 W01 vs W76, 945 W12 shipped vs W03, 846 QTY vs CTT02). |
| QTY002 | error | 945 W12: ordered minus shipped does not equal W1204. |
| QTY003 | error | 846 CTT01 does not equal the number of LIN loops. |

Document keys for DUP001: 940 W0502, 945 W0602, 846 BIA03, 947 W1502. A 940 and a 945 for the same order are not duplicates; the key includes the set type.

## Layout

```
x12val/parser.py      split text into segments; read delimiters from the ISA header
x12val/validator.py   rule catalog (RULES), segment and set specs, all checks
x12val/cli.py         argument parsing, text/JSON output, exit codes
x12val/builder.py     build synthetic interchanges (used by tests and sample generator)
tools/make_samples.py regenerate samples/good and samples/bad
samples/good/         one clean file per set (940, 945, 846, 947)
samples/bad/          files that trigger every rule at least once
tests/                unittest suite: one or more tests per rule, sample files, CLI
```

## Design notes

- Delimiters come from the ISA header: the element separator is character 4, and the component separator and segment terminator follow the 16th element separator. This lets the parser find a short ISA and report its real length.
- The rule catalog is one dictionary (`RULES`). Segment rules use a small table of mandatory and numeric element positions per segment ID. The highest mandatory position is the minimum element count, so a truncated segment gets SEG002 and not a list of SEG001 findings.
- Quantity sums use `decimal.Decimal`, so `15` and `15.0` compare equal and there is no float rounding.
- If a quantity element is not a number, the total check for that set is skipped; SEG003 already reports the bad value.
- Duplicate checks (ENV009, DUP001) run across all files in one call, so pass a whole day's folder to find a resend.
- The tests build interchanges in code and change one element at a time, so each rule test shows the exact input that triggers it. A coverage test fails if a rule ID has no test.

## Limits

- Supports 940, 945, 846, and 947 only, in a 4010-style layout. Other sets get envelope checks and a TXN002 warning.
- The element tables cover the segments used for keys and quantities (W05, W01, W76, W06, W12, W03, BIA, LIN, QTY, CTT, W15, W19, N1, LX, and envelope segments). It is not a full X12 implementation guide check: no code-list validation, no loop order, no element length limits, no date format checks.
- 947 has no total segment in this layout, so it has no quantity rule.
- QTY002 assumes W1204 is ordered minus shipped. Partners that send a signed or absolute difference need a rule change.
- Repetition separators (ISA11 in 5010) and binary segments are not handled.
- Files are read whole into memory.

All data in this repository is synthetic. Names such as "Acme Distribution", "DEMO-1001", and "DEMO-SKU-A" are fake and do not refer to any real company, order, or product.
