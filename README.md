# x12-edi-validator

[![ci](https://github.com/andrew-myers-collab/x12-edi-validator/actions/workflows/ci.yml/badge.svg)](https://github.com/andrew-myers-collab/x12-edi-validator/actions/workflows/ci.yml)

Warehouse EDI files (X12 940 shipping orders, 945 shipping advices, 846 inventory reports, 947 inventory adjustments, 856 ship notices, 944 receipt advices) often fail at the trading partner for small reasons: a control number that does not match its trailer, an SE segment count that is off by one, a truncated W12 line, an order sent twice, or line quantities that do not add up to the total. These problems are easy to find in code and hard to find by eye. `x12val` is a small Python standard-library CLI that reads X12 files, applies a fixed set of numbered rules, and reports each problem with its file, segment position, and rule ID, as text, JSON, JUnit XML, HTML, or SARIF. It exits nonzero when it finds an error, so it can gate a pipeline. It can also write a 997 acknowledgment from its findings, explain each rule with an example, and compare two files segment by segment.

## Quick start (30 seconds)

Requires Python 3 (tested on 3.14). Standard library only; no packages to install.

```
cd x12-edi-validator
py -3 -m x12val samples                 # demo: good and bad sample files
py -3 -m x12val --format json samples/bad/846_bad.edi
py -3 -m x12val --list-rules
py -3 -m x12val --codes-config examples/codes.json samples/bad/940_codes_bad.edi
py -3 -m x12val explain QTY001
py -3 -m x12val ack samples/bad/945_bad.edi
py -3 -m x12val diff --ignore-control examples/diff/945_v1.edi examples/diff/945_v2.edi
py -3 -m x12val --format html -o report.html samples
py -3 -m x12val --format sarif -o x12val.sarif samples/bad
py -3 -m x12val samples/bad/947_qty_bad.edi      # QTY006 demo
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
| COD001 | error | A coded element holds a value that is not in its code list (unit of measure, N101, BIA01). |
| DAT001 | error | A date element is not a real calendar date, or a time element is not HHMM or HHMMSS. |
| LEN001 | warning | An element is shorter or longer than its length limits. |
| ORD001 | error | A segment is out of order in its transaction set (one finding per set). |
| HL002 | error | 856 HL03 levels do not follow the order S, O, P, I down the parent chain. |
| QTY006 | warning | 947 W19 quantity is zero, or its sign conflicts with the adjustment reason. |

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

## Code lists, dates, lengths, and order (COD001, DAT001, LEN001, ORD001, HL002)

These rules apply to every file. All five can be turned off or re-graded with `--rules-config`.

- **COD001** checks a non-empty coded element against a small list in `x12val/codes.py`: unit of measure (W0102, W1206, W0702, W1903, SN103, QTY03; `EA CA CS PL BX`), N101 (`ST SF BT WH`), and BIA01 (`00 05`). The lists hold the codes the synthetic samples use. They are a starter set, not a copy of an X12 code list. `CS` and `WH` are in the lists because the samples use them.
- **DAT001** checks date elements with `datetime.date` (CCYYMMDD; ISA09 is YYMMDD) and time elements (HHMM or HHMMSS). Elements checked: ISA09, ISA10, GS04, GS05, BIA04, W0603, W1702, W1501, BSN03, BSN04, G6202. An empty optional element passes. A date element in this tool's sample layout is not always at the position a published guide uses; the table is `DATE_ELEMENTS` in `codes.py`.
- **LEN001** (warning) compares each listed element with its minimum and maximum length (table `LENGTHS` in `validator.py`). Numeric elements count digits only, so `-12.5` has length 3. Date and time elements are left to DAT001.
- **ORD001** uses one rank table per set (`SET_ORDER`). It reports the first segment that comes before a segment that must precede it, once per transaction set. Segments of one loop share a rank, so repeated N1/N3/N4 or LX/W01 loops are fine. Segments not in the table are ignored.
- **HL002** checks HL03 down the parent chain: no parent means `S`, `S` holds `O`, `O` holds `P` or `I`, `P` holds `I`. Other level codes and unknown parents are skipped (HL001 reports an unknown parent).

`--codes-config JSON` adds or replaces codes. It applies to validation and to `ack`. Lists are `UOM`, `N101`, and `BIA01`. An unknown list, an unknown key, or a bad value stops the run with exit code 2.

```json
{"codes": {"UOM": {"add": ["DZ"]}, "N101": {"replace": ["ST", "SF"]}}}
```

```
> py -3 -m x12val samples/bad/940_codes_bad.edi samples/bad/856_levels_bad.edi samples/bad/944_order_bad.edi
samples/bad/940_codes_bad.edi: seg 4 W05: WARNING LEN001: W0502 value 'DEMO-2006-EXTRA-LONG-VALUE' has length 26; the limit is 1 to 22
samples/bad/940_codes_bad.edi: seg 8 G62: ERROR DAT001: G6202 value '20260230' is not a valid date (CCYYMMDD)
samples/bad/940_codes_bad.edi: seg 10 W01: ERROR COD001: W0102 value 'XX' is not in code list UOM
samples/bad/856_levels_bad.edi: seg 10 HL: ERROR HL002: HL03 level 'I' is not allowed under level 'S'; order is S, O, P, I
samples/bad/944_order_bad.edi: seg 8 N1: ERROR ORD001: N1 must come before W07 (segment 7) in a 944 transaction set
3 file(s), 4 error(s), 1 warning(s)
```

The layout is a synthetic 4010-style layout. This tool makes no claim about 5010 or later releases.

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

Some rules have options in an `"options"` object. An unknown rule, an unknown option, or a bad value stops the run with exit code 2.

```json
{"options": {"QTY004": {"count": "item"}}}
```

`QTY002` `mode`: how W1204 relates to the 945 W12 quantities. `ordered_minus_shipped` (default) needs W1204 = ordered - shipped. `shipped_minus_ordered` needs W1204 = shipped - ordered. `absolute` needs W1204 = abs(ordered - shipped), so a negative W1204 fails. The sums use `Decimal`. The default message is unchanged; the other modes name their formula in the message.

```json
{"options": {"QTY002": {"mode": "absolute"}, "QTY004": {"count": "item"}}}
```

`QTY004` `count`: `all` (default) counts every HL segment in the 856. `item` counts only HL segments with HL03 = `I`, for partners that count item levels only. The message then reads `item-level HL segments`.

## Report formats (`--format junit|html|sarif`, `-o FILE`)

- `--format junit` writes one `<testsuite>` per file and one `<testcase>` per enabled rule. An error finding is a `<failure>`. A warning keeps the test passing and goes to `<system-out>`. CI servers can show the file as a test report.
- `--format html` writes one page with inline CSS: a summary line and a table of findings per file. It has no scripts and no external links, and it escapes all file content.
- `--format sarif` writes a SARIF 2.1.0 log (OASIS Standard, 2020) for code-scanning tools. It has one run, one rule per `RULES` entry (with its effective level, so `--rules-config` shows), and one result per finding. The result level is `error` or `warning`. The segment position is `startLine`, and a finding for the whole file has no region. The uri is the path as you typed it. SARIF 2.1.0 is the edition this tool writes; this build had no network access, so it did not check for a newer edition.
- `-o FILE` writes any format to a UTF-8 file. Use it in place of `>` on Windows PowerShell 5.1, which writes UTF-16.

```xml
<testsuites name="x12val" tests="26" failures="1" errors="0">
  <testsuite name="samples/bad/944_bad.edi" tests="26" failures="1" errors="0">
    <testcase classname="samples/bad/944_bad.edi" name="ENV001 ISA header is missing or is not the fixed 106-character length." />
```

## 947 adjustment quantity (QTY006)

QTY006 (warning) checks each 947 W19 line. It fires when the quantity (W1902) is zero, or when its sign conflicts with the reason in W1901. The reason table is `ADJUSTMENT_SIGNS` in `x12val/codes.py`: `DM` (damage write-off) must be negative and `FD` (found stock) must be positive. These two codes are synthetic and are not a copy of an X12 list. A reason that is not in the table only gets the zero check, so the sample reasons `AA` and `AU` are unchanged. A non-numeric quantity is left to SEG003. There is no 947 total in this layout, so there is no sum check. Turn the rule off or make it an error with `--rules-config`.

```
> py -3 -m x12val samples/bad/947_qty_bad.edi
samples/bad/947_qty_bad.edi: seg 6 W19: WARNING QTY006: W1902 quantity 3 conflicts with reason DM; it needs a negative quantity
samples/bad/947_qty_bad.edi: seg 8 W19: WARNING QTY006: W1902 adjustment quantity is 0 (reason FD)
1 file(s), 0 error(s), 2 warning(s)
```

## Large files (`--max-bytes`)

The CLI reads each file in 64 KB blocks with `parser.iter_segments(path)`, a generator that yields one segment at a time and finds the delimiters from the ISA header first. It gives the same segments, with the same 1-based positions, as `parse_text` on the whole text. `--max-bytes N` (default 52428800, 50 MB) refuses a file larger than N bytes: it prints a message and exits 2. An N below 1 also exits 2. The limit applies to validation; `ack` and `diff` still read the whole file.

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
x12val/parser.py      split text into segments (whole text or streamed from a file); read delimiters from the ISA header
x12val/validator.py   rule catalog (RULES), segment and set specs, all checks
x12val/cli.py         argument parsing, commands, text/JSON output, exit codes
x12val/rules_config.py load and check the JSON rule configuration, including options
x12val/codes.py       code lists, date and time element tables, --codes-config loader
x12val/reports.py     JUnit XML, HTML, and SARIF reports
x12val/ack.py         997 functional acknowledgment generator
x12val/explain.py     rule explanations and runnable bad/good examples
x12val/diff.py        segment-by-segment compare
x12val/builder.py     build synthetic interchanges (used by tests and sample generator)
tools/make_samples.py regenerate samples/ and examples/
samples/good/         one clean file per set (940, 945, 846, 947, 856, 944)
samples/bad/          files that trigger every rule at least once
examples/             rules.json, codes.json, generated 997 files (ack/), two 945 versions for diff (diff/)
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
- The element tables cover the segments used for keys and quantities (W05, W01, W76, W06, W12, W03, BIA, LIN, QTY, CTT, W15, W19, N1, LX, and envelope segments). It is not a full X12 implementation guide check. Code lists, element lengths, and segment order cover only the elements and segments in the tables; the code lists are a small starter set.
- 947 has no total segment in this layout, so it has no sum check. QTY006 checks each W19 line with a two-code synthetic reason table.
- 856 CTT01 is checked as the count of HL segments by default. Set the QTY004 `count` option to `item` for partners that count only item-level HL loops. A partner that counts SN1 lines needs QTY004 turned off.
- Segment order (ORD001) ranks whole loops. It does not check the order of segments inside one loop.
- The 997 is syntax-level: no AK4 element detail is written, and business-rule findings (QTY, DUP, HL) are reported as AK3 code 8. No TA1 is generated for ISA problems. Sets outside a GS group are not acknowledged.
- `diff` is a sequence diff. When many segments move, it can show a remove plus an add in place of an element change.
- QTY002 offers three sign modes (`mode` option). A partner that sends any other formula needs QTY002 turned off.
- Repetition separators (ISA11 in 5010) and binary segments are not handled.
- Validation reads each file in blocks and enforces `--max-bytes`, but it still holds all parsed segments of a file in memory. `ack` and `diff` read whole files.
- SARIF output has no code flows, fixes, or column positions, and it uses the 2.1.0 edition only.

All data in this repository is synthetic. Names such as "Acme Distribution", "DEMO-1001", "SHIP-DEMO-3001", and "DEMO-SKU-A" are fake and do not refer to any real company, order, or product.

## License

MIT. See [LICENSE](LICENSE).
