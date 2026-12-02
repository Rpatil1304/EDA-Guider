"""FastAPI router for the Clean dataset Q&A and visualization endpoints."""

from __future__ import annotations

from collections import OrderedDict
import json
import threading
from typing import Optional
import uuid
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
import pandas as pd

from app.clean_query.dataset_loader import load_clean_dataset
from app.clean_query.metadata_extractor import extract_dataset_metadata
from app.clean_query.service import process_clean_query

clean_router = APIRouter()

_MAX_CACHED_DATASETS = 16
_DATASET_CACHE: OrderedDict[str, tuple[pd.DataFrame, dict]] = OrderedDict()
_CACHE_LOCK = threading.Lock()


def _cache_dataset(df: pd.DataFrame, metadata: dict) -> str:
    dataset_id = uuid.uuid4().hex
    with _CACHE_LOCK:
        _DATASET_CACHE[dataset_id] = (df, metadata)
        _DATASET_CACHE.move_to_end(dataset_id)
        while len(_DATASET_CACHE) > _MAX_CACHED_DATASETS:
            _DATASET_CACHE.popitem(last=False)
    return dataset_id


def _get_cached_dataset(dataset_id: str) -> tuple[pd.DataFrame, dict] | None:
    with _CACHE_LOCK:
        entry = _DATASET_CACHE.get(dataset_id)
        if entry is not None:
            _DATASET_CACHE.move_to_end(dataset_id)
        return entry


@clean_router.post("/metadata")
def get_clean_metadata(
    file: UploadFile = File(...),
):
    """Upload a clean dataset and return its schema, metadata, and session ``dataset_id``."""
    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="No filename provided in upload.",
        )

    try:
        file.file.seek(0)
        content = file.file.read()
        df = load_clean_dataset(content, filename=file.filename)
        metadata = extract_dataset_metadata(df)
        dataset_id = _cache_dataset(df, metadata)
        return {
            "status": "success",
            "filename": file.filename,
            "dataset_id": dataset_id,
            "metadata": metadata,
        }
    except ValueError as val_err:
        raise HTTPException(
            status_code=400,
            detail=str(val_err),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "message": "Failed to extract metadata from clean dataset.",
                "error": str(exc),
            },
        )


@clean_router.post("/query")
def query_clean_dataset_endpoint(
    file: Optional[UploadFile] = File(None),
    query: str = Form(...),
    metadata_json: Optional[str] = Form(None),
    dataset_id: Optional[str] = Form(None),
):
    """Submit a natural language query against a cached or uploaded clean dataset."""
    if not query.strip():
        raise HTTPException(
            status_code=400,
            detail="Query cannot be empty.",
        )

    cached = _get_cached_dataset(dataset_id) if dataset_id else None
    if cached is None and (file is None or not file.filename):
        raise HTTPException(
            status_code=400,
            detail="Dataset session expired or missing; please re-upload the clean dataset.",
        )

    try:
        metadata = None
        if metadata_json:
            try:
                metadata = json.loads(metadata_json)
            except Exception:
                metadata = None

        if cached is not None:
            df, cached_metadata = cached
            if metadata is None:
                metadata = cached_metadata
        else:
            assert file is not None
            file.file.seek(0)
            content = file.file.read()
            df = load_clean_dataset(content, filename=file.filename)

        result = process_clean_query(
            df=df,
            user_query=query,
            metadata=metadata,
        )

        return result

    except ValueError as val_err:
        raise HTTPException(
            status_code=400,
            detail=str(val_err),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail={
                "message": "Failed to process query on clean dataset.",
                "error": str(exc),
            },
        )
