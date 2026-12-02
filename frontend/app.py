import json
from pathlib import Path

import streamlit as st

from api import analyze_dataset, export_cleaned_dataset
from components.report import display_report
from components.clean_section import display_clean_section


st.set_page_config(
    page_title="EDA-Guider",
    page_icon="📊",
    layout="wide",
)

st.title("EDA-Guider")

# Initialize UI mode in session state
if "app_mode" not in st.session_state:
    st.session_state["app_mode"] = "RAW"

# 2 Selection Buttons on UI: "RAW" and "Clean"
st.write("Select the workflow for your dataset:")
col1, col2 = st.columns(2)

with col1:
    raw_active = st.session_state["app_mode"] == "RAW"
    if st.button(
        "📁 RAW Dataset (Automated EDA)",
        use_container_width=True,
        type="primary" if raw_active else "secondary",
        key="btn_mode_raw",
    ):
        st.session_state["app_mode"] = "RAW"
        st.rerun()

with col2:
    clean_active = st.session_state["app_mode"] == "Clean"
    if st.button(
        "🧹 Clean Dataset (AI Q&A & Visualizer)",
        use_container_width=True,
        type="primary" if clean_active else "secondary",
        key="btn_mode_clean",
    ):
        st.session_state["app_mode"] = "Clean"
        st.rerun()

st.markdown("---")

# ============================================================
# Mode 1: RAW Dataset (Existing EDA Pipeline)
# ============================================================
if st.session_state["app_mode"] == "RAW":
    st.subheader("📁 RAW Dataset: Automated EDA Report")
    st.write(
        "Upload your raw dataset to profile it, generate rule-based preprocessing plans, "
        "and produce comprehensive EDA reports."
    )

    uploaded_file = st.file_uploader(
        "Upload your raw dataset",
        type=[
            "csv",
            "tsv",
            "xlsx",
            "xls",
            "xlsm",
            "json",
            "jsonl",
            "ndjson",
        ],
        key="raw_dataset_uploader",
    )

    if "raw_eda_result" not in st.session_state:
        st.session_state["raw_eda_result"] = None
    if "raw_cleaned_csv" not in st.session_state:
        st.session_state["raw_cleaned_csv"] = None
    if "raw_file_id" not in st.session_state:
        st.session_state["raw_file_id"] = None

    if uploaded_file is not None:
        file_id = f"{uploaded_file.name}_{uploaded_file.size}"
        if st.session_state.get("raw_file_id") != file_id:
            st.session_state["raw_eda_result"] = None
            st.session_state["raw_cleaned_csv"] = None
            st.session_state["raw_file_id"] = file_id

        st.success(f"File selected: {uploaded_file.name}")

        with st.expander("⚙️ Preprocessing Options (Optional)", expanded=False):
            opt_c1, opt_c2, opt_c3, opt_c4 = st.columns(4)
            with opt_c1:
                date_policy = st.selectbox(
                    "Numeric date format",
                    options=["Auto (review ambiguous)", "Day-first (DD/MM/YYYY)", "Month-first (MM/DD/YYYY)"],
                    key="raw_date_policy",
                )
            with opt_c2:
                case_strategy = st.selectbox(
                    "Categorical case",
                    options=["lower", "upper", "title"],
                    key="raw_case_strategy",
                )
            with opt_c3:
                data_loss_threshold = st.slider(
                    "Max conversion loss %",
                    min_value=0,
                    max_value=50,
                    value=30,
                    key="raw_loss_pct",
                ) / 100.0
            with opt_c4:
                sheet_name = st.text_input(
                    "Excel sheet (index or name)",
                    value="0",
                    key="raw_sheet_name",
                ).strip() or "0"

            opt_r2_c1, opt_r2_c2, opt_r2_c3 = st.columns([1, 1, 2])
            with opt_r2_c1:
                header_choice = st.selectbox(
                    "First row is header",
                    options=["Auto", "Yes", "No"],
                    key="raw_header_choice",
                )
            with opt_r2_c2:
                delimiter_choice = st.selectbox(
                    "CSV delimiter",
                    options=["Auto", "Comma (,)", "Semicolon (;)", "Tab (\\t)", "Pipe (|)"],
                    key="raw_delimiter_choice",
                )
            with opt_r2_c3:
                dataset_context = st.text_input(
                    "Dataset context / analysis goal (optional)",
                    placeholder="e.g., E-commerce orders; focus on delivery delays & revenue",
                    max_chars=300,
                    key="raw_dataset_context",
                )
            convert_null_like = st.checkbox(
                "Convert null-like text markers ('NA', 'missing', '') to NaN in cleaned data",
                value=False,
                key="raw_convert_null_like",
            )

        date_dayfirst = (
            True if date_policy.startswith("Day-first")
            else False if date_policy.startswith("Month-first")
            else None
        )
        has_header = (
            True if header_choice == "Yes"
            else False if header_choice == "No"
            else None
        )
        delimiter_map = {
            "Auto": "auto",
            "Comma (,)": "comma",
            "Semicolon (;)": "semicolon",
            "Tab (\\t)": "tab",
            "Pipe (|)": "pipe",
        }
        delimiter = delimiter_map[delimiter_choice]

        if st.button(
            "Generate EDA Report",
            type="primary",
            key="btn_generate_raw_eda",
        ):
            with st.spinner("Analyzing your dataset and generating EDA report..."):
                try:
                    result = analyze_dataset(
                        uploaded_file,
                        date_dayfirst=date_dayfirst,
                        case_strategy=case_strategy,
                        data_loss_threshold=data_loss_threshold,
                        sheet_name=sheet_name,
                        has_header=has_header,
                        delimiter=delimiter,
                        convert_null_like=convert_null_like,
                        dataset_context=dataset_context,
                    )

                    if result.get("status") != "success":
                        st.error("EDA analysis failed.")
                    else:
                        st.session_state["raw_eda_result"] = result
                        st.session_state["raw_cleaned_csv"] = None

                except Exception as error:
                    st.error(f"Failed to analyze dataset: {error}")

        if st.session_state.get("raw_eda_result") is not None:
            result_data = st.session_state["raw_eda_result"]
            st.success("EDA report generated successfully.")
            for warning in result_data.get("llm_warnings") or []:
                st.warning(warning)

            dl_col1, dl_col2 = st.columns(2)
            with dl_col1:
                if st.button("Prepare Cleaned CSV Download", key="btn_prepare_cleaned_csv"):
                    try:
                        st.session_state["raw_cleaned_csv"] = export_cleaned_dataset(
                            uploaded_file,
                            date_dayfirst=date_dayfirst,
                            case_strategy=case_strategy,
                            data_loss_threshold=data_loss_threshold,
                            sheet_name=sheet_name,
                            has_header=has_header,
                            delimiter=delimiter,
                            convert_null_like=convert_null_like,
                        )
                    except Exception as export_err:
                        st.error(f"Failed to export cleaned CSV: {export_err}")
                if st.session_state.get("raw_cleaned_csv") is not None:
                    st.download_button(
                        label="⬇️ Download Cleaned CSV",
                        data=st.session_state["raw_cleaned_csv"],
                        file_name=f"{Path(uploaded_file.name).stem}_cleaned.csv",
                        mime="text/csv",
                        key="dl_cleaned_csv",
                    )
            with dl_col2:
                st.download_button(
                    label="⬇️ Download Full Report (JSON)",
                    data=json.dumps(result_data, indent=2, default=str),
                    file_name=f"{Path(uploaded_file.name).stem}_eda_report.json",
                    mime="application/json",
                    key="dl_report_json",
                )

            display_report(result_data)

# ============================================================
# Mode 2: Clean Dataset (AI Q&A & Visualization Assistant)
# ============================================================
else:
    display_clean_section()
