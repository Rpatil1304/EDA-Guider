from io import BytesIO

import pandas as pd

from app.ingestion.loader import load_file
from app.profiling.raw_profiler import profile_raw_dataframe
from app.ingestion.structural import validate_structure


def test_load_csv_and_validate_structure():
    file_input = BytesIO(b"value,value,city\n1,2,Paris\n")
    file_input.name = "sample.csv"

    df, report = load_file(file_input)

    assert report["status"] == "success"
    assert report["delimiter"] == ","
    assert report["structural"]["duplicate_columns"] == ["value"]
    assert report["raw_profile"]["columns"][0]["name"] == "value"
    assert report["raw_profile"]["columns"][1]["name"] == "value"
    assert report["raw_profile"]["null_summary"]["total_missing_count"] == 0
    assert "preprocessing_plan" in report
    assert list(df.columns) == ["value", "value_2", "city"]
    assert df.iloc[0].to_dict() == {
        "value": 1,
        "value_2": 2,
        "city": "Paris",
    }


def test_load_excel():
    file_input = BytesIO()
    pd.DataFrame({"product": ["A"], "sales": [100]}).to_excel(
        file_input,
        index=False,
        engine="openpyxl",
    )
    file_input.name = "sample.xlsx"

    df, report = load_file(file_input)

    assert report["status"] == "success"
    assert report["file_type"] == "xlsx"
    assert df.to_dict("records") == [{"product": "A", "sales": 100}]


def test_structural_validation_reports_fatal_empty_dataframe():
    df, report = validate_structure(pd.DataFrame())

    assert df is None
    assert report["status"] == "error"
    assert report["fatal"] is True
    assert report["errors"][0]["type"] == "EmptyStructureError"


def test_structural_validation_warns_for_single_row_and_column():
    df, report = validate_structure(pd.DataFrame({"only": [1]}))

    assert df is not None
    assert report["status"] == "success"
    assert len(report["warnings"]) == 2


def test_raw_profile_reports_metrics_warnings_and_does_not_mutate():
    raw = pd.DataFrame(
        {
            "identifier": range(10),
            "constant": ["x"] * 10,
            "missing": [None] * 6 + ["ok"] * 4,
        }
    )
    original = raw.copy(deep=True)

    report = profile_raw_dataframe(raw)

    assert report["profile_type"] == "raw"
    assert report["row_count"] == 10
    assert report["columns"][0]["dtype"] == "int64"
    assert report["columns"][2]["null_percentage"] == 60.0
    assert report["null_summary"]["actual_null_count"] == 6
    assert report["null_summary"]["total_missing_percentage"] == 20.0
    assert report["columns"][0]["unique_count"] == 10
    assert report["columns"][0]["sample_values"] == [0, 1, 2, 3, 4]
    assert any(item["type"] == "high_cardinality" for item in report["warnings"])
    assert any(item["type"] == "constant_column" for item in report["warnings"])
    assert raw.equals(original)


def test_raw_profile_rolls_up_empty_whitespace_and_null_like_values():
    raw = pd.DataFrame(
        {
            "notes": ["", "  ", "NA", "ok"],
            "other": [None, "missing", "n/a", "fine"],
        }
    )
    original = raw.copy(deep=True)

    report = profile_raw_dataframe(raw)
    summary = report["null_summary"]

    assert summary["empty_string_count"] == 2
    assert summary["whitespace_only_count"] == 1
    assert summary["null_like_breakdown"]["na"] == 1
    assert summary["null_like_breakdown"]["missing"] == 1
    assert summary["null_like_breakdown"]["n/a"] == 1
    assert summary["columns_with_empty_strings"] == ["notes"]
    assert summary["columns_with_whitespace_only_values"] == ["notes"]
    assert raw.equals(original)


def test_preprocessing_plan_uses_raw_profile_evidence():
    raw = pd.DataFrame(
        {
            "customer_id": ["C001", "C002", "C003"],
            "age": [25, 30, 35],
            "active": ["yes", "no", "yes"],
            "notes": [" hello ", "NA", ""],
        }
    )
    from app.preprocessing.raw_rule_engine import (
        generate_preprocessing_plan_from_raw_profile,
    )

    profile = profile_raw_dataframe(raw)
    plan = generate_preprocessing_plan_from_raw_profile(raw, profile)

    actions = {(action.action, action.columns[0]) for action in plan.actions}
    assert ("preserve_identifier", "customer_id") in actions
    assert ("strip_whitespace", "notes") in actions
    assert ("replace_null_like", "notes") not in actions
    assert ("replace_empty_strings", "notes") not in actions
    assert ("convert_to_boolean", "active") in actions
    assert all(0 <= action.confidence <= 1 for action in plan.actions)


def test_grouped_numeric_values_are_profiled_as_numeric():
    from app.profiling.parsing import parse_numeric_value

    assert parse_numeric_value("1,610") == 1610
    assert parse_numeric_value("89,17,000") == 8917000
    assert parse_numeric_value("1,2,3") is None


def test_exported_index_column_is_reported_for_review():
    file_input = BytesIO(b",name\n0,A\n1,B\n")
    file_input.name = "indexed.csv"

    df, report = load_file(file_input)

    assert df is not None
    assert report["structural"]["index_like_columns"] == [""]
    assert any("Index-like columns" in warning for warning in report["structural"]["warnings"])


def test_zero_byte_file_is_rejected_before_parsing():
    file_input = BytesIO(b"")
    file_input.name = "empty.csv"

    df, report = load_file(file_input)

    assert df is None
    assert report["file_size_bytes"] == 0
    assert "zero bytes" in report["errors"][0]["message"]


def test_tsv_uses_tab_delimiter():
    file_input = BytesIO(b"name\tamount\nA\t10\nB\t20\n")
    file_input.name = "sample.tsv"

    df, report = load_file(file_input)

    assert report["status"] == "success"
    assert report["delimiter"] == "\t"
    assert df.to_dict("records") == [
        {"name": "A", "amount": 10},
        {"name": "B", "amount": 20},
    ]


def test_profile_reports_outliers_skewness_and_semantic_confidence():
    report = profile_raw_dataframe(
        pd.DataFrame({"amount": [1, 2, 3, 100], "status": ["yes", "no", "yes", "no"]})
    )

    amount = report["columns"][0]
    assert amount["semantic_type"] == "numeric"
    assert amount["classification_confidence"] == 1.0
    assert amount["outlier_count"] == 1
    assert amount["skewness"] > 1


def test_parseability_metrics_drive_one_semantic_conversion_type():
    raw = pd.DataFrame(
        {
            "amount": ["10", "20", "30", "40"],
            "date": ["2025-01-01", "2025-02-01", "2025-03-01", "2025-04-01"],
            "active": ["yes", "no", "true", "false"],
        }
    )
    report = profile_raw_dataframe(raw)
    profiles = {column["name"]: column for column in report["columns"]}

    assert profiles["amount"]["numeric_like_percentage"] == 100.0
    assert profiles["date"]["datetime_like_percentage"] == 100.0
    assert profiles["active"]["boolean_like_percentage"] == 100.0

    from app.preprocessing.raw_rule_engine import generate_preprocessing_plan_from_raw_profile

    plan = generate_preprocessing_plan_from_raw_profile(raw, report)
    conversions = {
        action.columns[0]: action.action
        for action in plan.actions
        if action.action.startswith("convert_to_")
    }
    assert conversions == {
        "amount": "convert_to_numeric",
        "date": "convert_to_datetime",
        "active": "convert_to_boolean",
    }


def test_semantic_classifier_covers_categorical_identifier_text_and_unresolved():
    raw = pd.DataFrame(
        {
            "category": ["A", "B"] * 5,
            "customer_id": [f"C{index:03d}" for index in range(10)],
            "description": [
                "short", "a longer note", "third text", "another description",
                "fifth value", "sixth longer value", "seventh", "eighth note",
                "ninth description", "tenth text",
            ],
            "misc": ["aa", "bb", "cc", "dd", "ee", "ff", "gg", "hh", "ii", "jj"],
        }
    )

    report = profile_raw_dataframe(raw)
    profiles = {column["name"]: column for column in report["columns"]}

    assert profiles["category"]["semantic_type"] == "categorical"
    assert profiles["customer_id"]["semantic_type"] == "identifier"
    assert profiles["description"]["semantic_type"] == "free_text"
    assert profiles["misc"]["semantic_type"] == "unresolved"
    assert all(0.0 <= profile["classification_confidence"] <= 1.0 for profile in profiles.values())

    from app.preprocessing.raw_rule_engine import generate_preprocessing_plan_from_raw_profile

    plan = generate_preprocessing_plan_from_raw_profile(raw, report)
    actions = {(action.action, action.columns[0]) for action in plan.actions}
    assert ("preserve_identifier", "customer_id") in actions
    assert ("preserve_free_text", "description") in actions
    assert ("review_semantic_type", "misc") in actions


def test_mixed_date_and_unit_formats_are_flagged_for_review():
    raw = pd.DataFrame(
        {
            "event_date": ["2025-01-01", "01/02/2025", "2025-03-01"],
            "weight": ["10 kg", "20 lbs", "30 kg"],
        }
    )

    report = profile_raw_dataframe(raw)
    profiles = {column["name"]: column for column in report["columns"]}

    assert profiles["event_date"]["mixed_format_warning"] is True
    assert profiles["weight"]["mixed_format_warning"] is True

    from app.preprocessing.raw_rule_engine import generate_preprocessing_plan_from_raw_profile

    plan = generate_preprocessing_plan_from_raw_profile(raw, report)
    review_columns = {
        action.columns[0]
        for action in plan.actions
        if action.action == "review_mixed_format"
    }
    assert review_columns == {"event_date", "weight"}


def test_colliding_normalized_headers_record_actual_unique_names():
    file_input = BytesIO(b"First Name,First-Name\nAlice,Bob\n")
    file_input.name = "headers.csv"

    df, report = load_file(file_input)

    assert report["status"] == "success"
    assert list(df.columns) == ["first_name", "first_name_2"]
    assert report["structural"]["normalized_columns"] == [
        {"original": "First Name", "new": "first_name"},
        {"original": "First-Name", "new": "first_name_2"},
    ]
    assert [col["normalized_name"] for col in report["raw_profile"]["columns"]] == [
        "first_name",
        "first_name_2",
    ]


def test_sniff_csv_handles_multibyte_utf8_across_sample_boundary():
    prefix = b"text,num\n" + (b"a" * (1024 * 1024 - 10))
    # 4-byte emoji placed right across the 1 MiB boundary
    payload = prefix + "🚀".encode("utf-8") + b",1\n"
    file_input = BytesIO(payload)
    file_input.name = "utf8_boundary.csv"

    df, report = load_file(file_input)

    assert report["status"] == "success", report["errors"]
    assert len(df) == 1
    assert df.iloc[0]["num"] == 1


def test_load_json_and_jsonl_datasets():
    json_input = BytesIO(b'[{"city": "Paris", "pop": 2}, {"city": "Lyon", "pop": 1}]')
    json_input.name = "cities.json"
    df_json, report_json = load_file(json_input)

    assert report_json["status"] == "success"
    assert report_json["file_type"] == "json"
    assert df_json.to_dict("records") == [
        {"city": "Paris", "pop": 2},
        {"city": "Lyon", "pop": 1},
    ]

    jsonl_input = BytesIO(b'{"city": "Berlin", "pop": 3}\n{"city": "Munich", "pop": 1}\n')
    jsonl_input.name = "cities.jsonl"
    df_jsonl, report_jsonl = load_file(jsonl_input)

    assert report_jsonl["status"] == "success"
    assert report_jsonl["file_type"] == "jsonl"
    assert len(df_jsonl) == 2


def test_load_excel_selects_requested_sheet_and_records_skipped():
    excel_buffer = BytesIO()
    with pd.ExcelWriter(excel_buffer, engine="openpyxl") as writer:
        pd.DataFrame({"a": [1]}).to_excel(writer, sheet_name="Summary", index=False)
        pd.DataFrame({"b": [2]}).to_excel(writer, sheet_name="Details", index=False)
    excel_buffer.seek(0)
    excel_buffer.name = "multi.xlsx"

    df, report = load_file(excel_buffer, sheet_name="Details")

    assert report["status"] == "success"
    assert report["selected_worksheet"] == "Details"
    assert report["worksheet_names"] == ["Summary", "Details"]
    assert report["skipped_worksheets"] == ["Summary"]
    assert df.to_dict("records") == [{"b": 2}]


def test_raw_profiler_ignores_null_like_markers_for_semantic_typing_and_parses_scientific():
    from app.profiling.parsing import parse_numeric_value

    assert parse_numeric_value("1.5e3") == 1500
    assert parse_numeric_value("-2.5E-2") == -0.025
    assert parse_numeric_value("1e500") is None

    raw = pd.DataFrame(
        {
            "age": ["25", "NA", "", "30", "missing", "35", "40", "1000"],
            "sci": ["1e2", "2e2", "3e2", "4e2", "5e2", "6e2", "7e2", "100"],
            "ts": [
                "2025-01-01T10:00:00Z",
                "2025-01-02T11:00:00Z",
                "2025-01-03",
                "2025-01-04",
                "NA",
                "2025-01-06",
                "2025-01-07",
                "2025-01-08",
            ],
            "city": ["Paris", "Paris", "London", "London", "Berlin", "Madrid", "Paris", "London"],
            "flag": ["yes", "no", "NA", "", "yes", "no", "yes", "no"],
        }
    )

    report = profile_raw_dataframe(raw)
    profiles = {col["name"]: col for col in report["columns"]}

    assert profiles["age"]["semantic_type"] == "numeric"
    assert profiles["age"]["numeric_like_percentage"] == 100.0
    assert profiles["age"]["outlier_count"] == 1
    assert profiles["age"]["outlier_values"] == [1000.0]

    assert profiles["sci"]["semantic_type"] == "numeric"
    assert profiles["sci"]["mixed_format_warning"] is False

    assert profiles["ts"]["semantic_type"] == "datetime"
    assert profiles["ts"]["mixed_format_warning"] is False

    assert profiles["city"]["semantic_type"] == "categorical"
    assert profiles["flag"]["semantic_type"] == "boolean"
    assert profiles["flag"]["boolean_like_percentage"] == 100.0


def test_header_detection_preserves_real_headers_with_variable_text_and_missing_numerics():
    csv_bytes = (
        b"Index,Organization Id,Name,Website,Country,Description,Founded,Industry,Number of employees\n"
        b"1,ORG001,Alpha Corp,https://alpha.example,Finland,Short note,1998,Software,120\n"
        b"2,ORG002,Beta LLC,https://beta.example,Germany,Much longer multi word description here,NA,Plastics,1500\n"
        b"3,ORG003,Gamma Inc,https://gamma.example,India,Mid description,2012,Finance,NA\n"
    )
    file_input = BytesIO(csv_bytes)
    file_input.name = "organizations.csv"

    df, report = load_file(file_input)

    assert report["status"] == "success"
    assert report["header_present"] is True
    assert list(df.columns) == [
        "index",
        "organization_id",
        "name",
        "website",
        "country",
        "description",
        "founded",
        "industry",
        "number_of_employees",
    ]
    assert report["raw_profile"]["columns"][7]["name"] == "Industry"


def test_header_detection_handles_genuinely_headerless_csv():
    file_input = BytesIO(b"1,Alice,25\n2,Bob,30\n3,Charlie,35\n")
    file_input.name = "no_header.csv"

    df, report = load_file(file_input)

    assert report["status"] == "success"
    assert report["header_present"] is False
    assert list(df.columns) == ["column_1", "column_2", "column_3"]
    assert len(df) == 3


def test_loader_honors_delimiter_header_and_convert_null_like_options():
    file_input = BytesIO(b"a;b\n1;NA\n2;\n")
    file_input.name = "custom.csv"

    df, report = load_file(
        file_input,
        header_override=True,
        delimiter_override=";",
        convert_null_like=True,
    )

    assert report["status"] == "success"
    assert report["delimiter"] == ";"
    assert report["header_present"] is True
    actions = {(a["action"], a["columns"][0]) for a in report["preprocessing_plan"]["actions"]}
    assert ("replace_null_like", "b") in actions
    assert ("replace_empty_strings", "b") in actions
