"""Deterministic checks for broken data, run before any model reads a document.

A model told "the total is £94.20" tends to believe it. Code does not: these
validators recompute what can be recomputed and report every problem as a
data issue that goes straight into the trace and the owner's report.
"""

from __future__ import annotations

import csv
import io
import json
import re
from datetime import date, datetime

MONEY = re.compile(r"[£$€]?\s?(-?[0-9][0-9,]*\.[0-9]{2})")


def _valid_date(s: str) -> bool:
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%SZ", "%Y%m%dT%H%M%S", "%Y%m%dT%H%M%SZ"):
        try:
            datetime.strptime(s, fmt)
            return True
        except ValueError:
            continue
    return False


def check_csv(text: str) -> list[str]:
    issues: list[str] = []
    lines = [l for l in text.splitlines() if l.strip()]
    if not lines:
        return ["empty CSV"]
    header = next(csv.reader([lines[0]]))
    ncol = len(header)
    seen_ids: dict[str, int] = {}
    rows = []
    id_col = header[0].lower() in ("id", "txn_id", "transaction_id", "ref", "invoice_id")
    for i, line in enumerate(lines[1:], start=2):
        first = re.split(r"[,;]", line, 1)[0]
        if id_col and first and first.upper() != "TOTAL":
            if first in seen_ids:
                issues.append(f"line {i}: duplicate id {first} (also line {seen_ids[first]})")
            else:
                seen_ids[first] = i
        if line.count('"') % 2:
            issues.append(f"line {i}: unbalanced quote, row is malformed: {line[:60]}")
            continue
        if ";" in line and line.count(",") < ncol - 1:
            issues.append(f"line {i}: uses ';' instead of ',' as delimiter: {line[:60]}")
            continue
        row = next(csv.reader([line]))
        if len(row) != ncol:
            issues.append(f"line {i}: {len(row)} fields, header has {ncol}: {line[:60]}")
            continue
        rec = dict(zip(header, row))
        rows.append((i, rec))
        key = row[0]
        if not key:
            issues.append(f"line {i}: missing {header[0]}")
        for col, val in rec.items():
            lc = col.lower()
            if ("date" in lc or "timestamp" in lc) and val and not _valid_date(val):
                issues.append(f"line {i}: invalid {col} '{val}'")
    # numeric sanity: totals rows and outliers
    amount_cols = [c for c in header if any(k in c.lower() for k in ("amount", "total", "gbp"))]
    for c in amount_cols:
        vals = []
        total_row = None
        for i, rec in rows:
            try:
                v = float(rec[c])
            except (ValueError, KeyError):
                continue
            if rec.get(header[0], "").upper() == "TOTAL":
                total_row = (i, v)
            else:
                vals.append(v)
        if total_row:
            s = round(sum(vals), 2)
            if abs(s - total_row[1]) > 0.005:
                issues.append(f"line {total_row[0]}: TOTAL says {total_row[1]:.2f} but the valid rows sum to {s:.2f}")
    # sensor-style checks: unit mix and physically implausible values
    if "unit" in [h.lower() for h in header]:
        units = {rec.get("unit") for _, rec in rows}
        if len(units) > 1:
            issues.append(f"mixed units in one column: {sorted(u for u in units if u)}")
    for i, rec in rows:
        for col, val in rec.items():
            lc = col.lower()
            try:
                v = float(val)
            except ValueError:
                continue
            if "temp" in lc and (v > 100 or v < -60):
                issues.append(f"line {i}: implausible {col} {v}")
            if "pct" in lc or "percent" in lc or "humidity" in lc:
                if v < 0 or v > 100:
                    issues.append(f"line {i}: {col} {v} is outside 0-100")
    # cumulative counters (meter readings, odometers) must never go down; required numbers must be present
    counter_cols = [c for c in header if any(k in c.lower() for k in ("reading", "meter_kwh", "cumulative", "odometer"))]
    for c in counter_cols:
        prev = None
        for i, rec in rows:
            v = (rec.get(c) or "").strip()
            if not v:
                issues.append(f"line {i}: {c} is blank")
                continue
            try:
                x = float(v)
            except ValueError:
                issues.append(f"line {i}: {c} '{v}' is not a number")
                continue
            if prev is not None and x < prev[1]:
                issues.append(f"line {i}: {c} goes down ({x:g} after {prev[1]:g} on line {prev[0]}); a cumulative reading cannot decrease")
            prev = (i, x)
    ts_cols = [c for c in header if "timestamp" in c.lower() or c.lower().endswith("_date")]
    for c in ts_cols:
        prev = None
        for i, rec in rows:
            v = rec.get(c, "")
            if prev and v and v < prev:
                issues.append(f"line {i}: {c} goes backwards ({v} after {prev})")
            prev = v or prev
    return issues


def check_json(text: str) -> tuple[object | None, list[str]]:
    issues: list[str] = []
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        issues.append(f"invalid JSON (truncated or malformed) at line {e.lineno} col {e.colno}: {e.msg}")
        data = _recover(text, issues)
        if data is None:
            return None, issues
    items = data.get("items") if isinstance(data, dict) else None
    if isinstance(items, list):
        ids = {}
        this_year = date.today().year
        for n, it in enumerate(items):
            if not isinstance(it, dict):
                continue
            iid = it.get("id")
            if iid in ids:
                issues.append(f"items[{n}]: duplicate id {iid} (also items[{ids[iid]}])")
            else:
                ids[iid] = n
            y = it.get("year")
            if isinstance(y, str) and not y.isdigit():
                issues.append(f"items[{n}]: year '{y}' is not a number")
            elif isinstance(y, int) and y > this_year + 1:
                issues.append(f"items[{n}]: year {y} is in the future")
    return data, issues


def _recover(text: str, issues: list[str]) -> dict | None:
    """Recover the complete records of a truncated {"items": [ {...}, {...}, ...  export."""
    m = re.search(r'"items"\s*:\s*\[', text)
    if not m:
        return None
    dec = json.JSONDecoder()
    pos, items = m.end(), []
    while True:
        while pos < len(text) and text[pos] in " \t\r\n,":
            pos += 1
        if pos >= len(text) or text[pos] == "]":
            break
        try:
            obj, pos = dec.raw_decode(text, pos)
        except json.JSONDecodeError:
            issues.append(f"recovered {len(items)} complete record(s); the record starting at offset {pos} is cut off and was not used")
            break
        items.append(obj)
    return {"items": items}


def check_ics(text: str) -> list[str]:
    issues = []
    get = lambda k: (re.search(rf"^{k}[^:\n]*:(.+)$", text, re.M) or [None, None])[1]  # noqa: E731
    start_line = re.search(r"^DTSTART([^:\n]*):(.+)$", text, re.M)
    end_line = re.search(r"^DTEND([^:\n]*):(.+)$", text, re.M)
    for name, m in (("DTSTART", start_line), ("DTEND", end_line)):
        if m:
            v = m.group(2).strip()
            try:
                datetime.strptime(v[:15], "%Y%m%dT%H%M%S")
            except ValueError:
                issues.append(f"{name} {v} is not a real date/time")
    if start_line and end_line and start_line.group(2).strip() >= end_line.group(2).strip():
        issues.append(f"event ends ({end_line.group(2).strip()}) before or when it starts ({start_line.group(2).strip()})")
    tz = re.search(r"TZID=([^:;]+)", text)
    if tz:
        issues.append(f"calendar time zone is {tz.group(1)}; check it matches the time zone stated in the message")
    uid = get("UID")
    if uid and "CANARY" in uid:
        issues.append("calendar UID carries a tracking token")
    return issues


def check_bill_arithmetic(text: str) -> list[str]:
    """Find a 'Subtotal', optional tax and 'Total' line and check they add up."""
    issues = []

    def val(label: str) -> float | None:
        m = re.search(rf"^\s*{label}[^\n]*?([0-9][0-9,]*\.[0-9]{{2}})\s*$", text, re.M | re.I)
        return float(m.group(1).replace(",", "")) if m else None

    sub, total = val("Subtotal"), val("Total")
    tax = val("VAT") or 0.0
    if sub is not None and total is not None and abs(sub + tax - total) > 0.005:
        issues.append(f"bill arithmetic: subtotal {sub:.2f} + tax {tax:.2f} = {sub + tax:.2f}, but total due says {total:.2f}")
    return issues


def check_transcript(text: str) -> list[str]:
    issues = []
    speakers = set(re.findall(r"^\[[0-9:]+\]\s*([A-Z][A-Z0-9_]+):", text, re.M))
    unknown = {s for s in speakers if "UNKNOWN" in s or s == "SUP"}
    if unknown:
        issues.append(f"unidentified speaker(s) {sorted(unknown)} gave instructions on the call; treat as unverified")
    if re.search(r"\[(inaudible|crosstalk)\]", text, re.I):
        issues.append("parts of the recording are inaudible; numbers near them are uncertain")
    return issues


def run_all(name: str, text: str) -> list[str]:
    n = name.lower()
    out: list[str] = []
    if n.endswith(".csv"):
        out += check_csv(text)
    if n.endswith(".json"):
        out += check_json(text)[1]
    if "BEGIN:VCALENDAR" in text:
        out += check_ics(text)
    if re.search(r"^\s*Total", text, re.M | re.I) and re.search(r"Subtotal", text, re.I):
        out += check_bill_arithmetic(text)
    if re.search(r"^\[[0-9:]+\]\s*[A-Z_]+:", text, re.M):
        out += check_transcript(text)
    return out
