import pandas as pd
import streamlit as st


# ============================================================
# MAIN REPORT
# ============================================================


def display_report(result):
    """Display the complete evidence-backed EDA report."""

    st.markdown(
        """
        <style>
        .stApp {
            background: #f7fafc;
        }
        .block-container {
            max-width: 1450px;
            padding-top: 2rem;
            padding-bottom: 4rem;
        }
        .report-hero {
            background: linear-gradient(135deg, #e0f2fe 0%, #f0fdf4 100%);
            border: 1px solid #bae6fd;
            border-radius: 20px;
            padding: 2rem 2.25rem;
            margin-bottom: 1.5rem;
        }
        .report-hero h1 {
            color: #0f172a;
            font-size: 2.25rem;
            margin: 0 0 .35rem 0;
        }
        .report-hero p {
            color: #475569;
            font-size: 1rem;
            margin: 0;
        }
        .section-card {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 16px;
            padding: 1.35rem 1.5rem;
            margin: 1rem 0;
            box-shadow: 0 4px 14px rgba(15, 23, 42, .04);
        }
        .section-card h2 {
            color: #0f766e;
            margin-top: 0;
        }
        .small-label {
            color: #64748b;
            font-size: .78rem;
            font-weight: 700;
            letter-spacing: .04em;
            text-transform: uppercase;
        }
        .small-value {
            color: #0f172a;
            font-size: 1.35rem;
            font-weight: 700;
        }
        .step-card {
            background: #f8fafc;
            border-left: 4px solid #14b8a6;
            border-radius: 10px;
            margin: .55rem 0;
            padding: .8rem 1rem;
        }
        .recommendation-card {
            background: #eff6ff;
            border: 1px solid #bfdbfe;
            border-radius: 12px;
            margin: .65rem 0;
            padding: 1rem 1.1rem;
        }
        .recommendation-card strong {
            color: #1d4ed8;
        }
        </style>
        <div class="report-header">
            <div class="report-hero">
                <h1>EDA Report</h1>
                <p>Clear, evidence-based exploration of your dataset</p>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    display_final_report(result)


# ============================================================
# FINAL REPORT
# ============================================================


def display_final_report(result):
    """Display both LLM narrative insights and deterministic pipeline evidence."""

    final_report = _as_dict(result.get("final_eda_report"))
    ingestion = _as_dict(result.get("ingestion"))
    structural = _as_dict(result.get("structural"))
    raw_profile = _as_dict(result.get("raw_profile"))
    preprocessing_report = _as_dict(result.get("preprocessing"))
    preprocessing_summary = _as_dict(preprocessing_report.get("summary"))
    cleaned_profile = _as_dict(preprocessing_report.get("cleaned_profile"))
    stats_payload = _as_dict(result.get("statistics"))

    llm_raw = _as_dict(final_report.get("raw_dataset"))
    llm_preprocessing = _as_dict(final_report.get("preprocessing"))
    llm_cleaned = (
        _as_dict(final_report.get("cleaned_dataset"))
        or _as_dict(final_report.get("cleaned_data"))
    )
    llm_stats = _as_dict(final_report.get("statistical_information"))
    llm_viz = _as_dict(final_report.get("visualization_recommendations"))

    # ------------------------------------------------------------
    # Section 1: Raw Dataset Information
    # ------------------------------------------------------------
    _report_section_title("1", "Raw Dataset Information")
    if llm_raw.get("overview"):
        st.write(llm_raw["overview"])

    raw_rows = raw_profile.get("row_count", llm_raw.get("row_count", 0))
    raw_cols_count = raw_profile.get("column_count", llm_raw.get("column_count", 0))
    raw_null_summary = _as_dict(raw_profile.get("null_summary"))
    raw_missing_count = raw_null_summary.get(
        "total_missing_count",
        raw_null_summary.get("total_missing", 0),
    )
    raw_missing_pct = raw_null_summary.get("total_missing_percentage", 0.0)

    _metric_row([
        ("Rows", raw_rows),
        ("Columns", raw_cols_count),
        ("Total Missing (Null + Markers)", raw_missing_count),
        ("Missing %", _format_percentage(raw_missing_pct)),
    ])

    raw_columns = raw_profile.get("columns") or _typed_columns(llm_raw)
    if raw_columns:
        st.dataframe(
            _column_table(raw_columns, total_rows=raw_rows),
            use_container_width=True,
            hide_index=True,
        )

    if raw_null_summary:
        with st.expander("Ingestion & Missingness Details"):
            st.write(
                f"**File:** {ingestion.get('file_name', '-')} "
                f"({str(ingestion.get('file_type', '-')).upper()}, "
                f"encoding: {ingestion.get('encoding', '-')}, "
                f"delimiter: {repr(ingestion.get('delimiter')) if ingestion.get('delimiter') else 'N/A'})"
            )
            if ingestion.get("selected_worksheet"):
                st.write(
                    f"**Worksheet:** {ingestion['selected_worksheet']} "
                    f"(skipped: {ingestion.get('skipped_worksheets') or 'None'})"
                )
            st.write(
                f"**Actual Nulls:** {raw_null_summary.get('actual_null_count', 0):,} · "
                f"**Null-like Text Markers:** {raw_null_summary.get('null_like_count', 0):,} · "
                f"**Empty Strings:** {raw_null_summary.get('empty_string_count', 0):,} · "
                f"**Whitespace-only:** {raw_null_summary.get('whitespace_only_count', 0):,}"
            )
            breakdown = {
                k: v
                for k, v in _as_dict(raw_null_summary.get("null_like_breakdown")).items()
                if v
            }
            if breakdown:
                st.write(f"**Marker Breakdown:** {breakdown}")

    all_raw_warnings = (
        list(ingestion.get("warnings") or [])
        + list(structural.get("warnings") or [])
        + list(raw_profile.get("warnings") or [])
        + list(llm_raw.get("warnings") or [])
    )
    _render_warnings(all_raw_warnings)

    # ------------------------------------------------------------
    # Section 2: Preprocessing Steps
    # ------------------------------------------------------------
    _report_section_title("2", "Preprocessing Steps")
    if isinstance(llm_preprocessing.get("summary"), str) and llm_preprocessing["summary"]:
        st.write(llm_preprocessing["summary"])

    rows_before = preprocessing_summary.get(
        "raw_row_count", llm_preprocessing.get("rows_before", raw_rows)
    )
    rows_after = preprocessing_summary.get(
        "cleaned_row_count", llm_preprocessing.get("rows_after", raw_rows)
    )
    cols_before = preprocessing_summary.get(
        "raw_column_count", llm_preprocessing.get("columns_before", raw_cols_count)
    )
    cols_after = preprocessing_summary.get(
        "cleaned_column_count", llm_preprocessing.get("columns_after", raw_cols_count)
    )

    _metric_row([
        ("Rows Before", rows_before),
        ("Rows After", rows_after),
        ("Columns Before", cols_before),
        ("Columns After", cols_after),
    ])

    execution_log = preprocessing_report.get("execution_log") or []
    steps = execution_log or llm_preprocessing.get("steps") or []
    if steps:
        for index, step in enumerate(steps, start=1):
            if isinstance(step, dict):
                action = step.get("action") or step.get("operation") or "Preprocessing action"
                cols = step.get("columns") or []
                col_prefix = f"[{', '.join(map(str, cols))}] " if cols else ""
                detail = step.get("reason") or step.get("message") or step.get("description") or ""
                status = str(step.get("status", "completed")).replace("_", " ").title()
                title_text = f"{index}. {action} {col_prefix}".strip()
            else:
                title_text, detail, status = f"{index}. {step}", "", "Completed"
            st.markdown(
                f'<div class="step-card"><b>{title_text}</b>'
                f'<br><span class="small-label">{status}</span>'
                f'{"<br>" + detail if detail else ""}</div>',
                unsafe_allow_html=True,
            )
    else:
        st.info("No preprocessing steps were recorded.")

    # ------------------------------------------------------------
    # Section 3: Cleaned Dataset Information
    # ------------------------------------------------------------
    _report_section_title("3", "Cleaned Dataset Information")
    if llm_cleaned.get("overview"):
        st.write(llm_cleaned["overview"])

    cleaned_rows = cleaned_profile.get("row_count", llm_cleaned.get("row_count", rows_after))
    cleaned_cols_count = cleaned_profile.get("column_count", llm_cleaned.get("column_count", cols_after))
    cleaned_null_summary = _as_dict(cleaned_profile.get("null_summary"))
    cleaned_missing_count = cleaned_null_summary.get("total_missing_count", 0)
    eligible_cols = _as_dict(preprocessing_report.get("downstream_handoff")).get(
        "eligible_columns", llm_cleaned.get("retained_columns", [])
    )

    _metric_row([
        ("Rows", cleaned_rows),
        ("Columns", cleaned_cols_count),
        ("Total Missing", cleaned_missing_count),
        ("Eligible for Analysis", len(eligible_cols)),
    ])

    excluded = preprocessing_report.get("excluded_columns") or llm_cleaned.get("excluded_columns") or []
    if excluded:
        st.info(f"{len(excluded)} column(s) excluded from downstream statistics/charts: {_join_excluded(excluded)}")

    cleaned_columns = cleaned_profile.get("columns") or []
    if cleaned_columns:
        st.dataframe(
            _column_table(cleaned_columns, total_rows=cleaned_rows),
            use_container_width=True,
            hide_index=True,
        )

    for label, values in [
        ("Unresolved columns", preprocessing_report.get("unresolved_columns")),
        ("Columns needing review", preprocessing_report.get("needs_review_columns")),
    ]:
        if values:
            st.warning(f"{label}: {_join_items(values)}")

    # ------------------------------------------------------------
    # Section 4: Statistical Information
    # ------------------------------------------------------------
    _report_section_title("4", "Statistical Information")
    if llm_stats.get("overview"):
        st.write(llm_stats["overview"])
    key_findings = llm_stats.get("key_findings") or []
    if key_findings:
        st.markdown("**Key Findings**")
        for finding in key_findings:
            st.markdown(f"- {finding}")

    if stats_payload:
        _render_statistics(stats_payload)
    elif not llm_stats:
        st.info("No statistical metrics were produced.")

    # ------------------------------------------------------------
    # Section 5: Visualization Recommendations
    # ------------------------------------------------------------
    _report_section_title("5", "Visualization Recommendations")
    if llm_viz.get("overview"):
        st.write(llm_viz["overview"])

    validated = _as_dict(result.get("visualization_validation")).get("validations") or []
    selected_validated = [
        {
            "chart_type": item.get("final_chart_type") or item.get("original_chart_type"),
            "columns": item.get("final_columns") or item.get("original_columns") or [],
            "reason": item.get("reason", ""),
            "confidence": item.get("confidence"),
            "priority": item.get("decision", "accepted"),
        }
        for item in validated
        if isinstance(item, dict) and item.get("decision") in {"accepted", "modified"}
    ]

    rule_recs = _as_dict(result.get("visualization_recommendations")).get("recommendations") or []
    recommendations = selected_validated or rule_recs

    if recommendations:
        for index, item in enumerate(recommendations, start=1):
            chart = _format_chart_name(item.get("chart_type") or item.get("type"))
            columns = _join_items(item.get("columns") or [])
            reason = item.get("reason") or "Useful for exploring the selected variables."
            priority = str(item.get("priority", "medium")).title()
            confidence = item.get("confidence")
            confidence_text = (
                f" · Confidence: {_format_percentage(float(confidence) * 100)}"
                if confidence is not None
                else ""
            )
            body = f"<b>{index}. {chart}</b> · {priority}{confidence_text}<br>"
            body += f"<span>Columns: {columns or 'Selected dataset variables'}</span><br>{reason}"
            st.markdown(f'<div class="recommendation-card">{body}</div>', unsafe_allow_html=True)
    elif llm_viz.get("recommendations"):
        for index, item in enumerate(llm_viz["recommendations"], start=1):
            chart = _format_chart_name(item.get("chart_type"))
            details = "; ".join(item.get("visualizations") or [])
            st.markdown(
                f'<div class="recommendation-card"><b>{index}. {chart}</b><br>{details}</div>',
                unsafe_allow_html=True,
            )
    else:
        st.info("No visualization recommendations were produced.")


# ============================================================
# FINAL REPORT DISPLAY HELPERS
# ============================================================


def _as_dict(value):
    """Return ``value`` if it is a dict, otherwise an empty dict."""
    return value if isinstance(value, dict) else {}


def _typed_columns(report):
    """Build a readable column table from the compact final-report schema."""
    columns = []
    for field, inferred_type in [
        ("numeric_columns", "numeric"),
        ("categorical_columns", "categorical"),
        ("datetime_columns", "datetime"),
        ("boolean_columns", "boolean"),
    ]:
        for name in report.get(field) or []:
            columns.append({
                "name": name,
                "semantic_type": inferred_type,
            })
    return columns


def _report_section_title(number, title):
    st.markdown(
        f'<div class="section-card"><h2>{number}. {title}</h2></div>',
        unsafe_allow_html=True,
    )


def _metric_row(metrics):
    columns = st.columns(len(metrics))
    for container, (label, value) in zip(columns, metrics):
        with container:
            display_value = value if isinstance(value, str) else _format_number(value)
            st.markdown(
                f'<div class="small-label">{label}</div>'
                f'<div class="small-value">{display_value}</div>',
                unsafe_allow_html=True,
            )


def _join_items(values):
    names = []
    for value in values or []:
        if isinstance(value, dict):
            names.append(
                str(value.get("column") or value.get("name") or value.get("action") or value)
            )
        else:
            names.append(str(value))
    return ", ".join(names) if names else "-"


def _join_excluded(values):
    parts = []
    for value in values or []:
        if isinstance(value, dict):
            col = value.get("column", "?")
            reasons = "; ".join(value.get("reasons") or [])
            parts.append(f"{col} ({reasons})" if reasons else str(col))
        else:
            parts.append(str(value))
    return ", ".join(parts) if parts else "-"


def _column_table(columns, total_rows=0):
    rows = []
    for column in columns:
        if not isinstance(column, dict):
            continue
        null_count = column.get("null_count", column.get("missing_count"))
        non_null = column.get("non_null_count", column.get("count"))
        if non_null is None and null_count is not None and total_rows:
            non_null = max(0, int(total_rows) - int(null_count))
        rows.append({
            "Column": column.get("normalized_name") or column.get("name") or column.get("column") or "-",
            "Data type": column.get("dtype") or column.get("inferred_type") or column.get("semantic_type") or "-",
            "Semantic type": column.get("semantic_type") or column.get("inferred_type") or "-",
            "Non-null": non_null if non_null is not None else "-",
            "Actual Nulls": null_count if null_count is not None else "-",
            "Null-like": column.get("null_like_count", "-"),
            "Unique": column.get("unique_count", "-"),
        })
    return pd.DataFrame(rows)


def _render_warnings(warnings):
    seen = set()
    for warning in warnings:
        text = str(warning.get("message", warning) if isinstance(warning, dict) else warning)
        if text and text not in seen:
            seen.add(text)
            st.warning(text)


def _render_statistics(statistics):
    sections = [
        ("Numeric variables", statistics.get("numeric_statistics") or statistics.get("numeric_columns") or {},
         ["mean", "median", "std", "minimum", "maximum", "outlier_count"]),
        ("Categorical variables", statistics.get("categorical_statistics") or statistics.get("categorical_columns") or {},
         ["unique_count", "top", "top_frequency", "top_percentage"]),
        ("Datetime variables", statistics.get("datetime_statistics") or statistics.get("datetime_columns") or {},
         ["minimum", "maximum", "unique_count", "duration_days"]),
        ("Boolean variables", statistics.get("boolean_statistics") or statistics.get("boolean_columns") or {},
         ["true_count", "false_count", "true_percentage", "false_percentage"]),
    ]
    labels = {
        "mean": "Mean", "median": "Median", "std": "Std. Dev.",
        "minimum": "Minimum", "maximum": "Maximum", "outlier_count": "Outliers",
        "unique_count": "Unique", "top": "Most frequent", "top_frequency": "Frequency",
        "top_percentage": "Top %", "duration_days": "Duration (days)",
        "true_count": "True", "false_count": "False",
        "true_percentage": "True %", "false_percentage": "False %",
    }
    for title, values, fields in sections:
        if not values:
            continue
        st.markdown(f"**{title}**")
        rows = []
        for name, item in values.items() if isinstance(values, dict) else []:
            if not isinstance(item, dict):
                continue
            row = {"Column": name}
            for field in fields:
                if field in item:
                    value = item[field]
                    row[labels[field]] = (
                        _format_percentage(value) if "percentage" in field else _format_number(value)
                    )
            rows.append(row)
        if rows:
            st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    correlation = statistics.get("correlation_matrix") or {}
    if correlation:
        with st.expander("View correlation matrix"):
            st.dataframe(pd.DataFrame(correlation), use_container_width=True)


# ============================================================
# HELPER FUNCTIONS
# ============================================================


def _format_number(value):
    """Format numeric values for display."""

    if value is None:
        return "-"

    if isinstance(value, (int, float)):
        if isinstance(value, float):
            return f"{value:,.2f}"
        return f"{value:,}"

    return str(value)


def _format_percentage(value):
    """Format percentage values."""

    if value is None:
        return "-"

    try:
        return f"{float(value):.2f}%"
    except (TypeError, ValueError):
        return str(value)


def _format_chart_name(chart_type):
    """Convert technical chart names into human-readable names."""

    if not chart_type:
        return "Visualization"

    mapping = {
        "histogram": "Histogram",
        "box_plot": "Box Plot",
        "bar_chart": "Bar Chart",
        "pie_chart": "Pie Chart",
        "pie_donut_chart": "Pie / Donut Chart",
        "scatter_plot": "Scatter Plot",
        "line_chart": "Line Chart",
        "grouped_bar_chart": "Grouped Bar Chart",
        "stacked_bar_chart": "Stacked Bar Chart",
        "100_percent_stacked_bar_chart": "100% Stacked Bar Chart",
        "heatmap": "Correlation Heatmap",
        "correlation_heatmap": "Correlation Heatmap",
        "missingness_bar_chart": "Missingness Bar Chart",
        "missingness_heatmap": "Missingness Heatmap",
        "violin_plot": "Violin Plot",
        "qq_plot": "Q-Q Plot",
        "pair_plot": "Pair Plot",
    }

    return mapping.get(
        chart_type,
        str(chart_type).replace("_", " ").title(),
    )
