import pandas as pd
import pytest

from app.preprocessing.preprocessor import execute_preprocessing_plan
from app.preprocessing.raw_rule_engine import generate_preprocessing_plan
from app.preprocessing.summary import build_preprocessing_summary_report
from app.profiling.raw_profiler import profile_raw_dataframe
from app.statistics.statistical_profiler import build_statistical_profile
from app.visualization.recommender import generate_visualization_recommendations


def test_statistical_profile_handles_sampling_boolean_nulls_and_constant_correlation():
    df = pd.DataFrame(
        {
            "num_a": [1, 2, 3, 4, 5, 6],
            "num_b": [2, 4, 6, 8, 10, 12],
            "const_num": [5, 5, 5, 5, 5, 5],
            "flag": ["yes", "no", "NA", "", "yes", "no"],
            "dt": [
                "2025-01-01",
                "2025-01-02T12:00:00Z",
                "2025-01-03",
                "2025-01-04",
                "2025-01-05",
                "2025-01-06",
            ],
        }
    )
    summary = {
        "cleaned_profile": {
            "columns": [
                {"name": "num_a", "semantic_type": "numeric"},
                {"name": "num_b", "semantic_type": "numeric"},
                {"name": "const_num", "semantic_type": "numeric"},
                {"name": "flag", "semantic_type": "boolean"},
                {"name": "dt", "semantic_type": "datetime"},
            ]
        },
        "downstream_handoff": {
            "eligible_columns": ["num_a", "num_b", "const_num", "flag", "dt"],
            "sampling": {"applied": True, "max_rows": 4},
        },
    }

    stats = build_statistical_profile(df, summary)

    assert stats.n_rows == 4
    assert (
        stats.boolean_columns["flag"].true_percentage
        + stats.boolean_columns["flag"].false_percentage
        == pytest.approx(100.0)
    )
    assert "const_num" not in stats.correlation_matrix
    assert set(stats.correlation_matrix.keys()) == {"num_a", "num_b"}
    assert stats.datetime_columns["dt"].count == 4


def test_visualization_recommendations_use_standardized_names_and_caps():
    raw = pd.DataFrame(
        {
            **{f"n{i}": list(range(10)) for i in range(8)},
            "const_n": [1] * 10,
            "cat": ["A", "B", "A", "B", "C", "A", "B", "C", "A", "B"],
            "active": ["yes", "no"] * 5,
        }
    )
    raw_profile = profile_raw_dataframe(raw)
    plan = generate_preprocessing_plan(raw, raw_profile)
    cleaned, log = execute_preprocessing_plan(raw, plan)
    summary = build_preprocessing_summary_report(raw_profile, cleaned, log)
    stats = build_statistical_profile(cleaned, summary)

    recs = generate_visualization_recommendations(stats)
    chart_types = {rec.chart_type for rec in recs.recommendations}

    assert "pie_donut_chart" not in chart_types
    assert "correlation_heatmap" not in chart_types
    assert "pie_chart" in chart_types
    assert "heatmap" in chart_types
    assert any(rec.chart_type == "bar_chart" and rec.columns == ["active"] for rec in recs.recommendations)
    assert not any("const_n" in rec.columns for rec in recs.recommendations)
    scatter_recs = [rec for rec in recs.recommendations if rec.chart_type == "scatter_plot"]
    assert len(scatter_recs) <= 15
