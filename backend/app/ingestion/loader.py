"""Defensive ingestion helpers for CSV and Excel datasets."""

from __future__ import annotations

import codecs
import csv
import io
import json
import os
from pathlib import Path
from typing import BinaryIO, TextIO, Union

import pandas as pd

from app.ingestion.structural import validate_structure
from app.profiling.parsing import parse_numeric_value
from app.profiling.raw_profiler import profile_raw_dataframe
from app.preprocessing.raw_rule_engine import (
    generate_preprocessing_plan_from_raw_profile,
)


FileInput = Union[str, os.PathLike[str], BinaryIO, TextIO]
SUPPORTED_EXTENSIONS = {"csv", "tsv", "xlsx", "xls", "xlsm", "json", "jsonl", "ndjson"}
_ENCODING_SAMPLE_BYTES = 256 * 1024
_SNIFF_SAMPLE_BYTES = 1024 * 1024


def validate_file_extension(file_path: str | os.PathLike[str]) -> str:
    """Return a supported lower-case extension or raise ``ValueError``."""

    extension = Path(file_path).suffix.lower().lstrip(".")
    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            "Unsupported file format. Supported types are CSV, TSV, XLS, XLSX, XLSM, JSON, and JSONL."
        )
    return extension


def validate_dataframe(df: pd.DataFrame) -> None:
    """Reject a DataFrame that cannot represent a usable dataset."""

    if df.empty:
        raise ValueError("The uploaded dataset is empty.")
    if len(df.columns) == 0:
        raise ValueError("The uploaded dataset contains no columns.")


def _new_report() -> dict:
    return {
        "status": "error",
        "encoding": None,
        "delimiter": None,
        "header_present": None,
        "file_type": None,
        "warnings": [],
        "errors": [],
        "file_size_bytes": None,
        "raw_header": [],
        "selected_worksheet": None,
        "worksheet_names": [],
        "skipped_worksheets": [],
    }


def _read_input(file_input: FileInput) -> tuple[bytes, str | None, str]:
    """Read an input once and return bytes, extension hint, and display name."""

    if isinstance(file_input, (str, os.PathLike)):
        path = Path(file_input)
        return path.read_bytes(), path.suffix.lower().lstrip("."), path.name

    if not hasattr(file_input, "read"):
        raise TypeError("file_input must be a path or a readable file-like object.")

    name = str(getattr(file_input, "name", "uploaded_file"))
    extension = Path(name).suffix.lower().lstrip(".") or None
    position = file_input.tell() if hasattr(file_input, "tell") else None
    try:
        if position is not None and hasattr(file_input, "seek"):
            file_input.seek(0)
        raw = file_input.read()
    finally:
        if position is not None and hasattr(file_input, "seek"):
            file_input.seek(position)

    if isinstance(raw, str):
        return raw.encode("utf-8"), extension, Path(name).name
    if isinstance(raw, bytes):
        return raw, extension, Path(name).name
    raise TypeError("The file-like object must return text or bytes from read().")


def _resolve_encoding_candidate(
    raw: bytes,
    encoding: str | None,
    confidence: float | None,
    warnings: list[str],
) -> tuple[str, float | None, list[str]] | None:
    """Validate a detected encoding against the full file when ASCII or low-confidence."""

    if not encoding:
        return None

    lowered = encoding.lower()
    # ASCII is a strict subset of UTF-8; late non-ASCII bytes would fail under 'ascii'.
    if lowered in {"ascii", "us-ascii"}:
        try:
            raw.decode("utf-8")
            return "utf-8", confidence, warnings
        except UnicodeDecodeError:
            return None

    if confidence is not None and confidence < 0.80:
        try:
            raw.decode("utf-8")
        except UnicodeDecodeError:
            pass
        else:
            warnings.append(
                "Low-confidence encoding was replaced with UTF-8 after strict decoding succeeded."
            )
            return "utf-8", confidence, warnings

    return encoding, confidence, warnings


def _detect_encoding(raw: bytes) -> tuple[str, float | None, list[str]]:
    """Detect text encoding from a bounded byte sample with BOM and UTF-8 checks."""

    warnings: list[str] = []
    if raw.startswith(b"\xff\xfe\x00\x00"):
        return "utf-32-le", 1.0, warnings
    if raw.startswith(b"\x00\x00\xfe\xff"):
        return "utf-32-be", 1.0, warnings
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig", 1.0, warnings
    if raw.startswith(b"\xff\xfe"):
        return "utf-16-le", 1.0, warnings
    if raw.startswith(b"\xfe\xff"):
        return "utf-16-be", 1.0, warnings

    sample = raw[:_ENCODING_SAMPLE_BYTES]

    try:
        import chardet

        result = chardet.detect(sample)
        resolved = _resolve_encoding_candidate(
            raw, result.get("encoding"), result.get("confidence"), warnings
        )
        if resolved is not None:
            return resolved
        # If the first chunk was pure ASCII but later bytes aren't UTF-8, sample the tail.
        if len(raw) > _ENCODING_SAMPLE_BYTES:
            tail_result = chardet.detect(raw[-_ENCODING_SAMPLE_BYTES:])
            resolved = _resolve_encoding_candidate(
                raw, tail_result.get("encoding"), tail_result.get("confidence"), warnings
            )
            if resolved is not None:
                return resolved
    except Exception as error:
        warnings.append(f"chardet detection was unavailable: {error}")

    try:
        from charset_normalizer import from_bytes

        match = from_bytes(sample).best()
        if match is not None:
            confidence = float(match.percent_coherence / 100)
            resolved = _resolve_encoding_candidate(raw, match.encoding, confidence, warnings)
            if resolved is not None:
                return resolved
    except Exception as error:
        warnings.append(
            f"charset-normalizer detection was unavailable: {error}"
        )

    warnings.append("Encoding detection fell back to UTF-8.")
    return "utf-8", None, warnings


def _decode_sniff_sample(raw: bytes, encoding: str) -> str:
    """Decode up to ``_SNIFF_SAMPLE_BYTES`` without splitting multi-byte chars."""

    sample_bytes = raw[:_SNIFF_SAMPLE_BYTES]
    is_complete = len(raw) <= _SNIFF_SAMPLE_BYTES
    try:
        decoder = codecs.getincrementaldecoder(encoding)("strict")
        # final=False leaves any split trailing multi-byte sequence buffered safely.
        text = decoder.decode(sample_bytes, final=is_complete)
    except (UnicodeDecodeError, LookupError) as error:
        raise ValueError(f"Unable to decode CSV content as {encoding}: {error}") from error
    return text.lstrip("\ufeff")


_NULL_LIKE_HEADER_MARKERS = {"", "na", "n/a", "nan", "null", "none", "missing"}
_BOOL_MARKERS = {"true", "false", "yes", "no", "y", "n"}


def _cell_kind(value: str) -> str:
    text = value.strip()
    if text.lower() in _NULL_LIKE_HEADER_MARKERS:
        return "empty"
    if parse_numeric_value(text) is not None:
        return "numeric"
    if text.lower() in _BOOL_MARKERS:
        return "boolean"
    return "text"


def _detect_header_present(rows: list[list[str]]) -> bool:
    """Detect whether row 0 is a header row without stdlib Sniffer's all-string/NA bugs."""

    non_empty_rows = [row for row in rows if any(cell.strip() for cell in row)]
    if len(non_empty_rows) < 2:
        return True

    first_row = non_empty_rows[0]
    width = len(first_row)
    data_rows = [row for row in non_empty_rows[1:26] if len(row) == width]
    if not data_rows:
        return True

    header_evidence = 0
    data_like_first_row = 0

    for col_idx in range(width):
        first_kind = _cell_kind(first_row[col_idx])
        col_kinds = [_cell_kind(row[col_idx]) for row in data_rows]
        substantive_kinds = [kind for kind in col_kinds if kind != "empty"]
        if not substantive_kinds:
            continue

        numeric_ratio = sum(kind == "numeric" for kind in substantive_kinds) / len(substantive_kinds)
        boolean_ratio = sum(kind == "boolean" for kind in substantive_kinds) / len(substantive_kinds)

        # Header cell is descriptive text over numeric/boolean data values,
        # or a blank unnamed-index cell at column 0 over numeric index values.
        if first_kind == "text" and (numeric_ratio >= 0.5 or boolean_ratio >= 0.5):
            header_evidence += 1
        elif col_idx == 0 and first_kind == "empty" and numeric_ratio >= 0.5:
            header_evidence += 1
        # First row has numeric/boolean values matching the column's data type.
        elif (
            (first_kind == "numeric" and numeric_ratio >= 0.5)
            or (first_kind == "boolean" and boolean_ratio >= 0.5)
        ):
            data_like_first_row += 1

    if header_evidence > 0:
        return True
    if data_like_first_row > 0:
        return False

    # All-text columns: a real header typically has unique non-empty labels
    # (allowing a single blank unnamed-index header at column 0).
    stripped_first = [cell.strip() for cell in first_row]
    label_cells = stripped_first[1:] if len(stripped_first) > 1 and not stripped_first[0] else stripped_first
    if any(not cell for cell in label_cells):
        return False
    if len(set(cell.lower() for cell in label_cells)) < len(label_cells):
        return False
    return True


def _sniff_csv(
    raw: bytes,
    encoding: str,
    delimiter_override: str | None = None,
    header_override: bool | None = None,
) -> tuple[str, bool, list[str]]:
    """Detect delimiter and header presence with optional user overrides."""

    warnings: list[str] = []
    sample = _decode_sniff_sample(raw, encoding)

    if not sample.strip():
        raise ValueError("The uploaded CSV file is empty.")

    if delimiter_override is not None:
        delimiter = delimiter_override
        try:
            rows_for_delimiter = list(csv.reader(io.StringIO(sample), delimiter=delimiter))
        except csv.Error:
            rows_for_delimiter = None
    else:
        candidates = ",;\t|"
        scored_delimiters = []
        parsed_rows_by_delimiter: dict[str, list[list[str]]] = {}
        for candidate in candidates:
            try:
                rows = list(csv.reader(io.StringIO(sample), delimiter=candidate))
            except csv.Error:
                continue
            widths = [len(row) for row in rows if any(cell.strip() for cell in row)]
            if not widths:
                continue
            consistent_rows = sum(width == widths[0] for width in widths)
            scored_delimiters.append((consistent_rows, widths[0] > 1, candidate))
            parsed_rows_by_delimiter[candidate] = rows
        if scored_delimiters:
            selected = max(scored_delimiters, key=lambda item: (item[1], item[0]))
            delimiter = selected[2]
            if not selected[1]:
                warnings.append("Possible single-column file; review the delimiter.")
        else:
            delimiter = ","
            warnings.append(
                "Delimiter detection found no candidate; comma was used as the fallback."
            )
            warnings.append("Possible single-column file; review the delimiter.")
        rows_for_delimiter = parsed_rows_by_delimiter.get(delimiter)

    if header_override is not None:
        header_present = header_override
    elif rows_for_delimiter is None:
        header_present = True
        warnings.append("Header detection failed; the first row was treated as a header.")
    else:
        header_present = _detect_header_present(rows_for_delimiter)

    return delimiter, header_present, warnings


def _read_first_csv_row(raw: bytes, encoding: str, delimiter: str) -> list[str]:
    """Stream-read only the first CSV record without decoding the whole file."""

    buffer = io.BytesIO(raw)
    wrapper = io.TextIOWrapper(buffer, encoding=encoding, newline="")
    try:
        return next(csv.reader(wrapper, delimiter=delimiter), [])
    finally:
        wrapper.detach()


def _restore_csv_header(
    df: pd.DataFrame,
    raw_header: list[str],
    header_present: bool,
) -> pd.DataFrame:
    """Undo pandas' automatic duplicate-header mangling using the raw header row."""

    if not header_present:
        return df

    if len(raw_header) == len(df.columns):
        df = df.copy()
        df.columns = raw_header
    return df


def _load_json_dataframe(raw: bytes, extension: str) -> tuple[pd.DataFrame, str]:
    """Load JSON or JSONL/NDJSON bytes into a flat DataFrame."""

    encoding, _, _ = _detect_encoding(raw)
    text = raw.decode(encoding).lstrip("\ufeff").strip()
    if not text:
        raise ValueError("The uploaded JSON file is empty.")

    if extension in {"jsonl", "ndjson"}:
        records = [json.loads(line) for line in text.splitlines() if line.strip()]
        if not records:
            raise ValueError("The uploaded JSONL file contains no records.")
        return pd.json_normalize(records), encoding

    parsed = json.loads(text)
    if isinstance(parsed, list):
        if not parsed:
            return pd.DataFrame(), encoding
        if all(isinstance(item, dict) for item in parsed):
            return pd.json_normalize(parsed), encoding
        return pd.DataFrame(parsed), encoding
    if isinstance(parsed, dict):
        # Support {"records": [...]} or columnar dict-of-lists / dict-of-scalars.
        if len(parsed) == 1:
            only_value = next(iter(parsed.values()))
            if isinstance(only_value, list) and all(isinstance(item, dict) for item in only_value):
                return pd.json_normalize(only_value), encoding
        return pd.DataFrame(parsed), encoding
    raise ValueError("Unsupported JSON structure; expected an array of objects or columnar object.")


def load_file(
    file_input: FileInput,
    date_dayfirst: bool | None = None,
    sheet_name: int | str = 0,
    header_override: bool | None = None,
    delimiter_override: str | None = None,
    convert_null_like: bool = False,
) -> tuple[pd.DataFrame | None, dict]:
    """Safely load one tabular input and return its ingestion report.

    The report always contains ``status``, ``encoding``, ``delimiter``,
    ``header_present``, ``warnings``, and ``errors``. On failure, the first
    tuple item is ``None`` and the error is recorded instead of propagated.
    """

    report = _new_report()
    try:
        raw, extension, file_name = _read_input(file_input)
        report["file_name"] = file_name
        report["file_size_bytes"] = len(raw)
        if not raw:
            raise ValueError("The uploaded file is zero bytes and cannot be loaded.")
        if extension is None:
            stripped = raw.lstrip()
            if raw.startswith(b"PK"):
                extension = "xlsx"
            elif raw.startswith(b"\xd0\xcf\x11\xe0"):
                extension = "xls"
            elif stripped.startswith((b"{", b"[")):
                extension = "json"
            else:
                extension = "csv"
            report["warnings"].append(
                f"No file extension was provided; content was treated as {extension}."
            )
        if extension not in SUPPORTED_EXTENSIONS:
            raise ValueError(
                "Unsupported file format. Provide a .csv, .tsv, .xlsx, .xls, .xlsm, .json, or .jsonl file."
            )
        report["file_type"] = extension

        if extension in {"csv", "tsv"}:
            encoding, confidence, detection_warnings = _detect_encoding(raw)
            report["encoding"] = encoding
            report["encoding_confidence"] = confidence
            report["warnings"].extend(detection_warnings)
            if confidence is not None and confidence < 0.80:
                report["warnings"].append(
                    f"Encoding detection confidence is low ({confidence:.2f}); review the decoded text."
                )
            delimiter, header_present, sniff_warnings = _sniff_csv(
                raw,
                encoding,
                delimiter_override="\t" if extension == "tsv" and delimiter_override is None else delimiter_override,
                header_override=header_override,
            )
            if extension == "tsv" and delimiter_override is None:
                delimiter = "\t"
            report["delimiter"] = delimiter
            report["header_present"] = header_present
            report["warnings"].extend(sniff_warnings)
            raw_header = _read_first_csv_row(raw, encoding, delimiter)
            report["raw_header"] = raw_header
            df = pd.read_csv(
                io.BytesIO(raw),
                encoding=encoding,
                delimiter=delimiter,
                header=0 if header_present else None,
                on_bad_lines="error",
                keep_default_na=False,
            )
            df = _restore_csv_header(df, raw_header, header_present)
            if not header_present:
                df.columns = [f"column_{idx + 1}" for idx in range(len(df.columns))]
        elif extension in {"json", "jsonl", "ndjson"}:
            df, encoding = _load_json_dataframe(raw, extension)
            report["encoding"] = encoding
            report["delimiter"] = None
            report["header_present"] = True
            report["raw_header"] = [str(col) for col in df.columns]
        else:
            report["delimiter"] = None
            report["header_present"] = True
            workbook = pd.ExcelFile(io.BytesIO(raw), engine=None)
            sheet_names = list(workbook.sheet_names)
            report["worksheet_names"] = sheet_names
            if isinstance(sheet_name, int):
                if sheet_name < 0 or sheet_name >= len(sheet_names):
                    raise ValueError(
                        f"Worksheet index {sheet_name} is out of range for workbook with {len(sheet_names)} sheet(s)."
                    )
                selected_sheet = sheet_names[sheet_name]
            else:
                if sheet_name not in sheet_names:
                    raise ValueError(
                        f"Worksheet '{sheet_name}' was not found in workbook sheets: {sheet_names}."
                    )
                selected_sheet = sheet_name
            report["selected_worksheet"] = selected_sheet
            report["skipped_worksheets"] = [name for name in sheet_names if name != selected_sheet]
            df = pd.read_excel(
                workbook,
                sheet_name=selected_sheet,
                keep_default_na=False,
            )
            report["raw_header"] = [str(col) for col in df.columns]
            if report["skipped_worksheets"]:
                report["warnings"].append(
                    f"Loaded worksheet '{selected_sheet}' from the Excel workbook; "
                    f"skipped worksheets: {report['skipped_worksheets']}."
                )

        report["raw_profile"] = profile_raw_dataframe(df)
        df, structural_report = validate_structure(df)
        report["structural"] = structural_report
        if df is None:
            report["errors"].extend(structural_report["errors"])
            return None, report

        for index, col_profile in enumerate(report["raw_profile"].get("columns", [])):
            if index < len(df.columns):
                col_profile["normalized_name"] = str(df.columns[index])

        report["preprocessing_plan"] = (
            generate_preprocessing_plan_from_raw_profile(
                df,
                report["raw_profile"],
                date_dayfirst=date_dayfirst,
                convert_null_like=convert_null_like,
            ).model_dump()
        )

        report["status"] = "success"
        report["rows"] = len(df)
        report["columns"] = len(df.columns)
        return df, report
    except Exception as error:
        report["errors"].append({"type": type(error).__name__, "message": str(error)})
        return None, report


def load_csv(file_input: FileInput) -> tuple[pd.DataFrame | None, dict]:
    """Load a CSV through :func:`load_file`."""

    return load_file(file_input)


def load_excel(file_input: FileInput) -> tuple[pd.DataFrame | None, dict]:
    """Load an Excel workbook through :func:`load_file`."""

    return load_file(file_input)


def get_file_metadata(file_path: str | os.PathLike[str]) -> dict:
    """Return basic metadata for a path without loading its contents."""

    path = Path(file_path)
    return {
        "file_name": path.name,
        "file_extension": path.suffix.lower(),
        "file_size_bytes": path.stat().st_size,
    }
