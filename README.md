# Daily PAX Briefing Agent

A local Windows Python job that calls the SQL Server stored procedure `dmo.PaxCount`, summarizes the previous operational day, and posts the result to a Microsoft Teams channel through a Teams Workflows webhook.

## How it works

```text
Windows Task Scheduler (daily, 10:00 local time)
        -> Python / pyodbc calls dmo.PaxCount
        -> pandas filters and summarizes event_Date = yesterday
        -> Adaptive Card posts to the Teams Workflows webhook
```

The stored procedure takes `@CustomerKey` and returns a rolling set of rows. The script selects yesterday locally using `event_Date` (`CAST(MaxEventTime AS date)` in the procedure), which represents when the passenger event occurred. `FlightDate` is the scheduled flight date and may differ.

## Report contents

- National passenger and boarding totals, flight count, and peak hour.
- Every airport, carrier, region, airport-carrier combination, and airport-destination pair returned for the report date.
- A complete 24-hour profile for the network and each airport.
- Numbered Teams messages when the report is too long for one post.
- A clear no-data notice if the procedure returns no rows for yesterday; older dates are never substituted.

## Setup

See [SETUP.md](SETUP.md) for installation, local configuration, Teams workflow, and Task Scheduler instructions. See [POWER_AUTOMATE_SETUP.md](POWER_AUTOMATE_SETUP.md) for connecting the existing Teams webhook workflow and [TEAMS_BRIEFING_TEMPLATE.md](TEAMS_BRIEFING_TEMPLATE.md) for report details and metric assumptions.

## Requirements

- Windows with Python 3.10 or newer.
- Microsoft ODBC Driver 17 for SQL Server.
- Python packages listed in [requirements.txt](requirements.txt).
- Network access to the SQL Server and the Teams Workflows webhook.
- A Teams/Microsoft 365 entitlement that permits the workflow, subject to tenant policy.

## Security

- `config.ini`, logs, environment files, certificate bundles, and private keys are excluded from Git.
- Keep database credentials and the Teams webhook URL on the local scheduled-task machine. Treat the webhook URL as a secret.
- The script keeps TLS certificate verification enabled and uses the Windows certificate store through `truststore`.
- Do not include real credentials, webhook URLs, production data, or run logs in issues or pull requests.

## Important data assumptions

The script sums the procedure's `total_pax` and `total_Boarding` values and counts distinct flights using `Airport + Carrier + Flight + FlightDate + Destination`. Confirm these definitions with the procedure owner before treating the summary as an operational source of record. The procedure output also cannot identify airports with zero activity unless an authoritative airport list is supplied.
