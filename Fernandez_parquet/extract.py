from pathlib import Path

import duckdb

DATA_DIR = Path(__file__).resolve().parent
CSV_FILE = DATA_DIR / "website_sessions.csv"
PARQUET_DIR = DATA_DIR / "parquets"
BRONZE = PARQUET_DIR / "bronze.parquet"


def extract_csv(connection, destination):
    connection.execute(
        """
        CREATE TEMP TABLE website_sessions AS
        SELECT *
        FROM read_csv_auto(?, dateformat = '%m/%d/%Y',
            types = {'session_date': 'DATE'})
        """,
        [str(CSV_FILE)],
    )
    connection.execute(
        "COPY website_sessions TO ? (FORMAT PARQUET)",
        [str(destination)],
    )


if __name__ == "__main__":
    PARQUET_DIR.mkdir(exist_ok=True)
    with duckdb.connect() as connection:
        extract_csv(connection, BRONZE)
    print(f"Wrote {BRONZE.relative_to(DATA_DIR).as_posix()}")
