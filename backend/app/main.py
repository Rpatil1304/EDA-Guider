
import io
import os
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Annotated, Optional

from fastapi import FastAPI, UploadFile, File, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response

from app.ingestion.loader import SUPPORTED_EXTENSIONS, load_file
from app.orchestration.pipeline import run_preprocessing_pipeline
from app.preprocessing.preprocessor import execute_preprocessing_plan
from app.schemas.preprocessing import PreprocessingPlan
from app.clean_query.router import clean_router


app = FastAPI(
    title="EDA-Guider",
    version="1.0.0",
)


# ============================================================
# CORS configuration
# ============================================================

_CORS_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ORIGINS", "*").split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_CORS_ORIGINS,
    allow_credentials="*" not in _CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(
    clean_router,
    prefix="/clean",
    tags=["Clean Dataset Q&A"],
)


# ============================================================
# Health check
# ============================================================

@app.get("/health")
async def health_check():
    """Health check endpoint."""

    return {
        "status": "ok"
    }


# ============================================================
# Dataset analysis
# ============================================================

def _parse_sheet_name(sheet_name: str) -> int | str:
    return int(sheet_name) if sheet_name.isdigit() else sheet_name


def _normalize_delimiter(delimiter: Optional[str]) -> Optional[str]:
    if not delimiter or delimiter == "auto":
        return None
    mapping = {
        ",": ",",
        "comma": ",",
        ";": ";",
        "semicolon": ";",
        "\t": "\t",
        "\\t": "\t",
        "tab": "\t",
        "|": "|",
        "pipe": "|",
    }
    resolved = mapping.get(delimiter.lower())
    if resolved is None:
        raise HTTPException(
            status_code=400,
            detail="Unsupported delimiter. Use comma, semicolon, tab, or pipe.",
        )
    return resolved


@app.post("/analyze")
def analyze(
    file: UploadFile = File(...),
    date_dayfirst: Annotated[Optional[bool], Query()] = None,
    case_strategy: Annotated[str, Query(pattern="^(lower|upper|title)$")] = "lower",
    data_loss_threshold: Annotated[float, Query(ge=0.0, le=1.0)] = 0.30,
    sheet_name: Annotated[str, Query()] = "0",
    has_header: Annotated[Optional[bool], Query()] = None,
    delimiter: Annotated[Optional[str], Query()] = None,
    convert_null_like: Annotated[bool, Query()] = False,
    dataset_context: Annotated[Optional[str], Query(max_length=300)] = None,
):
    """
    Analyze an uploaded tabular dataset.

    Defined as a synchronous FastAPI path operation so FastAPI runs it in a
    worker threadpool without blocking the ASGI event loop.
    """

    if not file.filename:
        raise HTTPException(
            status_code=400,
            detail="No filename was provided.",
        )

    file_extension = Path(file.filename).suffix.lower()
    extension_name = file_extension.lstrip(".")

    if extension_name not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=(
                "Unsupported file format. "
                "Supported formats are CSV, TSV, XLS, XLSX, XLSM, JSON, and JSONL."
            ),
        )

    temporary_path = None
    parsed_sheet = _parse_sheet_name(sheet_name)
    parsed_delimiter = _normalize_delimiter(delimiter)

    try:
        # --------------------------------------------------------
        # Save uploaded file temporarily
        # --------------------------------------------------------

        file.file.seek(0)
        file_content = file.file.read()

        with NamedTemporaryFile(
            delete=False,
            suffix=file_extension,
        ) as temporary_file:

            temporary_file.write(file_content)
            temporary_path = Path(temporary_file.name)

        # --------------------------------------------------------
        # Run the existing EDA pipeline
        # --------------------------------------------------------

        result = run_preprocessing_pipeline(
            temporary_path,
            data_loss_threshold=data_loss_threshold,
            case_strategy=case_strategy,
            date_dayfirst=date_dayfirst,
            sheet_name=parsed_sheet,
            generate_ydata_reports=False,
            save_debug_csv=False,
            header_override=has_header,
            delimiter_override=parsed_delimiter,
            convert_null_like=convert_null_like,
            dataset_context=dataset_context,
        )

        # --------------------------------------------------------
        # Check pipeline status
        # --------------------------------------------------------

        if result.get("status") != "success":

            pipeline_error = result.get(
                "pipeline_error"
            )

            raise HTTPException(
                status_code=500,
                detail={
                    "message": "EDA pipeline failed.",
                    "error": pipeline_error,
                },
            )

        # --------------------------------------------------------
        # Return privacy-safe report information
        #
        # Do NOT return cleaned_dataframe.
        # --------------------------------------------------------

        return {
            "status": "success",
            "filename": file.filename,

            "ingestion": result.get(
                "ingestion_report"
            ),

            "structural": result.get(
                "structural_report"
            ),

            "raw_profile": result.get(
                "raw_profile_report"
            ),

            "preprocessing": result.get(
                "preprocessing_summary_report"
            ),

            "statistics": (
                result["statistical_profile"].model_dump()
                if result.get("statistical_profile")
                else None
            ),

            "visualization_recommendations": (
                result[
                    "visualization_recommendations"
                ].model_dump()
                if result.get(
                    "visualization_recommendations"
                )
                else None
            ),

            "visualization_evidence": (
                result[
                    "visualization_evidence"
                ].model_dump()
                if result.get(
                    "visualization_evidence"
                )
                else None
            ),

            "visualization_validation": (
                result[
                    "llm_visualization_validation"
                ].model_dump()
                if result.get(
                    "llm_visualization_validation"
                )
                else None
            ),

            "eda_report": result.get(
                "eda_report_evidence"
            ),

            "final_eda_report": (
                result["final_eda_report"].model_dump()
                if result.get("final_eda_report")
                else None
            ),

            "llm_warnings": result.get("llm_warnings", []),
        }

    except HTTPException:
        raise

    except Exception as error:
        raise HTTPException(
            status_code=500,
            detail={
                "message": "Failed to analyze the uploaded dataset.",
                "type": type(error).__name__,
                "error": str(error),
            },
        )

    finally:

        # --------------------------------------------------------
        # Delete temporary uploaded file
        # --------------------------------------------------------

        if temporary_path is not None:

            try:
                temporary_path.unlink(
                    missing_ok=True
                )
            except Exception:
                pass


@app.post("/export-cleaned")
def export_cleaned(
    file: UploadFile = File(...),
    date_dayfirst: Annotated[Optional[bool], Query()] = None,
    case_strategy: Annotated[str, Query(pattern="^(lower|upper|title)$")] = "lower",
    data_loss_threshold: Annotated[float, Query(ge=0.0, le=1.0)] = 0.30,
    sheet_name: Annotated[str, Query()] = "0",
    has_header: Annotated[Optional[bool], Query()] = None,
    delimiter: Annotated[Optional[str], Query()] = None,
    convert_null_like: Annotated[bool, Query()] = False,
):
    """Run deterministic preprocessing locally and stream the cleaned CSV."""

    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename was provided.")

    file_extension = Path(file.filename).suffix.lower()
    if file_extension.lstrip(".") not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=(
                "Unsupported file format. "
                "Supported formats are CSV, TSV, XLS, XLSX, XLSM, JSON, and JSONL."
            ),
        )

    file.file.seek(0)
    raw_bytes = file.file.read()
    buffer = io.BytesIO(raw_bytes)
    buffer.name = file.filename
    parsed_sheet = _parse_sheet_name(sheet_name)
    parsed_delimiter = _normalize_delimiter(delimiter)

    try:
        df, report = load_file(
            buffer,
            date_dayfirst=date_dayfirst,
            sheet_name=parsed_sheet,
            header_override=has_header,
            delimiter_override=parsed_delimiter,
            convert_null_like=convert_null_like,
        )
        if df is None or report.get("status") != "success":
            errors = report.get("errors") or [{"message": "Failed to load file."}]
            raise ValueError(errors[0].get("message", "Failed to load file."))
        plan = PreprocessingPlan.model_validate(report["preprocessing_plan"])
        cleaned_df, _ = execute_preprocessing_plan(
            df,
            plan,
            data_loss_threshold=data_loss_threshold,
            case_strategy=case_strategy,
            date_dayfirst=date_dayfirst,
        )
        csv_bytes = cleaned_df.to_csv(index=False).encode("utf-8")
    except Exception as error:
        raise HTTPException(
            status_code=400,
            detail={"message": "Failed to export cleaned dataset.", "error": str(error)},
        )

    download_name = f"{Path(file.filename).stem}_cleaned.csv"
    return Response(
        content=csv_bytes,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{download_name}"'},
    )

