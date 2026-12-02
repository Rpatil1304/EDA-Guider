# Test suite for agent module
import pandas as pd

from app.agent.agent import build_llm_evidence_input

def test_agent_analysis():
    """Test agent analysis"""
    pass

def test_decision_parser():
    """Test decision parsing"""
    pass


def test_llm_evidence_input_excludes_dataset_values_and_keeps_aggregates():
    result = {
        "status": "success",
        "ingestion_report": {"file_name": "sample.csv", "rows": 2},
        "structural_report": {"status": "success"},
        "raw_profile_report": {
            "columns": [{
                "name": "amount",
                "dtype": "str",
                "sample_values": ["secret-value"],
                "outlier_values": [999],
                "unique_count": 2,
            }]
        },
        "preprocessing_plan": {"actions": []},
        "execution_log": [],
        "preprocessing_summary_report": {
            "cleaned_profile": {"columns": [{"name": "amount", "dtype": "float64"}]},
            "downstream_handoff": {"eligible_columns": ["amount"]},
        },
        "raw_ydata_profile_report": {"status": "generated", "html": "private html"},
        "cleaned_ydata_profile_report": {"status": "generated"},
        "cleaned_dataframe": pd.DataFrame({"amount": [1, 2]}),
    }

    evidence = build_llm_evidence_input(result)
    serialized = str(evidence)

    assert evidence["privacy"]["raw_dataset_values_included"] is False
    assert evidence["raw_profile"]["columns"][0]["unique_count"] == 2
    assert "secret-value" not in serialized
    assert "private html" not in serialized
    assert "cleaned_dataframe" not in evidence
    assert "html" not in evidence["raw_ydata_report"]


def test_langchain_model_inputs_strip_sample_and_outlier_values():
    from app.langchain.model import (
        prepare_final_report_input,
        prepare_visualization_validation_input,
    )

    raw_profile = {
        "row_count": 2,
        "column_count": 1,
        "columns": [
            {
                "name": "income",
                "dtype": "float64",
                "sample_values": ["TOP_SECRET_ROW_1", "TOP_SECRET_ROW_2"],
                "outlier_values": [9999999],
                "unique_count": 2,
            }
        ],
        "null_summary": {"total_missing_count": 0},
    }
    summary_report = {
        "summary": {"raw_row_count": 2, "cleaned_row_count": 2},
        "execution_log": [],
        "columns": [
            {
                "column_before": "income",
                "column_after": "income",
                "before": {"sample_values": ["TOP_SECRET_ROW_1"], "outlier_values": [9999999]},
                "after": {"sample_values": ["TOP_SECRET_ROW_1"], "outlier_values": [9999999]},
            }
        ],
        "cleaned_profile": {
            "row_count": 2,
            "column_count": 1,
            "columns": [
                {
                    "name": "income",
                    "sample_values": ["TOP_SECRET_ROW_1"],
                    "outlier_values": [9999999],
                }
            ],
        },
        "excluded_columns": [],
        "unresolved_columns": [],
        "needs_review_columns": [],
        "downstream_handoff": {"eligible_columns": ["income"]},
    }

    val_input = prepare_visualization_validation_input(
        raw_profile, summary_report, {"n_rows": 2, "n_cols": 1}, []
    )
    report_input = prepare_final_report_input(
        {
            "raw_profile_report": raw_profile,
            "preprocessing_summary_report": summary_report,
            "statistical_profile": {"n_rows": 2, "n_cols": 1},
        }
    )

    for payload in (val_input, report_input):
        serialized = str(payload)
        assert "TOP_SECRET_ROW_1" not in serialized
        assert "9999999" not in serialized
        assert "sample_values" not in serialized
        assert "outlier_values" not in serialized


def test_orchestration_pipeline_skips_ydata_and_debug_disk_writes_when_disabled(
    tmp_path, monkeypatch
):
    from io import BytesIO
    from starlette.datastructures import UploadFile
    import app.orchestration.pipeline as orch_pipeline
    import app.main as main_module

    monkeypatch.setattr(
        orch_pipeline,
        "validate_visualization_recommendations",
        lambda **kwargs: orch_pipeline.fallback_visualization_validation(
            kwargs["visualization_recommendations"]
        ),
    )
    monkeypatch.setattr(
        orch_pipeline,
        "generate_final_report",
        lambda _result: (_ for _ in ()).throw(RuntimeError("mock offline")),
    )

    csv_path = tmp_path / "sample.csv"
    csv_path.write_text("name,amount\nA,10\nB,20\n", encoding="utf-8")

    result = orch_pipeline.run_preprocessing_pipeline(
        csv_path,
        generate_ydata_reports=False,
        save_debug_csv=False,
    )

    assert result["status"] == "success"
    assert result["raw_ydata_profile_report"]["status"] == "skipped"
    assert result["cleaned_ydata_profile_report"]["status"] == "skipped"
    assert result["llm_warnings"]
    assert not (tmp_path / "sample_raw_profiling_report.html").exists()
    assert not (tmp_path / "sample_cleaned_profiling_report.html").exists()

    upload = UploadFile(filename="sample.csv", file=BytesIO(b"name,amount\nA,10\nB,20\n"))
    body = main_module.analyze(file=upload)
    assert body["status"] == "success"
    assert body["structural"]["status"] == "success"
    assert "llm_warnings" in body

    export_upload = UploadFile(filename="sample.csv", file=BytesIO(b"name,amount\n A ,10\nB,20\n"))
    export_resp = main_module.export_cleaned(file=export_upload)
    assert export_resp.status_code == 200
    assert "A,10" in export_resp.body.decode("utf-8")

    # Verify new options pass cleanly through /analyze and /export-cleaned
    ctx_upload = UploadFile(filename="ctx.csv", file=BytesIO(b"city;notes\nParis;NA\nLyon;\n"))
    ctx_body = main_module.analyze(
        file=ctx_upload,
        has_header=True,
        delimiter="semicolon",
        convert_null_like=True,
        dataset_context="European cities sample",
    )
    assert ctx_body["status"] == "success"
    assert ctx_body["preprocessing"]["cleaned_profile"]["null_summary"]["actual_null_count"] == 2
