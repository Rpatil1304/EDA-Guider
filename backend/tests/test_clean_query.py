from io import BytesIO

import pandas as pd
import pytest
from starlette.datastructures import UploadFile

from app.clean_query.code_generator import _parse_code_response
from app.clean_query.dataset_loader import load_clean_dataset
from app.clean_query.executor import CodeSecurityError, _execute_code_once, validate_code_ast
from app.clean_query.router import get_clean_metadata, query_clean_dataset_endpoint


def test_clean_executor_blocks_dunder_escapes_and_pandas_io():
    with pytest.raises(CodeSecurityError):
        validate_code_ast("x = ().__class__.__bases__[0].__subclasses__()")

    with pytest.raises(CodeSecurityError):
        validate_code_ast("pd.read_csv('secret.csv')")

    with pytest.raises(CodeSecurityError):
        validate_code_ast("df.to_csv('leak.csv')")

    with pytest.raises(CodeSecurityError):
        validate_code_ast("getattr(df, '__dict__')")


def test_clean_executor_enforces_timeout():
    df = pd.DataFrame({"a": [1, 2, 3]})
    with pytest.raises(TimeoutError):
        _execute_code_once("while True:\n    pass", df, timeout_seconds=0.3)


def test_clean_loader_sniffs_semicolon_csv_and_loads_json():
    semicolon_df = load_clean_dataset(b"city;pop\nParis;2\nLyon;1\n", filename="cities.csv")
    assert list(semicolon_df.columns) == ["city", "pop"]
    assert semicolon_df["pop"].tolist() == [2, 1]

    json_df = load_clean_dataset(
        b'[{"city": "Berlin", "pop": 3}]',
        filename="cities.json",
    )
    assert json_df.to_dict("records") == [{"city": "Berlin", "pop": 3}]


def test_parse_code_response_handles_fenced_json_and_invalid_shape():
    parsed = _parse_code_response(
        '```json\n{"intent": "calculation", "chart_type": "none", "explanation": "ok", "code": "```python\\noutput_result = 42\\n```"}\n```',
        "fallback",
    )
    assert parsed["code"] == "output_result = 42"

    with pytest.raises(ValueError):
        _parse_code_response('{"intent": "calculation", "code": ""}', "fallback")


def test_clean_router_caches_dataset_by_id(monkeypatch):
    import app.clean_query.service as service_mod

    monkeypatch.setattr(
        service_mod,
        "generate_python_code",
        lambda user_query, metadata, model_name=None: {
            "intent": "calculation",
            "chart_type": "none",
            "explanation": "mean",
            "code": "output_result = df['amount'].mean()",
        },
    )
    monkeypatch.setattr(
        service_mod,
        "generate_natural_language_answer",
        lambda user_query, execution_result, metadata=None, model_name=None: (
            f"Mean is {execution_result['result_string']}"
        ),
    )

    upload = UploadFile(filename="data.csv", file=BytesIO(b"name,amount\nA,10\nB,20\n"))
    meta_resp = get_clean_metadata(file=upload)
    assert meta_resp["status"] == "success"
    dataset_id = meta_resp["dataset_id"]
    assert dataset_id

    query_resp = query_clean_dataset_endpoint(
        file=None,
        query="What is the average amount?",
        dataset_id=dataset_id,
    )
    assert query_resp["status"] == "success"
    assert query_resp["result_data"] == 15.0
