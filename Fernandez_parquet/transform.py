import duckdb

from extract import BRONZE


def create_sessions_view(connection, source=BRONZE):
    connection.read_parquet(str(source)).create_view("raw_sessions")
    connection.execute(
        """
        CREATE VIEW clean_sessions AS
        WITH unique_rows AS (
            SELECT DISTINCT *
            FROM raw_sessions
        )
        SELECT
            session_id,
            CAST(session_date AS DATE) AS session_date,
            COALESCE(NULLIF(TRIM(device_type), ''), 'Unknown') AS device_type,
            COALESCE(NULLIF(TRIM(SPLIT_PART(browser_os, '|', 1)), ''), 'Unknown') AS browser,
            COALESCE(NULLIF(TRIM(SPLIT_PART(browser_os, '|', 2)), ''), 'Unknown') AS operating_system,
            session_purchase_made,
            session_duration_minutes,
            COALESCE(session_quality_score, AVG(session_quality_score) OVER ()) AS quality_score
        FROM unique_rows
        """
    )


if __name__ == "__main__":
    with duckdb.connect() as connection:
        create_sessions_view(connection)
        connection.sql("SELECT * FROM clean_sessions ORDER BY session_id LIMIT 10").show()
