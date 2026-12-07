# Python code walkthrough

The program is intentionally a single small script so it can run from Windows Task Scheduler without hosting an application or service. The main stages are kept in separate functions in [`pax_briefing.py`](../pax_briefing.py).

## Startup and configuration

### Imports and runtime paths

The script imports `pandas`, `pyodbc`, `requests`, and `truststore`. `truststore.inject_into_ssl()` lets Requests use Windows' native certificate store while leaving TLS verification enabled. Runtime paths are based on the script directory:

- `config.ini`: local connection settings; excluded from Git.
- `pax_briefing.log`: run status and diagnostics; excluded from Git.

### `load_config()`

Reads the local INI file and checks for the required `[database]` and `[app]` sections. It uses `ConfigParser(interpolation=None)` because webhook URLs can contain percent-encoded query characters such as `%2F`.

### `get_webhook_url()`

Reads `PAX_TEAMS_WEBHOOK_URL` first, then falls back to `[teams] webhook_url`. It requires HTTPS and does not log the URL.

## Database access

### `_odbc_value()`

Wraps ODBC connection-string values safely, including closing braces, so punctuation in a server, login, or password does not break connection parsing.

### `fetch_pax_data()`

Builds the ODBC connection string and executes `dmo.PaxCount` with a parameterized `CustomerKey`. The date range is currently controlled by the stored procedure; the Python call does not send an event date. The function returns the procedure result as a DataFrame.

## Prepare and aggregate

### `_clean_text()` and `_flight_key()`

Blank labels are normalized to `Unknown`. `_flight_key()` creates the composite flight-count key from the available airport, carrier, flight number, flight date, and destination fields.

### `prepare_day()`

Checks required columns, parses `event_Date`, selects yesterday's rows, normalizes labels, converts count/hour columns to numbers, and records data-quality notes. Invalid passenger/boarding values are filled as zero. Invalid hours are noted and excluded from hourly charts, but the rows remain in day totals.

If no selected `event_Date` rows exist, it returns a no-data explanation with the procedure's event-date coverage and the number of rows whose `FlightDate` matches the report date. It never falls back to the full rolling result.

### `_aggregate()`, `_share()`, `_fmt()`, and `_table()`

These helpers group sums of the procedure's passenger and boarding measures, count distinct composite flight keys, calculate displayed shares, format counts, and create pipe-delimited text tables for Adaptive Card text blocks.

## Build Teams messages

### `_split_blocks()`

Packs complete tables into numbered detail messages. If a table is too large, it splits between rows and repeats the table header. A single oversized row causes a clear error instead of silent truncation.

### `build_messages()`

Calculates national totals, peak hour, airport/carrier/region summaries, airport–carrier and airport–destination breakdowns, and 24-hour national and airport profiles. It builds one overview message plus enough detail messages for the report. Lists are derived from data, so new airport or carrier codes in procedure output are included without code changes.

## Deliver and exit

### `send_messages()`

Wraps each report part in a Microsoft Adaptive Card payload and posts it to the Teams Workflows webhook. Each text part is capped at 18,000 bytes. TLS verification stays enabled. An unsuccessful HTTP response stops the sequence; the response body and webhook URL are not logged.

### `main()`

Sets the report date to the previous local calendar date, logs coverage and row counts for both `FlightDate` and `event_Date`, fetches and builds the report, then sends it. It returns exit code `0` after all messages are sent and `1` on failure, allowing Task Scheduler to apply its configured restart policy.

## Dependency responsibilities

| Package / component | Role |
|---|---|
| `pyodbc` | ODBC connection to SQL Server. |
| Microsoft ODBC Driver 17 | SQL Server driver used by the connection string. |
| `pandas` | Date selection, cleanup, grouping, pivots, and totals. |
| `requests` | HTTPS POST to the Teams workflow. |
| `truststore` | Integrates Python TLS clients with the Windows certificate store. |
| Windows Task Scheduler | Starts the script daily and applies restart settings. |
| Teams Workflows | Receives the webhook card and posts it to a configured channel. |

No model, AI service, or scheduled cloud compute is used by the Python application.
