from pathlib import Path
from tempfile import TemporaryDirectory

import duckdb

from extract import BRONZE, PARQUET_DIR, extract_csv
from transform import create_sessions_view

GOLD = PARQUET_DIR / "gold.parquet"


def build_layers():
    PARQUET_DIR.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=PARQUET_DIR) as temporary:
        staging = Path(temporary)
        bronze = staging / BRONZE.name
        silver = staging / "silver.parquet"
        gold = staging / "gold.parquet"
        with duckdb.connect() as connection:
            extract_csv(connection, bronze)
            create_sessions_view(connection, bronze)
            connection.execute("COPY clean_sessions TO ? (FORMAT PARQUET)", [str(silver)])
            connection.read_parquet(str(silver)).create_view("silver_sessions")
            connection.execute(
                """
                CREATE TEMP TABLE gold_sessions AS
                SELECT
                    session_date,
                    device_type,
                    browser,
                    COUNT(*) AS sessions,
                    COUNT(*) FILTER (WHERE session_purchase_made) AS purchases,
                    SUM(session_duration_minutes) AS duration_sum,
                    COUNT(session_duration_minutes) AS duration_count,
                    SUM(quality_score) AS quality_sum,
                    COUNT(quality_score) AS quality_count
                FROM silver_sessions
                GROUP BY session_date, device_type, browser
                """,
            )
            connection.execute("COPY gold_sessions TO ? (FORMAT PARQUET)", [str(gold)])
        for layer in (bronze, silver, gold):
            layer.replace(PARQUET_DIR / layer.name)
            print(f"Wrote parquets/{layer.name}")


if __name__ == "__main__":
    build_layers()
