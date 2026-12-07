# Daily Pax Briefing Agent

## Executive summary

The Daily Pax Briefing Agent turns the output of the existing SQL Server procedure `dmo.PaxCount` into a daily operational summary and posts it to a Microsoft Teams channel. It is designed for airport operations teams and leaders who need a concise view of passenger activity without opening Power BI for the daily check.

The job runs on an existing Windows machine at 10:00 local time. Python calls the procedure, selects rows for the prior operational day, calculates totals and airport/carrier/hour breakdowns, and sends formatted Adaptive Card messages through an existing Teams Workflows webhook. The report is generated from fixed calculations and templates; it does not use a language model or send raw procedure rows to Teams.

**Expected incremental cost:** no separate AI model, hosted application, or new data store is introduced. Zero additional cost depends on using already-licensed Microsoft 365/Teams capabilities and existing Windows/SQL infrastructure; tenant licensing and policy must be confirmed by the organization.

## Business purpose

The source report is operational data spread across airports, hours, airlines, and destinations. This project makes the daily picture easier to consume by posting a repeatable summary and complete aggregate detail to a Teams channel. The design is intended to scale with additional airport and carrier codes because report groups are derived from procedure output rather than a hard-coded list.

## Daily output

The Teams post contains a national overview and numbered detail cards when needed. It includes:

- Daily pax and boarding totals, observed airport count, distinct-flight estimate, and busiest hour.
- Domestic/international totals when the procedure's `PassengerType` codes are present.
- Every airport and carrier in the returned data, plus airport–carrier and airport–destination summaries.
- All 24 national hourly buckets and a 24-hour profile for each airport.
- A visible no-data notice if the procedure has no rows for the requested day. The program never substitutes older dates.

This is an aggregate operational briefing, not a passenger-level manifest. Airports with zero activity cannot be listed unless the source also provides an authoritative airport reference list.

## Architecture at a glance

```mermaid
flowchart LR
    TS[Windows Task Scheduler<br/>10:00 local time] --> PY[Python briefing job]
    PY -->|EXEC dmo.PaxCount<br/>CustomerKey| SQL[(SQL Server)]
    SQL -->|Rolling result set| PY
    PY -->|Filter event_Date = yesterday<br/>aggregate and format| MSG[Overview + detail cards]
    MSG -->|HTTPS Adaptive Card POST| WF[Teams Workflows webhook]
    WF --> CH[Configured Teams channel]
```

See [Architecture and workflow](docs/architecture.md) for the component diagram and step-by-step flow.

## Date and metric rules

The procedure returns both `FlightDate` and `event_Date`. In the supplied procedure, `event_Date` is `CAST(MaxEventTime AS date)` and `hour` is derived from the same event timestamp. For a briefing about passengers handled yesterday, the Python job filters on `event_Date`; `FlightDate` describes the scheduled flight date and can differ.

The procedure defines `total_pax` as a count of `CheckInSequenceNumber` rows and `total_Boarding` as a count of distinct `MaxEventTime` values within each SQL group. The program sums these procedure measures. It estimates flight counts from a composite key (`Airport`, `Carrier`, `Flight`, `FlightDate`, `Destination`). These definitions must be confirmed with the data owner before the report is treated as an audited source of record. Full definitions and caveats are in [Data and metrics](docs/data-and-metrics.md).

## Repository guide

| File | Purpose |
|---|---|
| [`pax_briefing.py`](pax_briefing.py) | SQL call, date filtering, aggregation, message creation, and webhook delivery. |
| [`requirements.txt`](requirements.txt) | Python dependencies. |
| [`config.example.ini`](config.example.ini) | Safe configuration template with placeholders only. |
| [`SETUP.md`](SETUP.md) | Installation and first-run setup. |
| [`POWER_AUTOMATE_SETUP.md`](POWER_AUTOMATE_SETUP.md) | Teams Workflows webhook setup. |
| [`task_scheduler.xml`](task_scheduler.xml) | Editable Windows Task Scheduler template. |
| [`TEAMS_BRIEFING_TEMPLATE.md`](TEAMS_BRIEFING_TEMPLATE.md) | What readers see in Teams and how to interpret it. |
| [`docs/architecture.md`](docs/architecture.md) | Architecture diagram and end-to-end flow. |
| [`docs/data-and-metrics.md`](docs/data-and-metrics.md) | Source fields, aggregation rules, assumptions, and validation questions. |
| [`docs/code-walkthrough.md`](docs/code-walkthrough.md) | Function-by-function explanation of the Python program. |
| [`docs/operations-runbook.md`](docs/operations-runbook.md) | Daily operations, deployment, recovery, and troubleshooting. |
| [`SECURITY.md`](SECURITY.md) | Secret handling and security reporting guidance. |

## Quick start

1. Install Python 3.10+, Microsoft ODBC Driver 17 for SQL Server, and packages from `requirements.txt`.
2. Copy `config.example.ini` to `config.ini` and enter local SQL credentials, `CustomerKey`, and the Teams webhook URL. Never commit `config.ini`.
3. Follow [SETUP.md](SETUP.md) to run the script manually and configure the Windows scheduled task.

## Known limits and operational checks

- The procedure itself filters a rolling window using `FlightDate`; Python then filters the returned rows by `event_Date`. It currently fetches the procedure result before applying the report-day filter. A date parameter in the procedure could reduce transfer and runtime if the database owner supports it.
- The SQL procedure's `DATEDIFF(...) <= 91` condition has no lower bound, so future `FlightDate` values would also satisfy the condition. Ask the procedure owner to review the range predicate.
- The correct time zone for `MaxEventTime`, `event_Date`, and `hour` should be confirmed with the database owner.
- Confirm the meaning of `PassengerType` (`D` and `I`) and whether the procedure's boarding measure matches the business definition of a boarding.
- The scheduled-task XML is a template. Its account, Python path, script path, working directory, and start date must match the deployment machine.
- A webhook URL is a credential. If it is exposed, disable or replace the workflow URL and update the local configuration.

This repo does not include production credentials, webhook URLs, passenger data, or runtime logs.
