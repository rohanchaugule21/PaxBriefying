"""Daily passenger briefing: SQL Server -> deterministic report -> Teams webhook.

Required local configuration is described in SETUP.md. Never log connection
strings or webhook URLs; both may contain credentials.
"""

import configparser
import logging
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

# Use the Windows native certificate store so enterprise-approved root CAs are
# honored by this application. TLS certificate verification remains enabled.
import truststore

truststore.inject_into_ssl()

import pandas as pd
import pyodbc
import requests


BASE_DIR = Path(__file__).resolve().parent
CONFIG_FILE = BASE_DIR / "config.ini"
LOG_FILE = BASE_DIR / "pax_briefing.log"
MAX_MESSAGE_BYTES = 18_000

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
    handlers=[logging.FileHandler(LOG_FILE, encoding="utf-8"), logging.StreamHandler(sys.stdout)],
)
log = logging.getLogger(__name__)


def load_config() -> configparser.ConfigParser:
    if not CONFIG_FILE.exists():
        raise FileNotFoundError(f"Local config file not found: {CONFIG_FILE}")
    # Webhook URLs commonly contain percent-escaped query parameters (for
    # example %2F); ConfigParser interpolation would reject those by default.
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(CONFIG_FILE, encoding="utf-8")
    for section in ("database", "app"):
        if section not in cfg:
            raise KeyError(f"Missing [{section}] section in config.ini")
    return cfg


def _odbc_value(value: str) -> str:
    """Brace-quote an ODBC value, including any closing braces in the value."""
    return "{" + str(value).replace("}", "}}") + "}"


def fetch_pax_data(cfg: configparser.ConfigParser) -> pd.DataFrame:
    """Execute the stored procedure; date filtering is done after execution."""
    db = cfg["database"]
    customer_key = cfg["app"].getint("customer_key", fallback=1)
    conn_str = ";".join((
        "DRIVER={ODBC Driver 17 for SQL Server}",
        f"SERVER={_odbc_value(db['server'])}",
        f"DATABASE={_odbc_value(db['database'])}",
        f"UID={_odbc_value(db['username'])}",
        f"PWD={_odbc_value(db['password'])}",
        "TrustServerCertificate=yes",
    )) + ";"
    log.info("Connecting to SQL Server and executing dmo.PaxCount (CustomerKey=%d)", customer_key)
    with pyodbc.connect(conn_str, timeout=30) as conn:
        return pd.read_sql_query("EXEC dmo.PaxCount @CustomerKey = ?", conn, params=[customer_key])


def _clean_text(series: pd.Series) -> pd.Series:
    return series.fillna("Unknown").astype(str).str.strip().replace("", "Unknown")


def _flight_key(df: pd.DataFrame) -> pd.Series:
    # The procedure sample has one row per flight/type/hour. Collapse repeated
    # rows using the available flight identity fields for flight counts.
    columns = [c for c in ("Airport", "Carrier", "Flight", "FlightDate", "Destination") if c in df]
    if not columns:
        return pd.Series(range(len(df)), index=df.index).astype(str)
    return df[columns].fillna("Unknown").astype(str).agg("|".join, axis=1)


def prepare_day(df: pd.DataFrame, report_date: date) -> tuple[pd.DataFrame, list[str]]:
    required = {
        "Region", "Airport", "FlightDate", "event_Date", "Carrier", "Flight", "Destination",
        "PassengerType", "hour", "total_pax", "total_Boarding",
    }
    missing = sorted(required.difference(df.columns))
    if missing:
        raise ValueError("Stored procedure result is missing required columns: " + ", ".join(missing))

    # event_Date is CAST(MaxEventTime AS date) in dmo.PaxCount and matches the
    # operational day/hour when passengers were handled. FlightDate is the
    # scheduled flight date, which can differ from the event day.
    parsed_dates = pd.to_datetime(df["event_Date"], errors="coerce")
    dates = parsed_dates.dt.date
    day = df.loc[dates.eq(report_date)].copy()
    if day.empty:
        available_dates = dates.dropna()
        if available_dates.empty:
            coverage = "No valid event_Date values were returned."
        else:
            coverage = (
                f"Procedure event_Date coverage: {min(available_dates).isoformat()} through "
                f"{max(available_dates).isoformat()} across {len(df):,} returned rows."
            )
        flight_dates = pd.to_datetime(df["FlightDate"], errors="coerce").dt.date
        flight_date_count = int(flight_dates.eq(report_date).sum())
        flight_date_note = (
            f" FlightDate has {flight_date_count:,} row(s) for that date."
            if flight_date_count else ""
        )
        return day, [f"No procedure rows were returned for event_Date {report_date.isoformat()}. {coverage}{flight_date_note}"]

    notes: list[str] = []
    for column in ("Region", "Airport", "Carrier", "Flight", "Destination", "PassengerType"):
        day[column] = _clean_text(day[column])
    day["PassengerType"] = day["PassengerType"].str.upper()
    unexpected_types = sorted(set(day["PassengerType"]) - {"D", "I", "UNKNOWN"})
    if unexpected_types:
        notes.append("Unrecognized PassengerType values were kept as separate categories: " + ", ".join(unexpected_types))
    for column in ("total_pax", "total_Boarding", "hour"):
        day[column] = pd.to_numeric(day[column], errors="coerce")
    invalid_metric_rows = int(day[["total_pax", "total_Boarding"]].isna().any(axis=1).sum())
    if invalid_metric_rows:
        notes.append(f"{invalid_metric_rows} row(s) had missing/non-numeric passenger or boarding values; those values were treated as zero.")
    day[["total_pax", "total_Boarding"]] = day[["total_pax", "total_Boarding"]].fillna(0)
    invalid_hours = (
        day["hour"].isna()
        | ~day["hour"].between(0, 23)
        | day["hour"].mod(1).ne(0)
    )
    if invalid_hours.any():
        notes.append(f"{int(invalid_hours.sum())} row(s) had an invalid hour and are excluded from hourly profiles.")
    day["FlightKey"] = _flight_key(day)
    return day, notes


def _aggregate(day: pd.DataFrame, dimensions: list[str]) -> pd.DataFrame:
    result = day.groupby(dimensions, dropna=False).agg(
        Pax=("total_pax", "sum"),
        Boardings=("total_Boarding", "sum"),
        Flights=("FlightKey", "nunique"),
    ).reset_index()
    for column in ("Pax", "Boardings", "Flights"):
        result[column] = result[column].round().astype("int64")
    return result


def _share(part: int, total: int) -> str:
    return f"{part / total * 100:.1f}%" if total else "N/A"


def _fmt(value: object) -> str:
    try:
        return f"{int(round(float(value))):,}"
    except (TypeError, ValueError):
        return "0"


def _table(title: str, headers: list[str], rows: list[list[object]]) -> list[str]:
    lines = [title, " | ".join(headers)]
    lines.extend(" | ".join(str(value) for value in row) for row in rows)
    return lines


def _split_blocks(blocks: list[list[str]], byte_limit: int = MAX_MESSAGE_BYTES - 100) -> list[str]:
    """Pack complete report blocks into Teams-sized messages; never truncate."""
    messages: list[str] = []
    current: list[str] = []
    for block in blocks:
        text = "\n".join(block)
        if len(text.encode("utf-8")) > byte_limit:
            # A single table can be split safely by rows while repeating its header.
            if len(block) < 2:
                raise ValueError("A report section exceeds the Teams message limit and cannot be split safely.")
            heading, header, *rows = block
            page: list[str] = [heading, header]
            for row in rows:
                if len("\n".join(page + [row]).encode("utf-8")) > byte_limit:
                    if len(page) == 2:
                        raise ValueError("A single report row exceeds the Teams message limit.")
                    if current:
                        messages.append("\n".join(current))
                        current = []
                    messages.append("\n".join(page))
                    page = [heading + " (continued)", header]
                page.append(row)
            if current and len("\n".join(current + page).encode("utf-8")) <= byte_limit:
                current.extend(page)
            else:
                if current:
                    messages.append("\n".join(current))
                    current = []
                messages.append("\n".join(page))
            continue
        candidate = current + ([""] if current else []) + block
        if current and len("\n".join(candidate).encode("utf-8")) > byte_limit:
            messages.append("\n".join(current))
            current = block[:]
        else:
            current = candidate
    if current:
        messages.append("\n".join(current))

    total = len(messages)
    return [f"DAILY PAX BRIEFING — DETAIL {i} OF {total}\n\n{message}" for i, message in enumerate(messages, 1)]


def build_messages(raw: pd.DataFrame, report_date: date) -> list[str]:
    day, notes = prepare_day(raw, report_date)
    date_label = report_date.strftime("%d %B %Y")
    if day.empty:
        return [f"✈️ DAILY PAX BRIEFING — {date_label}\n\nNO DATA\n{notes[0]} No historical rows were substituted."]

    total_pax = int(day["total_pax"].sum())
    total_boardings = int(day["total_Boarding"].sum())
    airport = _aggregate(day, ["Airport"])
    carrier = _aggregate(day, ["Carrier"])
    region = _aggregate(day, ["Region"])
    route = _aggregate(day, ["Airport", "Destination"])
    airport_carrier = _aggregate(day, ["Airport", "Carrier"])
    pax_type = day.pivot_table(index="Airport", columns="PassengerType", values="total_pax", aggfunc="sum", fill_value=0)
    valid_hour = day["hour"].between(0, 23) & day["hour"].mod(1).eq(0)
    hourly_data = day.loc[valid_hour].copy()
    national_hourly = hourly_data.groupby("hour").agg(
        Pax=("total_pax", "sum"), Boardings=("total_Boarding", "sum"), Flights=("FlightKey", "nunique"),
    )
    for hour in range(24):
        if hour not in national_hourly.index:
            national_hourly.loc[hour] = [0, 0, 0]
    national_hourly = national_hourly.sort_index()
    peak_hour = int(national_hourly["Pax"].idxmax())
    peak_pax = int(national_hourly.loc[peak_hour, "Pax"])
    peak_boardings = int(national_hourly.loc[peak_hour, "Boardings"])
    total_flights = int(day["FlightKey"].nunique())
    airport_count = int(airport["Airport"].nunique())
    leading_airport = airport.sort_values(["Pax", "Airport"], ascending=[False, True]).iloc[0]
    leading_carrier = carrier.sort_values(["Pax", "Carrier"], ascending=[False, True]).iloc[0]
    leading_carrier_flights = int(day.loc[day["Carrier"].eq(leading_carrier["Carrier"]), "FlightKey"].nunique())

    overview = [
        f"✈️ DAILY PASSENGER BRIEFING — {date_label}",
        f"Generated: {datetime.now().astimezone().strftime('%Y-%m-%d %H:%M:%S %Z')}",
        "",
        "NATIONAL OVERVIEW",
        f"{airport_count} airports reported activity: {_fmt(total_pax)} passengers, {_fmt(total_boardings)} boardings, and {_fmt(total_flights)} flights.",
        f"Busiest hour: {peak_hour:02d}:00–{(peak_hour + 1) % 24:02d}:00 — {_fmt(peak_pax)} passengers and {_fmt(peak_boardings)} boardings.",
        f"Busiest airport: {leading_airport['Airport']} — {_fmt(leading_airport['Pax'])} passengers.",
        f"Leading carrier: {leading_carrier['Carrier']} — {_fmt(leading_carrier['Pax'])} passengers across {_fmt(leading_carrier_flights)} flights ({_share(int(leading_carrier['Pax']), total_pax)} of national passengers).",
        "",
        f"Rows included for report date: {_fmt(len(day))}.",
        "Airport rows include airports present in the procedure output. Airports with zero activity cannot be identified unless an airport reference list is supplied.",
        "Passenger/boarding totals are sums of the procedure result. Flight counts use distinct Airport + Carrier + Flight + FlightDate + Destination values.",
        "",
        "The following detail posts contain every airport, carrier, region, destination, and valid hour present in yesterday's result.",
    ]
    if "D" in pax_type.columns or "I" in pax_type.columns:
        dom = int(day.loc[day["PassengerType"].eq("D"), "total_pax"].sum())
        intl = int(day.loc[day["PassengerType"].eq("I"), "total_pax"].sum())
        other = total_pax - dom - intl
        overview.insert(5, f"Domestic: {_fmt(dom)} ({_share(dom, total_pax)}) | International: {_fmt(intl)} ({_share(intl, total_pax)})" + (f" | Other/unclassified: {_fmt(other)}" if other else ""))
    if notes:
        overview.extend(["", "DATA QUALITY NOTES", *[f"• {note}" for note in notes]])

    airports = airport.sort_values(["Pax", "Airport"], ascending=[False, True])
    airport_rows = []
    for _, row in airports.iterrows():
        code = row["Airport"]
        domestic = int(pax_type.loc[code].get("D", 0)) if code in pax_type.index else 0
        international = int(pax_type.loc[code].get("I", 0)) if code in pax_type.index else 0
        h = hourly_data.loc[hourly_data["Airport"].eq(code)].groupby("hour")["total_pax"].sum()
        peak = f"{int(h.idxmax()):02d}:00" if not h.empty else "N/A"
        airport_rows.append([code, _fmt(row["Pax"]), _fmt(row["Boardings"]), _fmt(row["Flights"]), _fmt(domestic), _fmt(international), _share(international, int(row["Pax"])), peak])

    carrier_rows = []
    for _, row in carrier.sort_values(["Pax", "Carrier"], ascending=[False, True]).iterrows():
        code = row["Carrier"]
        carrier_day = day.loc[day["Carrier"].eq(code)]
        intl = int(carrier_day.loc[carrier_day["PassengerType"].eq("I"), "total_pax"].sum())
        dom = int(carrier_day.loc[carrier_day["PassengerType"].eq("D"), "total_pax"].sum())
        carrier_rows.append([code, _fmt(row["Pax"]), _fmt(row["Boardings"]), _fmt(row["Flights"]), _fmt(dom), _fmt(intl), _share(int(row["Pax"]), total_pax)])

    region_rows = []
    for _, row in region.sort_values(["Pax", "Region"], ascending=[False, True]).iterrows():
        region_airports = day.loc[day["Region"].eq(row["Region"]), "Airport"].nunique()
        region_rows.append([row["Region"], _fmt(region_airports), _fmt(row["Pax"]), _fmt(row["Boardings"]), _fmt(row["Flights"])])

    route_rows = [[row["Airport"], row["Destination"], _fmt(row["Pax"]), _fmt(row["Boardings"]), _fmt(row["Flights"])] for _, row in route.sort_values(["Airport", "Pax", "Destination"], ascending=[True, False, True]).iterrows()]
    airport_carrier_rows = [[row["Airport"], row["Carrier"], _fmt(row["Pax"]), _fmt(row["Boardings"]), _fmt(row["Flights"])] for _, row in airport_carrier.sort_values(["Airport", "Pax", "Carrier"], ascending=[True, False, True]).iterrows()]
    hourly_rows = [[f"{hour:02d}:00–{(hour + 1) % 24:02d}:00", _fmt(national_hourly.loc[hour, "Pax"]), _fmt(national_hourly.loc[hour, "Boardings"]), _fmt(national_hourly.loc[hour, "Flights"])] for hour in range(24)]

    blocks = [
        _table("ALL AIRPORTS (all airports present in procedure output)", ["Airport", "Pax", "Boardings", "Flights", "Domestic pax", "International pax", "Intl share", "Peak hour"], airport_rows),
        _table("NATIONAL HOURLY PROFILE (all 24 hours)", ["Hour", "Pax", "Boardings", "Flights"], hourly_rows),
        _table("ALL CARRIERS", ["Carrier", "Pax", "Boardings", "Flights", "Domestic pax", "International pax", "National pax share"], carrier_rows),
        _table("AIRPORT-CARRIER DETAIL (every carrier at every airport)", ["Airport", "Carrier", "Pax", "Boardings", "Flights"], airport_carrier_rows),
        _table("ALL REGIONS", ["Region", "Active airports", "Pax", "Boardings", "Flights"], region_rows),
        _table("ALL AIRPORT-DESTINATION PAIRS", ["Airport", "Destination", "Pax", "Boardings", "Flights"], route_rows),
    ]

    # Detailed local-hour profile for every airport. This is generated dynamically,
    # so new airport codes in the stored procedure output are included automatically.
    airport_blocks: list[list[str]] = []
    for code in sorted(day["Airport"].unique()):
        airport_hour = hourly_data.loc[hourly_data["Airport"].eq(code)].groupby("hour").agg(
            Pax=("total_pax", "sum"), Boardings=("total_Boarding", "sum"), Flights=("FlightKey", "nunique"),
        )
        for hour in range(24):
            if hour not in airport_hour.index:
                airport_hour.loc[hour] = [0, 0, 0]
        airport_hour = airport_hour.sort_index()
        hrows = [[f"{hour:02d}:00", _fmt(airport_hour.loc[hour, "Pax"]), _fmt(airport_hour.loc[hour, "Boardings"]), _fmt(airport_hour.loc[hour, "Flights"])] for hour in range(24)]
        airport_blocks.append(_table(f"{code} — HOURLY PROFILE (all 24 hours)", ["Hour", "Pax", "Boardings", "Flights"], hrows))

    detail_messages = _split_blocks(blocks + airport_blocks)
    overview.insert(-1, f"Detail posts: {len(detail_messages)}")
    overview_text = "\n".join(overview)
    if len(overview_text.encode("utf-8")) > MAX_MESSAGE_BYTES:
        # The overview is normally small; fail explicitly rather than truncate it.
        raise ValueError("The overview exceeds the Teams message size limit.")
    return [overview_text, *detail_messages]


def get_webhook_url(cfg: configparser.ConfigParser) -> str:
    url = os.environ.get("PAX_TEAMS_WEBHOOK_URL", "").strip()
    if not url and cfg.has_section("teams"):
        url = cfg["teams"].get("webhook_url", "").strip()
    if not url:
        raise ValueError("Set PAX_TEAMS_WEBHOOK_URL or [teams] webhook_url in local config.ini")
    if not url.lower().startswith("https://"):
        raise ValueError("The Teams workflow webhook URL must use HTTPS")
    return url


def send_messages(webhook_url: str, messages: list[str]) -> None:
    for index, message in enumerate(messages, start=1):
        size = len(message.encode("utf-8"))
        if size > MAX_MESSAGE_BYTES:
            raise ValueError(f"Generated Teams message {index} exceeds the configured size limit ({size} bytes)")
        # The Teams channel workflow shown in the setup guide accepts Adaptive
        # Card or MessageCard payloads, not a bare {"text": ...} object.
        payload = {
            "type": "message",
            "attachments": [{
                "contentType": "application/vnd.microsoft.card.adaptive",
                "contentUrl": None,
                "content": {
                    "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                    "type": "AdaptiveCard",
                    "version": "1.2",
                    "body": [{
                        "type": "TextBlock",
                        "text": message,
                        "wrap": True,
                    }],
                },
            }],
        }
        response = requests.post(webhook_url, json=payload, timeout=30)
        if not response.ok:
            # Do not include response body or URL: either can expose sensitive data.
            raise RuntimeError(f"Teams workflow rejected message {index} with HTTP {response.status_code}")
        log.info("Posted Teams message %d of %d (%d bytes)", index, len(messages), size)


def main() -> int:
    report_date = date.today() - timedelta(days=1)
    log.info("=== PAX briefing starting; report date: %s ===", report_date.isoformat())
    try:
        cfg = load_config()
        webhook_url = get_webhook_url(cfg)
        data = fetch_pax_data(cfg)
        log.info("Stored procedure returned %d rows", len(data))
        for date_column in ("FlightDate", "event_Date"):
            if date_column in data.columns:
                returned_dates = pd.to_datetime(data[date_column], errors="coerce").dt.date.dropna()
                if not returned_dates.empty:
                    log.info(
                        "%s coverage returned by dmo.PaxCount: %s through %s; rows for report date: %d",
                        date_column, min(returned_dates), max(returned_dates),
                        int(returned_dates.eq(report_date).sum()),
                    )
        messages = build_messages(data, report_date)
        send_messages(webhook_url, messages)
    except Exception as exc:
        # Exception text is useful for diagnosis; credentials and webhook URLs are
        # deliberately never included in our own log messages.
        error_text = str(exc)
        if "webhook_url" in locals() and webhook_url:
            error_text = error_text.replace(webhook_url, "[Teams webhook URL redacted]")
        log.error("Briefing failed: %s", error_text)
        return 1
    log.info("=== Briefing complete; sent %d Teams message(s) ===", len(messages))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
