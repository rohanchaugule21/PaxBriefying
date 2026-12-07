# Architecture and end-to-end flow

## System purpose

The agent is a scheduled reporting bridge between the existing SQL Server procedure and a Teams channel. SQL Server remains the source of the operational measures. Python performs date selection, aggregation, and formatting on the Windows machine. Teams Workflows receives preformatted Adaptive Cards and posts them to the configured channel.

## Component diagram

```mermaid
flowchart LR
  subgraph Windows[Existing Windows operations machine]
    SCH[Task Scheduler<br/>daily 10:00 local time]
    PY[Python process<br/>pax_briefing.py]
    CFG[(Local config.ini<br/>credentials and webhook URL)]
    LOG[(pax_briefing.log<br/>status and diagnostics)]
    SCH -->|launches| PY
    CFG -. reads at startup .-> PY
    PY --> LOG
  end

  subgraph SQL[Existing SQL Server environment]
    SP[dmo.PaxCount]
    T[(dmo.PaxHourlyDetails)]
    A[(dmo.dim_airport)]
    T --> SP
    A --> SP
  end

  subgraph M365[Microsoft 365]
    WF[Teams Workflows webhook]
    CH[Configured Teams channel]
    WF --> CH
  end

  PY -->|ODBC / EXEC with CustomerKey| SP
  SP -->|Aggregated rolling result set| PY
  PY -->|HTTPS POST: Adaptive Card<br/>overview and details| WF
```

The local configuration is a credential boundary. It is excluded from Git; the report itself contains grouped totals rather than passenger-level identifiers. The webhook URL is a bearer-style secret and must be protected like a password.

## Sequence and decision flow

```mermaid
sequenceDiagram
  participant S as Task Scheduler
  participant P as Python agent
  participant D as SQL Server / dmo.PaxCount
  participant W as Teams Workflows
  participant C as Teams channel

  S->>P: Start at 10:00 local time
  P->>P: Set report date to yesterday
  P->>D: EXEC dmo.PaxCount @CustomerKey = ?
  D-->>P: Rolling grouped rows with FlightDate and event_Date
  P->>P: Log date coverage; select event_Date = report date
  alt No matching event_Date rows
    P->>W: Send a no-data Adaptive Card with coverage details
    W->>C: Post no-data notice
  else Matching rows exist
    P->>P: Calculate national, hourly, airport, carrier, region, route metrics
    P->>P: Split detail tables into message-sized parts
    loop Overview and each detail part
      P->>W: HTTPS POST Adaptive Card
      W->>C: Post report card
    end
  end
```

## Daily processing steps

1. **Schedule:** Windows Task Scheduler starts the script at 10:00 in the machine's local time zone. It can restart a failed task twice at 10-minute intervals, as configured in the XML template.
2. **Load configuration:** Python reads `config.ini`. The webhook URL can be supplied by `PAX_TEAMS_WEBHOOK_URL`; that environment variable takes precedence. ConfigParser interpolation is disabled so percent-escaped characters in the URL are accepted.
3. **Fetch:** `pyodbc` connects with Microsoft ODBC Driver 17 and calls `dmo.PaxCount` with the configured `CustomerKey`. The current procedure call has no report-date argument.
4. **Select report day:** Python selects `event_Date = yesterday`. `event_Date` is derived from `MaxEventTime`; `FlightDate` is the scheduled flight date and may be different.
5. **Calculate:** pandas aggregates procedure measures by airport, carrier, region, airport–carrier pair, airport–destination pair, and hour. A composite key estimates distinct flights.
6. **Format:** Python builds an overview plus complete detail tables. Long tables are split at row boundaries into numbered messages. The script caps each text part at 18,000 bytes, below the limit shown for the configured workflow.
7. **Deliver:** The script wraps each message in an Adaptive Card and sends it to the Teams Workflows webhook. The workflow posts it to its selected channel.
8. **Report status:** The log records start, SQL row count, `FlightDate` and `event_Date` coverage, report-date row counts, each successful post, and failures. The webhook URL is redacted from exception text.

## Failure behavior

- **No event rows for yesterday:** a no-data card reports the `event_Date` coverage and, if applicable, the number of rows whose `FlightDate` equals the report date. The program does not backfill another day.
- **SQL, configuration, or webhook failure:** the script logs the error and exits with status 1. It does not continue sending subsequent parts after a failed post.
- **Partial delivery:** because parts are posted sequentially, earlier cards can already be in the channel if a later post fails. A Task Scheduler restart may post those earlier cards again; there is no deduplication key today.

## Network and ownership

- Outbound SQL Server connectivity is required from the scheduled-task machine.
- Outbound HTTPS access to the Teams Workflows webhook is required.
- The Teams workflow is owned by user accounts, not by the channel itself. Assign a co-owner and document who maintains its URL and connection.
- The workflow is a Microsoft 365 dependency. Confirm entitlement, tenant policy, and retention requirements with the organization; this repo does not provision licenses or cloud resources.
