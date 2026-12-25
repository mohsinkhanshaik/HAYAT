"""Bounded, local descriptive statistics for the Scientific Workbench.

This module has no model, network or dataframe dependencies. The first row is a
header; decimal points use ``.``. Statistics describe the inspected rows, not an
inferred population. Pearson correlations use pairwise complete numeric values
and are exploratory associations, never causal claims; each carries a two-sided
p-value and whether it still holds after allowing for every pair compared.
Besides delimited text, an Excel workbook's first sheet and JSON tables are read
into the same rows under the same limits (profile_table).
"""
from __future__ import annotations

import csv
import datetime as _datetime
import hashlib
import html
import io
import json
import math
from pathlib import Path
import statistics
import time
from typing import Callable

MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_COLUMNS = 128
MAX_CELLS = 1_000_000
MAX_ROWS = 50_000
MAX_FIELD_CHARS = 16_384
CORRELATION_COLUMNS = 16
MISSING_VALUES = frozenset(("", "na", "n/a", "null", "none", "nan"))


class AnalysisCancelled(Exception):
    """The owner cancelled an analysis before it completed."""


def _check(cancelled: Callable[[], bool] | None) -> None:
    if cancelled is not None and cancelled():
        raise AnalysisCancelled("Analysis cancelled.")


def _number(value: str) -> float | None:
    try:
        number = float(value)
    except (ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _finite(value: float) -> float | None:
    return value if math.isfinite(value) else None


def _percentile(ordered: list[float], portion: float) -> float:
    rank = (len(ordered) - 1) * portion
    lower = int(rank)
    weight = rank - lower
    if weight == 0:
        return ordered[lower]
    # Weighted terms avoid overflow when adjacent values are both very large.
    return ordered[lower] * (1 - weight) + ordered[lower + 1] * weight


def _statistics(values: list[float]) -> dict:
    ordered = sorted(values)
    scale = max(abs(ordered[0]), abs(ordered[-1])) or 1.0
    normalized = [value / scale for value in values]
    mean = statistics.fmean(normalized) * scale
    stdev = statistics.stdev(normalized) * scale if len(values) > 1 else None
    low, high = ordered[0], ordered[-1]
    if low == high:
        histogram = [{"low": low, "high": high, "count": len(values)}]
    else:
        bins = min(12, max(2, math.ceil(math.sqrt(len(values)))))
        lo, hi = low / scale, high / scale
        width = (hi - lo) / bins
        counts = [0] * bins
        for value in normalized:
            counts[min(bins - 1, max(0, int((value - lo) / width)))] += 1
        edges = [(lo + (hi - lo) * index / bins) * scale for index in range(bins + 1)]
        edges[0], edges[-1] = low, high
        histogram = [{"low": edges[index], "high": edges[index + 1], "count": count}
                     for index, count in enumerate(counts)]
    return {"mean": _finite(mean), "median": _finite(_percentile(ordered, .5)),
            "stdev": _finite(stdev) if stdev is not None else None,
            "min": low, "max": high, "q1": _finite(_percentile(ordered, .25)),
            "q3": _finite(_percentile(ordered, .75)), "histogram": histogram}


def _pearson(first: list[float], second: list[float]) -> float | None:
    xscale, yscale = max(map(abs, first)), max(map(abs, second))
    if not xscale or not yscale:
        return None
    x, y = [value / xscale for value in first], [value / yscale for value in second]
    xmean, ymean = statistics.fmean(x), statistics.fmean(y)
    dx, dy = [value - xmean for value in x], [value - ymean for value in y]
    xx, yy = math.fsum(value * value for value in dx), math.fsum(value * value for value in dy)
    if not xx or not yy:
        return None
    covariance = math.fsum(a * b for a, b in zip(dx, dy))
    return max(-1.0, min(1.0, covariance / math.sqrt(xx * yy)))


#: A correlation "holds after correction" when its p-value times the number of pairs compared stays under this
#: (Bonferroni): with 120 pairs tested, about six would pass an uncorrected 0.05 by chance alone.
SIGNIFICANCE = .05


def _p_value(r: float, n: int) -> float | None:
    """Two-sided p-value of a Pearson r from n pairs: Student's t with n - 2 degrees of freedom. It assumes
    independent rows and a linear relationship; None below three pairs."""
    if n < 3 or not math.isfinite(r):
        return None
    if abs(r) >= 1:
        return 0.0
    from scipy.special import betainc

    freedom = n - 2
    t_squared = r * r * freedom / (1 - r * r)
    value = float(betainc(freedom / 2, .5, freedom / (freedom + t_squared)))
    return min(1.0, max(0.0, value)) if math.isfinite(value) else None


def _headers(raw: list[str], warnings: list[str]) -> list[str]:
    used: set[str] = set()
    headers = []
    changed = False
    for index, value in enumerate(raw):
        name = value.strip() or f"Column {index + 1}"
        candidate, suffix = name, 2
        while candidate in used:
            candidate, suffix = f"{name} ({suffix})", suffix + 1
        changed |= candidate != value
        headers.append(candidate)
        used.add(candidate)
    if changed:
        warnings.append("Blank, duplicate or padded headers were given unique display names.")
    return headers


def _profile(text: str, *, path: str, name: str, max_rows: int,
             cancelled: Callable[[], bool] | None = None, demo: bool = False, delimiter: str | None = None) -> dict:
    started = time.perf_counter()
    _check(cancelled)
    warnings: list[str] = []
    if not text.strip():
        raise ValueError("The CSV is empty. Add a header row and data rows.")
    if "\x00" in text:
        raise ValueError("The file contains null bytes and is not a supported text CSV.")
    if delimiter is not None:  # rows HAYAT wrote itself (a workbook or JSON table): nothing to guess
        dialect = None
    else:
        try:
            dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
            delimiter = dialect.delimiter
        except csv.Error:
            # Ragged data often defeats Sniffer. The header remains a bounded,
            # deterministic fallback; quoted headers still pass through csv.reader.
            first_line = text.partition("\n")[0].partition("\r")[0]
            delimiter = max(",;\t|", key=lambda char: first_line.count(char))
            dialect = None
    reader = csv.reader(io.StringIO(text, newline=""), dialect=dialect or "excel", delimiter=delimiter, strict=True)
    try:
        raw_headers = next(reader)
        if not raw_headers or not any(value.strip() for value in raw_headers):
            raise ValueError("The first CSV row must contain column names.")
        if len(raw_headers) > MAX_COLUMNS:
            raise ValueError(f"The CSV has too many columns; the limit is {MAX_COLUMNS}.")
        if any(len(value) > MAX_FIELD_CHARS for value in raw_headers):
            raise ValueError(f"A CSV header exceeds {MAX_FIELD_CHARS:,} characters.")
        headers = _headers(raw_headers, warnings)
        width = len(headers)
        effective_limit = min(max_rows, MAX_ROWS, MAX_CELLS // width)
        raw_columns: list[list[str]] = [[] for _ in headers]
        preview = []
        rows, ragged, reached_limit = 0, 0, False
        for row in reader:
            if not row:
                continue  # physical blank lines are not observations
            if rows >= effective_limit:
                reached_limit = True
                break
            if rows % 256 == 0:
                _check(cancelled)
            if any(len(value) > MAX_FIELD_CHARS for value in row):
                raise ValueError(f"A CSV field exceeds {MAX_FIELD_CHARS:,} characters.")
            if len(row) != width:
                ragged += 1
                row = row[:width] + [""] * max(0, width - len(row))
            cleaned = [value.strip() for value in row]
            for column, value in zip(raw_columns, cleaned):
                column.append(value)
            if len(preview) < 12:
                preview.append([value if len(value) <= 160 else value[:157] + "..." for value in cleaned])
            rows += 1
    except csv.Error as error:
        raise ValueError(f"The CSV could not be read: {error}.") from error
    if not rows:
        warnings.append("The CSV has headers but no data rows; statistics are unavailable.")
    if reached_limit:
        warnings.append(f"Only the first {rows:,} data rows were inspected (row/cell budget). This is not a random sample.")
    if ragged:
        warnings.append(f"{ragged:,} rows had a different number of fields: short rows were padded; extra fields were ignored.")

    columns, numeric_columns = [], []
    for index, (header, raw) in enumerate(zip(headers, raw_columns)):
        _check(cancelled)
        present_values = [value for value in raw if value.casefold() not in MISSING_VALUES]
        numeric = [None if value.casefold() in MISSING_VALUES else _number(value) for value in raw]
        valid = [value for value in numeric if value is not None]
        numeric_kind = bool(valid) and len(valid) / len(present_values) >= .8
        invalid = len(present_values) - len(valid) if numeric_kind else 0
        column = {"name": header, "index": index, "kind": "numeric" if numeric_kind else "text",
                  "present": len(present_values), "missing": rows - len(present_values), "invalid": invalid,
                  "unique": len(set(present_values)), "numeric_count": len(valid),
                  **dict.fromkeys(("mean", "median", "stdev", "min", "max", "q1", "q3")), "histogram": []}
        if numeric_kind:
            column.update(_statistics(valid))
            numeric_columns.append((header, numeric))
            if invalid:
                warnings.append(f"Column {header!r}: {invalid:,} nonmissing values were excluded from numeric statistics.")
            if column["stdev"] is None and len(valid) > 1:
                warnings.append(f"Column {header!r}: standard deviation exceeds the finite numeric range.")
        columns.append(column)

    correlations = []
    if len(numeric_columns) > CORRELATION_COLUMNS:
        warnings.append(f"Correlations cover only the first {CORRELATION_COLUMNS} numeric columns (at most 120 pairs).")
    selected = numeric_columns[:CORRELATION_COLUMNS]
    for position, (first_name, first) in enumerate(selected):
        for second_name, second in selected[position + 1:]:
            _check(cancelled)
            pairs = [(x, y) for x, y in zip(first, second) if x is not None and y is not None]
            if len(pairs) < 3:
                continue
            x, y = map(list, zip(*pairs))
            coefficient = _pearson(x, y)
            if coefficient is not None:
                correlations.append({"x": first_name, "y": second_name, "n": len(pairs), "r": coefficient})
    tested = len(correlations)
    for item in correlations:
        item["p"] = _p_value(item["r"], item["n"])
        item["holds_after_correction"] = item["p"] is not None and item["p"] * tested < SIGNIFICANCE
    correlations.sort(key=lambda item: abs(item["r"]), reverse=True)
    _check(cancelled)
    return {"path": path, "name": name, "demo": demo, "rows": rows, "columns": columns,
            "headers": headers, "row_limit_reached": reached_limit, "delimiter": delimiter,
            "warnings": warnings, "correlations": correlations, "correlation_tests": tested, "preview": preview,
            "elapsed_seconds": time.perf_counter() - started,
            "method": "Descriptive statistics; sample standard deviation (n-1); linearly interpolated quartiles; pairwise-complete "
                      "Pearson r with a two-sided p-value (t distribution, n-2 degrees of freedom); a pair holds after "
                      "correction when p times the number of pairs compared is below 0.05 (Bonferroni).",
            "limits": {"file_bytes": MAX_FILE_BYTES, "rows": effective_limit, "columns": MAX_COLUMNS,
                       "cells": MAX_CELLS, "correlation_columns": CORRELATION_COLUMNS,
                       "numeric_threshold": .8, "missing_tokens": sorted(MISSING_VALUES)}}


def profile_csv(path: str | Path, *, max_rows: int = MAX_ROWS,
                cancelled: Callable[[], bool] | None = None) -> dict:
    """Read a CSV locally and return a JSON-safe profile, without changing it.

    Files are limited to 32 MiB, 128 columns, 50,000 inspected rows and one
    million cells. Fields are limited to 16,384 characters. Invalid UTF-8 is
    rejected; UTF-8/UTF-16 byte order marks are supported. Numeric columns need
    at least 80% finite numeric values among nonmissing cells. There are no
    missing-value imputations. ``cancelled`` may return true or raise
    :class:`AnalysisCancelled`; it is polled during the computation.
    """
    if not isinstance(max_rows, int) or isinstance(max_rows, bool) or max_rows < 1:
        raise ValueError("The row limit must be a positive integer.")
    _check(cancelled)
    source = Path(path).expanduser()
    if not source.is_file():
        raise ValueError("Choose an existing CSV file.")
    if source.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("The CSV exceeds the 32 MiB file limit. Choose a smaller extract.")
    with source.open("rb") as handle:
        raw = handle.read(MAX_FILE_BYTES + 1)
    if len(raw) > MAX_FILE_BYTES:
        raise ValueError("The CSV exceeds the 32 MiB file limit. Choose a smaller extract.")
    _check(cancelled)
    encoding = "utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig"
    try:
        content = raw.decode(encoding)
    except UnicodeError as error:
        raise ValueError("The CSV must use UTF-8 or UTF-16 with a byte order mark.") from error
    profile = _profile(content, path=str(source.resolve()), name=source.name, max_rows=max_rows, cancelled=cancelled)
    profile["source_sha256"] = hashlib.sha256(raw).hexdigest()
    return profile


#: What profile_table opens besides delimited text: an Excel workbook's first sheet, a JSON array of records (or an
#: object holding one) and JSON lines. Older .xls workbooks need a reader HAYAT does not install.
WORKBOOK_SUFFIXES = frozenset((".xlsx", ".xlsm"))
JSON_SUFFIXES = frozenset((".json", ".jsonl", ".ndjson"))
TABLE_FILETYPES = (("Tables", "*.csv *.tsv *.txt *.xlsx *.xlsm *.json *.jsonl *.ndjson"),
                   ("Delimited text", "*.csv *.tsv *.txt"), ("Excel workbooks", "*.xlsx *.xlsm"),
                   ("JSON tables", "*.json *.jsonl *.ndjson"), ("All files", "*.*"))


def _cell_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "TRUE" if value else "FALSE"
    if isinstance(value, _datetime.datetime) and value.time() == _datetime.time(0) and value.tzinfo is None:
        return value.date().isoformat()  # Excel keeps a date as midnight of that day
    if isinstance(value, (_datetime.datetime, _datetime.date, _datetime.time)):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer() and abs(value) < 1e15:
        return str(int(value))
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return str(value)


def _rows_text(rows: list[list[str]]) -> str:
    """Rows as comma-separated text for _profile, with empty rows and trailing empty columns left out."""
    rows = [row for row in rows if any(cell.strip() for cell in row)]
    width = max((max((index for index, cell in enumerate(row) if cell.strip()), default=-1) for row in rows),
                default=-1) + 1
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    for row in rows:
        writer.writerow((row + [""] * width)[:width])
    return buffer.getvalue()


def _workbook_rows(source: Path, cancelled, warnings: list[str]) -> list[list[str]]:
    from openpyxl import load_workbook

    try:
        workbook = load_workbook(source, read_only=True, data_only=True)
    except Exception as error:  # openpyxl raises zipfile, KeyError and its own errors for damaged files
        raise ValueError(f"The workbook could not be read: {type(error).__name__}.") from error
    try:
        sheets = workbook.worksheets
        if not sheets:
            raise ValueError("The workbook has no worksheets.")
        if len(sheets) > 1:
            warnings.append(f"The workbook has {len(sheets)} sheets; only the first, {sheets[0].title!r}, was inspected.")
        rows: list[list[str]] = []
        for index, row in enumerate(sheets[0].iter_rows(values_only=True)):
            if index % 256 == 0:
                _check(cancelled)
            if len(rows) > MAX_ROWS + 1:  # the header, the row budget and one more, so _profile reports the limit
                break
            rows.append([_cell_text(value) for value in row[:MAX_COLUMNS + 1]])
        return rows
    finally:
        workbook.close()


def _json_rows(text: str, suffix: str, warnings: list[str]) -> list[list[str]]:
    try:
        if suffix == ".json":
            data = json.loads(text)
            if isinstance(data, dict):  # {"data": [...]} and the like: the first list of records in it
                data = next((value for value in data.values() if isinstance(value, list)), None)
            records = data
        else:
            records = [json.loads(line) for line in text.splitlines() if line.strip()]
    except json.JSONDecodeError as error:
        raise ValueError(f"The JSON could not be read: {error.msg} at line {error.lineno}.") from error
    if not isinstance(records, list) or not records or not all(isinstance(record, dict) for record in records):
        raise ValueError("A JSON table must be a list of objects (one per row), or JSON lines with one object each.")
    headers: dict[str, None] = {}
    for record in records:
        headers.update(dict.fromkeys(str(key) for key in record))
        if len(headers) > MAX_COLUMNS:
            raise ValueError(f"The JSON table has too many fields; the limit is {MAX_COLUMNS} columns.")
    if any(isinstance(value, (dict, list)) for record in records for value in record.values()):
        warnings.append("Nested JSON values were kept as compact JSON text.")
    return [list(headers)] + [[_cell_text(record.get(key)) for key in headers] for record in records]


def profile_table(path: str | Path, *, max_rows: int = MAX_ROWS,
                  cancelled: Callable[[], bool] | None = None) -> dict:
    """Profile delimited text (as profile_csv), an Excel workbook's first sheet, or a JSON table.

    A workbook or JSON table becomes the same rows a CSV would give, under the same file, column, row, cell and
    field limits, and the profile says which format it came from. The source file is never changed.
    """
    source = Path(path).expanduser()
    suffix = source.suffix.casefold()
    if suffix not in WORKBOOK_SUFFIXES | JSON_SUFFIXES:
        profile = profile_csv(source, max_rows=max_rows, cancelled=cancelled)
        profile["source_format"] = "delimited text"
        return profile
    if not isinstance(max_rows, int) or isinstance(max_rows, bool) or max_rows < 1:
        raise ValueError("The row limit must be a positive integer.")
    _check(cancelled)
    if not source.is_file():
        raise ValueError("Choose an existing table file.")
    if source.stat().st_size > MAX_FILE_BYTES:
        raise ValueError("The file exceeds the 32 MiB file limit. Choose a smaller extract.")
    raw = source.read_bytes()
    notes: list[str] = []
    if suffix in WORKBOOK_SUFFIXES:
        rows, kind = _workbook_rows(source, cancelled, notes), "Excel workbook"
    else:
        try:
            text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
        except UnicodeError as error:
            raise ValueError("The JSON must use UTF-8 or UTF-16 with a byte order mark.") from error
        rows, kind = _json_rows(text, suffix, notes), "JSON table"
    _check(cancelled)
    content = _rows_text(rows)
    if not content.strip():
        raise ValueError(f"The {kind.lower()} holds no rows.")
    profile = _profile(content, path=str(source.resolve()), name=source.name, max_rows=max_rows,
                       cancelled=cancelled, delimiter=",")
    profile["warnings"][:0] = notes
    profile["source_format"] = kind
    profile["source_sha256"] = hashlib.sha256(raw).hexdigest()
    if kind == "Excel workbook":
        profile["method"] += (" Workbook cells are read as the values Excel last saved (a formula never calculated reads "
                              "as missing); dates become ISO dates.")
    return profile


def demo_text() -> str:
    lines = ["Trial,Temperature C,Response mV,Elapsed s,Batch"]
    for trial in range(1, 49):
        temperature = 18 + trial * .35
        response = 4.2 * temperature + math.sin(trial * .8) * 6
        elapsed = 30 + (trial * 7) % 37
        lines.append(f"{trial},{'' if trial in (8, 31) else f'{temperature:.2f}'},{response:.3f},{elapsed},{'A' if trial <= 24 else 'B'}")
    return "\n".join(lines)


def demo_profile() -> dict:
    """A deterministic instrument example, clearly labelled and never written."""
    return _profile(demo_text(), path="Built-in demo", name="Built-in demo", max_rows=MAX_ROWS, demo=True)


def _escape(value: object) -> str:
    value = " ".join(str(value).split())
    value = html.escape(value, quote=False)
    for character in ("\\", "`", "|", "*", "_", "[", "]", "#"):
        value = value.replace(character, "\\" + character)
    return value


def _format(value: float | None) -> str:
    return "—" if value is None else f"{value:.6g}"


def report_markdown(profile: dict) -> str:
    """Export inspected measurements and explicit methods as safe Markdown."""
    title = _escape(profile["name"])
    lines = [f"# Scientific Workbench — {title}", "", f"Source: {_escape(profile['path'])}", "",
             f"Inspected rows: {profile['rows']:,} · Columns: {len(profile['columns']):,}", ""]
    if not profile.get("demo") and profile.get("source_sha256"):
        lines += ["SHA-256 of source bytes: " + _escape(profile["source_sha256"]), ""]
    if profile.get("demo"):
        lines += ["**Built-in synthetic demonstration. These are not observations from your files.**", ""]
    lines += ["## Column measurements", "",
              "Column | Type | Present | Missing | Invalid | Unique | Mean | Median | Sample SD | Minimum | Q1 | Q3 | Maximum",
              "--- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---:"]
    for column in profile["columns"]:
        cells = [_escape(column["name"]), column["kind"], str(column["present"]), str(column["missing"]),
                 str(column["invalid"]), str(column["unique"])]
        cells += [_format(column[key]) for key in ("mean", "median", "stdev", "min", "q1", "q3", "max")]
        lines.append(" | ".join(cells))
    tested = profile.get("correlation_tests", len(profile["correlations"]))
    lines += ["", "## Exploratory correlations", "",
              "Pair | Pearson r | Complete pairs | p (two-sided) | Holds after correction",
              "--- | ---: | ---: | ---: | ---"]
    for pair in profile["correlations"]:
        p = pair.get("p")
        lines.append(f"{_escape(pair['x'])} / {_escape(pair['y'])} | {pair['r']:.6g} | {pair['n']:,} | "
                     f"{'—' if p is None else '< 0.0001' if p < .0001 else f'{p:.4f}'} | "
                     f"{'yes' if pair.get('holds_after_correction') else 'no'}")
    if not profile["correlations"]:
        lines += ["No eligible variable pairs | — | — | — | —"]
    lines += ["", "Correlations use pairwise complete observations (at least three). Constant columns are omitted. "
              f"A pair holds after correction when its p-value times the {tested:,} pairs compared stays below 0.05 "
              "(Bonferroni). p-values assume independent rows and a straight-line relationship. These are exploratory "
              "associations: no population inference or causal claim is made.", "",
              "## Method and limits", "", profile["method"], "",
              "Numeric columns require at least 80% finite numeric entries among nonmissing cells. "
              "Missing values (blank, NA, N/A, null, none, NaN; case insensitive) and invalid numeric entries are excluded; "
              "they are never replaced. Text columns have no numeric summary. Unique counts exclude missing cells. "
              "The first row is a header; numbers use a decimal point.", "",
              "Analysis is bounded to 32 MiB, 128 columns, 50,000 rows and 1,000,000 cells. "
              "Correlations use the first 16 numeric columns. A limited extract is the beginning of the file, not a random sample.", ""]
    delimiter = {"\t": "tab", ",": "comma", ";": "semicolon", "|": "pipe"}.get(
        profile.get("delimiter"), _escape(profile.get("delimiter", "unknown")))
    lines += [f"Inspected delimiter: {delimiter}. Effective inspected-row budget: {profile['limits']['rows']:,}.", ""]
    if profile["warnings"]:
        lines += ["## Data checks", ""] + ["- " + _escape(warning) for warning in profile["warnings"]] + [""]
    return "\n".join(lines)
