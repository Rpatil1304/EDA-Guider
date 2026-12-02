import json
from typing import Any, Dict, Optional
import requests

from config import (
    ANALYZE_ENDPOINT,
    CLEAN_METADATA_ENDPOINT,
    CLEAN_QUERY_ENDPOINT,
    EXPORT_CLEANED_ENDPOINT,
)


def _raise_for_backend_error(response: requests.Response) -> None:
    if response.ok:
        return
    try:
        err_data = response.json()
        err_detail = err_data.get("detail", err_data)
    except Exception:
        err_detail = response.text
    raise RuntimeError(f"Server Error ({response.status_code}): {err_detail}")


def _build_query_params(
    date_dayfirst: Optional[bool] = None,
    case_strategy: str = "lower",
    data_loss_threshold: float = 0.30,
    sheet_name: str = "0",
    has_header: Optional[bool] = None,
    delimiter: Optional[str] = None,
    convert_null_like: bool = False,
    dataset_context: Optional[str] = None,
) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "case_strategy": case_strategy,
        "data_loss_threshold": data_loss_threshold,
        "sheet_name": sheet_name or "0",
        "convert_null_like": str(bool(convert_null_like)).lower(),
    }
    if date_dayfirst is not None:
        params["date_dayfirst"] = str(date_dayfirst).lower()
    if has_header is not None:
        params["has_header"] = str(has_header).lower()
    if delimiter and delimiter != "auto":
        params["delimiter"] = delimiter
    if dataset_context and dataset_context.strip():
        params["dataset_context"] = dataset_context.strip()[:300]
    return params


def analyze_dataset(
    file,
    date_dayfirst: Optional[bool] = None,
    case_strategy: str = "lower",
    data_loss_threshold: float = 0.30,
    sheet_name: str = "0",
    has_header: Optional[bool] = None,
    delimiter: Optional[str] = None,
    convert_null_like: bool = False,
    dataset_context: Optional[str] = None,
):
    """
    Send the uploaded dataset to the FastAPI backend
    and return the generated EDA report.
    """
    files = {
        "file": (
            file.name,
            file.getvalue(),
            file.type or "application/octet-stream",
        )
    }

    response = requests.post(
        ANALYZE_ENDPOINT,
        files=files,
        params=_build_query_params(
            date_dayfirst=date_dayfirst,
            case_strategy=case_strategy,
            data_loss_threshold=data_loss_threshold,
            sheet_name=sheet_name,
            has_header=has_header,
            delimiter=delimiter,
            convert_null_like=convert_null_like,
            dataset_context=dataset_context,
        ),
        timeout=300,
    )

    _raise_for_backend_error(response)
    return response.json()


def export_cleaned_dataset(
    file,
    date_dayfirst: Optional[bool] = None,
    case_strategy: str = "lower",
    data_loss_threshold: float = 0.30,
    sheet_name: str = "0",
    has_header: Optional[bool] = None,
    delimiter: Optional[str] = None,
    convert_null_like: bool = False,
) -> bytes:
    """Request the locally preprocessed cleaned CSV bytes from the backend."""
    files = {
        "file": (
            file.name,
            file.getvalue(),
            file.type or "application/octet-stream",
        )
    }

    response = requests.post(
        EXPORT_CLEANED_ENDPOINT,
        files=files,
        params=_build_query_params(
            date_dayfirst=date_dayfirst,
            case_strategy=case_strategy,
            data_loss_threshold=data_loss_threshold,
            sheet_name=sheet_name,
            has_header=has_header,
            delimiter=delimiter,
            convert_null_like=convert_null_like,
        ),
        timeout=180,
    )

    _raise_for_backend_error(response)
    return response.content


def fetch_clean_metadata(file) -> Dict[str, Any]:
    """Fetch structural and statistical metadata for a clean dataset."""
    files = {
        "file": (
            file.name,
            file.getvalue(),
            file.type or "application/octet-stream",
        )
    }

    response = requests.post(
        CLEAN_METADATA_ENDPOINT,
        files=files,
        timeout=120,
    )

    _raise_for_backend_error(response)
    return response.json()


def submit_clean_query(
    file,
    query: str,
    metadata: Optional[Dict[str, Any]] = None,
    dataset_id: Optional[str] = None,
) -> Dict[str, Any]:
    """Submit a natural language query against the clean dataset."""
    data = {
        "query": query,
    }

    if metadata:
        data["metadata_json"] = json.dumps(metadata)
    if dataset_id:
        data["dataset_id"] = dataset_id

    files = None
    if not dataset_id and file is not None:
        files = {
            "file": (
                file.name,
                file.getvalue(),
                file.type or "application/octet-stream",
            )
        }

    response = requests.post(
        CLEAN_QUERY_ENDPOINT,
        files=files,
        data=data,
        timeout=180,
    )

    # Fall back to uploading the file once if the backend restarted and lost its cache.
    if response.status_code == 400 and dataset_id and file is not None:
        data.pop("dataset_id", None)
        files = {
            "file": (
                file.name,
                file.getvalue(),
                file.type or "application/octet-stream",
            )
        }
        response = requests.post(
            CLEAN_QUERY_ENDPOINT,
            files=files,
            data=data,
            timeout=180,
        )

    if not response.ok:
        try:
            err_data = response.json()
            err_detail = err_data.get("detail", err_data)
        except Exception:
            err_detail = response.text
        raise RuntimeError(f"Server Error ({response.status_code}): {err_detail}")

    return response.json()
