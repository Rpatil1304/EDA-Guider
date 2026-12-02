"""Dataset loader for the Clean section.

Supports loading cleaned tabular datasets from CSV, TSV, and Excel (XLSX, XLS, XLSM)
sources, accepting file paths, byte streams, or uploaded file buffers.
"""

from __future__ import annotations

import io
import os
from pathlib import Path
from typing import Any, BinaryIO, Optional, Union

import pandas as pd


from app.ingestion.loader import (
    SUPPORTED_EXTENSIONS,
    _detect_encoding,
    _load_json_dataframe,
    _sniff_csv,
)


SupportedFile = Union[str, os.PathLike, BinaryIO, bytes]


def load_clean_dataset(
    file_source: SupportedFile,
    filename: Optional[str] = None,
    sheet_name: Optional[Union[str, int]] = 0,
) -> pd.DataFrame:
    """Load a clean dataset from CSV, TSV, Excel, JSON, or JSONL."""
    detected_name = filename
    raw_bytes: bytes

    # Extract bytes and filename
    if isinstance(file_source, (str, os.PathLike)):
        path = Path(file_source)
        if not path.is_file():
            raise ValueError(f"File not found: {path}")
        raw_bytes = path.read_bytes()
        if not detected_name:
            detected_name = path.name

    elif isinstance(file_source, bytes):
        raw_bytes = file_source

    elif hasattr(file_source, "read"):
        if not detected_name and hasattr(file_source, "name"):
            detected_name = str(file_source.name)

        # Seek to beginning if possible
        if hasattr(file_source, "seek"):
            try:
                file_source.seek(0)
            except Exception:
                pass

        content = file_source.read()
        if isinstance(content, str):
            raw_bytes = content.encode("utf-8")
        elif isinstance(content, bytes):
            raw_bytes = content
        else:
            raise ValueError("Unsupported content type from readable file source.")
    else:
        raise ValueError("Invalid file_source: expected path, bytes, or file-like object.")

    if not raw_bytes:
        raise ValueError("The uploaded file is empty (0 bytes).")

    # Detect extension
    extension = ""
    if detected_name:
        extension = Path(detected_name).suffix.lower().lstrip(".")

    # If extension is still missing, try to infer from magic bytes
    if not extension:
        stripped = raw_bytes.lstrip()
        if raw_bytes.startswith(b"PK\x03\x04"):
            extension = "xlsx"
        elif raw_bytes.startswith(b"\xd0\xcf\x11\xe0"):
            extension = "xls"
        elif stripped.startswith((b"{", b"[")):
            extension = "json"
        else:
            extension = "csv"

    if extension not in SUPPORTED_EXTENSIONS:
        raise ValueError(
            f"Unsupported file format '.{extension}'. "
            "Supported formats are CSV, TSV, XLSX, XLS, XLSM, JSON, and JSONL."
        )

    # Load based on format
    buffer = io.BytesIO(raw_bytes)

    if extension in {"xlsx", "xlsm"}:
        try:
            df = pd.read_excel(buffer, engine="openpyxl", sheet_name=sheet_name)
        except Exception as exc:
            raise ValueError(f"Failed to read Excel file (.xlsx/.xlsm): {exc}") from exc

    elif extension == "xls":
        try:
            df = pd.read_excel(buffer, engine="xlrd", sheet_name=sheet_name)
        except Exception as exc:
            raise ValueError(f"Failed to read Excel file (.xls): {exc}") from exc

    elif extension in {"json", "jsonl", "ndjson"}:
        try:
            df, _ = _load_json_dataframe(raw_bytes, extension)
        except Exception as exc:
            raise ValueError(f"Failed to read JSON file (.{extension}): {exc}") from exc

    else:
        # CSV or TSV with encoding + delimiter sniffing
        encoding, _, _ = _detect_encoding(raw_bytes)
        delimiter, header_present, _ = _sniff_csv(raw_bytes, encoding)
        if extension == "tsv":
            delimiter = "\t"
        try:
            df = pd.read_csv(
                io.BytesIO(raw_bytes),
                encoding=encoding,
                sep=delimiter,
                header=0 if header_present else None,
            )
        except Exception as exc:
            raise ValueError(f"Failed to decode and parse CSV/TSV file: {exc}") from exc

    # Validate resulting dataframe
    if df.empty:
        raise ValueError("The uploaded dataset contains no rows.")
    if len(df.columns) == 0:
        raise ValueError("The uploaded dataset contains no columns.")

    # Clean column names (strip whitespace and ensure string type)
    df.columns = [str(c).strip() for c in df.columns]

    return df
