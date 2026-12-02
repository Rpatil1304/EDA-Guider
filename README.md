# EDA-Guider

AI-Driven Exploratory Data Analysis and Decision-Support System

EDA-Guider is an exploratory data analysis (EDA) platform for tabular datasets (CSV, TSV, XLS, XLSX, XLSM). It combines deterministic data profiling and transformation rules with Google Gemini to generate structured analysis reports and provide interactive natural language querying.

Original raw data is never modified. Raw data rows are not sent to external LLMs; only aggregate metadata, schema details, and summary statistics are processed for report and query generation.

---

## Modes of Operation

### 1. RAW Dataset Mode (Automated EDA)
Designed for uncleaned datasets.
- **Profiling:** Detects data types, corrupt headers, null-like tokens (`NA`, `NULL`, `None`, empty strings), formatted numbers, dates, and outliers.
- **Rule-Based Preprocessing:** Deterministically normalizes missing tokens and data types on an isolated internal copy. Source data remains untouched.
- **Audit Logging:** Records every transformation step with confidence scores and before-and-after missing rates.
- **Statistical Analysis:** Computes summary metrics, distributions, IQR outlier thresholds, skewness, kurtosis, and correlation matrices.
- **Two-Stage Gemini Reporting:**
  - Prunes candidate charts to remove redundant visualizations.
  - Generates a structured executive EDA report covering raw data summary, preprocessing steps, cleaned data profile, statistics, and visualization insights.

### 2. Clean Dataset Mode (Interactive Q&A and Visualizer)
Designed for clean, ready-to-analyze datasets.
- **Natural Language Queries:** Query the dataset in plain English.
- **Sandboxed Code Generation:** Generates Pandas and Plotly code to compute answers and interactive charts.
- **AST Security Sandbox:** Validates generated code using Python Abstract Syntax Trees (AST) against an approved module list (`pandas`, `numpy`, `plotly`, `math`, `datetime`, `re`) and blocks hazardous built-ins (`open`, `eval`, `exec`).
- **Self-Healing Execution:** Captures execution errors and tracebacks, automatically retrying code generation up to two times.

---

## System Architecture

```text
                           User Dataset
                 (CSV / TSV / XLS / XLSX / XLSM)
                                |
        +-----------------------+-----------------------+
        |                                               |
        v                                               v
[ RAW Dataset Mode ]                           [ Clean Dataset Mode ]
Ingestion & Type Inference                     Metadata & Schema Extraction
        |                                               |
Deterministic Preprocessing (Deep Copy)         Natural Language User Query
        |                                               |
Audit Trail & Statistical Analysis              LLM Code Generation (Pandas/Plotly)
        |                                               |
Candidate Visualization Engine                  AST Code Validation & Security Check
        |                                               |
Two-Stage Gemini Pipeline                       Sandboxed Execution & Auto-Retry
  1. Chart Pruning                                      |
  2. Executive Report Generation                Synthesized Response & Plotly Chart
        |                                               |
        +-----------------------+-----------------------+
                                |
                                v
                        Streamlit Frontend
```

---

## Project Structure

```text
EDA-Guider/
├── backend/
│   ├── app/
│   │   ├── clean_query/      # Clean dataset Q&A and visualization engine
│   │   ├── execution/        # Safe transformation execution
│   │   ├── ingestion/        # File validation and loaders
│   │   ├── langchain/        # Two-stage Gemini LLM pipelines and prompts
│   │   ├── orchestration/    # End-to-end pipeline coordination
│   │   ├── preprocessing/    # Transformation rules
│   │   ├── profiling/        # Type inference and data profiling
│   │   ├── statistics/       # Descriptive and bivariate statistics
│   │   ├── visualization/    # Chart recommendation engine
│   │   ├── config.py         # App configuration
│   │   ├── llm_client.py     # Gemini client interface
│   │   └── main.py           # FastAPI entry point
│   └── requirements.txt      # Backend dependencies
├── frontend/
│   ├── components/           # Streamlit view components
│   ├── api.py                # Backend API client
│   ├── app.py                # Streamlit application entry point
│   └── config.py             # Frontend configuration
├── docker-compose.yml        # Docker composition file
├── Dockerfile                # Backend container definition
└── README.md
```


## Security and Privacy

- **Data Privacy:** Raw data records are never passed to external LLM APIs. Only metadata schemas and computed aggregate statistics are shared.
- **Immutability:** Operations run on deep copies of the data, leaving user input files untouched.
- **Code Sandboxing:** All dynamically generated code passes through an AST parser before execution to prevent arbitrary code execution and restrict imports to an allowlist.

