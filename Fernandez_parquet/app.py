from html import escape
from math import ceil
from pathlib import Path

import duckdb
import streamlit as st

from build_layers import GOLD
from dashboard_settings import ALL_DEVICES, CHART_CONFIG, SECTION_COLUMNS, TRAFFIC_COLOR


def show_device_comparison(devices):
    rows = []
    for row in devices:
        rate = row["Purchase rate (%)"]
        rows.append(f"""
            <tr>
              <th scope="row">{escape(row["Device"].capitalize())}</th>
              <td>{row["Sessions"]:,}</td>
              <td>{row["Sessions with purchase"]:,}</td>
              <td class="device-rate">
                <strong>{rate:.1f}%</strong>
              </td>
            </tr>
        """)

    st.html(f"""
          <section class="device-comparison" aria-labelledby="device-comparison-title">
            <h2 class="dashboard-section-title chart-title" id="device-comparison-title">Purchase rate by device</h2>
            <table aria-labelledby="device-comparison-title">
              <thead>
                <tr>
                  <th scope="col">Device</th>
                  <th scope="col">Sessions</th>
                  <th scope="col">Sessions with a purchase</th>
                  <th scope="col">Purchase rate</th>
                </tr>
              </thead>
              <tbody>{"".join(rows)}</tbody>
            </table>
          </section>
    """)


def show_dashboard(connection):
    connection.read_parquet(str(GOLD)).create_view("gold_sessions")
    first_day, last_day = connection.execute(
        "SELECT MIN(session_date), MAX(session_date) FROM gold_sessions"
    ).fetchone()
    if first_day is None:
        st.info("The dataset has no dated sessions.")
        return

    st.html(f"""
        <header class="sessions-masthead">
          <h1>Website sessions</h1>
          <p>Filter visits by date and device to see how traffic changes and how often a session includes a purchase.</p>
          <p>Dataset coverage: <time datetime="{first_day:%Y-%m-%d}">{first_day:%d %b %Y}</time>
             to <time datetime="{last_day:%Y-%m-%d}">{last_day:%d %b %Y}</time></p>
        </header>
    """)

    devices = connection.execute(
        "SELECT DISTINCT device_type FROM gold_sessions ORDER BY device_type"
    ).fetchall()
    date_filter, device_filter = st.columns([2, 1])
    date_range = date_filter.date_input(
        "Session dates", (first_day, last_day), min_value=first_day, max_value=last_day
    )
    device = device_filter.selectbox(
        "Device", [ALL_DEVICES, *(device_type for (device_type,) in devices)]
    )
    if len(date_range) != 2:
        st.info("Select both a start date and an end date.")
        return

    start_day, end_day = date_range
    selected_device = None if device == ALL_DEVICES else device
    connection.execute(
        """
        CREATE TEMP TABLE filtered_sessions AS
        SELECT *
        FROM gold_sessions
        WHERE session_date BETWEEN ? AND ?
          AND device_type = COALESCE(?, device_type)
        """,
        [start_day, end_day, selected_device],
    )

    count, purchases, purchase_rate, duration, quality = connection.execute(
        """
        SELECT
            COALESCE(SUM(sessions), 0),
            SUM(purchases),
            100.0 * SUM(purchases) / NULLIF(SUM(sessions), 0),
            SUM(duration_sum) / NULLIF(SUM(duration_count), 0),
            SUM(quality_sum) / NULLIF(SUM(quality_count), 0)
        FROM filtered_sessions
        """
    ).fetchone()
    if not count:
        st.info("No sessions match these filters. Try a wider date range or choose All devices.")
        return

    device_summary = connection.execute(
        """
        SELECT
            device_type AS Device,
            CAST(SUM(sessions) AS BIGINT) AS Sessions,
            CAST(SUM(purchases) AS BIGINT) AS "Sessions with purchase",
            ROUND(100.0 * SUM(purchases) / SUM(sessions), 1) AS "Purchase rate (%)",
            ROUND(SUM(duration_sum) / NULLIF(SUM(duration_count), 0), 1) AS "Avg. duration (min)"
        FROM filtered_sessions
        GROUP BY device_type
        ORDER BY "Purchase rate (%)" DESC, Sessions DESC, Device
        """
    ).to_arrow_table()
    device_rows = device_summary.to_pylist()
    st.html(f"""
        <dl class="session-summary" aria-label="Sessions in the selected filters">
          <div><dt>Sessions</dt><dd>{count:,}</dd></div>
          <div><dt>Sessions with a purchase</dt><dd>{purchases:,}</dd></div>
          <div><dt>Purchase rate</dt><dd>{purchase_rate:.1f}%</dd></div>
        </dl>
    """)
    if len(device_rows) > 1:
        leader, runner_up = device_rows[:2]
        if leader["Purchase rate (%)"] > runner_up["Purchase rate (%)"]:
            st.write(
                f'{leader["Device"].capitalize()} led on purchase rate at '
                f'{leader["Purchase rate (%)"]:.1f}% '
                f'({leader["Sessions with purchase"]:,} of {leader["Sessions"]:,} sessions).'
            )

    daily_sessions = connection.execute(
        """
        WITH daily AS (
            SELECT session_date, CAST(SUM(sessions) AS BIGINT) AS sessions
            FROM filtered_sessions
            GROUP BY session_date
        ), calendar AS (
            SELECT CAST(day AS DATE) AS day, COALESCE(daily.sessions, 0) AS sessions
            FROM generate_series(CAST(? AS DATE), CAST(? AS DATE), INTERVAL 1 DAY) AS dates(day)
            LEFT JOIN daily ON daily.session_date = dates.day
        )
        SELECT CAST(day AS VARCHAR) AS day, sessions,
            ROUND(AVG(sessions) OVER (ORDER BY day ROWS BETWEEN 6 PRECEDING AND CURRENT ROW), 1)
                AS rolling_average
        FROM calendar
        ORDER BY day
        """,
        [start_day, end_day],
    ).to_arrow_table()
    browser_sessions = connection.execute(
        """
        SELECT browser, CAST(SUM(sessions) AS BIGINT) AS sessions
        FROM filtered_sessions
        GROUP BY browser
        ORDER BY sessions DESC, browser
        """
    ).to_arrow_table()

    if len(device_rows) > 1:
        comparison, trend = st.columns(SECTION_COLUMNS, gap="medium")
        with comparison:
            show_device_comparison(device_rows)
    else:
        trend = st.container()
    with trend:
        st.html('<h2 class="dashboard-section-title chart-title">Daily sessions</h2>')
        st.caption("Dashed gray shows daily sessions. Solid blue shows the average over the last seven days, starting at the selected date.")
        days = daily_sessions["day"].to_pylist()
        tooltip = [
            {"field": "day", "type": "nominal", "title": "Date"},
            {"field": "sessions", "type": "quantitative", "title": "Daily sessions"},
            {"field": "rolling_average", "type": "quantitative", "title": "7-day average", "format": ".1f"},
        ]
        st.vega_lite_chart(
            daily_sessions,
            {
                "config": CHART_CONFIG,
                "height": 215,
                "encoding": {
                    "x": {
                        "field": "day", "type": "ordinal", "title": "Date",
                        "axis": {"values": days[::ceil(len(days) / 5)], "labelAngle": 0,
                                 "labelExpr": "utcFormat(toDate(datum.value), '%b %d')"},
                    },
                    "tooltip": tooltip,
                },
                "layer": [
                    {
                        "mark": {"type": "line", "color": "#65758b", "strokeWidth": 1,
                                 "strokeDash": [4, 3], "point": len(days) == 1},
                        "encoding": {"y": {"field": "sessions", "type": "quantitative", "title": "Sessions"}},
                    },
                    {
                        "mark": {"type": "line", "color": TRAFFIC_COLOR, "strokeWidth": 2,
                                 "point": len(days) == 1},
                        "encoding": {"y": {"field": "rolling_average", "type": "quantitative", "title": "Sessions"}},
                    },
                    {"mark": {"type": "rect", "opacity": 0}},
                ],
            },
        )

    engagement, browsers = st.columns(SECTION_COLUMNS, gap="medium")
    with engagement:
        st.html('<h2 class="dashboard-section-title chart-title">Session engagement</h2>')
        st.metric("Avg. duration", f"{duration:.1f} min" if duration is not None else "—")
        st.metric("Avg. quality score", f"{quality:.2f}" if quality is not None else "—")
        st.caption("Missing quality scores are filled with the dataset average before filtering.")
    with browsers:
        st.html('<h2 class="dashboard-section-title chart-title">Sessions by browser</h2>')
        st.vega_lite_chart(
            browser_sessions,
            {
                "config": CHART_CONFIG,
                "height": 240,
                "encoding": {
                    "x": {"field": "sessions", "type": "quantitative", "title": "Sessions",
                          "axis": {"tickCount": 4, "tickMinStep": 1},
                          "scale": {"domain": [0, ceil(browser_sessions["sessions"][0].as_py() * 1.2)]}},
                    "y": {"field": "browser", "type": "nominal", "sort": "-x", "title": None},
                },
                "layer": [
                    {"mark": {"type": "bar", "color": TRAFFIC_COLOR, "cornerRadiusEnd": 3,
                              "height": 23, "tooltip": True}},
                    {"mark": {"type": "text", "align": "left", "dx": 5, "color": "#17263b"},
                     "encoding": {"text": {"field": "sessions", "type": "quantitative", "format": ",d"}}},
                ],
            },
        )

    with st.expander("View chart data and device details"):
        st.markdown("**Device details**")
        st.dataframe(device_summary, hide_index=True, width="stretch")
        st.markdown("**Daily sessions**")
        st.dataframe(
            daily_sessions.rename_columns(["Date", "Sessions", "Rolling average"]),
            hide_index=True,
        )
        st.markdown("**Sessions by browser**")
        st.dataframe(browser_sessions.rename_columns(["Browser", "Sessions"]), hide_index=True)


st.set_page_config(page_title="Website Sessions", layout="wide")
st.html(Path(__file__).with_name("dashboard.css"))

if not GOLD.is_file():
    st.error('Gold data is missing. Run `python build_layers.py` from the project root.')
    st.stop()

with duckdb.connect() as connection:
    show_dashboard(connection)
