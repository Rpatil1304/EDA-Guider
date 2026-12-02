import os

BACKEND_URL = os.getenv("BACKEND_URL", "http://127.0.0.1:8000").rstrip("/")
ANALYZE_ENDPOINT = f"{BACKEND_URL}/analyze"
EXPORT_CLEANED_ENDPOINT = f"{BACKEND_URL}/export-cleaned"
CLEAN_METADATA_ENDPOINT = f"{BACKEND_URL}/clean/metadata"
CLEAN_QUERY_ENDPOINT = f"{BACKEND_URL}/clean/query"
