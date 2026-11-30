# x12-edi-validator

[![ci](https://github.com/andrew-myers-collab/x12-edi-validator/actions/workflows/ci.yml/badge.svg)](https://github.com/andrew-myers-collab/x12-edi-validator/actions/workflows/ci.yml)

Warehouse EDI files (X12 940 shipping orders, 945 shipping advices, 846 inventory reports, 947 inventory adjustments, 856 ship notices, 944 receipt advices) often fail at the trading partner for small reasons: a control number that does not match its trailer, an SE segment count that is off by one, a truncated W12 line, an order sent twice, or line quantities that do not add up to the total. These problems are easy to find in code and hard to find by eye. `x12val` is a small Python standard-library CLI that reads X12 files, applies a fixed set of numbered rules, and reports each problem with its file, segment position, and rule ID, as text, JSON, JUnit XML, or HTML. It exits nonzero when it finds an error, so it can gate a pipeline. It can also write a 997 acknowledgment from its findings, explain each rule with an example, and compare two files segment by segment.

## Quick start (30 seconds)

Requires Python 3 (tested on 3.14). Standard library only; no packages to install.

```
cd x12-edi-validator
py -3 -m x12val samples                 # demo: good and bad sample files
py -3 -m x12val --format json samples/bad/846_bad.edi
py -3 -m x12val --list-rules
py -3 -m x12val explain QTY001
py -3 -m x12val ack samples/bad/945_bad.edi
py -3 -m x12val diff --ignore-control examples/diff/945_v1.edi examples/diff/945_v2.edi
py -3 -m x12val --format html -o report.html samples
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
| QTY004 | error | 856 CTT01 does not equal the number of HL segments. |
| QTY005 | warning | 856 SN102 or 944 W0701 quantity is zero or negative. |
| HL001 | error | 856 HL01 is not in sequence from 1, or HL02 names a parent HL that does not come before it. |

QTY001 also covers 856 (CTT02 hash total vs sum of SN102, when CTT02 is sent) and 944 (W1401 vs sum of W0701).

Document keys for DUP001: 940 W0502, 945 W0602, 846 BIA03, 947 W1502, 856 BSN02, 944 W1703. A 940 and a 945 for the same order are not duplicates; the key includes the set type.

## 856 and 944 support

The 856 ship notice needs BSN, HL, and SN1. The 944 receipt advice needs W17, W07, and W14. Both get the element checks (SEG001-SEG003), the duplicate check (DUP001), and the quantity rules above. `samples/good/856_good.edi` and `samples/good/944_good.edi` are clean. `samples/bad/856_bad.edi` and `samples/bad/944_bad.edi` trigger HL001, QTY004, QTY001, and QTY005.

```
samples/bad/856_bad.edi: seg 13 HL: ERROR HL001: HL01 is '5'; expected 4
samples/bad/856_bad.edi: seg 16 CTT: ERROR QTY004: CTT01 says 3 HL segments; counted 4
samples/bad/856_bad.edi: seg 16 CTT: ERROR QTY001: CTT02 hash total 16 does not equal sum of SN102 15
samples/bad/944_bad.edi: seg 6 W07: WARNING QTY005: W0701 quantity is 0
samples/bad/944_bad.edi: seg 9 W14: ERROR QTY001: W1401 total 30 does not equal sum of W0701 lines 6
```

## Rule configuration (`--rules-config`)

A JSON file can turn a rule off or change its severity. Severity sets the exit code, so a warning never fails a pipeline. An unknown rule ID, an unknown key, or a bad severity stops the run with exit code 2.

```json
{
  "rules": {
    "QTY005": {"severity": "error"},
    "DUP001": {"severity": "warning"},
    "TXN002": {"enabled": false}
  }
}
```

```
> py -3 -m x12val --rules-config examples/rules.json samples/bad/944_bad.edi samples/bad/997_unsupported.edi
samples/bad/944_bad.edi: seg 6 W07: ERROR QTY005: W0701 quantity is 0
samples/bad/944_bad.edi: seg 9 W14: ERROR QTY001: W1401 total 30 does not equal sum of W0701 lines 6
2 file(s), 2 error(s), 0 warning(s)
```

With a config, `--list-rules` shows the effective severity, or `off`. The config also applies to `ack` and to the JUnit report.

## Report formats (`--format junit|html`, `-o FILE`)

- `--format junit` writes one `<testsuite>` per file and one `<testcase>` per enabled rule. An error finding is a `<failure>`. A warning keeps the test passing and goes to `<system-out>`. CI servers can show the file as a test report.
- `--format html` writes one page with inline CSS: a summary line and a table of findings per file. It has no scripts and no external links, and it escapes all file content.
- `-o FILE` writes any format to a UTF-8 file. Use it in place of `>` on Windows PowerShell 5.1, which writes UTF-16.

```xml
<testsuites name="x12val" tests="21" failures="1" errors="0">
  <testsuite name="samples/bad/944_bad.edi" tests="21" failures="1" errors="0">
    <testcase classname="samples/bad/944_bad.edi" name="ENV001 ISA header is missing or is not the fixed 106-character length." />
```

## 997 functional acknowledgment (`ack`)

`x12val ack FILE [--control N] [--rules-config JSON] [-o OUT]` validates one file and writes a 997 for it. Sender and receiver swap from the input ISA and GS. The 997 has one transaction set per functional group in the input.

| 997 part | Content |
|----|----|
| AK1 | GS01 functional ID and GS06 group control number of the input group. |
| AK2 | ST01 and ST02 of each input transaction set. |
| AK3 | One per segment with a finding: segment ID, position in the set (ST = 1), and code 3 (mandatory segment missing, TXN001), 2 (unexpected segment, ENV008), or 8 (data element errors, all other rules). |
| AK5 | `A` no findings, `E` warnings only, `R` one or more errors. Codes: 1 set not supported, 2 trailer missing, 3 control number mismatch, 4 segment count wrong, 5 segments in error. |
| AK9 | `A`, `E`, `P` (some sets rejected), or `R` (all sets rejected, or a GE error). AK902 = GE01, AK903 = sets received, AK904 = sets accepted. AK905 code 4 = GE02 mismatch, 5 = GE01 count wrong. |

```
> py -3 -m x12val ack samples/bad/945_bad.edi --control 902
ISA*00*          *00*          *ZZ*DEMORECEIVER   *ZZ*DEMOSENDER     *261201*0800*U*00401*000000902*0*T*>~
GS*FA*DEMORECEIVER*DEMOSENDER*20261201*0800*902*X*004010~
ST*997*0001~
AK1*SW*202~
AK2*945*0001~
AK3*W12*7**8~
AK3*W12*10**8~
AK3*W03*11**8~
AK5*R*5~
AK9*R*2*1*0*5~
SE*9*0001~
GE*1*902~
IEA*1*000000902~
```

ISA09/10 and GS04/05 hold the current date and time. The files in `examples/ack/` use a fixed time. Exit code: 0 when every group is `A` or `E`, 1 when a group is `R` or `P`, 2 for a usage problem (no GS group, bad path, bad `--control`).

## Rule explanations (`explain`)

`x12val explain RULE-ID` prints the rule, why it matters, and a bad and a good example. Each example is a recipe on a clean synthetic file. A test runs every recipe: the bad example must trigger its rule, and the good example must be clean.

```
> py -3 -m x12val explain QTY005
QTY005  (warning)
856 SN102 or 944 W0701 quantity is zero or negative.

Why: A zero or negative quantity on an ASN or receipt line is usually a mapping error.

Example in a 944 transaction set:
  Bad:
    W07*0*EA**VN*DEMO-SKU-A~
    W14*6~
  Good:
    W07*24*EA**VN*DEMO-SKU-A~
    W14*30~
```

## Segment diff (`diff`)

`x12val diff FILE_A FILE_B [--ignore-control]` matches segments with `difflib` and prints one line per change. A changed segment shows each changed element. An added or removed segment shows `+` or `-`. The two files can use different delimiters, and trailing empty elements are ignored. `--ignore-control` skips control numbers, dates, and times (ISA09/10/13, GS04/05/06, ST02, SE02, GE02, IEA02), so a resend compares on content only. Exit code: 0 = same, 1 = different, 2 = file not readable.

```
> py -3 -m x12val diff --ignore-control examples/diff/945_v1.edi examples/diff/945_v2.edi
+ seg 11: N9*LT*LOT-DEMO-02
~ seg 12->13 W1203: '4' -> '3'
~ seg 12->13 W1204: '1' -> '2'
~ seg 13->14 W0301: '14' -> '13'
~ seg 14->15 SE01: '12' -> '13'
5 difference(s)
```

The words `ack`, `explain`, and `diff` are commands only in the first position. To validate a file with one of these names, write it as `./diff`.

## Layout

```
x12val/parser.py      split text into segments; read delimiters from the ISA header
x12val/validator.py   rule catalog (RULES), segment and set specs, all checks
x12val/cli.py         argument parsing, commands, text/JSON output, exit codes
x12val/rules_config.py load and check the JSON rule configuration
x12val/reports.py     JUnit XML and HTML reports
x12val/ack.py         997 functional acknowledgment generator
x12val/explain.py     rule explanations and runnable bad/good examples
x12val/diff.py        segment-by-segment compare
x12val/builder.py     build synthetic interchanges (used by tests and sample generator)
tools/make_samples.py regenerate samples/ and examples/
samples/good/         one clean file per set (940, 945, 846, 947, 856, 944)
samples/bad/          files that trigger every rule at least once
examples/             rules.json, generated 997 files (ack/), two 945 versions for diff (diff/)
tests/                unittest suite: one or more tests per rule, sample files, CLI, new features
```

## Design notes

- Delimiters come from the ISA header: the element separator is character 4, and the component separator and segment terminator follow the 16th element separator. This lets the parser find a short ISA and report its real length.
- The rule catalog is one dictionary (`RULES`). Segment rules use a small table of mandatory and numeric element positions per segment ID. The highest mandatory position is the minimum element count, so a truncated segment gets SEG002 and not a list of SEG001 findings.
- Quantity sums use `decimal.Decimal`, so `15` and `15.0` compare equal and there is no float rounding.
- If a quantity element is not a number, the total check for that set is skipped; SEG003 already reports the bad value.
- Duplicate checks (ENV009, DUP001) run across all files in one call, so pass a whole day's folder to find a resend.
- The tests build interchanges in code and change one element at a time, so each rule test shows the exact input that triggers it. A coverage test fails if a rule ID has no test.

## Limits

- Supports 940, 945, 846, 947, 856, and 944 only, in a 4010-style layout. Other sets get envelope checks and a TXN002 warning.
- The element tables cover the segments used for keys and quantities (W05, W01, W76, W06, W12, W03, BIA, LIN, QTY, CTT, W15, W19, N1, LX, and envelope segments). It is not a full X12 implementation guide check: no code-list validation, no loop order, no element length limits, no date format checks.
- 947 has no total segment in this layout, so it has no quantity rule.
- 856 CTT01 is checked as the count of HL segments. Some partners count only item-level HL loops or SN1 lines; turn QTY004 off for them. The HL check covers sequence and parent order only, not the level order (S, O, P, I).
- The 997 is syntax-level: no AK4 element detail is written, and business-rule findings (QTY, DUP, HL) are reported as AK3 code 8. No TA1 is generated for ISA problems. Sets outside a GS group are not acknowledged.
- `diff` is a sequence diff. When many segments move, it can show a remove plus an add in place of an element change.
- QTY002 assumes W1204 is ordered minus shipped. Partners that send a signed or absolute difference need a rule change.
- Repetition separators (ISA11 in 5010) and binary segments are not handled.
- Files are read whole into memory.

All data in this repository is synthetic. Names such as "Acme Distribution", "DEMO-1001", "SHIP-DEMO-3001", and "DEMO-SKU-A" are fake and do not refer to any real company, order, or product.
